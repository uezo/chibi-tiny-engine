"""One versioned user dictionary shared by all synthesis workers."""
import hashlib
import os
from pathlib import Path
import tempfile
import threading
import unicodedata

# Enter through the package lock, as voice loading also imports chibi_yomi
# on a separate startup thread. Its initializer itself imports words.
from chibi_yomi import words as yomi_words

MAX_ENTRIES = 2000
MAX_BYTES = 2 * 1024 * 1024


class Conflict(Exception):
    pass


def pair(item):
    word, reading = item.get('word'), item.get('reading')
    if not isinstance(word, str) or not isinstance(reading, str):
        raise ValueError('表記と読みを入力してください。')
    if any(unicodedata.category(c) in ('Cc', 'Cs', 'Zl', 'Zp') for c in word + reading):
        raise ValueError('改行や制御文字は使えません。')
    reading = reading.strip().replace('’', "'").replace('‘', "'")
    reading = ''.join(chr(ord(c) + 96) if 'ぁ' <= c <= 'ゖ' else c for c in reading)
    word = word.strip()
    if not word or not any(c.isalnum() for c in word):
        raise ValueError('表記には文字または数字を含めてください。')
    try:
        key, value = yomi_words.entry(word, reading)
    except ValueError:
        raise ValueError("読みはカタカナで、アクセントの ' は拍の区切りに1つまで指定できます。") from None
    if len(key) > 64 or len(value) > 96:
        raise ValueError('表記は64文字、読みは96文字までです。')
    return key, value


def snapshot(words):
    items = tuple(sorted(words.items()))
    tsv = yomi_words.DICTIONARY + '\n' + ''.join(w + '\t' + r + '\n' for w, r in items)
    return items, hashlib.sha256(tsv.encode()).hexdigest(), tsv


def parse_tsv(raw):
    if len(raw) > MAX_BYTES:
        raise ValueError('ファイルの上限は2 MiBです。')
    try:
        body = raw.decode('utf-8-sig')
    except UnicodeDecodeError:
        raise ValueError('UTF-8で保存したTSVファイルを選んでください。') from None
    words, lines = {}, {}
    duplicates = 0
    for number, line in enumerate(body.replace('\r\n', '\n').replace('\r', '\n').split('\n'), 1):
        if not line.strip(' 　'):
            continue
        if number == 1 and line.strip() == yomi_words.DICTIONARY:
            continue
        if line.count('\t') != 1:
            raise ValueError(f'{number}行目：表記と読みをタブで区切ってください。')
        word, reading = line.split('\t')
        try:
            key, value = pair({'word': word, 'reading': reading})
        except ValueError as exc:
            raise ValueError(f'{number}行目：{exc}') from None
        if key in words:
            if value != words[key]:
                raise ValueError(f'{number}行目：{lines[key]}行目と同じ表記に別の読みがあります。')
            duplicates += 1
            continue
        if len(words) >= MAX_ENTRIES:
            raise ValueError(f'{number}行目：登録上限の2,000件を超えています。')
        words[key] = value
        lines[key] = number
    if not words:
        raise ValueError('登録できる単語がありません。')
    return words, duplicates


class Lexicon:
    def __init__(self, path):
        self.path = Path(path) if path is not None else None
        self.lock = threading.Lock()
        self.current = snapshot(yomi_words.load_dictionary(path) if self.path is not None and self.path.exists() else {})

    def preview(self, item):
        if not isinstance(item, dict):
            raise ValueError('試聴する単語を入力してください。')
        key, reading = pair(item)
        words = dict(self.current[0])
        if isinstance(item.get('original'), str):
            words.pop(item['original'], None)
        words[key] = reading
        return tuple(sorted(words.items()))

    def update(self, item, *, delete=False):
        # A cancelled request must not interrupt an in-progress file replacement.
        with self.lock:
            items, revision, _ = self.current
            if item.get('revision') != revision:
                raise Conflict('別の画面で辞書が変更されました。再読み込みしてから操作してください。')
            words = dict(items)
            original = item.get('original')
            if original is not None:
                if not isinstance(original, str) or original not in words:
                    raise ValueError('対象の単語が見つかりません。')
                del words[original]
            if not delete:
                key, reading = pair(item)
                if key in words:
                    raise Conflict('登録済みです。一覧の「編集」から変更してください。')
                if len(words) >= MAX_ENTRIES:
                    raise ValueError('登録上限は2,000件です。')
                words[key] = reading
            elif original is None:
                raise ValueError('削除する単語を指定してください。')
            return self._save(words)

    def import_tsv(self, raw, *, apply=False, revision=None, overwrite=False):
        incoming, duplicates = parse_tsv(raw)
        with self.lock:
            items, current_revision, _ = self.current
            if apply and revision != current_revision:
                raise Conflict('辞書が変更されました。もう一度ファイルを選んで確認してください。')
            words = dict(items)
            additions, changes = [], []
            for key, value in incoming.items():
                if key not in words:
                    additions.append({'word': key, 'reading': value})
                    words[key] = value
                elif words[key] != value:
                    changes.append({'word': key, 'reading': value, 'previous': words[key]})
                    if overwrite:
                        words[key] = value
            if len(words) > MAX_ENTRIES:
                raise ValueError(f'登録後は{len(words):,}件になり、上限の2,000件を超えます。')
            if apply and (additions or (overwrite and changes)):
                self._save(words)
            return dict(revision=self.current[1], additions=additions, changes=changes,
                        identical=len(incoming)-len(additions)-len(changes), duplicates=duplicates,
                        updated=len(changes) if apply and overwrite else 0, total=len(words), applied=apply)

    def _save(self, words):
        new = snapshot(words)
        if self.path is None:
            self.current = new
            return new
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = tempfile.NamedTemporaryFile(dir=self.path.parent, mode='w', encoding='utf-8', delete=False)
        try:
            with tmp:
                tmp.write(new[2])
                tmp.flush()
                os.fsync(tmp.fileno())
            os.replace(tmp.name, self.path)
        finally:
            Path(tmp.name).unlink(missing_ok=True)
        self.current = new
        return new
