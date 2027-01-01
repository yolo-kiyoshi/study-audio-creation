# Study Audio

日英対訳CSVから、和訳 → 0.8秒 → 米国英語 → 1.5秒の順で聴けるMP3を作ります。CPUで合成し、外部の音声合成・翻訳APIは使いません。すべてプロジェクトルートで実行します。

## 初回導入（Apple Silicon Mac、要ネット接続）

HomebrewとPoetryを用意します。ビルドツールがなければ `xcode-select --install` を先に実行します。

```bash
brew install python@3.11 ffmpeg espeak-ng cmake
# Poetry が未導入の場合のみ
brew install poetry
poetry env use "$(brew --prefix python@3.11)/bin/python3.11"
poetry install
poetry run python -m study_audio prepare
```

Python 3.12 を使用する場合は、`poetry env use` に `python3.12` の実行ファイルを指定してから `poetry install` を実行してください。

prepare は FFmpeg の libmp3lame と eSpeak NG を確認し、Kokoro v1.0 の重み・設定・話者を .models/、UniDic と en_core_web_sm 3.8.0 を仮想環境に導入します。最後に別プロセスで日英の短文を合成します。仮想環境の再作成後は再実行してください。標準話者は jf_alpha と af_heart。変更する場合は prepare と build の両方に同じ指定（例 `--ja-voice jm_kumo --en-voice am_michael`）を付けます。

## 試聴と生成（準備後はネット接続不要）

```bash
poetry run python -m study_audio build sample.csv --limit 3 --out preview
afplay preview/all.mp3
poetry run python -m study_audio build sample.csv --out listen
poetry run python -m study_audio build sample.csv --mode recall --repeat-en 2 --split chapter --out practice
poetry run python -m study_audio build sample.csv --gap 4 --en-speed 0.9 --split row --out cards
```

- `--out` の既定は output。既定の `--split all` は all.mp3、chapter は章の初出順、row は入力順で 0001.mp3 から採番します。同名ファイルは成功時に置換します。以前の余分なファイルは残るため、教材ごとに別ディレクトリを推奨します。
- `--mode listen` は通常再生。recall は英文1回分の実測時間の1.2倍（3〜12秒）待ちます。`--gap` は両モードより優先する固定秒数。`--after` は最後の問を含む問末の秒数（既定1.5）。0も指定できます。
- `--repeat-en` は英語の総再生回数（既定1、間隔1秒）。`--ja-speed` と `--en-speed` は各0.5〜2倍（既定1）。`--limit` は全行検証後に先頭から使う問数です。
- .cache/wav/ に日英別の音声が残ります。文・言語・話者・速度・モデル・前処理版が同じなら再利用します。無音や反復を変えても再合成しません。音声には教材内容が含まれるので外部共有に注意してください。

## 自分の教材

`mkdir -p data` で作成した data/ に UTF-8（BOM可）の book.csv を保存し、sample.csv の代わりに指定します。

```csv
ja,en,chapter,ja_reading
次の会議は4月1日です。,Our next meeting is on April first.,lesson01,次の会議はしがつついたちです。
明日の朝、雨が降ったら家にいます。,"If it rains tomorrow morning, I'll stay home.",lesson02,
```

ja と en は必須。chapter は章別のときだけ必須。日本語の読み間違いは ja_reading に読み上げたい全文を入れて直します。空欄なら ja を使います。カンマや改行を含む欄は二重引用符で囲みます。複数行のレコードでは終端行を表示します。元のCSVは変更しません。

## 問題の切り分け

- Python の版が違う場合は `poetry env info` と env use の指定を確認します。名前解決に失敗した場合は導入時のネット接続とDNSを確認してください。
- `ffmpeg -hide_banner -encoders | grep libmp3lame`、`ffprobe -version`、`espeak-ng --version` が失敗する場合は Homebrew の導入と PATH を確認します。
- 辞書・話者不足なら話者名を一覧で確認し prepare を再実行します。オフラインの初期化確認は `poetry run python -m study_audio check`。build は HF_HUB_OFFLINE を設定し、Python の接続・名前解決を抑止します。OS全体の通信遮断にはWi-Fi等も切ってください。
- 合成エラーでは該当行の句読点や読みを確認してください。長い文には句読点を補います。キャッシュ破損時は .cache/wav を別名に移して再生成します。

## 検証と構成

```bash
poetry run pytest -q
# prepare 後にネットワークを切って実行
REAL_TTS=1 poetry run pytest -s tests/test_real.py
ffprobe -v error -show_streams preview/all.mp3
```

通常テストはモデル不要です。結合テストは一時フォルダの空キャッシュから新しい文とサンプルを合成し、1本・2本・5本の出力、MP3、24 kHz、モノラル、128 kbps、時間を検査します。Python 3.12 では依存関係の導入と通常テストを確認済みです。Python 3.11 と実モデル・MP3出力は未確認です。

study_audio/__main__.py がCLI、core.py がCSV・WAVキャッシュ・PCM連結・FFmpeg出力、kokoro_engine.py が準備と合成を担当します。エンジン交換時は synth(lang, text, voice, speed) から24 kHzモノラル符号付き16ビットのリトルエンディアンPCMを順に返し、core.py のキャッシュキーの版も変更してください。

## 出典・ライセンス

- [Kokoro](https://github.com/hexgrad/kokoro)、[Kokoro-82M と話者一覧](https://huggingface.co/hexgrad/Kokoro-82M/blob/main/VOICES.md)、[Misaki](https://github.com/hexgrad/misaki/blob/main/pyproject.toml) は Apache-2.0。
- [PyTorch](https://github.com/pytorch/pytorch) は BSD 系、[spaCy](https://spacy.io/models/en) と en_core_web_sm は MIT、[UniDic](https://clrd.ninjal.ac.jp/unidic/) は辞書版ごとの利用条件を参照してください。
- [eSpeak NG](https://github.com/espeak-ng/espeak-ng) は GPL-3.0 以降、[FFmpeg](https://ffmpeg.org/legal.html) は構成により LGPL/GPL、[libmp3lame](https://ffmpeg.org/ffmpeg-codecs.html#libmp3lame) は LGPL。
