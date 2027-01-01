from . import openai_engine, polly_engine

import csv
import hashlib
import json
import os
import subprocess
import tempfile
import wave
from pathlib import Path

RATE = 24000


def read_rows(path, chapter=False):
    rows = []
    with open(path, encoding="utf-8-sig", newline="") as f:
        reader = csv.reader(f, strict=True)
        fields = None
        try:
            for values in reader:
                line = reader.line_num
                if not values:
                    continue
                if fields is None:
                    fields = values
                    required = {"ja", "en"} | ({"chapter"} if chapter else set())
                    if not required <= set(fields) or len(set(fields)) != len(fields):
                        raise ValueError(f"{line}行: ヘッダー不足または重複 {sorted(required)}")
                    continue
                if len(values) != len(fields):
                    raise ValueError(f"{line}行: 列数不一致")
                row = dict(zip(fields, map(str.strip, values)))
                for key in sorted(required):
                    if not row[key]:
                        raise ValueError(f"{line}行: {key} が空です")
                row["ja"] = row.get("ja_reading") or row["ja"]
                row["line"] = line
                rows.append(row)
        except csv.Error:
            raise ValueError(f"{reader.line_num}行: CSV形式エラー") from None
        if not rows:
            raise ValueError(f"{reader.line_num or 1}行: 教材が空です")
    return rows


def silence(seconds):
    frames = round(seconds * RATE)
    while frames:
        size = min(frames, RATE)
        yield bytes(size * 2)
        frames -= size


def encode(path, blocks):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=path.parent) as folder:
        temp = Path(folder) / "audio.mp3"
        cmd = ["ffmpeg", "-v", "error", "-f", "s16le", "-ar", str(RATE),
               "-ac", "1", "-i", "pipe:0", "-c:a", "libmp3lame", "-b:a", "128k", str(temp)]
        with subprocess.Popen(cmd, stdin=subprocess.PIPE) as proc:
            for block in blocks:
                proc.stdin.write(block)
            proc.stdin.close()
            if proc.wait() or not temp.stat().st_size:
                raise RuntimeError("MP3変換失敗")
        os.replace(temp, path)


def cached(cache, synth, row, lang, voice, speed, engine="kokoro"):
    text = row[lang]
    key = [text, lang, voice, speed, "Kokoro-82M-v1.0", "kokoro/misaki-0.9.4",
           "spacy-3.8.7-sm-3.8.0", "pcm-v1"]
    if engine == "polly":
        key = [text, lang, voice, speed, engine, polly_engine.CACHE_VERSION]
    if engine == "openai":
        key = [text, lang, voice, speed, engine, openai_engine.MODEL,
               openai_engine.INSTRUCTIONS, "pcm-v1"]
    path = cache / (hashlib.sha256(json.dumps(key).encode()).hexdigest() + ".wav")
    try:
        if not path.exists():
            with tempfile.TemporaryDirectory(dir=cache) as folder:
                tmp = Path(folder) / "voice.wav"
                with wave.open(str(tmp), "wb") as w:
                    w.setparams((1, 2, RATE, 0, "NONE", ""))
                    for chunk in synth(lang, text, voice, speed):
                        if not chunk or len(chunk) % 2:
                            raise ValueError
                        w.writeframesraw(chunk)
                    if not w.getnframes():
                        raise ValueError
                os.replace(tmp, path)
        with wave.open(str(path)) as w:
            n = w.getnframes()
            if not n or w.getparams()[:3] != (1, 2, RATE) or path.stat().st_size != 44 + n*2:
                raise ValueError
            return path, n / RATE
    except (openai_engine.SpeechError, polly_engine.SpeechError) as exc:
        raise type(exc)(f"{row['line']}行 {lang}: {exc}") from None
    except Exception:
        raise ValueError(f"{row['line']}行 {lang}: 合成失敗・長文・音声欠落またはキャッシュ異常") from None


def play(path):
    with wave.open(str(path)) as w:
        while data := w.readframes(RATE):
            yield data


def blocks(rows, args, synth, cache):
    cache.mkdir(parents=True, exist_ok=True)
    for row in rows:
        ja, _ = cached(cache, synth, row, "ja", args.ja_voice, args.ja_speed)
        en, duration = cached(cache, synth, row, "en", args.en_voice, args.en_speed, args.en_engine)
        gap = args.gap
        if gap is None:
            gap = .8 if args.mode == "listen" else min(12, max(3, 1.2 * duration))
        yield from play(ja)
        yield from silence(gap)
        for i in range(args.repeat_en):
            if i:
                yield from silence(1)
            yield from play(en)
        yield from silence(args.after)


def groups(rows, split):
    if split == "all":
        yield "all.mp3", rows
        return
    if split in ("5", "10"):
        size = int(split)
        for start in range(0, len(rows), size):
            end = min(start + size, len(rows))
            yield f"{start+1:04}-{end:04}.mp3", rows[start:end]
        return
    grouped = {}
    for index, row in enumerate(rows):
        key = row["chapter"] if split == "chapter" else index
        grouped.setdefault(key, []).append(row)
    for i, group in enumerate(grouped.values(), 1):
        yield f"{i:04}.mp3", group
