"""Exercise constructor downloads and cache recovery without network access."""
from concurrent.futures import ThreadPoolExecutor
import hashlib
from io import BytesIO
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from chibi_tiny_engine import ChibiTinyEngine, default_voice


class DefaultVoiceTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.dict(os.environ, CHIBI_TINY_CACHE=str(self.root)))
        files = []
        for repo, source, _, _ in default_voice._FILES:
            data = source.encode()
            files.append((repo, source, len(data), hashlib.sha256(data).hexdigest()))
        self.enterContext(patch.object(default_voice, "_FILES", files))
        self.get = self.enterContext(patch.object(default_voice, "urlopen", side_effect=self.response))

    @staticmethod
    def response(url, timeout):
        return BytesIO(url.split("/resolve/")[1].split("/", 1)[1].encode())

    def test_constructor_and_offline_reuse(self):
        engine = ChibiTinyEngine()
        self.assertFalse(engine.ready)
        self.assertEqual(self.get.call_count, 5)
        folder = engine._folder
        self.assertTrue(folder.is_relative_to(self.root))
        self.assertEqual({p.name for p in folder.iterdir()},
                         {"config.json", "model.safetensors", "en.pt", "zh.pt", "laugh.json", "voice.json"})
        self.assertEqual(json.loads((folder / "voice.json").read_bytes()),
                         dict(voice="maid-k2-3481", speed=1.0, exclamation_strength=1.0, laugh="auto"))
        self.get.side_effect = AssertionError("unexpected download")
        self.assertEqual(ChibiTinyEngine()._folder, folder)

    def test_restore_published_emphasis_without_downloading_again(self):
        manifest = ChibiTinyEngine()._folder / "voice.json"
        settings = json.loads(manifest.read_bytes())
        settings["exclamation_strength"] = 0.5
        manifest.write_text(json.dumps(settings), encoding="utf-8")
        self.get.side_effect = AssertionError("unexpected download")
        ChibiTinyEngine()
        self.assertEqual(json.loads(manifest.read_bytes())["exclamation_strength"], 1.0)

    def test_explicit_path_and_invalid_arguments(self):
        self.get.side_effect = AssertionError("unexpected download")
        self.assertEqual(ChibiTinyEngine(self.root)._folder, self.root)
        with self.assertRaises(ValueError):
            ChibiTinyEngine(workers=0)
        with self.assertRaises(ValueError):
            ChibiTinyEngine(voice="another-voice")
        self.assertFalse(list(self.root.iterdir()))

    def test_repair(self):
        folder = ChibiTinyEngine()._folder
        self.get.reset_mock()
        (folder / "zh.pt").unlink()
        (folder / "en.pt").write_bytes(b"x" * len("en/en.pt"))
        ChibiTinyEngine()
        self.assertEqual(self.get.call_count, 2)
        self.assertEqual((folder / "en.pt").read_bytes(), b"en/en.pt")
        self.assertEqual((folder / "zh.pt").read_bytes(), b"zh/zh.pt")

    def test_failed_download(self):
        self.get.side_effect = [BytesIO(b"config.json"), BytesIO(b"invalid")]
        with self.assertRaisesRegex(OSError, "model.safetensors"):
            ChibiTinyEngine()
        self.assertFalse(list(self.root.rglob("model.safetensors")))
        self.get.reset_mock()
        self.get.side_effect = self.response
        ChibiTinyEngine()
        self.assertEqual(self.get.call_count, 4)

    def test_concurrent_construction(self):
        with ThreadPoolExecutor(4) as executor:
            engines = list(executor.map(lambda _: ChibiTinyEngine(), range(4)))
        self.assertEqual(len({e._folder for e in engines}), 1)
        self.assertEqual(self.get.call_count, 5)


if __name__ == "__main__":
    unittest.main()
