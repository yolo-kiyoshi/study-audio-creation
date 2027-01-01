# Study Audio

日英対訳CSVから、和訳 → 0.8秒 → 米国英語 → 1.5秒の順で聴けるMP3を作ります。既定では日英ともローカルCPUで合成します。build で明示的に選んだ場合のみ、英語に Amazon Polly または OpenAI API を使います。すべてプロジェクトルートで実行します。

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

## 英語だけ Amazon Polly Neural で生成する（任意・従量課金）

通常の prepare 後、AWS CLI v2 と `polly:SynthesizeSpeech` 権限のある認証プロファイルを使います。追加の Python パッケージは不要です。CLI 未導入なら `brew install awscli` を実行してください。

```bash
export AWS_PROFILE=personal  # 自分のプロファイル名に変更
export AWS_REGION=ap-northeast-1
aws sts get-caller-identity

# 同じ3問を米国英語の2話者で比較
for voice in Joanna Matthew; do
  poetry run python -m study_audio build sample.csv --limit 3 \
    --en-engine polly --en-voice "$voice" --out "preview/polly-$voice"
done
afplay preview/polly-Joanna/all.mp3
afplay preview/polly-Matthew/all.mp3

# 手元の教材を全問生成
poetry run python -m study_audio build data/TOEFL_100_CORE_PHRASES.csv \
  --en-engine polly --en-voice Joanna --mode recall --repeat-en 2 \
  --out output/toefl-polly
```

- `--en-engine polly` の既定は Joanna。日本語は Kokoro のままです。リージョンは AWS_REGION、AWS_DEFAULT_REGION、東京の順で決定します。
- 外部送信できる教材でのみ使用してください。未生成の英文を一時ファイル経由で AWS CLI に渡します。CLI の履歴記録やデバッグログは無効にしてください。3,000文字を超える英文は句読点や空白で分割します。
- [Polly Neural](https://docs.aws.amazon.com/polly/latest/dg/NTTS-main.html) の [16 kHz PCM](https://docs.aws.amazon.com/polly/latest/dg/API_SynthesizeSpeech.html) を FFmpeg で24 kHzに変換します。速度変更はローカル処理です。キャッシュは変換後なので、速度・話者・英文を変えると再課金の対象です。反復・間隔の変更では再合成しません。
- 接続失敗時はネットワークと上記の STS コマンドで認証を確認します。ログイン期限切れなら利用中の認証方式で再ログインしてください。権限エラーなら対象プロファイルに `polly:SynthesizeSpeech` が許可されているか確認してください。失敗時の自動再試行はありません。再実行時は完成済みの WAV を再利用します。

### TOEFL 100問の分割出力

```bash
./scripts/build-toefl-polly.sh 10  # 10問ずつ10本
./scripts/build-toefl-polly.sh 5   # 5問ずつ20本
./scripts/build-toefl-polly.sh     # 全問を1本
```

日本語はKokoro、英語はPolly NeuralのJoannaです。AWS_PROFILE未設定時はpersonalを使います。
出力先は `output/TOEFL_100_CORE_PHRASES/` 配下です。10問なら `by-10/0001-0010.mp3`、5問なら `by-5/0001-0005.mp3` から始まり、全問なら `all.mp3` です。
CSVの1行を1問として入力順に数え、最後の端数も出力します。分割数だけ変えても既存のWAVを再利用します。他の教材にも build の `--split 5` または `--split 10` を使えます。

## 英語だけ OpenAI で生成する（任意・従量課金）

[OpenAI の提供終了予定](https://developers.openai.com/api/docs/deprecations)によると、`gpt-4o-mini-tts` は2027年1月6日に終了予定です。以降も既存のキャッシュから再出力できます。新規合成できない場合は `--en-engine openai` と OpenAI 用の話者指定を外すと、ローカルの Kokoro を使えます。自動で別モデルには切り替えません。

通常の prepare を済ませた後、Mac の zsh で次を実行します。キーは入力中に表示されず、コマンド履歴にも含まれません。API 側の課金設定が必要です。キーをCSVやソースコードに書かないでください。

```zsh
read -rs 'OPENAI_API_KEY?OpenAI API key: '; echo
export OPENAI_API_KEY
poetry run python -m study_audio build data/TOEFL_100_CORE_PHRASES.csv \
  --en-engine openai --limit 3 --out output/toefl-preview
afplay output/toefl-preview/all.mp3

# 全問を英作文練習用に出力
poetry run python -m study_audio build data/TOEFL_100_CORE_PHRASES.csv \
  --en-engine openai --mode recall --repeat-en 2 --out output/toefl-recall
unset OPENAI_API_KEY
```

- 未生成の en 欄だけを固定の読み上げ指示・話者・速度とともに [Speech API](https://developers.openai.com/api/reference/resources/audio/subresources/speech/methods/create) に送ります。日本語はローカルの Kokoro のままです。外部送信できる教材に限って使用してください。
- 既定話者は marin。別の声は `--en-voice cedar` などで指定します。話者・速度・英文・モデル・読み上げ指示の変更は新たな合成の対象です。反復や無音の変更では再課金されません。試聴と全問生成も同じキャッシュを使います。
- API の24 kHz PCMを .cache/wav/ に保存します。全件キャッシュ済みならキーも通信も不要です。キャッシュ削除で再課金が発生し得ます。
- 401 はキー、403 は権限、429 は API 残高や利用制限を確認します。通信失敗時は自動再試行しません。長文は分割送信するため、途中失敗後の再実行で同じ行の一部が再課金される場合があります。

## Kokoro で試聴と生成（準備後はネット接続不要）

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
- 辞書・話者不足なら話者名を一覧で確認し prepare を再実行します。オフラインの初期化確認は `poetry run python -m study_audio check`。既定の build は HF_HUB_OFFLINE を設定し、Python の接続・名前解決を抑止します。OS全体の通信遮断にはWi-Fi等も切ってください。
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
