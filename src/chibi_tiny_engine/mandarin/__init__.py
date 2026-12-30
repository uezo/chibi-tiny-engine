"""Offline pronunciation of Latin words in Mandarin. One instance per zh worker."""
from functools import lru_cache
from pathlib import Path
import re
import string

from .._vendor.tiny_voca_zh import zh_text as zh
from .zh_words import FOLD, LATIN, UNIT, Readings

DATA = Path(__file__).parent
# Each pronunciation syllable occupies one character, so even recursive splits
# of very long sentences cannot break a syllable, word lookup or tone number.
MARK = re.compile(r"[\ue000-\uf8ff]")
RUN = re.compile(r"([\ue000-\uf8ff]+)")


class Mandarin:
    def __init__(self, voice_folder):
        self.lookup = Readings()
        self.syllables = {}
        self._markers = {}
        parse = lru_cache(maxsize=4096)(self._parse)
        with (DATA / "names.tsv").open(encoding="utf8") as names:
            for row in names:
                word, hanzi, pronunciation = row.rstrip().split("\t")
                key = word.lower()
                if key not in self.lookup.words:
                    syllables = [parse(s, c) for s, c in zip(pronunciation.split(), hanzi, strict=True)]
                    self.lookup.register(key, self._encode(zh.apply_sandhi(syllables)))
        parse.cache_clear()
        self._overrides(DATA / "pinyin.tsv")
        custom = voice_folder / "zh-pinyin.tsv"
        if custom.exists():
            self._overrides(custom)
        self.lookup.letters = str.maketrans({c: self.lookup.words[c] for c in string.ascii_lowercase})

    @staticmethod
    def _parse(token, char):
        parts = zh.split_pinyin(token)
        if parts is None or not re.fullmatch("[a-zü]+[1-5]", token):
            raise ValueError(f"Unsupported pinyin: {token!r}")
        return zh.Syllable(*parts, char)

    def _encode(self, syllables):
        result = []
        for syllable in syllables:
            key = (syllable.initial, syllable.final, syllable.tone)
            if key not in self._markers:
                marker = chr(0xe000 + len(self._markers))
                if not MARK.fullmatch(marker):
                    raise ValueError("Too many distinct Mandarin syllables")
                self._markers[key] = marker
                self.syllables[marker] = zh.Syllable(*key, "?")
            result.append(self._markers[key])
        return "".join(result)

    def _overrides(self, path):
        seen = set()
        with path.open(encoding="utf-8-sig") as source:
            for n, line in enumerate(source, 1):
                if not line.strip() or line.startswith("#"):
                    continue
                key, _, value = line.rstrip().partition("\t")
                key = " ".join(key.translate(FOLD).lower().split())
                parts = key.split()
                tokens = value.split()
                if (not 1 <= len(parts) <= 4 or not LATIN.search(key) or key in seen
                        or not all(UNIT.fullmatch(p) for p in parts) or not 1 <= len(tokens) <= 64):
                    raise ValueError(f"{path}:{n}: invalid or duplicate pinyin entry")
                seen.add(key)
                try:
                    spoken = self._encode(self._parse(t, "?") for t in tokens)
                except ValueError as exc:
                    raise ValueError(f"{path}:{n}: {exc}") from exc
                self.lookup.register(key, spoken)

    def prepare(self, sentence):
        # No user-provided character may refer to an internal marker.
        return self.lookup.replace(MARK.sub("", sentence))

    def phonemize(self, text):
        if not MARK.search(text):
            return zh.phonemize(text)
        pieces = []
        for i, part in enumerate(RUN.split(zh.normalize_text(text))):
            if i % 2:
                pieces.extend(("syllable", self.syllables[c]) for c in part)
            elif part:
                pieces.extend(zh.pieces(part))
        return zh.tokenize(pieces)
