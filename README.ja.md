# ChibiTinyEngine

<p align="center">
  <img src="assets/hero.png" alt="ChibiTinyEngine — chibi-tts + Tiny Voca" width="100%">
</p>

<p align="center">
  <a href="README.md">English</a> · <strong>日本語</strong>
</p>

**超軽量モデルで CPU だけで軽快にしゃべる、日・英・中 3 言語対応のオフライン音声合成エンジン。**

[chibi-tts](https://github.com/simulacra-inc/chibi-tts)（日本語）と [Tiny Voca](https://github.com/n4ze3m/tiny-voca)（英語・中国語）をベースに、アプリ組み込み向けの機能を上乗せした非公式の Python 音声合成エンジンです。FP32 モデルでも各言語わずか約 18 MB という軽さで、GPU なしの CPU 環境でも自然な声を高速に合成できます。

両モデルの軽快な合成能力を活かしつつ、3 言語の統合・並列ワーカーによる非同期合成・キュー管理・発音辞書・笑い声補正・REST API サーバーなどを一式まとめ、そのまま TTS サービスや音声対話アプリとして使えるようにしました。既定の話者は [AI Maid K2-3481 日本語版](https://huggingface.co/uezo/maid-k2-3481-chibi-tts) と [英語・中国語版](https://huggingface.co/uezo/maid-k2-3481-tiny-voca) です。お好みの話者モデルにも切り替えられます。

<!-- TODO: GitHub の Issue/PR 欄に AI-Maid-K2-3481-Morning-FP32.mp4 をドラッグ＆ドロップして発行された user-attachments URL をここに貼ると、GitHub 上でインライン再生されます -->
<!-- https://github.com/user-attachments/assets/YOUR-VIDEO-ID -->

## 💎 Features

- **ゼロ設定ですぐ試せる**：引数なしの `ChibiTinyEngine()` や `chibi-tiny-server` で、既定の 3 言語モデルを自動ダウンロード・SHA-256 検証してキャッシュします。
- **超軽量・CPU オフラインで高速合成**：各言語約 18 MB の FP32 モデルで、GPU なし・完全オフラインのまま自然な声を軽快に合成できます。
- **1 インスタンスで日・英・中の 3 言語を切り替え**：日本語（chibi-tts）と英語・中国語（Tiny Voca）を共通 API で発話ごとに切り替えられます。
- **音声対話アプリ向けの非同期・並列設計**：`await engine.synthesize(...)` と `engine.submit(...)` に対応。複数ワーカーでの並列合成、待機キュー、待機中の合成リクエストのキャンセル、複数話者での読みモデル（`ChibiYomi`）共有を備えています。
- **自然な読みと細かな表情づけ**：日本語のアクセント辞書（稼働中の動的更新対応）・笑い声の音素長補正・感嘆符の強さ調整に加え、中国語文に混じる英字・固有名詞の読み上げにも対応しています。
- **REST API サーバー同梱**：音声合成 API（`/synthesize`）と日本語アクセント辞書 API を `chibi-tiny-server` 1 コマンドで起動できます。

## 📦 インストール

Python 3.11 以上と Git が必要です。インストール時は GitHub と PyPI に接続します。モデルを配置した後はオフラインで合成できます。

```sh
pip install git+https://github.com/uezo/chibi-tiny-engine.git
```

`examples/` のサンプルスクリプトを試す場合や、ライブラリーを改造して使う場合は、リポジトリをクローンして仮想環境にインストールしてください。

**macOS / Linux**

```sh
git clone https://github.com/uezo/chibi-tiny-engine.git
cd chibi-tiny-engine
python3.11 -m venv .venv
source .venv/bin/activate
python -m pip install -e .
```

**Windows（PowerShell）**

```powershell
git clone https://github.com/uezo/chibi-tiny-engine.git
cd chibi-tiny-engine
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e .
```

## 🚀 クイックスタート

`ChibiTinyEngine()` で AI Maid K2-3481 をすぐに使えます。初回は**インスタンス生成時**に Hugging Face から日本語・英語・中国語の FP32 モデルと日本語の笑い声補正データ（計約 55 MB）を取得します。既定は日本語、話速 `1.0`、`exclamation_strength=1.0`、`laugh="auto"` です。

取得先のリビジョンは固定しています。`~/.cache/chibi-tiny-engine/`（環境変数 `CHIBI_TINY_CACHE` で変更可）のファイルを SHA-256 で検証し、不足・破損したファイルだけ再取得します。すべて揃っていれば以降はオフラインで使えます。モデルの読み込みとウォームアップは `async with` や `start()` の開始時に行います。

ワーカープロセスを起動するため、Python スクリプトは必ず `.py` ファイルに書き、`if __name__ == "__main__":` の内側から実行してください。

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
        print("対応言語:", engine.profile.languages)
        for lang in engine.profile.languages:
            speech = await engine.synthesize(SAMPLES[lang], language=lang)
            Path(f"{lang}.wav").write_bytes(speech.audio)

if __name__ == "__main__":
    asyncio.run(main())
```

リポジトリをクローンした場合は、同梱のサンプルスクリプトでもすぐ試せます。

```sh
python examples/speak.py --text "おかえりなさい！" -o ja.wav
python examples/speak.py --language en --text "Welcome home!" -o en.wav
python examples/speak.py --language zh --text "欢迎回来！" -o zh.wav
```

既に動いているイベントループでダウンロード中も他の処理を続ける場合は、`engine = await asyncio.to_thread(ChibiTinyEngine)` でインスタンスを作り、`async with engine:` で使います。

## 💬 音声対話アプリへの組み込み

アプリの起動時に 1 インスタンスを作り、全会話で共有します。起動時に各ワーカーがモデルを読み込み、試験合成を終えると利用可能になります。

```python
import asyncio
from chibi_tiny_engine import ChibiTinyEngine

async def main():
    async with ChibiTinyEngine(workers=3, threads=2, queue_size=9) as engine:
        speech = await engine.synthesize("ふふ、こんにちは！", response_format="pcm")
        pcm = speech.audio  # 24 kHz、モノラル、符号付き 16-bit、リトルエンディアン
        print(len(pcm), speech.duration)

if __name__ == "__main__":
    asyncio.run(main())
```

既存アプリに起動・終了フックがある場合は、起動時に `await engine.astart()`、終了時に `await engine.aclose()` を呼べます（終了後に再起動したい場合は新しいインスタンスを作成します）。

### 言語の切り替え

言語は次の優先順位で決まります。すべて省略すると `ja` です。

1. 発話時の `language=` 引数（例：`await engine.synthesize(text, language="zh")`）
2. 起動時の `default_language=` 引数（例：`ChibiTinyEngine(default_language="en")`）
3. `voice.json` の `"default_language"`

指定した言語のモデル（`en.pt` や `zh.pt`）がない場合は `ValueError` になります。言語の自動判定や翻訳は行いません。英語・中国語では日本語用の読み推定、辞書、笑い声補正、感嘆符の強さ調整、および `preview` は使用しません。

### 別スレッド・同期処理からの投入

`submit()` は呼び出し元のスレッドですぐに `concurrent.futures.Future[Speech]` を返します。イベントループは不要です。同期アプリでは `with ChibiTinyEngine() as engine:` で起動と終了を管理できます。

```python
from queue import SimpleQueue
from chibi_tiny_engine import ChibiTinyEngine

completed = SimpleQueue()

def on_text(engine, sentence):
    job = engine.submit(sentence, response_format="pcm", speed=1.05)
    job.add_done_callback(completed.put)
    return job
```

別の処理で完了済みの Future から `job.result().audio` を取得します。コールバック内ではキューに渡すだけにし、再生やエンジン終了は別の場所で行ってください。asyncio 側からは `await asyncio.wrap_future(job)` でも受け取れます。

### 並列数・待機キュー・割り込み

1 つのエンジンで全言語が同じワーカーと待機キューを共有します。既定では実行 3 件＋待機 9 件の最大 12 件を受け付けます。

| 起動時の引数 | 既定値 | 設定範囲と意味 |
|---|---:|---|
| `workers` | 3 | 1 以上。エンジン全体の最大同時処理件数（各ワーカーは 1 件ずつ処理） |
| `threads` | 2 | 1 以上。各ワーカーの PyTorch 推論用スレッド数（増やしても同時受付枠は増えません） |
| `queue_size` | 9 | 0 以上。エンジン全体で追加待機できる件数。`0` にすると実行枠が埋まった時点で新規受付を断ります |

```python
engine = ChibiTinyEngine(workers=4, threads=2, queue_size=12)
```

各ワーカーが対応言語すべてのモデルと発音辞書を保持するため、`workers` を増やすとメモリ使用量も増えます（日本語の読みモデル `chibi-yomi` は親プロセスで共有します）。

* **混雑時の挙動**：`workers + queue_size` 件が埋まると即時に `EngineBusy` が発生します。完了順は保証されないため、発話順に再生する場合は文番号で並べてください。
* **待機中の合成リクエストのキャンセル**：`submit()` が返す Future の `cancel()` を呼ぶと、待機中のリクエストを取り消して受付枠を空けられます。処理開始後は `False` が返り、完了まで枠を使います。`synthesize()` を待つ asyncio Task をキャンセルすると、結果を待つのをやめられます。割り込み時の再生停止と古い応答の破棄はアプリ側で行ってください。
* **状態確認と例外**：`engine.ready` と `engine.in_flight` で状態を確認できます。終了処理は新規受付を止め、受け付け済みの仕事の完了を待ちます。起動前・終了後の受付は `EngineUnavailable`、入力不正は `ValueError`、読める箇所がない場合は `NothingToSay` です。ワーカーが異常終了して `BrokenProcessPool` が返った場合は、エンジンを閉じて新しいインスタンスを起動してください。

### 複数の話者で読みモデルを共有する

`ChibiYomi()` を 1 つ作って各エンジンの `yomi=` に渡すと、同じプロセス内で複数の話者を使うときも日本語の読みモデルを 1 個だけ共有できます。最初のエンジン起動時に自動でロードされ、最後のエンジン終了時に解放されます。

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

* `yomi=` を省略した場合はエンジンごとに 1 つ自動生成します（1 話者で複数ワーカーを動かす場合も読みモデルは 1 個です）。
* 任意の読みモデルを使う場合は `ChibiYomi("path/to/yomi")` を指定します（フォルダ内に `config.json`, `model.safetensors`, `words.tsv` を配置）。
* ユーザー辞書やリクエストごとの読み指定はエンジンごとに独立しています。話者ごとに辞書ファイルを分ける場合は `dictionary=` をそれぞれ指定してください。
* 実行例は `examples/shared_yomi.py` を参照してください。

## 🧩 REST API サーバー

`chibi-tiny-server` コマンドと試聴用の Web UI は、エンジンと一緒にインストールされます。

### 起動方法

```sh
chibi-tiny-server
```

引数を省略すると既定の AI Maid を使います。ローカルの話者を使う場合は `chibi-tiny-server voices/my-voice` のようにフォルダを指定してください。

既定では `http://127.0.0.1:8765` で起動します。対話端末でローカル起動した場合は一時的な Bearer API キーが自動生成され、標準エラー出力に表示されます。

常駐運用やループバック以外での待ち受けには、環境変数 `CHIBI_API_KEY` または `--token-file` でキーを指定します。キーは空白を含まない印字可能な ASCII 文字で 32 文字以上にしてください。次の例ではリポジトリのルートで初回だけキーを作り、キーとユーザー辞書を Git の管理対象外の `.chibi-tiny/` に保存します。

```sh
# 初回のみ（macOS / Linux）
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

`http://127.0.0.1:8765/` をブラウザで開いて API キーを入力すると、言語選択・音声合成・WAV ダウンロード・日本語アクセント辞書の編集と試聴ができます。

### エンドポイント

合成・辞書 API には `Authorization: Bearer <APIキー>` ヘッダーが必要です。

| メソッド | パス | 内容 |
|---|---|---|
| `GET` | `/` | ブラウザ試聴・アクセント辞書管理 UI |
| `GET` | `/health` | 稼働確認（認証なしで `status`、認証ありで話者・対応言語・ワーカー数・`in_flight` 等を返却） |
| `POST` | `/synthesize` | JSON で音声合成し、WAV または PCM を返却 |
| `GET` / `PUT` / `DELETE` | `/dictionary` | 日本語アクセント辞書の取得・追加・編集・削除 |
| `GET` | `/dictionary.tsv` | ユーザー辞書を TSV 形式でダウンロード |
| `POST` | `/dictionary/import` | TSV 一括登録（`?apply=1` で反映、`&overwrite=1` で上書き、`If-Match` に `revision` を指定） |
| `POST` | `/dictionary/preview` | 辞書に保存せず仮の読みで試聴用 WAV を生成 |

別のターミナルでリポジトリのルートに移動します。一時キーで起動した場合は、起動したターミナルに表示されたキーを入力してください。ファイルで起動した場合は、入力用の行をコメントアウトし、下の `cat` の行を有効にします。

```sh
curl -fsS http://127.0.0.1:8765/health

# 起動方法に合わせてどちらか一方を実行
CHIBI_API_KEY="$(python3 -c 'from getpass import getpass; print(getpass("API key: "))')"
# CHIBI_API_KEY="$(cat .chibi-tiny/api-key)"

printf 'Authorization: Bearer %s\n' "$CHIBI_API_KEY" | curl -fsS \
  -H @- \
  -H "Content-Type: application/json" \
  --data '{"text":"おかえりなさい！","language":"ja","speed":1.0}' \
  http://127.0.0.1:8765/synthesize -o hello.wav
```

### Python アプリと HTTP サーバーを同一プロセスで共有する

起動済みの `ChibiTinyEngine` を `chibi_tiny_server.app.make_app()` に渡すと、アプリ内の直接呼び出しと HTTP API でワーカー枠と辞書を共有できます。アプリを起動するシェルで `export CHIBI_API_KEY="$(cat .chibi-tiny/api-key)"` などを実行し、環境変数を設定してください。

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

## ⚙️ 合成オプションと戻り値

`synthesize()` と `submit()` は同じオプションを受け付けます。テキストは 1〜400 文字です。

| 項目 | 既定値 | 内容 |
|---|---|---|
| `language` | 設定値または `"ja"` | `"ja"`, `"en"`, `"zh"` のうち話者が対応する言語 |
| `response_format` | `"wav"` | `"wav"` または `"pcm"` |
| `speed` | 設定値または `1.0` | 話速（`0.5`〜`2.0`） |
| `exclamation_strength` | 設定値または `1.0` | 日本語の「！」の強さを `0.0`〜`1.0` で調整 |
| `laugh` | 設定値（未指定なら `laugh.json` ありで `"auto"`、なしで `"off"`） | `"auto"`, `"tagged"`, `"off"` |
| `seed` | `0` | `0`〜`2147483647` の整数 |
| `preview` | `None` | その発話だけに使う日本語辞書エントリ（例：`{"word": "橋", "reading": "ハシ'"}`） |

* AI Maid K2-3481 の公開モデルは、学習後に「！」の埋め込みを通常の区切りとの中間（0.50）に調整済みです。`exclamation_strength=1.0` で公開時の表現を維持し、値を下げるとさらに弱められます。
* `laugh="auto"` は句読点で区切られた「ふふ」「あはは」「えっへへ」などを検出し、合成前に音素長を補正します。文中に `<laugh>ふふ、</laugh>` がある場合はタグ部分だけを補正します。`tagged` はタグ部分のみ、`off` は補正しません。
* 戻り値の `Speech` は `audio`（`bytes`）、`response_format`、`sample_rate`、`samples`、`duration`（秒）、`synthesis_seconds`（読み推論・プロセス間受け渡しを含む処理秒数。キュー待機時間を除く）を持ちます。

## 📁 音声フォルダの構成

```text
voices/my-voice/
  model.safetensors    chibi-tts の FP32 重み（必須）
  config.json          モデル付属の設定（必須）
  en.pt                英語用 Tiny Voca の FP32 重み（任意）
  zh.pt                普通話用 tiny-voca-zh の FP32 重み（任意）
  voice.json           話者名と初期値（任意）
  laugh.json           日本語の笑い声補正ルール（任意）
  zh-pinyin.tsv        中国語に混じる英字の読み辞書（任意）
  icon.webp            ブラウザ試聴 UI 用アイコン（任意）
```

1 フォルダにつき 1 つの話者設定を使用します。日本語の単一話者モデルなら先頭の 2 ファイルだけでも動作します。複数話者を含むチェックポイントでは `voice.json` で `config.json` の `voices` にある話者名を指定するか、`ChibiTinyEngine(path, voice="maid-k2-3481")` のように起動時に指定します。

* 追加する `en.pt` / `zh.pt` には、日本語モデルで選択した話者と同じ名前の話者が必要です。サンプリング周波数（例 24 kHz）も日本語モデルに合わせてください。
* 量子化モデル（INT8 / INT4）は対象外です（FP32 のみ対応）。
* フォルダ内の Python コードは実行しません。設定ファイルは起動時に読み込むため、編集後はエンジンを再起動してください。

`voice.json` で指定できる項目の例：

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

### 手動でモデルを用意する場合（任意）

`ChibiTinyEngine("voices/maid-k2-3481")` のようにフォルダを指定すると、その中のファイルだけを使い、自動取得は行いません。独自の話者を使う場合やオフライン環境に持ち込む場合に便利です。

AI Maid K2-3481 の FP32 音声モデルは 1 言語あたり約 18 MB です。このほかに、日本語の読みモデル（`chibi-yomi`、約 41 MB）をエンジンに同梱しています。読みモデルは全話者で共通です。

話者フォルダ（例：`voices/maid-k2-3481/`）を作り、Hugging Face から FP32 モデルを配置します。日本語モデルが必須で、英語・中国語モデルは必要な言語だけ追加できます。

| 配布元 | 取得するファイル | 音声フォルダ内の配置名 |
|---|---|---|
| [日本語版（必須）](https://huggingface.co/uezo/maid-k2-3481-chibi-tts) | `model.safetensors`, `config.json` | `model.safetensors`, `config.json` |
| 日本語版の笑い声補正（任意） | `examples/laugh.json` | `laugh.json` |
| [英語・中国語版（任意）](https://huggingface.co/uezo/maid-k2-3481-tiny-voca) | `en/en.pt`, `zh/zh.pt` | `en.pt`, `zh.pt` |

[Hugging Face CLI](https://huggingface.co/docs/huggingface_hub/guides/cli) を使う場合の例（macOS / Linux）：

```sh
python -m pip install huggingface_hub

# 日本語モデル（必須）＋笑い声補正（任意）
hf download uezo/maid-k2-3481-chibi-tts model.safetensors config.json examples/laugh.json --local-dir voices/maid-k2-3481
mv voices/maid-k2-3481/examples/laugh.json voices/maid-k2-3481/laugh.json

# 英語・中国語モデル（使う言語だけでOK）
hf download uezo/maid-k2-3481-tiny-voca en/en.pt zh/zh.pt --local-dir voices/maid-k2-3481
mv voices/maid-k2-3481/en/en.pt voices/maid-k2-3481/en.pt
mv voices/maid-k2-3481/zh/zh.pt voices/maid-k2-3481/zh.pt
```

同じフォルダに `voices/maid-k2-3481/voice.json` を作成します（`laugh.json` を置いた場合は笑い声の自動補正も有効になります）。

```json
{
  "voice": "maid-k2-3481",
  "exclamation_strength": 1.0
}
```

## 🔧 詳細カスタマイズ（任意）

### 中国語に混じる英字の読み方

`language="zh"` では、`请用USB播放Beethoven的XYZ。` のように中国語文に混じる英字や固有名詞を普通話の声でそのまま読み上げます（英語モデルの追加呼び出しはありません）。

* 空白区切りで最大 4 語の最長一致を優先します（大小文字・全角半角は区別しません）。同じ見出しでは **話者ごとの `zh-pinyin.tsv` → 内蔵ピンイン → 内蔵の漢字読み → CedPane** の順に優先します。
* `USB` は声調付きの読み、`Beethoven` は固有名詞の読みを使い、未登録の `XYZ` は 1 文字ずつ読みます。長い英文や URL には `language="en"` を使ってください。
* 話者ごとに読みを追加・上書きしたい場合は、`zh.pt` と同じフォルダに UTF-8・タブ区切りの `zh-pinyin.tsv` を置きます（声調は 1〜4、軽声は 5、1 行あたり最大 64 音節）。重複や不正な音節があると起動時にエラーになります。

```text
USB	you1 ai1 si5 bi1
ChatGPT	cha4 te5 ji1 pi1 ti1
```

### 笑い声の音素長補正（`laugh.json`）

`laugh.json` を音声フォルダに置くと、日本語の笑い声の音素長を補正できます。カタカナはひらがなにそろえ、最初に `overrides` の完全一致、次に `patterns` を上から順に照合します。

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

* `pattern` は「固定部分＋繰り返すかな 1 字＋回数（`+` または `{n,}`、1〜99）＋任意の `っ?`」の形式で書きます（自由な正規表現は受け付けません）。
* `initial` は固定部分、`repeat` は最後を除く繰り返し、`final` は最後の 1 字の音素長です。末尾に「っ」が付く場合は `closed_final`（省略時は `final`）の後に `closure` を続けます。
* 配列には音素ごとの正の整数フレーム数を指定します（1 フレームは `hop / sample_rate` 秒）。読みを明示する場合は `"ふふ": {"phones": "f u f u", "frames": [5, 11, 2, 10]}` と書けます。合成時の音素列と一致しない箇所には適用しません。

### 日本語アクセント辞書

`ChibiTinyEngine(dictionary=".chibi-tiny/words.tsv")` またはサーバーの `--dictionary .chibi-tiny/words.tsv` で保存先を指定します。初回の更新時にフォルダとファイルを作成します。省略した場合はメモリ上でのみ管理します。複数のプロセスから同じファイルを同時に更新しないでください。

* **起動時に読み込むファイル**：エンジンが保存した TSV を使います。新規保存時の先頭行は `chibi-yomi-words 3` で、2 行目以降に表記と読みがタブ区切りで並びます。
* **一括インポート**：Web UI と `import_tsv()` では、ヘッダーのない UTF-8 の 2 列 TSV も使えます。手持ちの単語リストは一度インポートすると、次回の起動時に読み込める形式で保存されます。

次の例では変更内容を取得してから一括登録し、同じ表記の読みを上書きします。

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

変更は次回の投入から反映されます（処理中・待機中の発話には投入時の辞書を使います）。

## 🌏 他の言語への対応

韓国語を追加する場合を例に、主な変更箇所を紹介します。日本語モデルと話者名・サンプリング周波数が同じ韓国語モデル（`ko.pt`）を音声フォルダに用意し、中国語版を参考に以下を実装します。

| ファイル | 変更内容 |
|---|---|
| `voice.py` | `ko.pt` を検出して対応言語に `ko` を追加 |
| `worker.py` | 韓国語モデルの読み込みと音声合成 |
| `_vendor/tiny_voca_ko/` | 学習時と同じ音素変換処理を含む韓国語用ランタイムを追加 |
| `default_voice.py` | 既定の話者でも韓国語を使う場合のみ、自動取得の対象に追加 |
| `cli.py`、`app.py`、Web UI | 言語選択に韓国語を追加 |

## ⚖️ ライセンス・同梱ライブラリー/データ

ChibiTinyEngine は [Apache License, Version 2.0](LICENSE)（`Apache-2.0`）で公開しています。同梱のサードパーティ製コード、辞書、モデルにはそれぞれのライセンスが適用されます。別途ダウンロードする音声モデルの利用条件は各配布元でご確認ください。

* 中国語版の [tiny-voca-zh](https://github.com/xiaoliukuailiu/tiny-voca-zh) は英語版と同じモジュール名を使うため、推論コードを [別の名前で同梱](src/chibi_tiny_engine/_vendor/tiny_voca_zh/) しています。中国語文に混じる英字の読み処理もここから呼び出します。英語版との競合を避けるため、同じ環境に `tiny-voca-zh` を別途インストールしないでください。
* 日本語の[読みモデルと標準辞書](src/chibi_tiny_engine/yomi/)、英語の[発音辞書と発音推定データ](src/chibi_tiny_engine/phonemizer/)も同梱しています。各プロジェクトの版とライセンスは [notices](src/chibi_tiny_engine/notices/)、英語辞書の出典とライセンスは [phonemizer](src/chibi_tiny_engine/phonemizer/) にあります。
* 中国語の英字固有名詞辞書には、[CedPane](https://github.com/ssb22/CedPane/tree/280e7126c69b83125e3963bca285e7721f26e480) の `cedpane.tsv` から英語表記が 4 文字以上で表記・読み候補が一意のものを中心に抽出した 34,001 件（独自辞書と統合後は 34,089 件）を使用しています。CedPane 由来データの公開条件は [PDDL](https://opendatacommons.org/licenses/pddl/1-0/) で、配布元の Unlicense と加工内容を [src/chibi_tiny_engine/notices/CedPane/](src/chibi_tiny_engine/notices/CedPane/) に同梱しています。

## ❤️ 謝辞

このプロジェクトは、超軽量で素晴らしい日本語音声合成モデル [chibi-tts](https://github.com/simulacra-inc/chibi-tts) および [chibi-yomi](https://github.com/simulacra-inc/chibi-yomi) を開発・公開してくださった逆瀬川さん（Simulacra Inc.）をはじめ、英語版の [Tiny Voca](https://github.com/n4ze3m/tiny-voca)・[dizione](https://github.com/n4ze3m/dizione)、中国語版の [tiny-voca-zh](https://github.com/xiaoliukuailiu/tiny-voca-zh)、[pypinyin](https://github.com/mozillazg/python-pinyin)、[CedPane](https://github.com/ssb22/CedPane) の開発者・コントリビューターの皆さまのおかげで成り立っています。本当にありがとう！🙌
