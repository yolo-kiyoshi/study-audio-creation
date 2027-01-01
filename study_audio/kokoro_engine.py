import os
import re
import subprocess
import sys
from pathlib import Path

from .openai_engine import connecting

ROOT = Path(".models")
REPO = "hexgrad/Kokoro-82M"
WEIGHTS = "kokoro-v1_0.pth"


def offline(event, args):
    if not connecting.get() and event in ("socket.connect", "socket.getaddrinfo"):
        raise OSError("オフライン実行中")


def initialize(args):
    prepare = args.command == "prepare"
    if not prepare:
        os.environ.update(HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1")
        sys.addaudithook(offline)
    voices = {"ja": args.ja_voice, "en": args.en_voice}
    if getattr(args, "en_engine", "kokoro") != "kokoro":
        del voices["en"]
    files = ["config.json", WEIGHTS, *(f"voices/{v}.pt" for v in voices.values())]
    if "libmp3lame" not in subprocess.check_output(
            ["ffmpeg", "-hide_banner", "-encoders"], text=True):
        raise ValueError("FFmpeg に libmp3lame がありません")
    subprocess.run(["espeak-ng", "-q", "-v", "en-us", "test"], check=True)
    import unidic
    import spacy
    if prepare:
        from huggingface_hub import hf_hub_download
        for name in files:
            hf_hub_download(REPO, name, local_dir=ROOT)
        if not (Path(unidic.DICDIR) / "sys.dic").is_file():
            subprocess.run([sys.executable, "-m", "unidic", "download"], check=True)
        if not spacy.util.is_package("en_core_web_sm"):
            subprocess.run([sys.executable, "-m", "pip", "install", "--no-deps",
                "https://github.com/explosion/spacy-models/releases/download/"
                "en_core_web_sm-3.8.0/en_core_web_sm-3.8.0-py3-none-any.whl"], check=True)
        # Reload package metadata after installing dictionaries.
        subprocess.run([sys.executable, "-m", "study_audio", "check",
                        "--ja-voice", voices["ja"], "--en-voice", voices["en"]], check=True)
        return
    for path in [*(ROOT / f for f in files), Path(unidic.DICDIR) / "sys.dic"]:
        if not path.is_file() or not path.stat().st_size:
            raise ValueError(f"不足: {path}")
    if not spacy.util.is_package("en_core_web_sm"):
        raise ValueError("en_core_web_sm がありません")
    from kokoro import KModel, KPipeline
    from loguru import logger
    logger.remove()
    model = KModel(repo_id=REPO, config=str(ROOT / "config.json"),
                   model=str(ROOT / WEIGHTS)).to("cpu").eval()
    pipes = {k: KPipeline(lang_code=code, repo_id=REPO, model=model, device="cpu")
             for k, code in (("ja", "j"), ("en", "a")) if k in voices}
    from misaki.espeak import EspeakFallback
    if "en" in pipes and not isinstance(pipes["en"].g2p.fallback, EspeakFallback):
        raise ValueError("eSpeak NG の初期化失敗")

    def synth(lang, text, voice, speed):
        import numpy as np
        pipe = pipes[lang]
        for sentence in text.splitlines():
            if not sentence.strip():
                continue
            for ps in phonemes(pipe.g2p, sentence.strip()):
                count = 0
                for result in pipe.generate_from_tokens(
                        ps, voice=str(ROOT / "voices" / (voice + ".pt")), speed=speed):
                    if result.phonemes != ps or result.audio is None:
                        raise ValueError("音声欠落")
                    audio = result.audio.detach().cpu().numpy()
                    peak = np.max(np.abs(audio))
                    if not np.isfinite(peak) or peak <= 0:
                        raise ValueError("無音または破損")
                    yield (audio * (29000 / peak)).astype("<i2").tobytes()
                    count += 1
                if not count:
                    raise ValueError("音声欠落")
    return synth


def phonemes(g2p, text):
    if len(text) <= 400:
        ps, tokens = g2p(text)
        if not ps.strip() or "❓" in ps:
            raise ValueError("発音不能")
        if len(ps) <= 510:
            yield ps
            return
    for pattern in (r"[。！？.!?、,;]", r"\s"):
        cuts = [m.end() for m in re.finditer(pattern, text) if m.end() < len(text)]
        if cuts:
            cut = min(cuts, key=lambda i: abs(i - len(text)/2))
            for part in (text[:cut], text[cut:]):
                yield from phonemes(g2p, part.strip())
            return
    raise ValueError("長文を分割できません")
