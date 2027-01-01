"""English-only Speech API adapter. No retries or redirects for paid requests."""
import json
import os
import re
from contextvars import ContextVar
from http.client import HTTPSConnection, HTTPException

MODEL = "gpt-4o-mini-tts"
VOICES = "alloy ash ballad coral echo fable onyx nova sage shimmer verse marin cedar".split()
INSTRUCTIONS = (
    "Read the English text verbatim, without introductions or commentary. "
    "Use a natural General American accent, as a professional TOEFL textbook narrator. "
    "Speak clearly, slightly slower than conversational pace, with natural connected "
    "speech, stress and intonation. Avoid exaggerated emotion."
)
connecting = ContextVar("openai_connecting", default=False)


class SpeechError(RuntimeError):
    """Safe to display without the API key, input text or response body."""


def chunks(text):
    while len(text) > 1500:
        cuts = list(re.finditer(r"(?<=[.!?,;])\s+|\s+", text[:1500]))
        if not cuts:
            raise SpeechError("英文が長すぎます。空白や句読点で区切ってください")
        sentences = [m for m in cuts if text[m.start()-1] in ".!?"]
        cut = (sentences or cuts)[-1]
        yield text[:cut.start()]
        text = text[cut.end():].lstrip()
    if text:
        yield text


def request(text, voice, speed, key):
    body = json.dumps(dict(model=MODEL, input=text, instructions=INSTRUCTIONS,
                           voice=voice, speed=speed, response_format="pcm"))
    conn = HTTPSConnection("api.openai.com", timeout=90)
    try:
        token = connecting.set(True)
        try:
            conn.connect()
        finally:
            connecting.reset(token)
        conn.request("POST", "/v1/audio/speech", body, {
            "Authorization": "Bearer " + key, "Content-Type": "application/json"})
        with conn.getresponse() as response:
            if response.status != 200:
                reason = {401: "APIキーを確認してください", 403: "API利用権限を確認してください",
                          404: "モデルの提供状況を確認してください",
                          429: "API残高・利用上限・リクエスト頻度を確認してください"}
                raise SpeechError(f"OpenAI HTTP {response.status} " +
                                  reason.get(response.status, "音声生成に失敗しました"))
            if response.getheader("Content-Type", "").split(";")[0] not in (
                    "audio/pcm", "application/octet-stream", "audio/raw"):
                raise SpeechError("OpenAI の応答形式がPCMではありません")
            data = response.read()
    except (OSError, HTTPException, ValueError) as exc:
        raise SpeechError(f"OpenAI 通信失敗 ({type(exc).__name__})") from None
    finally:
        conn.close()
    if not data or len(data) % 2 or not any(data):
        raise SpeechError("OpenAI の音声が空または破損しています")
    return data


def synthesize(text, voice, speed):
    key = os.environ.get("OPENAI_API_KEY", "").strip()
    if not key:
        raise SpeechError("OPENAI_API_KEY を環境変数に設定してください")
    for part in chunks(text):
        yield request(part, voice, speed, key)
