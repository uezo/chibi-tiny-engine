"""A bounded, thread-safe chibi-tts process pool shared by sync and asyncio callers."""
import asyncio
from concurrent.futures import Future, ProcessPoolExecutor, ThreadPoolExecutor
from concurrent.futures.process import BrokenProcessPool
from dataclasses import dataclass, replace
import multiprocessing
import os
from pathlib import Path
import threading
import time

from chibi_tts import text
from .reader import ChibiYomi, MissingReading, PreparedReader
from .voice import Voice, number


class EngineBusy(RuntimeError):
    """The admission limit has been reached. No job was queued."""


class EngineUnavailable(RuntimeError):
    """The engine has not started, is closing, or has lost a worker."""


class NothingToSay(ValueError):
    """The reader found no speakable text or could not split an utterance."""


@dataclass(frozen=True, slots=True)
class Speech:
    audio: bytes
    response_format: str
    samples: int
    synthesis_seconds: float
    sample_rate: int

    @property
    def duration(self) -> float:
        return self.samples / self.sample_rate


def _initialize(profile, probe, threads, barrier):
    try:
        from .worker import init
        init(threads, barrier, profile, probe)
    except BaseException:
        barrier.abort()
        raise


def _synthesize(plain, spans, speed, strength, seed, fmt, prepared):
    from .worker import synth
    return synth(plain, spans, speed, strength, seed, fmt, prepared)


def _synthesize_intl(language, source, speed, seed, fmt):
    from .worker import synth_intl
    return synth_intl(language, source, speed, seed, fmt)


def _dispatch_intl(pool, language, source, speed, seed, fmt):
    started = time.perf_counter()
    raw, samples, rate = pool.submit(_synthesize_intl, language, source, speed, seed, fmt).result()
    if raw is None:
        raise NothingToSay(f"No readable text for {language} or phrase too long")
    return Speech(raw, fmt, samples, time.perf_counter() - started, rate)


def _dispatch(pool, yomi, rules, source, speed, strength, mode, seed, fmt, words):
    """One admitted job covers both stages. Never run inference on the caller's loop."""
    started = time.perf_counter()
    reader = yomi._for_request(words)
    plain, spans = rules.annotations(source, mode)
    prepared = PreparedReader()
    pieces = text.sentences(text.finished(plain))
    while True:
        try:
            prepared.prepare(reader, pieces)
        except ValueError as exc:
            raise NothingToSay("No readable Japanese or phrase too long") from exc
        try:
            raw, samples, rate = pool.submit(_synthesize, plain, spans, speed, strength,
                                             seed, fmt, prepared).result()
            break
        except MissingReading as exc:
            # The upstream renderer can split a sentence after predicting its
            # frame count. Cache the additional pieces under the SAME dictionary.
            piece = exc.args[0]
            if not piece or piece in prepared.layers:
                raise
            # Include siblings so one split at commas costs just one retry.
            pieces = next((parts for parent in prepared.layers
                           if piece in (parts := text.shorter(parent))), (piece,))
    if raw is None:
        raise NothingToSay("No readable Japanese or phrase too long")
    return Speech(raw, fmt, samples, time.perf_counter() - started, rate)


