"""Apply the active voice’s optional phoneme timings before acoustic inference."""
import math
import re

import torch
from chibi_tts import infer, text
from chibi_tts.model import UtteranceTooLong


_MARKS = "、，,。．！!？?…"
_TAG = re.compile(r"</?laugh>", re.I)


def _hira(s):
    return re.sub("[ァ-ヶ]", lambda m: chr(ord(m[0]) - 96), s)


def _compact(s):
    return "".join(s.split())


_CANDIDATE = re.compile(r"(?:^|[" + _MARKS + r"「『（(\r\n])[ \t　]*([ぁ-ゖー]+)"
                        + r"(?=[ \t　]*(?:[" + _MARKS + r"」』）)\r\n]|$))")


class Rules:
    def __init__(self, timings):
        self.entries = {word: (list(phones), frames) for word, phones, frames in timings.overrides}
        self.patterns = timings.patterns

    def resolve(self, word):
        if word in self.entries:
            return self.entries[word]
        for rule in self.patterns:
            result = rule.resolve(word)
            if result is not None:
                return result
        return None

    def annotations(self, source, mode):
        if mode == "off" or not (self.entries or self.patterns):
            return _TAG.sub("", source), []
        plain, spans = self._parse(source, mode)
        return plain, [(pos, word, *timing) for pos, word in spans
                       if (timing := self.resolve(word)) is not None]

    def _parse(self, source, mode):
        """Explicit tags take precedence over detection. Off still strips the tags."""
        if not _TAG.search(source):
            if mode != "auto":
                return source, []
            return source, [(len(_compact(source[:m.start(1)])), m[1])
                            for m in _CANDIDATE.finditer(_hira(source))]
        plain, spans, start, last, valid = "", [], None, 0, True
        for tag in _TAG.finditer(source):
            plain += source[last:tag.start()]
            last = tag.end()
            if tag[0][1] != "/":
                valid &= start is None
                start = len(plain)
            elif start is None:
                valid = False
            else:
                word = _hira(plain[start:].strip().rstrip(_MARKS).strip())
                spans.append((len(_compact(plain[:start])), word))
                start = None
        return plain + source[last:], spans if valid and start is None and mode != "off" else []


def _edits(piece, offset, spans, symbols, speed):
    written = _hira(_compact(piece))
    indices = [i for i, s in enumerate(symbols) if s != text.SP]
    stream = [symbols[i].lower() for i in indices]
    clauses = list(re.finditer("[^" + _MARKS + "]+", written))
    edges = [i for i, s in enumerate(stream) if s in (text.BOS, text.EOS, *text.PUNCTUATION)]
    runs = [(i + 1, j) for i, j in zip(edges, edges[1:]) if i + 1 < j]
    edits = {}
    for start, word, phones, frames in spans:
        pos = start - offset
        if pos < 0 or not written.startswith(word, pos):
            continue
        # Prefer exact clause alignment. In particular, ふふ is also a
        # suffix of うふふ and can appear in an unrelated dictionary reading.
        clause = next((i for i, m in enumerate(clauses)
                       if m.start() == pos and m[0] == word), None)
        if clause is not None:
            if len(clauses) != len(runs):
                continue
            first, end = runs[clause]
            if stream[first:end] != phones:
                continue
        else:
            # An inline explicit tag (or quoted fragment) can lack a pause.
            # Count overlapping occurrences and reject ambiguous substitutions.
            positions = [i for i in range(len(written)) if written.startswith(word, i)]
            hits = [i for i in range(len(stream)) if stream[i:i + len(phones)] == phones]
            if len(hits) != len(positions):
                continue
            first = hits[positions.index(pos)]
        for i, duration in zip(indices[first:first + len(phones)], frames):
            edits[i] = max(1, math.floor(duration / speed + 0.5))
    return edits


# Same sentence splitting, seed progression and peak handling as the FP32
# example. Leave the predicted inter-phrase pauses and all other phones alone.
def render(model, reader, voice, plain, spans, speed, seed):
    device = next(model.parameters()).device
    voices = torch.tensor([model.config.voices.index(voice)], device=device)
    full = text.finished(plain)
    compact = _compact(full)
    waves = []

    def render_piece(piece, offset):
        layer = text.read(reader, piece)
        if layer is None:
            return
        symbols, ids, stress = text.model_input(*layer)
        if len(ids) <= model.config.max_tokens - infer.TOKEN_MARGIN:
            changes = _edits(piece, offset, spans, symbols, speed) if offset >= 0 else {}
            tokens = torch.tensor([ids], device=device)
            lengths = torch.tensor([len(ids)], device=device)
            fixed = None
            if changes:
                # fixed_durations takes a complete vector. Predict once at the requested
                # speed and replace just the tagged phones. Keep the predicted pauses.
                hidden, mask = infer.encode(model, tokens, torch.tensor([stress], device=device), voices, lengths)
                fixed = infer.durations(model, hidden, mask, tokens, speed)
                for index, frames in changes.items():
                    fixed[0, index] = frames
            try:
                out = infer.synthesize(model, tokens, torch.tensor([stress], device=device), voices,
                                       lengths, speed=speed, seed=seed + len(waves), fixed_durations=fixed)
            except UtteranceTooLong:
                pass
            else:
                wave = out["wave"][0, :int(out["samples"][0])].cpu()
                if not torch.isfinite(wave).all():
                    raise RuntimeError("non-finite speech samples")
                waves.append(wave)
                return
        parts = text.shorter(piece)
        if not parts:
            raise ValueError("Unable to split an overlong utterance")
        for part in parts:
            render_piece(part, offset)
            if offset >= 0:
                offset += len(_compact(part))

    cursor = 0
    for sentence in text.sentences(full):
        piece = _compact(sentence)
        offset = compact.find(piece, cursor)
        cursor = offset + len(piece) if offset >= 0 else len(compact)
        render_piece(sentence, offset)
    if not waves:
        raise infer.NothingToSay("No Japanese text to read")
    return infer.limit_peak(torch.cat(waves))
