"""Latin-to-Hanzi pronunciation prototype. Load once, then call replace per utterance."""
from pathlib import Path
import re
import string

DEFAULT = Path(__file__).with_name("readings.tsv")
LATIN = re.compile("[A-Za-zＡ-Ｚａ-ｚ]")
WIDTH = re.compile("[Ａ-Ｚａ-ｚ０-９．－＋＃　‑‐’]")
FOLD = str.maketrans({**{i: i-0xfee0 for i in range(0xff01, 0xff5f)},
                      "　": " ", "‑": "-", "‐": "-", "’": "'"})
# Match complete alphanumeric units. Never replace AI inside e.g. MAIL.
UNIT = re.compile(r"[A-Za-z0-9]+(?:[._'-][A-Za-z0-9]+)*(?:\+\+|#)?")
PART = re.compile("[A-Za-z]+")
READING = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff，、。 ]+")


class Readings:
    def __init__(self, path=DEFAULT):
        self.words = {}
        self.phrases = {}
        with Path(path).open(encoding="utf-8-sig") as file:
            for line_no, line in enumerate(file, 1):
                if not line.strip() or line.startswith("#"):
                    continue
                key, _, value = line.rstrip("\r\n").partition("\t")
                key = " ".join(key.translate(FOLD).lower().split())
                parts = key.split()
                if (not 1 <= len(parts) <= 4 or not LATIN.search(key)
                        or not all(UNIT.fullmatch(p) for p in parts)
                        or not READING.fullmatch(value) or not any(c.isalpha() for c in value)):
                    raise ValueError(f"Invalid dictionary entry on line {line_no}")
                if key in self.words:
                    raise ValueError(f"Duplicate entry on line {line_no}: {key}")
                self.register(key, value)
        missing = set(string.ascii_lowercase) - self.words.keys()
        if missing:
            raise ValueError(f"Missing letter names: {sorted(missing)}")
        self.letters = str.maketrans({c: self.words[c] for c in string.ascii_lowercase})

    def register(self, key, value):
        """Index a normalized, validated entry, including a possible phrase prefix."""
        self.words[key] = value
        parts = key.split()
        if len(parts) > 1:
            self.phrases[parts[0]] = max(len(parts), self.phrases.get(parts[0], 1))

    def replace(self, text, trace=None):
        """Return speech input. Optionally collect (source, reading, method) for review."""
        if not LATIN.search(text):
            return text
        if WIDTH.search(text):
            text = WIDTH.sub(lambda m: m[0].translate(FOLD), text)
        units = list(UNIT.finditer(text))
        result = []
        pos = i = 0
        while i < len(units):
            item = units[i]
            i += 1
            key = item[0].lower()
            end = item.end()
            best = key
            # Look ahead only for known phrase starts, up to four tokens.
            upto = min(len(units), i - 1 + self.phrases.get(key, 1))
            for j in range(i, upto):
                if not text[units[j-1].end():units[j].start()].isspace():
                    break
                key += " " + units[j][0].lower()
                if key in self.words:
                    best, end, i = key, units[j].end(), j + 1
            value = self.words.get(best)
            method = "dictionary"
            if value is None:
                if not PART.search(best):
                    continue
                method = "spelling"
                # Leave numbers for the existing Chinese number normalizer.
                value = PART.sub(lambda m: self.words.get(m[0]) or m[0].translate(self.letters), best)
            result.extend((text[pos:item.start()], value))
            if trace is not None:
                trace.append((text[item.start():end], value, method))
            pos = end
        result.append(text[pos:])
        return "".join(result)


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("text")
    parser.add_argument("--dictionary", type=Path, default=DEFAULT)
    args = parser.parse_args()
    print(Readings(args.dictionary).replace(args.text))
