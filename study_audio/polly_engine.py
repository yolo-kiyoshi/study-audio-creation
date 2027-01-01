"""Amazon Polly Neural via AWS CLI v2. Only English text leaves the machine."""
import os
import re
from pathlib import Path
import subprocess
import tempfile

VOICES = "Joanna Matthew Danielle Gregory Ivy Kendra Kimberly Salli Joey Justin Kevin Ruth Stephen".split()
CACHE_VERSION = "neural-en-US-pcm16k-atempo24k-v1"


class SpeechError(RuntimeError):
    """Safe error message without the submitted text or AWS diagnostics."""


def chunks(text):
    # SynthesizeSpeech accepts at most 3000 billed characters.
    text = text.strip()
    while len(text) > 3000:
        cut = max(text.rfind(mark, 0, 3000) for mark in (". ", "? ", "! ", "\n"))
        if cut < 0:
            cut = text.rfind(" ", 0, 3000)
        if cut < 0:
            raise SpeechError("英文が長すぎます。空白や句読点で区切ってください")
        yield text[:cut+1].strip()
        text = text[cut+1:].lstrip()
    if text:
        yield text


def diagnose(result, region):
    # CLI diagnostics may echo the request, local paths or credentials.
    stderr = result.stderr.decode("utf-8", errors="replace")
    match = re.search(r"An error occurred \(([A-Za-z][A-Za-z0-9_.-]{0,70})\)", stderr)
    code = match.group(1) if match else f"CLI exit {result.returncode}"
    profile = os.getenv("AWS_DEFAULT_PROFILE") or os.getenv("AWS_PROFILE") or "default"
    prefix = f"Amazon Polly [{code}, profile={profile}, region={region}]: "
    rules = [
        ("AccessDenied|UnauthorizedOperation", "polly:SynthesizeSpeech の権限を確認してください"),
        ("Could not connect|connect timeout|connection reset|proxy URL",
         "AWS 認証先に接続できません" if "signin.aws.amazon.com" in stderr
         else "AWS に接続できません。ネットワーク・プロキシを確認してください"),
        ("SSL validation|CERTIFICATE_VERIFY_FAILED", "AWS 接続時の証明書検証に失敗しました"),
        ("config profile .* could not be found", "プロファイルがありません。aws configure list-profiles で確認してください"),
        ("aws sso login|SSO session", "SSO 認証を aws sso login で更新してください"),
        ("aws login|login session|LoginRefresh|RefreshToken|signin token",
         "ログインセッションを aws login で更新してください"),
        ("Unable to locate credentials|NoCredentials|Partial credentials",
         "認証情報がありません。AWS_PROFILE を設定してください"),
        ("ExpiredToken|InvalidClientTokenId|UnrecognizedClient|InvalidAccessKeyId|security token|SignatureDoesNotMatch",
         "認証情報が無効または期限切れです。aws sts get-caller-identity で確認してください"),
        ("Throttl|TooManyRequests", "リクエスト上限です。時間を置いて再実行してください"),
        ("InvalidParameter|EngineNotSupported|LanguageNotSupported|TextLengthExceeded",
         "リージョン・話者・入力長を確認してください"),
        ("ParamValidation|Unknown options|required:|Error parsing parameter",
         "AWS CLI の引数エラーです。aws --version で v2 か確認してください"),
    ]
    for pattern, hint in rules:
        if re.search(pattern, stderr, re.IGNORECASE):
            return prefix + hint
    return prefix + "AWS CLI が失敗しました。同じ環境で aws sts get-caller-identity を確認してください"


def request(text, voice):
    region = os.getenv("AWS_REGION") or os.getenv("AWS_DEFAULT_REGION") or "ap-northeast-1"
    with tempfile.TemporaryDirectory() as tmp:
        source = Path(tmp) / "input.txt"
        target = Path(tmp) / "speech.pcm"
        # Keep the text out of command-line arguments and shell history.
        source.write_text(text, encoding="utf-8")
        cmd = ["aws", "polly", "synthesize-speech", "--region", region,
               "--engine", "neural", "--language-code", "en-US", "--voice-id", voice,
               "--output-format", "pcm", "--sample-rate", "16000", "--text-type", "text",
               "--no-cli-pager", "--text", "file://" + str(source), str(target)]
        try:
            result = subprocess.run(cmd, capture_output=True, timeout=100,
                                    env=dict(os.environ, AWS_MAX_ATTEMPTS="1",
                                             AWS_CLI_AUTO_PROMPT="off"))
        except FileNotFoundError:
            raise SpeechError("AWS CLI v2 が必要です。brew install awscli") from None
        except subprocess.TimeoutExpired:
            raise SpeechError("Amazon Polly の応答がタイムアウトしました") from None
        if result.returncode:
            raise SpeechError(diagnose(result, region))
        if not target.exists():
            raise SpeechError("Amazon Polly の音声ファイルがありません")
        return target.read_bytes()


def synthesize(text, voice, speed):
    for part in chunks(text):
        raw = request(part, voice)
        if not raw or len(raw) % 2 or not any(raw):
            raise SpeechError("Amazon Polly の音声が空または破損しています")
        cmd = ["ffmpeg", "-v", "error", "-f", "s16le", "-ar", "16000",
               "-ac", "1", "-i", "pipe:0"]
        if speed != 1:
            cmd += ["-af", f"atempo={speed}"]
        cmd += ["-ar", "24000", "-f", "s16le", "pipe:1"]
        pcm = subprocess.run(cmd, input=raw, capture_output=True)
        if pcm.returncode or not any(pcm.stdout):
            raise SpeechError("Polly 音声の24 kHz変換に失敗しました")
        yield pcm.stdout
