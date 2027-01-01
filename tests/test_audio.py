import pytest
from study_audio.__main__ import parse
from study_audio.core import RATE, blocks, groups, read_rows, encode
from study_audio.kokoro_engine import phonemes


def test_kokoro_import():
    from kokoro import KPipeline
    assert KPipeline is not None


def test_csv(tmp_path):
    p = tmp_path / "input.csv"
    p.write_text('\ufeffja,en,ja_reading\n\n日,"a,b\nc",にち\n', encoding="utf8")
    assert read_rows(p)[0] == dict(line=4, ja="にち", en="a,b\nc", ja_reading="にち")
    with pytest.raises(ValueError, match="chapter"):
        read_rows(p, True)


@pytest.mark.parametrize("data", ["", "ja,en\n", "ja\na", "ja,en\na,", "ja,en\na",
                                  "ja,en\na,b,c", 'ja,en\na,"b'])
def test_invalid(tmp_path, data):
    p = tmp_path / "bad.csv"
    p.write_text(data)
    with pytest.raises(ValueError, match="行"):
        read_rows(p)


def test_groups():
    rows = read_rows("sample.csv", True)
    assert rows[2]["ja"] == "次の会議はしがつついたちです。"
    assert list(groups(rows, "all")) == [("all.mp3", rows)]
    assert list(groups(rows, "row"))[-1] == ("0005.mp3", rows[-1:])
    rows[0]["chapter"] = rows[2]["chapter"] = "../"
    assert list(groups(rows, "chapter")) == [
        ("0001.mp3", [rows[0], rows[2]]), ("0002.mp3", [rows[1]]), ("0003.mp3", rows[3:])]


def test_pcm(tmp_path):
    calls = []
    rows = read_rows("sample.csv")[:3]
    def synth(lang, text, voice, speed):
        calls.append((lang, text))
        yield lang.encode()
        yield b"!!"

    def render(*options):
        return b"".join(blocks(rows, parse(["build", "sample.csv", *options]), synth, tmp_path))

    assert render() == (b"ja!!"+bytes(38400)+b"en!!"+bytes(72000))*3
    assert render("--mode","recall","--repeat-en","2","--after","0") == (
        b"ja!!"+bytes(144000)+b"en!!"+bytes(48000)+b"en!!")*3
    assert render("--mode","recall","--gap","0","--after","0") == b"ja!!en!!"*3
    assert len(calls) == 6
    rows[1]["en"] = "changed"
    render()
    assert len(calls) == 7 and calls[-1] == ("en","changed")
    render("--ja-speed","1.1")
    assert len(calls) == 10


@pytest.mark.parametrize("duration,gap", [(5,6),(11,12)])
def test_recall(tmp_path, duration, gap):
    def synth(lang, *_):
        yield b"xx" if lang == "ja" else b"yy"*RATE*duration
    args = parse("build sample.csv --mode recall --after 0".split())
    assert b"".join(blocks(read_rows("sample.csv")[:1], args, synth, tmp_path)) == (
        b"xx"+bytes(RATE*2*gap)+b"yy"*RATE*duration)


def test_long():
    def g2p(t):
        return t*2, []
    assert list(phonemes(g2p, "a"*150+"。"+"b"*150)) == [("a"*150+"。")*2, "b"*300]
    with pytest.raises(ValueError):
        list(phonemes(g2p, "a"*300))


def test_missing(tmp_path):
    with pytest.raises(ValueError, match="2行 ja"):
        list(blocks(read_rows("sample.csv"), parse(["build","sample.csv"]), lambda *_: [], tmp_path))
    assert not list(tmp_path.glob("*.wav"))


@pytest.mark.parametrize("options", ["--limit 0","--after nan","--gap -1","--repeat-en 0",
                                     "--ja-speed 0","--en-voice ../a"])
def test_options(options):
    with pytest.raises(SystemExit):
        parse(["build","x",*options.split()])


def test_failed_encoder(tmp_path, monkeypatch):
    import subprocess
    import sys
    original = subprocess.Popen
    monkeypatch.setattr(subprocess, "Popen", lambda cmd, **kw:
                        original([sys.executable, "-c", "import sys; sys.stdin.read(); sys.exit(1)"], **kw))
    path = tmp_path / "all.mp3"
    path.write_bytes(b"previous")
    with pytest.raises(RuntimeError):
        encode(path, [b"xx"])
    assert path.read_bytes() == b"previous"
    assert list(tmp_path.iterdir()) == [path]


@pytest.mark.parametrize("size,count", [(5,20), (10,10)])
def test_fixed_groups(size, count):
    args = parse(["build", "input.csv", "--split", str(size)])
    rows = list(range(1, 101))
    files = list(groups(rows, args.split))
    assert len(files) == count
    assert files[0][0] == f"0001-{size:04}.mp3"
    assert files[-1][0] == f"{101-size:04}-0100.mp3"
    assert all(len(group) == size for _, group in files)
    assert [row for _, group in files for row in group] == rows
    assert list(groups(rows[:13], args.split))[-1] == ("0011-0013.mp3", [11, 12, 13])
