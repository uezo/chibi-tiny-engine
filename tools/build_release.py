"""Build a source ZIP and wheel with pip, setuptools >= 77 and wheel installed."""
from pathlib import Path
import subprocess
import sys
import tempfile
from zipfile import ZipFile, ZIP_DEFLATED

project = Path(__file__).resolve().parents[1]
PROJECT_NAME = "chibi-tiny-engine"


def package_files():
    pkg = project / "src/chibi_tiny_engine"
    for pattern in ("**/*.py", "notices/*/LICENSE", "notices/*/REVISION", "mandarin/*.tsv",
                    "phonemizer/*", "yomi/config.json", "yomi/model.safetensors", "yomi/words.tsv"):
        for path in sorted(pkg.glob(pattern)):
            if path.is_file() and not path.name.startswith(".") and "__pycache__" not in path.parts:
                if path.is_symlink():
                    raise ValueError(path)
                yield path


def build(dist):
    dist.mkdir(exist_ok=True)
    files = [project / name for name in (
        ".gitignore", ".gitattributes", "LICENSE", "pyproject.toml", "MANIFEST.in",
        "README.md", "README.ja.md", "assets/hero.png", "tools/build_release.py",
    )]
    for folder in ("examples", "tests", "src/chibi_tiny_server"):
        files.extend(sorted((project / folder).glob("*.py")))
    for name in ("index.html", "ui.js", "dictionary.js", "style.css"):
        files.append(project / "src/chibi_tiny_server/ui" / name)
    files.extend(package_files())
    with tempfile.TemporaryDirectory() as tmp:
        archive = Path(tmp) / (PROJECT_NAME + ".zip")
        with ZipFile(archive, "w", ZIP_DEFLATED) as z:
            for path in files:
                if path.is_symlink() or not path.resolve().is_relative_to(project):
                    raise ValueError(path)
                z.write(path, Path(PROJECT_NAME) / path.relative_to(project))
        with ZipFile(archive) as z:
            z.extractall(tmp)
        subprocess.run([sys.executable, "-m", "pip", "wheel", "--no-index", "--no-deps",
                        "--no-build-isolation", "--no-cache-dir", "-w", str(dist), "."],
                       cwd=Path(tmp) / PROJECT_NAME, check=True)
        (dist / archive.name).write_bytes(archive.read_bytes())


if __name__ == "__main__":
    build(project / "dist")
