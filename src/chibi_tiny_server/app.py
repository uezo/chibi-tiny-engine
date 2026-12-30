"""ChibiTinyEngine HTTP service. Synthesis runs in isolated worker processes."""
import asyncio
from concurrent.futures.process import BrokenProcessPool
import hmac
from html import escape
from string import Template
import json
from pathlib import Path
import time

from aiohttp import web

from chibi_tiny_engine import EngineBusy, EngineUnavailable, ChibiTinyEngine, NothingToSay
from chibi_tiny_engine.lexicon import Conflict, MAX_BYTES


def speech_args(j, preview, profile):
    if not isinstance(j, dict):
        raise ValueError("Expected JSON object")
    options = dict(j)
    if preview:
        entry = options.pop("entry", None)
        if not isinstance(entry, dict):
            raise ValueError("試聴する単語を入力してください。")
    if set(options) - {"text", "input", "voice", "model", "language", "speed", "exclamation_strength",
                        "laugh", "seed", "response_format"}:
        raise ValueError("Unexpected JSON field")
    if ("text" in options) == ("input" in options):
        raise ValueError("Provide exactly one of text or input")
    if (options.pop("voice", profile.voice) != profile.voice or
            options.pop("model", "chibi-tts") not in ("chibi-tts", profile.voice, *profile.aliases)):
        raise ValueError(f"Only {profile.voice} is available")
    if any(v is None for v in options.values()):
        raise ValueError("Null options are not supported")
    if "input" in options:
        options["text"] = options.pop("input")
    if preview:
        options.setdefault("language", "ja")
        options["preview"] = entry
    return options


def error(status, message):
    headers = {"Retry-After": "1"} if status in (429, 503) else {}
    return web.json_response({"error": message}, status=status, headers=headers)


