"""Exercise voice settings using only the Japanese single-speaker quickstart files."""
import asyncio
import json
from pathlib import Path
import shutil
import tempfile

from chibi_tiny_engine import ChibiTinyEngine, Voice


async def check(root):
    source = Path("voices/maid-k2-3481")
    bare = root / "bare"
    custom = root / "custom"
    for folder in (bare, custom):
        folder.mkdir()
        for filename in ("config.json", "model.safetensors"):
            shutil.copyfile(source / filename, folder / filename)

    speaker = Voice.load(bare).voice
    settings = {"voice": speaker, "speed": 1.2, "exclamation_strength": .8}
    (custom / "voice.json").write_text(json.dumps(settings), encoding="utf-8")
    laugh = custom / "laugh.json"
    laugh.write_text(json.dumps({"ふふ": [5, 11, 2, 10]}), encoding="utf-8")
    phrase = "ふふ、おはようございます！"
    async with ChibiTinyEngine(bare, workers=1) as a, ChibiTinyEngine(custom, workers=1) as b:
        assert a.profile.voice == b.profile.voice == speaker
        assert (a.profile.laugh, b.profile.laugh) == ("off", "auto")
        assert (a.profile.exclamation_strength, b.profile.exclamation_strength) == (1., .8)
        x, y = await asyncio.gather(a.synthesize(phrase), b.synthesize(phrase))
        assert x.audio != y.audio
        assert (await b.synthesize(phrase, laugh="off")).audio != y.audio
        assert (await b.synthesize(phrase, speed=1., exclamation_strength=1., laugh="off")).audio == x.audio
        assert (await a.synthesize(phrase)).audio == x.audio

    laugh.write_text(json.dumps({"ふふ": {"phones": "f u f u", "frames": [3]}}), encoding="utf-8")
    try:
        Voice.load(custom)
    except ValueError as exc:
        assert "frames" in str(exc)
    else:
        raise AssertionError("invalid laugh durations accepted")

    # Test speaker selection on metadata alone, without distributing a second voice.
    path = bare / "config.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    data.update(voices=[speaker, "other"], phase_noise=[0., 0.])
    path.write_text(json.dumps(data), encoding="utf-8")
    try:
        Voice.load(bare)
    except ValueError as exc:
        assert "other" in str(exc)
    else:
        raise AssertionError("ambiguous voice accepted")
    assert Voice.load(bare, voice="other").voice == "other"
    print("PASS independent profiles, bare model, custom defaults, malformed timings, speaker selection")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as temp:
        asyncio.run(check(Path(temp)))
