"""Serve one voice folder over HTTP with a browser-based playback UI."""
import argparse
import os
from pathlib import Path
import secrets
import sys


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("voice_dir", nargs="?", type=Path, help="FP32 folder (default: AI Maid K2-3481, ~55 MB on first use)")
    parser.add_argument("--host", default="127.0.0.1", help="listen address (default: 127.0.0.1)")
    parser.add_argument("--port", type=int, default=8765, help="listen port (default: 8765)")
    parser.add_argument("--token-file", type=Path, help="Bearer key file (32+ printable ASCII characters, "
                        "no spaces). Otherwise use CHIBI_API_KEY or a temporary key on an interactive loopback terminal")
    parser.add_argument("--dictionary", type=Path, help="user dictionary TSV (default: in memory)")
    parser.add_argument("--voice", help="speaker name for a multi-speaker model")
    parser.add_argument("--default-language", choices=("ja", "en", "zh"))
    parser.add_argument("--yomi", type=Path, help="override the bundled Japanese reader folder")
    parser.add_argument("--workers", type=int, default=3)
    parser.add_argument("--threads", type=int, default=2)
    parser.add_argument("--queue-size", type=int, default=9)
    args = parser.parse_args()

    from aiohttp import web
    from chibi_tiny_engine import ChibiTinyEngine
    from .app import make_app

    if not 1 <= args.port <= 65535:
        parser.error("--port must be between 1 and 65535")
    if not args.host.strip():
        parser.error("--host must be a non-empty address")
    if args.voice_dir is not None and not (args.voice_dir / "model.safetensors").is_file():
        parser.error(f"Missing model.safetensors in {args.voice_dir}")
    token = os.getenv("CHIBI_API_KEY")
    if args.token_file is not None:
        try:
            token = args.token_file.read_bytes().rstrip(b"\r\n")
        except OSError as exc:
            parser.error(str(exc))
    temporary = token is None
    if temporary:
        if args.host not in ("127.0.0.1", "::1") or not sys.stderr.isatty():
            parser.error("Set CHIBI_API_KEY or provide --token-file when running unattended or beyond loopback")
        token = secrets.token_urlsafe(32)
    try:
        if args.dictionary is not None:
            args.dictionary.parent.mkdir(parents=True, exist_ok=True)
        engine = ChibiTinyEngine(args.voice_dir, voice=args.voice, yomi=args.yomi,
                                 dictionary=args.dictionary, default_language=args.default_language,
                                 workers=args.workers, threads=args.threads, queue_size=args.queue_size)
        app = make_app(engine, token=token, manage_engine=True)
    except (ValueError, OSError) as exc:
        parser.error(str(exc))
    if temporary:
        print(f"Temporary API key for this session: {token}", file=sys.stderr)
    web.run_app(app, host=args.host, port=args.port, access_log=None, handler_cancellation=True,
                shutdown_timeout=20, keepalive_timeout=15)
