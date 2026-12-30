"""FP32 synthesis. Only imported inside a single-job-at-a-time worker process."""
import io
import os
from pathlib import Path
import wave

import numpy as np
import torch
from chibi_tts import infer, text
from . import laugh


def init(threads, barrier, profile, probe_reader):
    global model, period, bang, bang_id, voice, international
    torch.set_num_threads(threads)
    torch.set_num_interop_threads(1)
    model = infer.load(profile.folder)
    voice = profile.voice
    if voice not in model.config.voices or model.config.sample_rate != profile.sample_rate:
        raise ValueError("Voice changed during startup")
    bang_id = text.SYMBOL_TO_ID["!"]
    period = model.tokens.weight[text.SYMBOL_TO_ID["_"]].detach().clone()
    bang = model.tokens.weight[bang_id].detach().clone()
    probe = synth("こんにちは。", [], 1., profile.exclamation_strength, 0, "wav", probe_reader)[0]
    if not probe or probe[:4] != b"RIFF":
        raise RuntimeError("Voice warm-up failed")
    international = {}
    for language, line in (("en", "Hello."), ("zh", "你好。")):
        if language not in profile.languages:
            continue
        if language == "en":
            # Frontend selection and dizione's cache are process-global.
            # Configure only this dedicated worker, never the host application.
            os.environ["TINY_VOCA_FRONTEND"] = "own"
            os.environ["DIZIONE_DATA"] = str(Path(__file__).resolve().parent / "phonemizer")
            os.environ.pop("DIZIONE_OVERRIDES", None)
            import dizione
            from tiny_voca import infer as runtime
            dizione.reset()
            runtime.set_frontend("own")
            options = {}
        else:
            # Keep multi-character pronunciations enabled for the Mandarin model.
            os.environ.pop("PYPINYIN_NO_PHRASES", None)
            from ._vendor.tiny_voca_zh import infer as runtime
            from .mandarin import Mandarin
            reader = Mandarin(profile.folder)
            options = dict(prepare=reader.prepare, phonemize=reader.phonemize)
        checkpoint = runtime.load_model(profile.folder / f"{language}.pt")
        if voice not in checkpoint.config.speakers or checkpoint.config.sample_rate != profile.sample_rate:
            raise ValueError(f"Incompatible {language} checkpoint for {voice}")
        international[language] = runtime, checkpoint, options
        if not synth_intl(language, line, 1., 0, "pcm")[0]:
            raise RuntimeError(f"{language} warm-up failed")
    # Every advertised language must work in every process.
    barrier.wait(timeout=90)


@torch.inference_mode()
def synth_intl(language, source, speed, seed, fmt):
    runtime, checkpoint, options = international[language]
    try:
        samples, _ = runtime.speak_text(checkpoint, source, voice, speed=speed, seed=seed, **options)
    except ValueError:
        return None, 0, checkpoint.config.sample_rate
    return _encode(samples, checkpoint.config.sample_rate, fmt)


@torch.inference_mode()
def synth(plain, spans, speed, strength, seed, fmt, reader):
    # Always interpolate from the untouched endpoints. This model belongs to one process.
    model.tokens.weight[bang_id].copy_(torch.lerp(period, bang, strength))
    try:
        if not spans:
            samples = infer.speak(model, reader, plain, voice, speed=speed, seed=seed)[0]
        else:
            samples = laugh.render(model, reader, voice, plain, spans, speed, seed)
    except (ValueError, infer.NothingToSay):
        return None, 0, model.config.sample_rate
    return _encode(samples, model.config.sample_rate, fmt)


def _encode(samples, sample_rate, fmt):
    raw = np.clip(np.rint(samples.numpy() * 32768), -32768, 32767).astype("<i2").tobytes()
    if fmt == "wav":
        buf = io.BytesIO()
        with wave.open(buf, "wb") as f:
            f.setparams((1, 2, sample_rate, 0, "NONE", ""))
            f.writeframes(raw)
        raw = buf.getvalue()
    return raw, len(samples), sample_rate