class ChibiTinyEngine:
    """Start once via 'with' or 'async with', then share across threads and loops.

    Omitting voice_dir synchronously prepares AI Maid K2-3481 at construction
    (about 55 MB on first use). An explicit folder always stays local.
    """

    def __init__(self, voice_dir=None, *, voice=None, yomi=None, dictionary=None, default_language=None,
                 workers=3, threads=2, queue_size=9):
        for key, size, minimum in (("workers", workers, 1), ("threads", threads, 1),
                                   ("queue_size", queue_size, 0)):
            if type(size) is not int or size < minimum:
                raise ValueError(f"{key} must be an integer >= {minimum}")
        if voice_dir is None:
            from .default_voice import default_voice_dir
            voice_dir = default_voice_dir(voice)
        self._folder = Path(voice_dir).absolute()
        self._voice = voice
        self._default_language = default_language
        self._profile = None
        self._yomi = yomi if isinstance(yomi, ChibiYomi) else ChibiYomi(yomi)
        self._dispatchers = None
        self._rules = None
        self._dictionary = Path(dictionary).absolute() if dictionary is not None else None
        self.workers, self.threads = workers, threads
        self.capacity = workers + queue_size
        # Lifecycle operations may wait on processes. Submission never acquires
        # that lock or waits for a worker, file I/O, or another caller's loop.
        self._lifecycle = threading.Lock()
        self._lock = threading.Lock()
        self._pool = None
        self._lexicon = None
        self._pending = 0
        self._broken = False
        self._closed = False

    @property
    def yomi(self) -> ChibiYomi:
        return self._yomi

    @property
    def profile(self) -> Voice:
        if self._profile is None:
            raise EngineUnavailable("Start the engine first")
        return self._profile

    @property
    def default_language(self) -> str:
        return self.profile.default_language

    @property
    def in_flight(self):
        with self._lock:
            return self._pending

    @property
    def ready(self):
        with self._lock:
            return self._pool is not None and not self._broken

    @property
    def lexicon(self):
        if self._lexicon is None:
            raise EngineUnavailable("Start the engine first")
        return self._lexicon

    def start(self):
        """Blocking warm-up. Async callers should use async with or astart()."""
        with self._lifecycle:
            if self._closed or self._broken:
                raise EngineUnavailable("Create a new engine after shutdown or worker failure")
            if self._pool is not None:
                return self
            profile = Voice.load(self._folder, self._voice)
            if self._default_language is not None:
                profile = replace(profile, default_language=profile.resolve_language(self._default_language))
            from .lexicon import Lexicon
            from .laugh import Rules
            lexicon = Lexicon(self._dictionary)
            rules = Rules(profile.timings)
            ctx = multiprocessing.get_context("spawn")
            barrier = ctx.Barrier(self.workers)
            pool = None
            self._yomi._acquire()
            try:
                probe = PreparedReader()
                probe.prepare(self._yomi._for_request(()), ("こんにちは。",))
                pool = ProcessPoolExecutor(max_workers=self.workers, mp_context=ctx,
                                           initializer=_initialize,
                                           initargs=(profile, probe, self.threads, barrier))
                # The barrier in init ensures every model has rendered a test clip.
                jobs = [pool.submit(os.getpid) for _ in range(self.workers)]
                for job in jobs:
                    job.result()
                dispatchers = ThreadPoolExecutor(max_workers=self.workers,
                                                 thread_name_prefix="chibi-yomi")
            except BaseException:
                barrier.abort()
                if pool is not None:
                    pool.shutdown(wait=True, cancel_futures=True)
                self._yomi._release()
                raise
            with self._lock:
                self._profile = profile
                self._lexicon = lexicon
                self._rules = rules
                self._dispatchers = dispatchers
                self._pool = pool
            return self

    async def astart(self):
        startup = asyncio.create_task(asyncio.to_thread(self.start))
        try:
            return await asyncio.shield(startup)
        except asyncio.CancelledError:
            # No context manager will call __aexit__ if __aenter__ is cancelled.
            try:
                await startup
            finally:
                await self.aclose()
            raise

    def _done(self, job):
        with self._lock:
            self._pending -= 1
            if not job.cancelled() and isinstance(job.exception(), BrokenProcessPool):
                self._broken = True

    def submit(self, text: str, *, language: str | None = None,
               speed: float | None = None, exclamation_strength: float | None = None,
               laugh: str | None = None, seed: int = 0, response_format: str = "wav",
               preview: dict | None = None) -> Future[Speech]:
        """Submit without waiting. The Future is independent of any asyncio loop."""
        if not isinstance(text, str) or not text.strip() or len(text) > 400 or "\x00" in text:
            raise ValueError("Expected 1 to 400 characters")
        text.encode("utf-8")
        profile = self.profile
        language = profile.resolve_language(language)
        speed = profile.speed if speed is None else number("speed", speed, .5, 2.)
        strength = (profile.exclamation_strength if exclamation_strength is None
                    else number("exclamation_strength", exclamation_strength, 0., 1.))
        laugh = profile.laugh if laugh is None else laugh
        if response_format not in ("wav", "pcm") or laugh not in ("auto", "tagged", "off"):
            raise ValueError("response_format: wav/pcm, laugh: auto/tagged/off")
        if type(seed) is not int or not 0 <= seed < 2**31:
            raise ValueError("seed must be an integer from 0 to 2147483647")
        if language == "ja":
            lexicon = self.lexicon
            words = lexicon.current[0] if preview is None else lexicon.preview(preview)
        elif preview is not None:
            raise ValueError("Dictionary preview requires language='ja'")
        with self._lock:
            if self._pool is None or self._broken:
                raise EngineUnavailable("Engine is not running")
            if self._pending >= self.capacity:
                raise EngineBusy("Synthesis queue full")
            if language == "ja":
                job = self._dispatchers.submit(_dispatch, self._pool, self._yomi, self._rules,
                                               text, speed, strength, laugh, seed, response_format, words)
            else:
                job = self._dispatchers.submit(_dispatch_intl, self._pool, language, text,
                                               speed, seed, response_format)
            self._pending += 1
        # Register outside the lock. Completed futures run callbacks inline.
        job.add_done_callback(self._done)
        return job

    async def synthesize(self, text: str, **options) -> Speech:
        """Await on the caller's loop. Cancellation only frees a slot when work actually stops."""
        return await asyncio.wrap_future(self.submit(text, **options))

    def close(self):
        """Reject new work and drain accepted jobs. Safe to call repeatedly."""
        with self._lifecycle:
            with self._lock:
                pool, self._pool = self._pool, None
                self._closed = True
            if pool is not None:
                # Accepted jobs may still need to submit their TTS phase.
                self._dispatchers.shutdown(wait=True)
                pool.shutdown(wait=True)
                self._yomi._release()

    async def aclose(self):
        await asyncio.to_thread(self.close)

    def __enter__(self):
        return self.start()

    def __exit__(self, *args):
        self.close()

    async def __aenter__(self):
        return await self.astart()

    async def __aexit__(self, *args):
        await self.aclose()
