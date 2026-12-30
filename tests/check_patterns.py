"""Test voice pack compatibility without starting any synthesis workers."""
import json
from pathlib import Path
import tempfile

from chibi_tiny_engine.voice import _timings
from chibi_tiny_engine.laugh import Rules


def check(path):
    def load(data):
        path.write_text(json.dumps(data), encoding="utf-8")
        return Rules(_timings(path))

    pattern = dict(pattern="あは+っ?", initial=[14], repeat=[3,11], final=[3,10], closure=[2])
    assert load({}).annotations("<laugh>あはは。</laugh>", "auto") == ("あはは。", [])
    old = {"ふふ":{"phones":"f u f u", "frames":[5,11,2,10]}}
    assert load(old).resolve("ふふ") == (["f","u","f","u"],(5,11,2,10))
    rules = load(dict(patterns=[pattern], overrides={"あはは":[13,4,11,4,6], **old}))
    assert rules.resolve("あはは")[1] == (13,4,11,4,6)
    assert rules.resolve("あははっ")[1] == (14,3,11,3,10,2)
    assert rules.resolve("ふふ")[1] == (5,11,2,10)
    assert rules.resolve("あ"+"は"*99)[1] == (14,)+(3,11)*98+(3,10)
    assert rules.resolve("あっはは") is None
    assert not rules.annotations("あははと笑う。", "auto")[1]
    assert rules.annotations("アハハハハハ。", "auto")[1] == rules.annotations(
        "<laugh>あははははは。</laugh>", "tagged")[1]
    assert not rules.annotations("ふふ。<laugh>ぐすん。</laugh>", "auto")[1]
    assert load({"patterns":[dict(pattern,pattern="あは{2,}っ?")]}).resolve("あは") is None
    for bad in (dict(patterns=[dict(pattern, pattern="(あは+)+")]),
                dict(patterns=[dict(pattern, repeat=[3])]), dict(patterns=[pattern,pattern]),
                dict(patterns=[dict(pattern,closure=[0])]), dict(overrides={"ふふ":[5]})):
        try:
            load(bad)
        except ValueError:
            continue
        raise AssertionError(bad)
    print("PASS legacy, precedence, generated lengths, tag priority, validation")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        check(Path(tmp)/"laugh.json")
