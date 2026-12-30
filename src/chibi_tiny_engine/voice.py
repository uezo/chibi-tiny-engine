"""Load an FP32 checkpoint and its optional declarative voice settings."""
from dataclasses import dataclass
import json
import re
from pathlib import Path

from chibi_tts import config, text


def number(name, value, low, high):
    if type(value) not in (float, int) or not low <= value <= high:
        raise ValueError(f"{name} must be between {low} and {high}")
    return float(value)


def _object(path):
    def unique(pairs):
        fields = {}
        for key, value in pairs:
            if key in fields:
                raise ValueError(f"{path}: duplicate field {key!r}")
            fields[key] = value
        return fields

    data = json.loads(path.read_text(encoding="utf-8-sig"), object_pairs_hook=unique)
    if not isinstance(data, dict):
        raise ValueError(f"{path}: expected an object")
    return data


def _phones(kana):
    from chibi_yomi import text as yomi_text
    katakana = "".join(chr(ord(c) + 96) if "ぁ" <= c <= "ゖ" else c for c in kana)
    return tuple(p.lower() for mora in yomi_text.moras_of(katakana) for p in mora)


def _frames(values, count, context):
    if (not isinstance(values, list) or len(values) != count
            or not all(type(f) is int and 1 <= f <= 1000 for f in values)):
        raise ValueError(f"{context}: expected {count} positive integer frames (1–1000)")
    return tuple(values)


@dataclass(frozen=True, slots=True)
class RepeatPattern:
    regex: re.Pattern
    head: tuple
    unit: tuple
    initial: tuple
    repeat: tuple
    final: tuple
    closed_final: tuple
    closure: tuple

    @classmethod
    def parse(cls, row, context):
        # Only a literal kana prefix, a single repeated kana and an optional
        # final っ. Never compile arbitrary expressions from a voice pack.
        if not isinstance(row, dict) or not isinstance(row.get("pattern"), str):
            raise ValueError(f"{context}: expected pattern")
        match = re.fullmatch(r"([ぁ-ゖー]{0,39})([ぁ-ゖ])(\+|\{[1-9][0-9]?,\})(っ\?)?", row["pattern"])
        if not match or match[2] == "っ":
            raise ValueError(f"{context}: invalid repetition pattern")
        prefix, kana, quantifier, optional = match.groups()
        required = {"pattern", "initial", "repeat", "final"}
        if optional:
            required.add("closure")
        if not required <= row.keys() or row.keys() - required - ({"closed_final"} if optional else set()):
            raise ValueError(f"{context}: invalid timing fields for {row['pattern']}")
        head, unit = _phones(prefix), _phones(kana)
        if _phones(prefix + kana) != head + unit:
            raise ValueError(f"{context}: repeated kana must be a separate mora")
        regex = re.compile(re.escape(prefix) + "(" + re.escape(kana) + quantifier + ")" +
                           ("(っ?)" if optional else ""))
        return cls(regex, head, unit,
                   _frames(row["initial"], len(head), context),
                   _frames(row["repeat"], len(unit), context),
                   _frames(row["final"], len(unit), context),
                   _frames(row.get("closed_final", row["final"]), len(unit), context),
                   _frames(row["closure"], 1, context) if optional else ())

    def resolve(self, word):
        match = self.regex.fullmatch(word)
        if not match:
            return None
        n = len(match[1])
        closed = bool(self.closure and match[2])
        phones = self.head + self.unit * n + (("cl",) if closed else ())
        tail = self.closed_final + self.closure if closed else self.final
        return list(phones), self.initial + self.repeat * (n - 1) + tail


@dataclass(frozen=True, slots=True)
class LaughTimings:
    overrides: tuple = ()
    patterns: tuple = ()

    def __bool__(self):
        return bool(self.overrides or self.patterns)


