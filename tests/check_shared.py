"""Integration checks using the installed wheel, with two engines using the same voice."""
import asyncio
from pathlib import Path
import tempfile
from unittest.mock import patch

from chibi_tiny_engine import ChibiTinyEngine, ChibiYomi
from chibi_tiny_engine.reader import text


async def check():
    folder = Path("voices/maid-k2-3481")
    yomi = ChibiYomi()
    a = ChibiTinyEngine(folder, workers=2, yomi=yomi)
    b = ChibiTinyEngine(folder, workers=1, yomi=yomi)
    assert a.yomi is b.yomi is yomi and not yomi.ready
    phrase = "はしを見てください。"
    entries = [{"word":"はし", "reading":s} for s in ("ハ'シ", "ハシ'")]
    with patch.object(text, "reader", wraps=text.reader) as load:
        try:
            await asyncio.gather(a.astart(), b.astart())
            assert yomi.ready and load.call_count == 1
            base = yomi._for_request(())
            refs = {}
            for i, engine in enumerate((a, b)):
                for j, entry in enumerate(entries):
                    refs[i,j] = (await engine.synthesize(phrase, preview=entry)).audio
                assert refs[i,0] != refs[i,1]
                engine.lexicon.update(dict(entries[i], revision=engine.lexicon.current[1]))
            for _ in range(3):
                results = await asyncio.gather(*(
                    engine.synthesize(phrase, preview=entries[1-i] if override else None)
                    for i,engine in enumerate((a,b)) for override in (False, True, False, True)
                ))
                expected = [refs[i,i^j] for i in range(2) for j in (0,1,0,1)]
                assert [s.audio for s in results] == expected
            assert base is yomi._for_request(())
            assert "はし" not in base.words.readings
            jobs = [a.submit(phrase) for _ in range(5)]
            await a.aclose()
            assert all(j.result().audio == refs[0,0] for j in jobs)
            assert yomi.ready and b.ready and not a.ready
            assert (await b.synthesize(phrase)).audio == refs[1,1]
            assert load.call_count == 1
            del base
        finally:
            await asyncio.gather(a.aclose(), b.aclose())
    assert not yomi.ready
    private = ChibiTinyEngine(folder, workers=1)
    assert private.yomi is not yomi
    async with private:
        assert private.yomi.ready and not yomi.ready
        assert (await private.synthesize(phrase, preview=entries[0])).audio == refs[0,0]
        assert (await private.synthesize("ふふ。" + "あ" * 345, speed=.9)).duration > 30
    assert not private.yomi.ready
    with tempfile.TemporaryDirectory() as root:
        invalid = ChibiYomi(root)
        try:
            await ChibiTinyEngine(folder,yomi=invalid).astart()
        except FileNotFoundError:
            assert not invalid.ready
        else:
            raise AssertionError("missing yomi model was accepted")
    print("PASS concurrent startup, single reader load, per-voice dictionaries and previews, "
          "drain, last close, internal reader, long input and startup failure")


if __name__ == "__main__":
    asyncio.run(check())
