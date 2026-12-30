# ChibiTinyEngine

<p align="center">
  <img src="assets/hero.png" alt="ChibiTinyEngine — chibi-tts + Tiny Voca" width="100%">
</p>

<p align="center">
  <strong>English</strong> · <a href="README.ja.md">日本語</a>
</p>

**A lightweight, offline CPU speech synthesis engine for Japanese, English, and Mandarin.**

An unofficial Python TTS engine built on top of [chibi-tts](https://github.com/simulacra-inc/chibi-tts) (Japanese) and [Tiny Voca](https://github.com/n4ze3m/tiny-voca) (English & Mandarin), adding production-ready features for voice apps. Each FP32 voice model is only ~18 MB per language, delivering natural speech smoothly on CPU with no GPU required.

Building on the speed and compactness of both models, ChibiTinyEngine unifies all three languages into a single instance and bundles parallel async synthesis, queue management, pronunciation dictionaries, laughter duration tuning, and a REST API server—ready to run out of the box as a local TTS service or inside a voice app. The default voice is [AI Maid K2-3481 (Japanese)](https://huggingface.co/uezo/maid-k2-3481-chibi-tts) and [AI Maid K2-3481 (English & Mandarin)](https://huggingface.co/uezo/maid-k2-3481-tiny-voca). You can also supply your own voice folder.

<!-- TODO: Drag and drop AI-Maid-K2-3481-Morning-FP32.mp4 into a GitHub Issue/PR comment and paste the generated user-attachments URL here for inline video playback -->
<!-- https://github.com/user-attachments/assets/YOUR-VIDEO-ID -->

## 💎 Features

- **Zero-config quickstart**: Call `ChibiTinyEngine()` or `chibi-tiny-server` with no arguments to auto-download, verify (SHA-256), and cache the default 3-language voice.
- **Ultra-lightweight, fast offline CPU synthesis**: ~18 MB FP32 weights per language, running completely offline on CPU with low latency.
- **3 languages in 1 engine instance**: Switch between Japanese (`chibi-tts`), English (`Tiny Voca`), and Mandarin (`tiny-voca-zh`) per utterance through a unified Python API.
- **Built for voice dialogue apps**: Supports `await engine.synthesize(...)` and thread-safe `engine.submit(...)`, with multi-process parallel workers, a bounded queue, cancellation of queued requests, and shared Japanese reading models (`ChibiYomi`) across multiple voices.
- **Fine-grained pronunciation & expression**: Live-updatable Japanese accent dictionary, laughter phoneme duration tuning, exclamation strength control, and embedded Latin-word pronunciation in Mandarin.
- **Bundled REST API server**: Start a local HTTP service (`/synthesize` and Japanese dictionary endpoints) with a single `chibi-tiny-server` command.

## 📦 Installation

Requires Python 3.11 or later and Git. Installation needs access to GitHub and PyPI. Synthesis runs offline once the voice models are in place.

```sh
pip install git+https://github.com/uezo/chibi-tiny-engine.git
```

To run the scripts in `examples/` or modify the library locally, clone the repository into a virtual environment:

**macOS / Linux**

```sh
git clone https://github.com/uezo/chibi-tiny-engine.git
cd chibi-tiny-engine
python3.11 -m venv .venv
source .venv/bin/activate
python -m pip install -e .
```

**Windows (PowerShell)**

```powershell
git clone https://github.com/uezo/chibi-tiny-engine.git
cd chibi-tiny-engine
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e .
```

## 🚀 Quickstart

`ChibiTinyEngine()` uses AI Maid K2-3481 by default. On first use, the **constructor** downloads the Japanese, English and Mandarin FP32 models and Japanese laughter rules from Hugging Face (about 55 MB total). The defaults are Japanese, speed `1.0`, `exclamation_strength=1.0` and `laugh="auto"`.

The engine pins both repository revisions and checks the files in `~/.cache/chibi-tiny-engine/` (override with `CHIBI_TINY_CACHE`) using SHA-256. Only missing or damaged files are fetched. With a valid cache, the engine works offline. Entering `async with` or calling `start()` loads and warms up the models.

Because worker processes are spawned on startup, place your code in a `.py` file and call it inside `if __name__ == "__main__":`.

```python
import asyncio
from pathlib import Path
from chibi_tiny_engine import ChibiTinyEngine

SAMPLES = {
    "ja": "おかえりなさい！",
    "en": "Welcome home!",
    "zh": "欢迎回来！",
}

async def main():
    async with ChibiTinyEngine() as engine:
        print("Languages:", engine.profile.languages)
        for lang in engine.profile.languages:
            speech = await engine.synthesize(SAMPLES[lang], language=lang)
            Path(f"{lang}.wav").write_bytes(speech.audio)

if __name__ == "__main__":
    asyncio.run(main())
```

If you cloned the repository, you can also try the bundled CLI script:

```sh
python examples/speak.py --text "おかえりなさい！" -o ja.wav
python examples/speak.py --language en --text "Welcome home!" -o en.wav
python examples/speak.py --language zh --text "欢迎回来！" -o zh.wav
```

To keep an active event loop responsive during the download, construct the engine with `engine = await asyncio.to_thread(ChibiTinyEngine)`, then use `async with engine:`.

## 💬 Embedding in Voice Apps

Create one engine instance at app startup and share it across all conversations. On startup, each worker loads the models and runs a warmup synthesis before accepting requests.

```python
import asyncio
from chibi_tiny_engine import ChibiTinyEngine

async def main():
    async with ChibiTinyEngine(workers=3, threads=2, queue_size=9) as engine:
        speech = await engine.synthesize("ふふ、こんにちは！", response_format="pcm")
        pcm = speech.audio  # 24 kHz, mono, signed 16-bit little-endian PCM
        print(len(pcm), speech.duration)

if __name__ == "__main__":
    asyncio.run(main())
```

If your application manages its own lifecycle hooks, call `await engine.astart()` on startup and `await engine.aclose()` on shutdown (create a new instance to restart after closing).

### Switching languages

Language selection follows this priority order (defaulting to `"ja"` if all are omitted):

1. Per-request `language=` argument (e.g., `await engine.synthesize(text, language="zh")`)
2. Engine startup `default_language=` argument (e.g., `ChibiTinyEngine(default_language="en")`)
3. `"default_language"` in `voice.json`

Requesting a language without its corresponding weights (`en.pt` / `zh.pt`) raises `ValueError`. Automatic language detection and translation are not performed. Japanese-specific features (reading estimation, accent dictionary, laughter tuning, exclamation strength, and `preview`) are ignored for English and Mandarin.

### Submitting from another thread or synchronous code

`submit()` immediately returns a `concurrent.futures.Future[Speech]` from the caller's thread without requiring an asyncio event loop. Synchronous apps can use `with ChibiTinyEngine() as engine:`.

```python
from queue import SimpleQueue
from chibi_tiny_engine import ChibiTinyEngine

completed = SimpleQueue()

def on_text(engine, sentence):
    job = engine.submit(sentence, response_format="pcm", speed=1.05)
    job.add_done_callback(completed.put)
    return job
```

Read `job.result().audio` from another consumer thread. Keep callbacks lightweight (enqueue only; handle playback and engine shutdown elsewhere). From asyncio, you can also await a Future via `await asyncio.wrap_future(job)`.

### Concurrency, queuing, and interruption

All languages in one engine share the same worker pool and waiting queue. By default, an engine accepts up to 12 in-flight requests (3 running + 9 queued).

| Argument | Default | Range & meaning |
|---|---:|---|
| `workers` | 3 | >= 1. Max concurrent syntheses across the engine (1 job per worker) |
| `threads` | 2 | >= 1. PyTorch CPU inference threads per worker (does not increase concurrency slots) |
| `queue_size` | 9 | >= 0. Max additional queued requests. Set `0` to reject new requests once all workers are busy |

```python
engine = ChibiTinyEngine(workers=4, threads=2, queue_size=12)
```

Each worker loads the weights and pronunciation dictionaries for all enabled languages, so increasing `workers` increases memory usage (the Japanese `chibi-yomi` reader is shared in the parent process).

* **Backpressure**: Once `workers + queue_size` slots are full, new requests immediately raise `EngineBusy`. Completion order is not guaranteed; tag chunks with sequence numbers if you need ordered playback.
* **Cancelling queued requests**: Call `cancel()` on the Future returned by `submit()` to free a slot if the request is still queued. Once processing starts, `cancel()` returns `False` and the slot stays occupied until completion. Cancelling an asyncio Task awaiting `synthesize()` stops the wait. Your app should stop playback and discard any results from the interrupted turn.
* **State & exceptions**: Inspect `engine.ready` and `engine.in_flight`. Shutdown stops accepting new work and waits for accepted jobs to finish. Exceptions: `EngineUnavailable` (before start / after close), `ValueError` (invalid input), `NothingToSay` (no pronounceable text), and `BrokenProcessPool` (worker crashed—close and recreate the engine).

### Sharing one reading model across multiple voices

Create a single `ChibiYomi()` instance and pass it via `yomi=` to multiple engines in the same process so the Japanese reading model is loaded only once. It loads automatically when the first engine starts and releases when the last engine closes.

```python
import asyncio
from chibi_tiny_engine import ChibiTinyEngine, ChibiYomi

async def main():
    yomi = ChibiYomi()
    async with (
        ChibiTinyEngine(yomi=yomi, workers=2) as maid,
        ChibiTinyEngine("voices/another-voice", yomi=yomi, workers=2) as other,
    ):
        first, second = await asyncio.gather(
            maid.synthesize("ふふ、おかえりなさい！"),
            other.synthesize("ただいま！"),
        )
        print(first.duration, second.duration)

if __name__ == "__main__":
    asyncio.run(main())
```

* Omitting `yomi=` creates one per engine (still shared across all workers of that engine).
* Pass `ChibiYomi("path/to/yomi")` to use a custom reader directory containing `config.json`, `model.safetensors`, and `words.tsv`.
* User dictionaries and per-request `preview` overrides remain isolated per engine; pass `dictionary=` separately for each voice if needed.
* See `examples/shared_yomi.py` for a runnable example.

## 🧩 REST API Server

The standard installation includes the `chibi-tiny-server` command and the web UI.

### Starting the server

```sh
chibi-tiny-server
```

Omit the folder to use the default AI Maid voice. To use a local voice, run `chibi-tiny-server voices/my-voice`.

By default, the server listens on `http://127.0.0.1:8765`. When started interactively on loopback without a key, it generates a temporary Bearer API key and prints it to stderr.

For unattended use or listening beyond loopback, set `CHIBI_API_KEY` or pass `--token-file`. The key must contain at least 32 printable ASCII characters without spaces. The following commands create a key once and store it alongside the persistent dictionary in `.chibi-tiny/`, which Git ignores. Run them from the repository root.

```sh
# First run only (macOS / Linux)
(
  umask 077
  mkdir -p .chibi-tiny
  if [ ! -e .chibi-tiny/api-key ]; then
    python -c 'import secrets; print(secrets.token_urlsafe(32))' > .chibi-tiny/api-key
  fi
)

chibi-tiny-server \
  --token-file .chibi-tiny/api-key \
  --host 127.0.0.1 --port 8765 \
  --dictionary .chibi-tiny/words.tsv \
  --workers 3 --threads 2 --queue-size 9
```

Opening `http://127.0.0.1:8765/` in a browser and entering your API key also provides a built-in web page for testing synthesis, downloading WAVs, and editing the Japanese accent dictionary.

### Endpoints

All synthesis and dictionary endpoints require `Authorization: Bearer <API_KEY>`.

| Method | Path | Description |
|---|---|---|
| `GET` | `/` | Built-in test & Japanese dictionary web UI |
| `GET` | `/health` | Health check (`status` without auth; voice, languages, workers, `in_flight`, etc. with auth) |
| `POST` | `/synthesize` | Synthesize speech from JSON and return WAV or PCM audio |
| `GET` / `PUT` / `DELETE` | `/dictionary` | Read, add, update, or delete Japanese accent dictionary entries |
| `GET` | `/dictionary.tsv` | Export the user dictionary as TSV |
| `POST` | `/dictionary/import` | Bulk import TSV (`?apply=1` to save, `&overwrite=1` to overwrite, `If-Match` with `revision`) |
| `POST` | `/dictionary/preview` | Preview a temporary reading as WAV without saving to the dictionary |

In a second terminal, open the repository root. If you started the server with a temporary key, paste the key printed by that server when prompted. If you used a key file, use the commented `cat` command instead of the prompt.

```sh
curl -fsS http://127.0.0.1:8765/health

# Choose one of these two commands.
CHIBI_API_KEY="$(python3 -c 'from getpass import getpass; print(getpass("API key: "))')"
# CHIBI_API_KEY="$(cat .chibi-tiny/api-key)"

printf 'Authorization: Bearer %s\n' "$CHIBI_API_KEY" | curl -fsS \
  -H @- \
  -H "Content-Type: application/json" \
  --data '{"text":"おかえりなさい！","language":"ja","speed":1.0}' \
  http://127.0.0.1:8765/synthesize -o hello.wav
```

### Sharing an engine with an HTTP server in the same process

Pass a running `ChibiTinyEngine` to `chibi_tiny_server.app.make_app()` to share workers and the user dictionary between Python and HTTP clients. Set `CHIBI_API_KEY` in the app’s environment, for example with `export CHIBI_API_KEY="$(cat .chibi-tiny/api-key)"`.

```python
import os
from aiohttp import web
from chibi_tiny_engine import ChibiTinyEngine
from chibi_tiny_server.app import make_app

async def run(dialogue):
    async with ChibiTinyEngine(dictionary=".chibi-tiny/words.tsv") as engine:
        api = make_app(engine, token=os.environ["CHIBI_API_KEY"])
        runner = web.AppRunner(api, access_log=None)
        await runner.setup()
        try:
            await web.TCPSite(runner, "127.0.0.1", 8765).start()
            await dialogue(engine)
        finally:
            await runner.cleanup()
```

## ⚙️ Synthesis Options & Return Value

`synthesize()` and `submit()` accept the same options. Input text must be 1–400 characters.

| Option | Default | Description |
|---|---|---|
| `language` | configured or `"ja"` | `"ja"`, `"en"`, or `"zh"` (must be supported by the voice folder) |
| `response_format` | `"wav"` | `"wav"` or `"pcm"` |
| `speed` | configured or `1.0` | Speaking rate (`0.5`–`2.0`) |
| `exclamation_strength` | configured or `1.0` | Japanese `!` emphasis interpolation (`0.0`–`1.0`) |
| `laugh` | configured (`"auto"` if `laugh.json` exists, else `"off"`) | `"auto"`, `"tagged"`, or `"off"` |
| `seed` | `0` | Integer in `0`–`2147483647` |
| `preview` | `None` | One-off Japanese dictionary entry (e.g., `{"word": "橋", "reading": "ハシ'"}`) |

* The published AI Maid K2-3481 model already blends the learned `!` embedding halfway toward the regular pause embedding. Keep `exclamation_strength=1.0` to preserve the published sound. Lower values soften it further.
* `laugh="auto"` detects standalone Japanese laughs (such as `ふふ`, `あはは`, `えっへへ`) separated by punctuation and adjusts their phoneme durations before synthesis. If `<laugh>...</laugh>` tags are present, only tagged spans are adjusted. `tagged` adjusts tagged spans only; `off` disables adjustment.
* The returned `Speech` object provides `audio` (`bytes`), `response_format`, `sample_rate`, `samples`, `duration` (seconds), and `synthesis_seconds` (processing time including reading inference and IPC, excluding queue wait time).

## 📁 Voice Folder Structure

```text
voices/my-voice/
  model.safetensors    chibi-tts FP32 weights (required)
  config.json          Model config (required)
  en.pt                Tiny Voca English FP32 weights (optional)
  zh.pt                tiny-voca-zh Mandarin FP32 weights (optional)
  voice.json           Speaker name & defaults (optional)
  laugh.json           Japanese laughter duration rules (optional)
  zh-pinyin.tsv        Custom Latin-word readings for Mandarin (optional)
  icon.webp            Icon for the built-in server test UI (optional)
```

Each folder defines one speaker configuration. Single-speaker Japanese models work with just the first two files. For multi-speaker checkpoints, set `"voice"` in `voice.json` (matching an entry in `config.json`) or pass `ChibiTinyEngine(path, voice="maid-k2-3481")`.

* Each optional checkpoint (`en.pt` or `zh.pt`) must include the exact speaker name selected for Japanese and use the same sample rate (e.g. 24 kHz).
* Only FP32 weights are supported (INT8 / INT4 quantized models are not supported).
* No Python code inside a voice folder is executed. Config files are loaded at startup; restart the engine after editing them.

Example `voice.json`:

```json
{
  "voice": "maid-k2-3481",
  "name": "AI Maid K2-3481",
  "aliases": ["k2"],
  "default_language": "ja",
  "speed": 1.0,
  "exclamation_strength": 1.0,
  "laugh": "auto",
  "example": "おかえりなさい！"
}
```

### Prepare a local voice folder (optional)

Passing a folder such as `ChibiTinyEngine("voices/maid-k2-3481")` uses only local files and skips automatic downloads. This is useful for custom voices and offline deployments.

The AI Maid K2-3481 FP32 voice weights are about 18 MB per language. The engine also bundles one shared Japanese reading model (`chibi-yomi`, about 41 MB), which you only need once across all voices.

Create a speaker folder (e.g., `voices/maid-k2-3481/`) and place FP32 weights from Hugging Face inside it. The Japanese model is required; English and Mandarin models are optional.

| Source | Files to download | Target path in voice folder |
|---|---|---|
| [Japanese (required)](https://huggingface.co/uezo/maid-k2-3481-chibi-tts) | `model.safetensors`, `config.json` | `model.safetensors`, `config.json` |
| Japanese laughter rules (optional) | `examples/laugh.json` | `laugh.json` |
| [English & Mandarin (optional)](https://huggingface.co/uezo/maid-k2-3481-tiny-voca) | `en/en.pt`, `zh/zh.pt` | `en.pt`, `zh.pt` |

Example using the [Hugging Face CLI](https://huggingface.co/docs/huggingface_hub/guides/cli) (macOS / Linux):

```sh
python -m pip install huggingface_hub

# Japanese model (required) + laughter rules (optional)
hf download uezo/maid-k2-3481-chibi-tts model.safetensors config.json examples/laugh.json --local-dir voices/maid-k2-3481
mv voices/maid-k2-3481/examples/laugh.json voices/maid-k2-3481/laugh.json

# English & Mandarin models (download whichever languages you need)
hf download uezo/maid-k2-3481-tiny-voca en/en.pt zh/zh.pt --local-dir voices/maid-k2-3481
mv voices/maid-k2-3481/en/en.pt voices/maid-k2-3481/en.pt
mv voices/maid-k2-3481/zh/zh.pt voices/maid-k2-3481/zh.pt
```

Create `voices/maid-k2-3481/voice.json` in the same folder (if `laugh.json` is present, automatic laughter tuning is enabled):

```json
{
  "voice": "maid-k2-3481",
  "exclamation_strength": 1.0
}
```

## 🔧 Advanced Customization (Optional)

### Embedded Latin words in Mandarin

With `language="zh"`, Latin words and proper nouns embedded in Mandarin sentences (such as `请用USB播放Beethoven的XYZ。`) are spoken in the Mandarin voice without invoking the English model.

* Prefers the longest space-separated match up to 4 words (case- and width-insensitive). Priority order: **per-voice `zh-pinyin.tsv` → built-in pinyin → built-in Chinese readings → CedPane**.
* `USB` uses a toned pinyin reading, `Beethoven` uses its Chinese proper-noun reading, and unknown abbreviations like `XYZ` are spelled out letter by letter. Use `language="en"` for full English sentences or URLs.
* To add or override entries per voice, place a UTF-8 tab-separated `zh-pinyin.tsv` beside `zh.pt` (tones `1`–`4`, neutral tone `5`, up to 64 syllables per line). Duplicate or invalid entries raise an error on startup.

```text
USB	you1 ai1 si5 bi1
ChatGPT	cha4 te5 ji1 pi1 ti1
```

### Laughter phoneme duration tuning (`laugh.json`)

Place `laugh.json` in the voice folder to tune Japanese laughter timing. Katakana is normalized to hiragana; exact matches in `overrides` are checked first, followed by `patterns` in order.

```json
{
  "patterns": [
    {
      "pattern": "あは+っ?",
      "initial": [14],
      "repeat": [3, 11],
      "final": [3, 10],
      "closed_final": [2, 7],
      "closure": [2]
    }
  ],
  "overrides": {
    "あはは": [13, 4, 11, 4, 6]
  }
}
```

* `pattern` uses the format `<prefix><repeating-kana><quantifier><optional っ?>`, where quantifier is `+` or `{n,}` (`1`–`99`). Arbitrary regexes are not accepted.
* `initial` sets phoneme frame counts for the prefix, `repeat` for non-final repetitions, and `final` for the final syllable. When ending with `っ`, `closed_final` (or `final` if omitted) is followed by `closure`.
* Each array contains positive integers (1 frame = `hop / sample_rate` seconds). To specify phones explicitly, use `{"phones": "f u f u", "frames": [5, 11, 2, 10]}`. Mismatched phoneme sequences are left untouched.

### Japanese accent dictionary

Use `ChibiTinyEngine(dictionary=".chibi-tiny/words.tsv")` or the server option `--dictionary .chibi-tiny/words.tsv` to persist entries. The first update creates the file and its parent directory. Omit the path for an in-memory dictionary. Only one process should update a given file.

* **Startup file**: Use a TSV exported by the engine. A new file written by the engine starts with `chibi-yomi-words 3`, followed by one word and its reading per line, separated by a tab.
* **Bulk import**: The web UI and `import_tsv()` also accept two-column UTF-8 TSV without the header. To use an existing list, import it once and let the engine save the startup file.

The example below previews the changes and then applies them, replacing readings for matching words.

```python
raw = "橋\tハシ'\n箸\tハ'シ\n".encode()
plan = await asyncio.to_thread(engine.lexicon.import_tsv, raw)
await asyncio.to_thread(
    engine.lexicon.import_tsv,
    raw,
    apply=True,
    revision=plan["revision"],
    overwrite=True,
)
```

Updates apply starting with the next submitted request (in-flight and queued jobs keep the dictionary active when they were submitted).

## 🌏 Supporting Additional Languages

To add Korean, for example, place a Korean model (`ko.pt`) with the same speaker name and sample rate as the Japanese model in the voice folder. Use the Mandarin implementation as a guide for these changes.

| File | Change |
|---|---|
| `voice.py` | Detect `ko.pt` and add `ko` to the supported languages |
| `worker.py` | Load the Korean model and synthesize speech |
| `_vendor/tiny_voca_ko/` | Add the Korean runtime with the same phoneme conversion used during training |
| `default_voice.py` | Include the model in automatic downloads only if the default voice also supports Korean |
| `cli.py`, `app.py`, Web UI | Add Korean to the language options |

## ⚖️ Licenses, Bundled Libraries & Data

ChibiTinyEngine is licensed under the [Apache License, Version 2.0](LICENSE) (`Apache-2.0`). Bundled third-party code, dictionaries, and model weights retain their respective licenses. See each downloaded voice model’s repository for its terms.

* [tiny-voca-zh](https://github.com/xiaoliukuailiu/tiny-voca-zh) uses the same Python module name as English Tiny Voca. We bundle its [Mandarin inference code under a separate name](src/chibi_tiny_engine/_vendor/tiny_voca_zh/) and adapt it to handle Latin words in Mandarin sentences. Installing `tiny-voca-zh` separately in the same environment would conflict with English Tiny Voca.
* The engine includes the [Japanese reading model and dictionary](src/chibi_tiny_engine/yomi/) and [English phonemizer data](src/chibi_tiny_engine/phonemizer/). See [notices](src/chibi_tiny_engine/notices/) for upstream versions and licenses and [phonemizer](src/chibi_tiny_engine/phonemizer/) for English dictionary attribution and licenses.
* Mandarin proper-noun pronunciation includes 34,001 entries extracted from [CedPane](https://github.com/ssb22/CedPane/tree/280e7126c69b83125e3963bca285e7721f26e480) `cedpane.tsv` (34,089 entries after merging custom entries). CedPane-derived data is distributed under [PDDL](https://opendatacommons.org/licenses/pddl/1-0/); upstream Unlicense terms and processing details are included in [src/chibi_tiny_engine/notices/CedPane/](src/chibi_tiny_engine/notices/CedPane/).

## ❤️ Acknowledgements

Special thanks to Sakasegawa (Simulacra Inc.) for creating and open-sourcing [chibi-tts](https://github.com/simulacra-inc/chibi-tts) and [chibi-yomi](https://github.com/simulacra-inc/chibi-yomi), which made ultra-lightweight Japanese speech synthesis possible. Huge thanks as well to the authors and contributors of [Tiny Voca](https://github.com/n4ze3m/tiny-voca), [dizione](https://github.com/n4ze3m/dizione), [tiny-voca-zh](https://github.com/xiaoliukuailiu/tiny-voca-zh), [pypinyin](https://github.com/mozillazg/python-pinyin), and [CedPane](https://github.com/ssb22/CedPane). Thank you so much! 🙌
