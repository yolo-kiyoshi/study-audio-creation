import argparse
import math
import re
from pathlib import Path

from . import openai_engine, polly_engine

from .core import blocks, encode, groups, read_rows
from .kokoro_engine import initialize

ENGLISH = {"openai": openai_engine, "polly": polly_engine}


def parse(argv=None):
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="command", required=True)
    for cmd in ("prepare", "check", "build"):
        p = sub.add_parser(cmd)
        p.add_argument("--ja-voice", default="jf_alpha")
        p.add_argument("--en-voice")
    p.add_argument("--en-engine", choices=["kokoro", *ENGLISH], default="kokoro",
                   help="polly / openai は未生成の英文のみ有料APIに送信します")
    p.add_argument("csv", type=Path)
    p.add_argument("--out", type=Path, default=Path("output"))
    p.add_argument("--limit", type=int)
    p.add_argument("--mode", choices=["listen", "recall"], default="listen")
    p.add_argument("--split", choices=["all", "chapter", "row", "5", "10"], default="all",
                   help="5 または 10 を指定すると、CSVの指定問数ごとに分割します")
    p.add_argument("--gap", type=float)
    p.add_argument("--after", type=float, default=1.5)
    p.add_argument("--repeat-en", type=int, default=1)
    p.add_argument("--ja-speed", type=float, default=1.)
    p.add_argument("--en-speed", type=float, default=1.)
    a = parser.parse_args(argv)
    if a.en_voice is None:
        a.en_voice = {"openai": "marin", "polly": "Joanna", "kokoro": "af_heart"}[a.en_engine]
    for lang, code in (("ja", "j"), ("en", "a")):
        if lang == "en" and a.en_engine in ENGLISH:
            if a.en_voice not in ENGLISH[a.en_engine].VOICES:
                parser.error("--en-voice は " + ", ".join(ENGLISH[a.en_engine].VOICES))
            continue
        if not re.fullmatch(code + "[fm]_[a-z0-9_]+", getattr(a, lang+"_voice")):
            parser.error(f"--{lang}-voice の言語または形式が不正です")
    if a.command == "build":
        for key in ("gap", "after", "limit", "repeat_en", "ja_speed", "en_speed"):
            value = getattr(a, key)
            if value is None:
                continue
            if key.endswith("speed") and not .5 <= value <= 2:
                parser.error(f"{key} は 0.5～2.0 です")
            if key in ("limit", "repeat_en") and value < 1:
                parser.error(f"{key} は正の整数です")
            if key in ("gap", "after") and not 0 <= value < math.inf:
                parser.error(f"{key} は0以上の有限値です")
    return a


def main():
    a = parse()
    if a.command == "build":
        rows = read_rows(a.csv, a.split == "chapter")[:a.limit]
    if a.en_engine in ENGLISH:
        local = None

        def synth(lang, text, voice, speed):
            nonlocal local
            if lang == "en":
                return ENGLISH[a.en_engine].synthesize(text, voice, speed)
            if local is None:
                local = initialize(a)
            return local(lang, text, voice, speed)
    else:
        synth = initialize(a)
    if a.command == "check":
        for lang, sentence, voice in (("ja", "こんにちは。", a.ja_voice),
                                      ("en", "Hello there.", a.en_voice)):
            if not sum(map(len, synth(lang, sentence, voice, 1.))):
                raise ValueError(f"{lang} の音声なし")
        print("日英の合成確認完了")
    if a.command == "build":
        for name, group in groups(rows, a.split):
            path = a.out / name
            encode(path, blocks(group, a, synth, Path(".cache/wav")))
            print(path)


if __name__ == "__main__":
    try:
        main()
    except (openai_engine.SpeechError, polly_engine.SpeechError) as exc:
        raise SystemExit(str(exc))
    except UnicodeDecodeError:
        raise SystemExit("CSV は UTF-8 で保存してください")
    except Exception as exc:
        raise SystemExit(f"{exc}\n入力・環境を確認し、不足時は poetry install と "
                         "poetry run python -m study_audio prepare を同じ話者指定で実行してください")
