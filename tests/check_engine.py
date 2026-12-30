"""Integration test. Run with the installed wheel, without the REST dependencies."""
import asyncio
from concurrent.futures import ThreadPoolExecutor
import sys
import threading
import time

from chibi_tiny_engine import EngineBusy, EngineUnavailable, ChibiTinyEngine, NothingToSay


def rejects(exc, call, *args, **kwargs):
    try:
        call(*args, **kwargs)
    except exc:
        return
    raise AssertionError(f"Expected {exc}")


async def main():
    folder = sys.argv[1] if len(sys.argv) > 1 else "voices/maid-k2-3481"
    engine = ChibiTinyEngine(folder, workers=3, queue_size=5)
    rejects(EngineUnavailable, engine.submit, "こんにちは。")
    rejects(ValueError, ChibiTinyEngine, folder, workers=0)
    async with engine:
        assert "aiohttp" not in sys.modules
        assert "chibi_tts" in sys.modules and "chibi_yomi" in sys.modules
        phrase = "ふふ、白猫ですね！"
        alt = {"word": "白猫", "reading": "クロネコ"}
        profile = engine.profile
        variation = {"laugh": "off"} if profile.laugh == "auto" else {"speed": 1.25 if profile.speed <= 1 else .9}
        strength = 0. if profile.exclamation_strength >= .5 else 1.
        options = [{}, {"preview": alt}, variation, {"exclamation_strength": strength}]
        ref = [await engine.synthesize(phrase, **args) for args in options]
        assert len({x.audio for x in ref}) == len(ref)
        pcm = await engine.synthesize(phrase, response_format="pcm")
        assert pcm.audio == ref[0].audio[44:] and len(pcm.audio) == 2 * pcm.samples
        assert pcm.duration == pcm.samples/24000
        rejects(ValueError, engine.submit, phrase, speed=float("nan"))
        rejects(ValueError, engine.submit, phrase, seed=True)
        try:
            await engine.synthesize("。")
        except NothingToSay:
            pass
        else:
            raise AssertionError("Expected NothingToSay")

        gate = threading.Barrier(8)
        def call(i):
            gate.wait(10)
            # Four event loops on separate threads, four plain threaded callers.
            args = options[i % 4]
            if i < 4:
                return asyncio.run(engine.synthesize(phrase, **args))
            return engine.submit(phrase, **args).result(timeout=15)
        loop = asyncio.get_running_loop()
        with ThreadPoolExecutor(8) as threads:
            jobs = [loop.run_in_executor(threads, call, i) for i in range(8)]
            results = await asyncio.gather(*jobs)
        assert all(x.audio==ref[i%4].audio for i,x in enumerate(results))
        print("PASS 8 threads / 4 event loops + Future, settings isolated")

        long = "おはようございます。今日は、いいお天気ですね。" * 5
        t = time.perf_counter()
        jobs = [engine.submit(long) for _ in range(3)]
        old = engine.submit(phrase)
        extra = [engine.submit(phrase) for _ in range(4)]
        assert engine.in_flight == 8
        rejects(EngineBusy, engine.submit, phrase)
        assert extra[-1].cancel()
        assert engine.in_flight == 7
        raw = "白猫\tクロネコ\n".encode()
        lex = engine.lexicon
        lex.import_tsv(raw, apply=True, revision=lex.current[1])
        new = engine.submit(phrase)
        async with asyncio.timeout(3):
            while not jobs[0].running():
                assert not jobs[0].done(), "job finished before cancellation test"
                await asyncio.sleep(.001)
        waiter = asyncio.wrap_future(jobs[0])
        waiter.cancel()
        await asyncio.sleep(0)
        assert not jobs[0].cancelled() and engine.in_flight == 8
        ticks = 0
        while not all(job.done() for job in jobs):
            ticks += 1
            await asyncio.sleep(.01)
        elapsed = time.perf_counter()-t
        audio = [job.result() for job in jobs]
        assert ticks >= 2
        assert (await asyncio.wrap_future(old)).audio == ref[0].audio
        assert (await asyncio.wrap_future(new)).audio == ref[1].audio
        await asyncio.gather(*(asyncio.wrap_future(f) for f in extra[:-1]))
        print("PASS cancellation, capacity, dictionary snapshot, ticks", ticks,
              "3 jobs wall",round(elapsed,3),"sum",round(sum(x.synthesis_seconds for x in audio),3))
        last = engine.submit(phrase)
    assert last.result().audio == ref[1].audio and engine.in_flight == 0
    rejects(EngineUnavailable, engine.submit, phrase)
    await engine.aclose()
    print("PASS shutdown drains, no HTTP")


if __name__ == "__main__":
    asyncio.run(main())
