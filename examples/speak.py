"""Run as a .py file after installing chibi-tiny-engine."""
import argparse
import asyncio
from pathlib import Path
from chibi_tiny_engine import ChibiTinyEngine


async def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("voice_dir", nargs="?", help="FP32 voice folder (default: AI Maid K2-3481)")
    parser.add_argument("--language", choices=("ja", "en", "zh"))
    parser.add_argument("--text")
    parser.add_argument("-o", "--output", type=Path, default=Path("voice-example.wav"))
    args = parser.parse_args()
    async with ChibiTinyEngine(args.voice_dir) as engine:
        examples = {"ja": "ふふ、おかえりなさい！", "en": "Welcome home!", "zh": "欢迎回来！"}
        text = args.text if args.text is not None else examples[args.language or engine.default_language]
        speech = await engine.synthesize(text, language=args.language)
        await asyncio.to_thread(args.output.write_bytes, speech.audio)
        print(f"{args.output}: {speech.duration:.2f} s audio, {speech.synthesis_seconds:.3f} s synthesis")


if __name__ == "__main__":
    asyncio.run(main())
