"""Test the installed HTTP API and web UI on loopback."""
import asyncio
import json
from pathlib import Path
import secrets
import sys
import tempfile

from aiohttp.test_utils import TestClient, TestServer
from chibi_tiny_server.app import make_app
from chibi_tiny_engine import ChibiTinyEngine


async def check(models, path, yomi=None):
    engine = ChibiTinyEngine(models, yomi=yomi, dictionary=path, workers=2, queue_size=1)
    key = secrets.token_hex(20)
    headers = {"Authorization": "Bearer " + key}
    async with engine:
        for invalid in ("", b"short", "x" * 32 + " "):
            try:
                make_app(engine, token=invalid)
            except ValueError:
                continue
            raise AssertionError("invalid token accepted")
        app = make_app(engine, token=key.encode())
        async with TestClient(TestServer(app, host="127.0.0.1")) as client:
            async def post(data, route="/synthesize", status=200):
                async with client.post(route, json=data, headers=headers) as r:
                    body = await r.read()
                    assert r.status == status, (r.status, body[:100])
                    if status == 200:
                        assert r.headers["X-Sample-Rate"] == "24000"
                        assert "synth;dur=" in r.headers["Server-Timing"]
                    if status == 429:
                        assert r.headers["Retry-After"] == "1"
                    return body

            async def dictionary():
                async with client.get("/dictionary", headers=headers) as r:
                    return await r.json()

            async with client.get("/health", headers=headers) as r:
                health = await r.json()
                assert health["capacity"] == 3 and health["voice"] == engine.profile.voice
                assert (health["workers"], health["threads"], health["queue_size"]) == (2, 2, 1)
                assert health["languages"] == list(engine.profile.languages)
                assert health["default_language"] == engine.default_language == "ja"
            async with client.get("/") as r:
                html = await r.text()
                assert r.status == 200 and f"<h1>{engine.profile.name}</h1>" in html
                assert f'data-mode="{engine.profile.laugh}"' in html
                assert ('/icon.webp' in html) == (engine.profile.folder/"icon.webp").exists()
                assert 'value="ja" selected' in html
                for code in ("en", "zh"):
                    assert (f'<option value="{code}"' in html) == (code in engine.profile.languages)
            for route in ("/ui.js", "/dictionary.js", "/style.css"):
                async with client.get(route) as r:
                    assert r.status == 200 and await r.read()
            for invalid in ("fr", "", ["zh"], None):
                await post({"text":"Hello", "language":invalid}, status=400)
            for lang, phrase in (("en", "Hello there!"), ("zh", "早上好！")):
                opts = {"text":phrase, "language":lang}
                if lang not in engine.profile.languages:
                    await post(opts, status=400)
                    continue
                direct, rest = await asyncio.gather(engine.synthesize(phrase, language=lang), post(opts))
                assert direct.audio == rest and len(rest) > 1000
                assert await post(dict(opts, response_format="pcm")) == rest[44:]
                await post(dict(opts, text="..."), status=422)
                if lang == "zh":
                    mixed = "请用USB播放Beethoven的XYZ。"
                    combined = await post(dict(opts, text=mixed))
                    assert combined == (await engine.synthesize(mixed, language="zh")).audio
                    assert combined != await post(dict(opts, text="请用播放的。"))
            await post({"text":"あ", "voice":"invalid"},status=400)
            await post({"text":"あ", "model":"invalid"},status=400)
            await post({"text":"あ", "speed":None},status=400)
            async with client.post("/synthesize",json={"text":"テスト"}) as r:
                assert r.status == 401
            for opts in ({"text":""}, {"text":"あ", "speed":0}, {"text":"あ","input":"あ"},
                         {"text":"あ","preview":{}}, {"input":"あ","laugh":"unknown"}):
                await post(opts,status=400)
            await post({"text":"。"},status=422)
            await post({"text":"あ"},route="/dictionary/preview",status=400)
            line = "ふふ、白猫ですね！"
            payload = {"text":line}
            entry = {"word":"白猫", "reading":"クロネコ"}
            await post({"input": line}, route="/v1/audio/speech", status=404)
            direct, rest = await asyncio.gather(engine.synthesize(line), post(payload))
            assert direct.audio == rest
            assert await post(dict(payload, language="ja")) == rest
            assert (await post(dict(payload,response_format="pcm"))) == rest[44:]
            preview = await post(dict(payload,entry=entry), "/dictionary/preview")
            assert preview != rest and preview == (await engine.synthesize(line,preview=entry)).audio
            rev = (await dictionary())["revision"]
            async with client.put("/dictionary", json=dict(entry, revision=rev), headers=headers) as r:
                assert r.status == 200
            assert preview == (await engine.synthesize(line)).audio
            assert preview == await post(payload)
            async with client.get("/dictionary.tsv",headers=headers) as r:
                incoming = await r.read() + "橋\tハシ'\n".encode()
            tsv = dict(headers, **{"Content-Type":"text/tab-separated-values"})
            async with client.post("/dictionary/import",data=incoming,headers=tsv) as r:
                info = await r.json()
                assert r.status == 200 and len(info["additions"]) == 1
            tsv["If-Match"] = json.dumps(info["revision"])
            async with client.post("/dictionary/import?apply=1", data=incoming, headers=tsv) as r:
                assert r.status == 200 and (await r.json())["total"] == 2
            async with client.delete("/dictionary",json={"original":"白猫","revision":(await dictionary())["revision"]},
                                     headers=headers) as r:
                assert r.status == 200
            assert path.read_text() == "chibi-yomi-words 3\n橋\tハシ'\n"
            jobs = [engine.submit("おはようございます。今日は良いお天気ですね。" * 4) for _ in range(3)]
            await post(payload,status=429)
            await asyncio.gather(*(asyncio.wrap_future(j) for j in jobs))
        assert engine.ready and (await engine.synthesize(line)).audio == rest
    assert not engine.ready
    print("PASS direct / REST bytes, removed route returns 404, auth, input, shared capacity, dictionary, TSV, lifecycle")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("voices/maid-k2-3481")
        asyncio.run(check(folder, Path(tmp) / ".chibi-tiny" / "words.tsv"))
