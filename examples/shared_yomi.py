"""Share one chibi-yomi across two independent engines, optionally with different voices."""
import argparse
import asyncio
from pathlib import Path

from chibi_tiny_engine import ChibiTinyEngine, ChibiYomi


async def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("voice_dir", nargs="?", type=Path, default=Path("voices/maid-k2-3481"))
    parser.add_argument("other_voice_dir", nargs="?", type=Path, help="defaults to the first voice")
    args = parser.parse_args()
    yomi = ChibiYomi()
    async with (
        ChibiTinyEngine(args.voice_dir, yomi=yomi, workers=1) as first,
        ChibiTinyEngine(args.other_voice_dir or args.voice_dir, yomi=yomi, workers=1) as second,
    ):
        # In a dialogue application, keep both engines open across turns.
        replies = await asyncio.gather(
            first.synthesize("ふふ、おかえりなさい！", language="ja"),
            second.synthesize("ただいま！", language="ja"),
        )
        for index, speech in enumerate(replies, start=1):
            path = Path(f"reply-{index}.wav")
            await asyncio.to_thread(path.write_bytes, speech.audio)
            print(path, f"{speech.duration:.2f} s")


if __name__ == "__main__":
    asyncio.run(main())
