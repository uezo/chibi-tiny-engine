"""Run against an installed wheel and the optional English and Mandarin models."""
import asyncio
import json
import os
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

from chibi_tiny_engine import ChibiTinyEngine, NothingToSay, Voice
from chibi_tiny_engine.mandarin import Mandarin, zh

K2 = Path("voices/maid-k2-3481")
MULTILINGUAL = all((K2/name).is_file() for name in ("en.pt", "zh.pt"))
LINES = {"ja": "ふふ、おかえりなさい！", "en": "Good morning, Master.", "zh": "主人，早上好！"}


class LanguageTest(unittest.IsolatedAsyncioTestCase):
    def test_mandarin_dictionary(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            reader = Mandarin(folder)
            def phones(text):
                return reader.phonemize(reader.prepare(text)).symbols
            self.assertEqual(phones("Beethoven"), zh.phonemize("贝多芬").symbols)
            self.assertEqual(phones("Michael"), zh.phonemize("迈克尔").symbols)
            self.assertEqual(phones("London Bridge"), zh.phonemize("伦敦桥").symbols)
            self.assertEqual(phones("请试试ＸＹＺ。"), zh.phonemize("请试试艾克斯歪贼德。").symbols)
            self.assertEqual(phones("USB"), ("<bos>", "iu1", "ai1", "s", "i5", "b", "i1", "<eos>"))
            self.assertEqual(phones("你好，今天是2026年。"), zh.phonemize("你好，今天是2026年。").symbols)
            self.assertEqual(reader.prepare("\ue000测试"), "测试")
            custom = folder / "zh-pinyin.tsv"
            custom.write_text("USB\tni3 hao3\nNew Voice\tma1\n", encoding="utf8")
            reader = Mandarin(folder)
            self.assertEqual(phones("usb"), ("<bos>", "n", "i3", "h", "ao3", "<eos>"))
            self.assertEqual(phones("NEW VOICE"), zh.phonemize("妈").symbols)
            custom.write_text("Bad\tma9\n", encoding="utf8")
            with self.assertRaisesRegex(ValueError, "zh-pinyin.tsv:1"):
                Mandarin(folder)

    @unittest.skipUnless(MULTILINGUAL, "Requires en.pt and zh.pt")
    @patch.dict(os.environ, TINY_VOCA_FRONTEND="espeak", DIZIONE_DATA="missing",
                DIZIONE_OVERRIDES="missing", PYPINYIN_NO_PHRASES="1")
    async def test_interleaved(self):
        async with ChibiTinyEngine(K2, workers=1) as engine:
            self.assertEqual(engine.profile.languages, ("ja", "en", "zh"))
            self.assertEqual(os.environ["TINY_VOCA_FRONTEND"], "espeak")
            self.assertEqual(os.environ["DIZIONE_DATA"], "missing")
            self.assertEqual(os.environ["DIZIONE_OVERRIDES"], "missing")
            self.assertEqual(os.environ["PYPINYIN_NO_PHRASES"], "1")
            self.assertEqual(engine.default_language, "ja")
            default = await engine.synthesize(LINES["ja"])
            jobs = [engine.submit(LINES[lang], language=lang) for lang in ("en", "zh", "ja")]
            en, zh, ja = await asyncio.gather(*(asyncio.wrap_future(job) for job in jobs))
            self.assertEqual(default.audio, ja.audio)
            async def chinese(sentence):
                return (await engine.synthesize(sentence, language="zh")).audio
            self.assertEqual(await chinese("Beethoven"), await chinese("贝多芬"))
            self.assertEqual(await chinese("XYZ"), await chinese("艾克斯歪贼德"))
            self.assertEqual(await chinese("USB"), await chinese("ＵＳＢ"))
            self.assertNotEqual(await chinese("请检查ChatGPT。"), await chinese("请检查。"))
            self.assertGreater(len(await chinese("USB" + "，USB" * 48)), len(await chinese("USB")))
            for lang, clip in (("en", en), ("zh", zh), ("ja", ja)):
                self.assertEqual(clip.audio[:4], b"RIFF")
                self.assertEqual(clip.sample_rate, 24000)
                self.assertGreater(clip.samples, 1000)
                pcm = await engine.synthesize(LINES[lang], language=lang, response_format="pcm")
                self.assertEqual(pcm.audio, clip.audio[44:])
                self.assertEqual(len(pcm.audio), pcm.samples * 2)
                faster = await engine.synthesize(LINES[lang], language=lang, speed=1.3)
                self.assertLess(faster.samples, clip.samples)
            for lang in ("en", "zh"):
                with self.assertRaises(NothingToSay):
                    await engine.synthesize("...", language=lang)
                with self.assertRaises(ValueError):
                    engine.submit(LINES[lang], language=lang, preview={})
            for bad in ("", "fr", ["en"]):
                with self.assertRaises(ValueError):
                    engine.submit("Hello", language=bad)
            self.assertEqual(engine.in_flight, 0)

    @unittest.skipUnless(MULTILINGUAL, "Requires en.pt and zh.pt")
    async def test_defaults(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            for name in ("config.json", "model.safetensors", "en.pt", "zh.pt"):
                shutil.copyfile(K2 / name, folder / name)
            settings = folder / "voice.json"
            settings.write_text('{"voice":"maid-k2-3481", "default_language":"en"}')
            for override, expected in ((None, "en"), ("zh", "zh")):
                async with ChibiTinyEngine(folder, workers=1, default_language=override) as engine:
                    self.assertEqual(engine.default_language, expected)
                    spoken = await engine.synthesize(LINES[expected])
                    explicit = await engine.synthesize(LINES[expected], language=expected)
                    self.assertEqual(spoken.audio, explicit.audio)
                    self.assertGreater((await engine.synthesize(LINES["ja"], language="ja")).samples, 0)
            settings.write_text(json.dumps({"default_language": "fr", "voice": "maid-k2-3481"}))
            with self.assertRaisesRegex(ValueError, "default_language"):
                Voice.load(folder)

    def test_japanese_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            for name in ("config.json", "model.safetensors"):
                shutil.copyfile(K2 / name, Path(tmp) / name)
            self.assertEqual(Voice.load(tmp).languages, ("ja",))
            with self.assertRaisesRegex(ValueError, "language"):
                ChibiTinyEngine(tmp, default_language="en").start()


if __name__ == "__main__":
    unittest.main()
