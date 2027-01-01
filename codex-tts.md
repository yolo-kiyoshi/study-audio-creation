# 日英対訳CSVから英語学習用のMP3を作る

この作業ディレクトリで、手元の参考書の例文を個人学習用に読み上げるPythonのCLIを実装してください。CSVの1行が1問です。既存ファイルを確認し、設計の説明に続けて、実装、テスト、サンプルでの動作確認まで進めてください。やり取りとREADMEは日本語でお願いします。

## 最初に動かすもの

和訳を日本語で1回読み、0.8秒待ち、英文を米国英語で1回読み、1.5秒待って次の行に進みます。CSVの順序を保ち、全問を1本のMP3にします。まずサンプルの先頭3問でこの流れを確認してから、下記の設定と分割出力を実装してください。

- 主な環境はMacBook Air M1、Python 3.11、Poetry。CPUのみで動かし、CUDAやDockerは必須にしません。
- OSSとローカルで利用できる公開モデルを使い、外部の音声合成・翻訳サービス、APIキー、従量課金は使いません。参考書の文章や音声を外部に送信しません。
- 動作確認には同梱のサンプルか自作例文のみを使ってください。実教材のファイルを探索・閲覧せず、本文をログに残さず、実教材、生成音声、モデル、キャッシュをGit管理から除外します。

## 入力

Pythonの標準csvモジュールでUTF-8のCSVを読みます。BOMの有無、引用符内のカンマや改行に対応してください。次の2列だけで実行できるようにします。

```csv
ja,en
今日は家でのんびりするつもりです。,I'm going to take it easy at home today.
明日の朝、雨が降ったら家にいます。,"If it rains tomorrow morning, I'll stay home."
```

- 必須の `ja` と `en` は確定済みの和訳と英文です。自動翻訳、要約、添削は行いません。
- 任意の `chapter` は章別出力用です。`ja_reading` が空でなければ、その行の日本語だけ、こちらの全文を読みます。「4月1日」を「しがつついたち」と読ませる用途です。元のCSVは書き換えません。
- 空行は無視します。ヘッダー不足、欠損、列ずれ、空の教材は合成前に検出し、該当する行番号と理由を表示して非ゼロで終了します。

## 音声合成とオフライン実行

- 公式のPythonパッケージ `kokoro`、`misaki[en,ja]`、PyTorch、モデル `hexgrad/Kokoro-82M` を利用します。依存関係の互換性を確認し、使用したバージョンを固定してください。
- 日本語は `lang_code="j"` と `jf_alpha`、米国英語は `lang_code="a"` と `af_heart` を初期値とします。1つのKModelを言語別のKPipelineで共有し、行ごとに読み直しません。複数の音声断片が返る場合はすべて順に使います。上限を超える長文は句読点で分割し、切り捨てや音声の欠落を検知したら行番号と対象言語を表示します。
- ネット接続は依存関係の導入と `prepare` のときだけ許可します。`prepare` はモデル本体、設定、指定話者、必要な日本語辞書（UniDic等）、英語用のspaCyモデル（en_core_web_sm等）を用意し、英語の未知語に使うeSpeak NGと、FFmpegのlibmp3lameの利用可否も確認します。テスト用の短い日英の例文で初期化まで確認してください。
- `build` ではライブラリの読み込み前に `HF_HUB_OFFLINE=1` を設定し、モデル・辞書・話者の存在を確かめ、ローカルから読み込みます。必要なものがなければ自動ダウンロードせず、何が足りないかと復旧コマンドを表示します。
- 日本語と英語を別々にWAVでキャッシュし、実際の読み上げ文、言語、話者、速度、モデルと前処理のバージョンをキーに含めます。無音時間や繰り返し回数の変更時は再合成しません。片言語だけ修正したら、その音声だけ更新します。
- 音量差と音割れに注意し、24 kHz・モノラルのPCMで無音を挿入、連結します。全件をメモリにためず、出力ファイルごとに最後に一度だけFFmpegのlibmp3lameで128 kbpsのMP3に変換します。失敗時に不完全なMP3を完成品として残さないでください。

## 利用例とオプション

以下のコマンドで利用できるようにしてください。`sample.csv` があればそのまま使い、なければ上の2例を含む架空の5問を2章に分けて用意してください。

```bash
poetry install
poetry run python -m study_audio prepare
poetry run python -m study_audio build sample.csv --limit 3 --out preview
poetry run python -m study_audio build sample.csv --out listen
poetry run python -m study_audio build sample.csv --mode recall --repeat-en 2 --split chapter --out practice
poetry run python -m study_audio build sample.csv --gap 4 --en-speed 0.9 --split row --out cards
```

- `--mode listen` が既定です。`--mode recall` では和訳のあと、自分で英語を言うために、英語1回分の実測秒数の1.2倍（最短3秒、最長12秒）待ちます。英語を先に合成して長さを測っても、再生順は常に日本語が先です。
- `--gap` を指定したらモードより優先して日英間を固定秒数にします。`--after` は各問末の無音で既定1.5秒。`--repeat-en` は英語の総再生回数で既定1回、2回以上なら繰り返しの間に1秒入れます。
- `--ja-speed` と `--en-speed` はそれぞれ既定1.0倍。`--ja-voice`、`--en-voice` はprepareとbuildの両方で指定可能にします。無効な指定は理由を表示します。
- `--limit N` は先頭N問の試聴用です。`--out` は出力先ディレクトリです。`--split all`（既定）は `all.mp3`、`chapter` は章ごと、`row` は1問ごとに `0001.mp3` のような連番にします。章は初出順、章内はCSV順とし、章別の場合だけ章名を必須にします。章名をそのままパスに使わず、連番を付けて衝突を避けます。

## 完了条件

1. pytestでCSVの引用符・BOM・欠損・読みの指定、音声の順序、無音の長さ、反復、章分け、キャッシュの再利用を検証してください。通常のテストは音声合成を差し替え、モデルも通信も不要にします。
2. サンプル5問を使って実モデルで生成し、全体1本、章別2本、個別5本を確認してください。ffprobeで形式、チャンネル数、サンプルレート、再生時間を確認します。初回準備後、外部通信を遮断し、合成済み音声のキャッシュが空でも新しい文を生成できるか確認してください。
3. 日本語READMEにMacでの導入、試聴、本番用CSVの場所、各コマンド、読み間違いの直し方、使用したOSSとモデルの出典・ライセンスを記載してください。最後に変更ファイル、テスト結果、試聴用MP3の場所を報告し、環境上できなかった検証は未検証と明記してください。

実装時は [Kokoro公式](https://github.com/hexgrad/kokoro)、[話者一覧](https://huggingface.co/hexgrad/Kokoro-82M/blob/main/VOICES.md)、[Misakiの依存関係](https://github.com/hexgrad/misaki/blob/main/pyproject.toml)、[FFmpegのMP3エンコーダー](https://ffmpeg.org/ffmpeg-codecs.html#libmp3lame) を参照してください。