def _timings(path):
    if not path.exists():
        return LaughTimings()
    data = _object(path)
    if "patterns" in data or "overrides" in data:
        if data.keys() - {"patterns", "overrides"}:
            raise ValueError(f"{path}: unknown fields, put individual words in overrides")
        entries, patterns = data.get("overrides", {}), data.get("patterns", [])
    else:
        entries, patterns = data, []  # Flat v0.3 voice packs
    if not isinstance(entries, dict) or not isinstance(patterns, list):
        raise ValueError(f"{path}: expected overrides object and patterns array")
    rules = tuple(RepeatPattern.parse(row, f"{path}: patterns[{i}]") for i, row in enumerate(patterns))
    if len({r.regex.pattern for r in rules}) != len(rules):
        raise ValueError(f"{path}: duplicate pattern")
    rows = []
    for word, row in entries.items():
        if not re.fullmatch("[ぁ-ゖー]{1,40}", word):
            raise ValueError(f"{path}: invalid laugh entry {word!r}")
        if isinstance(row, list):
            phones, frames = _phones(word), row
        elif (isinstance(row, dict) and set(row) == {"phones", "frames"}
              and isinstance(row["phones"], str)):
            seq = row["phones"].split()
            if not seq or not all(s in text.PHONE_SET for s in seq):
                raise ValueError(f"{path}: invalid phones for {word!r}")
            phones, frames = tuple(p.lower() for p in seq), row["frames"]
        else:
            raise ValueError(f"{path}: invalid laugh entry {word!r}")
        rows.append((word, phones, _frames(frames, len(phones), f"{path}: {word}")))
    return LaughTimings(tuple(rows), rules)


@dataclass(frozen=True, slots=True)
class Voice:
    folder: Path
    voice: str
    name: str
    aliases: tuple[str, ...]
    sample_rate: int
    speed: float
    exclamation_strength: float
    laugh: str
    example: str
    timings: LaughTimings
    languages: tuple[str, ...] = ("ja",)
    default_language: str = "ja"

    def resolve_language(self, language):
        if language is None:
            return self.default_language
        if language not in self.languages:
            raise ValueError(f"Unsupported language for {self.voice}. Expected one of {self.languages}")
        return language

    @classmethod
    def load(cls, folder, voice=None):
        folder = Path(folder).resolve()
        if not (folder / "model.safetensors").is_file():
            raise FileNotFoundError(folder / "model.safetensors")
        model, _ = config.read(folder)
        manifest = folder / "voice.json"
        data = _object(manifest) if manifest.exists() else {}
        unknown = data.keys() - {"voice", "name", "aliases", "speed", "exclamation_strength",
                                 "laugh", "example", "default_language"}
        if unknown:
            raise ValueError(f"{manifest}: unknown fields {sorted(unknown)}")
        if voice is not None and "voice" in data and data["voice"] != voice:
            raise ValueError("voice conflicts with voice.json; use a separate voice folder")
        selected = data.get("voice", voice if voice is not None else
                            model.voices[0] if len(model.voices) == 1 else None)
        if selected not in model.voices:
            raise ValueError(f"Set voice in voice.json or pass voice=. Available voices: {model.voices}")
        name = data.get("name", selected)
        aliases = data.get("aliases", [])
        example = data.get("example", "こんにちは！今日はどんな一日でしたか？")
        if not isinstance(aliases, list) or not all(isinstance(v, str) and v.strip()
                                                    for v in [selected, name, example, *aliases]):
            raise ValueError(f"{manifest}: expected non-empty name, example and aliases")
        if len(example) > 400 or "\x00" in example:
            raise ValueError("Invalid example text")
        timings = _timings(folder / "laugh.json")
        mode = data.get("laugh", "auto" if timings else "off")
        if mode not in ("off", "auto", "tagged") or (mode != "off" and not timings):
            raise ValueError(f"{manifest}: auto/tagged require a non-empty laugh.json")
        languages = ("ja",) + tuple(lang for lang in ("en", "zh") if (folder / f"{lang}.pt").is_file())
        default = data.get("default_language", "ja")
        if default not in languages:
            raise ValueError(f"{manifest}: default_language must be one of {languages}")
        return cls(folder, selected, name, tuple(aliases), model.sample_rate,
                   number("speed", data.get("speed", 1.), .5, 2.),
                   number("exclamation_strength", data.get("exclamation_strength", 1.), 0., 1.),
                   mode, example, timings, languages, default)