def make_app(engine: ChibiTinyEngine, *, token: str | bytes, manage_engine: bool = False):
    """Share a running engine or let aiohttp own startup and shutdown."""
    if isinstance(token, str):
        token = token.encode()
    if not isinstance(token, bytes) or len(token) < 32 or not all(33 <= b <= 126 for b in token):
        raise ValueError("API key must contain at least 32 printable ASCII characters without spaces")
    app = web.Application(client_max_size=16384)

    async def lifespan(app):
        if manage_engine:
            await engine.astart()
        elif not engine.ready:
            raise RuntimeError("Start the shared engine before serving HTTP")
        try:
            profile = engine.profile
            icon = profile.folder / "icon.webp"
            if icon.is_file():
                pages["/icon.webp"] = ("image/webp", icon.read_bytes())
            labels = {"ja": "日本語", "en": "English", "zh": "中文"}
            choices = "".join(
                f'<option value="{lang}"{" selected" if lang == profile.default_language else ""}>{labels[lang]}</option>'
                for lang in profile.languages
            )
            html = Template((ui / "index.html").read_text(encoding="utf-8")).substitute(
                name=escape(profile.name), example=escape(profile.example),
                choices=choices, single="disabled" if len(profile.languages) == 1 else "",
                icon='<img src="/icon.webp" alt="" width="70" height="70">' if icon.is_file() else '',
                favicon='<link rel="icon" href="/icon.webp">' if icon.is_file() else '',
                rate=f"{profile.sample_rate / 1000:g}", speed=profile.speed,
                strength=profile.exclamation_strength, mode=profile.laugh,
                has_laugh=int(bool(profile.timings)))
            pages["/"] = ("text/html", html.encode())
            print(f"{profile.voice} ready: {engine.workers} workers, {engine.threads} threads each, {engine.capacity} slots")
            yield
        finally:
            if manage_engine:
                await engine.aclose()

    def authorized(request):
        return hmac.compare_digest(request.headers.get("Authorization", "").encode(), b"Bearer " + token)

    def unavailable():
        # Only the standalone service may request a restart.
        if manage_engine:
            raise web.GracefulExit()
        return error(503, "Synthesis engine unavailable")

    async def health(request):
        if not engine.ready:
            return unavailable()
        state = {"status": "ok"}
        if authorized(request):
            state.update(voice=engine.profile.voice, precision="fp32", sample_rate=engine.profile.sample_rate,
                         languages=engine.profile.languages, default_language=engine.default_language,
                         workers=engine.workers, threads=engine.threads,
                         queue_size=engine.capacity - engine.workers,
                         in_flight=engine.in_flight, capacity=engine.capacity)
        return web.json_response(state, headers={"Cache-Control": "no-store"})

    async def dictionary(request):
        if not authorized(request):
            return error(401, "Bearer token required")
        lexicon = engine.lexicon
        current = lexicon.current
        if request.method in ("PUT", "DELETE"):
            if request.content_type != "application/json":
                return error(415, "Send application/json")
            try:
                async with asyncio.timeout(10):
                    item = json.loads((await request.read()).decode("utf-8"))
                if not isinstance(item, dict):
                    raise ValueError("Expected JSON object")
                current = await asyncio.to_thread(lexicon.update, item, delete=request.method == "DELETE")
            except TimeoutError:
                return error(408, "Request body timed out")
            except Conflict as exc:
                return error(409, str(exc))
            except (UnicodeError, json.JSONDecodeError, RecursionError):
                return error(400, "Invalid JSON")
            except ValueError as exc:
                return error(400, str(exc))
            except OSError:
                return error(500, "辞書を保存できませんでした。")
        items, revision, tsv = current
        headers = {"Cache-Control": "no-store"}
        if request.path == "/dictionary.tsv":
            headers["Content-Disposition"] = 'attachment; filename="words.tsv"'
            return web.Response(text=tsv, content_type="text/tab-separated-values", headers=headers)
        return web.json_response({"revision": revision, "entries": [
            {"word": w, "reading": r} for w, r in items]}, headers=headers)

    async def import_dictionary(request):
        if not authorized(request):
            return error(401, "Bearer token required")
        if request.content_type != "text/tab-separated-values":
            return error(415, "Content-Type は text/tab-separated-values を指定してください。")
        options = request.query
        if any(k not in ("apply", "overwrite") or v not in ("0", "1") for k, v in options.items()):
            return error(400, "apply と overwrite は 0 または 1 を指定してください。")
        try:
            async with asyncio.timeout(15):
                raw = await request.clone(client_max_size=MAX_BYTES + 1).read()
            if len(raw) > MAX_BYTES:
                return error(413, "ファイルの上限は2 MiBです。")
            result = await asyncio.to_thread(
                engine.lexicon.import_tsv, raw, apply=options.get("apply") == "1",
                overwrite=options.get("overwrite") == "1",
                revision=request.headers.get("If-Match", "").strip('"'))
        except web.HTTPRequestEntityTooLarge:
            return error(413, "ファイルの上限は2 MiBです。")
        except TimeoutError:
            return error(408, "ファイルの受信がタイムアウトしました。")
        except Conflict as exc:
            return error(409, str(exc))
        except ValueError as exc:
            return error(400, str(exc))
        except OSError:
            return error(500, "辞書を保存できませんでした。")
        return web.json_response(result, headers={"Cache-Control": "no-store"})

    async def speech(request):
        if not authorized(request):
            return error(401, "Bearer token required")
        if request.content_type != "application/json":
            return error(415, "Send application/json")
        try:
            async with asyncio.timeout(10):
                payload = json.loads((await request.read()).decode("utf-8"))
            args = speech_args(payload, request.path == "/dictionary/preview", engine.profile)
        except TimeoutError:
            return error(408, "Request body timed out")
        except (UnicodeError, json.JSONDecodeError, RecursionError):
            return error(400, "Invalid JSON")
        except ValueError as exc:
            return error(400, str(exc))
        start = time.perf_counter()
        try:
            async with asyncio.timeout(60):
                result = await engine.synthesize(**args)
        except TimeoutError:
            return error(504, "Synthesis timed out")
        except EngineBusy as exc:
            return error(429, str(exc))
        except (BrokenProcessPool, EngineUnavailable):
            return unavailable()
        except NothingToSay as exc:
            return error(422, str(exc))
        except ValueError as exc:
            return error(400, str(exc))
        except Exception as exc:
            print("Synthesis error:", type(exc).__name__)
            return error(500, "Synthesis failed")
        total = time.perf_counter() - start
        mime = "audio/wav" if result.response_format == "wav" else "application/octet-stream"
        return web.Response(body=result.audio, content_type=mime, headers={
            "Cache-Control": "no-store", "X-Sample-Rate": str(result.sample_rate),
            "X-Audio-Seconds": f"{result.duration:.4f}",
            "Server-Timing": f"synth;dur={result.synthesis_seconds*1000:.1f}, total;dur={total*1000:.1f}"})

    # Serve only the reviewed UI files. No directory listing or arbitrary paths.
    ui = Path(__file__).resolve().parent / "ui"
    pages = {
        "/": None,
        "/dictionary.js": ("text/javascript", (ui / "dictionary.js").read_bytes()),
        "/ui.js": ("text/javascript", (ui / "ui.js").read_bytes()),
        "/style.css": ("text/css", (ui / "style.css").read_bytes()),
        "/icon.webp": None,
    }

    async def page(request):
        if pages[request.path] is None:
            raise web.HTTPNotFound()
        mime, body = pages[request.path]
        return web.Response(body=body, content_type=mime, headers={
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
            "Referrer-Policy": "no-referrer",
            "Content-Security-Policy": ("default-src 'none'; script-src 'self'; style-src 'self'; "
                                        "img-src 'self'; media-src blob:; connect-src 'self'; "
                                        "frame-ancestors 'none'; base-uri 'none'; form-action 'none'"),
        })

    for route in pages:
        app.router.add_get(route, page)
    app.cleanup_ctx.append(lifespan)
    app.router.add_get("/health", health)
    app.router.add_get("/dictionary", dictionary)
    app.router.add_put("/dictionary", dictionary)
    app.router.add_delete("/dictionary", dictionary)
    app.router.add_get("/dictionary.tsv", dictionary)
    app.router.add_post("/dictionary/import", import_dictionary)
    app.router.add_post("/dictionary/preview", speech)
    app.router.add_post("/synthesize", speech)
    return app
