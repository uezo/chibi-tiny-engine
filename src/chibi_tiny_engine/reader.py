"""A single parent-process chibi-yomi reader, shared by one or more voice engines."""
from copy import copy
from pathlib import Path
import threading
from types import SimpleNamespace

from chibi_tts import text


class ChibiYomi:
    """Lazily loaded CPU reader. Engines retain it from warm-up through queue drain."""

    def __init__(self, folder=None):
        self.folder = (Path(folder).absolute() if folder is not None else
                       Path(__file__).resolve().parent / "yomi")
        self._lock = threading.Lock()
        self._reader = None
        self._users = 0

    @property
    def ready(self):
        return self._reader is not None

    def _acquire(self):
        with self._lock:
            if self._reader is None:
                for filename in ("model.safetensors", "config.json", "words.tsv"):
                    if not (self.folder / filename).is_file():
                        raise FileNotFoundError(self.folder / filename)
                self._reader = text.reader(self.folder, self.folder / "words.tsv")
            self._users += 1

    def _release(self):
        with self._lock:
            self._users -= 1
            if not self._users:
                self._reader = None

    def _for_request(self, words):
        # Only the dictionary changes. A shallow copy keeps the exact same
        # eval-mode model and avoids rebuilding the dictionary for every sentence.
        reader = self._reader
        if reader is None:
            raise RuntimeError("No active engine for this reader")
        if words:
            reader = copy(reader)
            reader.words = reader.words.with_words(words)
        return reader


class MissingReading(Exception):
    """A TTS duration overflow caused resegmentation in the worker."""


class PreparedReader:
    """Layer-1 data only. This is the only reader passed through the process queue."""

    def __init__(self):
        self.layers = {}

    def prepare(self, reader, pieces):
        import torch
        with torch.inference_mode():
            for piece in pieces:
                if piece not in self.layers:
                    self.layers[piece] = text.read(reader, piece)

    def read(self, piece):
        from chibi_yomi import NothingToRead
        if piece not in self.layers:
            raise MissingReading(piece)
        layer = self.layers[piece]
        if layer is None:
            raise NothingToRead("nothing to read")
        return SimpleNamespace(symbols=layer[0], pitch=layer[1])
