"""Fetch the pinned AI Maid voice into a private, versioned cache."""
import hashlib
from http.client import HTTPException
import json
import logging
import os
from pathlib import Path
import tempfile
import threading
from urllib.request import urlopen

_NAME = "maid-k2-3481"
_JA = "https://huggingface.co/uezo/maid-k2-3481-chibi-tts/resolve/2292b1cd5ee37b0d00de0b29c5b33f7c34a52d25"
_INTL = "https://huggingface.co/uezo/maid-k2-3481-tiny-voca/resolve/87afe045b02750fa9777017bde74c116b662bf03"
_FILES = (
    (_JA, "config.json", 3552, "d467790250065cb8212a94d2d7700a265db7d26be3cabd88b6166308649e745a"),
    (_JA, "model.safetensors", 18149500, "a7166a945148869970646671d0f23e972788a7bdbf9ee8e64a135dfd50af2e69"),
    (_JA, "examples/laugh.json", 1402, "6a63c6d220379dff09325eca828e2281a8e4c7fc7df3d61289757236162bae3c"),
    (_INTL, "en/en.pt", 18208255, "4b0497b1bf803d0099ab3745af1f1f5daf3aee7cd370f4db8c6dc93a7e4f60a7"),
    (_INTL, "zh/zh.pt", 18322047, "c8278ffaf600c9d936689c25359db5e65bef18fec2e72786a038eef198705cc4"),
)
# The published ! embedding already includes the 0.50 blend. Keep it intact.
_SETTINGS = dict(voice=_NAME, speed=1.0, exclamation_strength=1.0, laugh="auto")
_lock = threading.Lock()


def _valid(path, size, digest):
    if not path.is_file() or path.stat().st_size != size:
        return False
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest() == digest


def _fetch(path, url, size, digest):
    logging.getLogger(__name__).info("Downloading %s/%s from Hugging Face", _NAME, path.name)
    try:
        # Each file is at most 19 MB. Never read beyond its expected size + 1.
        with urlopen(url, timeout=60) as response:
            data = response.read(size + 1)
        if len(data) != size or hashlib.sha256(data).hexdigest() != digest:
            raise OSError("size or SHA-256 mismatch")
    except (OSError, HTTPException) as exc:
        raise OSError(f"Could not download {_NAME}/{path.name} from Hugging Face: {exc}. "
                      "Retry or pass voice_dir with local models.") from exc
    _publish(path, data)


def _publish(path, data):
    # Concurrent processes may populate the same cache. Only expose complete files.
    with tempfile.TemporaryDirectory(dir=path.parent) as tmp:
        staged = Path(tmp) / path.name
        staged.write_bytes(data)
        staged.replace(path)


def default_voice_dir(voice=None):
    """Resolve all files synchronously, before the engine is returned."""
    if voice is not None and voice != _NAME:
        raise ValueError(f"The default model only supports {_NAME!r}. Pass voice_dir for another voice.")
    root = os.environ.get("CHIBI_TINY_CACHE") or "~/.cache/chibi-tiny-engine"
    folder = Path(root).expanduser().absolute() / _NAME / "v1"
    with _lock:
        folder.mkdir(parents=True, exist_ok=True)
        for repo, source, size, digest in _FILES:
            target = folder / Path(source).name
            if not _valid(target, size, digest):
                _fetch(target, f"{repo}/{source}", size, digest)
        manifest = folder / "voice.json"
        settings = (json.dumps(_SETTINGS, indent=2) + "\n").encode()
        if not manifest.is_file() or manifest.read_bytes() != settings:
            _publish(manifest, settings)
    return folder
