import json
import math
from pathlib import Path
import shutil
import subprocess
import sys
import wave
from array import array

import pytest

from study_audio import polly_engine as polly
from study_audio.__main__ import main, parse


def test_options():
    assert parse("build x --en-engine polly".split()).en_voice == "Joanna"
    with pytest.raises(SystemExit):
        parse("build x --en-engine polly --en-voice marin".split())
    text = "A sample sentence. " * 300
    parts = list(polly.chunks(text))
    assert max(map(len, parts)) <= 3000
    assert " ".join(parts) == text.strip()


def test_failure(monkeypatch):
    def failed(cmd, **kw):
        return subprocess.CompletedProcess(cmd, 1, b"", b"AccessDenied private")
    monkeypatch.setattr(subprocess, "run", failed)
    with pytest.raises(polly.SpeechError, match="SynthesizeSpeech") as exc:
        polly.request("private", "Joanna")
    assert "private" not in str(exc.value)


@pytest.mark.skipif(not (shutil.which("ffmpeg") and shutil.which("ffprobe")),
                    reason="requires FFmpeg")
def test_polly_mp3(tmp_path, monkeypatch):
    import study_audio.__main__ as cli

    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("AWS_PROFILE", "test-profile")
    monkeypatch.setenv("AWS_REGION", "ap-northeast-1")
    Path("sample.csv").write_text("ja,en\n非公開,Read A & B.\n")
    monkeypatch.setattr(cli, "initialize", lambda _: lambda *args: [b"ab"*24000])
    run = subprocess.run
    calls = []
    raw = array("h", [int(5000*math.sin(i*.16)) for i in range(16000)]).tobytes()

    def mock_aws(cmd, **kw):
        if cmd[0] != "aws":
            return run(cmd, **kw)
        opts = {
            k:cmd[i+1] for i,k in enumerate(cmd) if k.startswith("--") and k != "--no-cli-pager"}
        assert opts["--engine"] == "neural"
        assert opts["--language-code"] == "en-US"
        assert opts["--sample-rate"] == "16000" and opts["--output-format"] == "pcm"
        assert kw["env"]["AWS_PROFILE"] == "test-profile"
        path = Path(opts["--text"].removeprefix("file://"))
        assert path.read_text() == "Read A & B."
        assert "Read A" not in str(cmd)
        calls.append((opts["--voice-id"], path))
        Path(cmd[-1]).write_bytes(raw)
        return subprocess.CompletedProcess(cmd, 0, b"", b"")

    monkeypatch.setattr(subprocess, "run", mock_aws)
    args = ["study_audio","build","sample.csv","--en-engine","polly","--repeat-en","2"]
    monkeypatch.setattr(sys,"argv",args)
    main()
    main()
    assert len(calls) == 1 and calls[0][0] == "Joanna"
    assert not calls[0][1].exists()
    args.extend(["--en-voice","Matthew","--en-speed","0.8"])
    main()
    assert [v for v,_ in calls] == ["Joanna","Matthew"]
    frames = []
    for path in Path(".cache/wav").glob("*.wav"):
        with wave.open(str(path)) as wav:
            assert wav.getframerate() == 24000
            frames.append(wav.getnframes())
    assert sorted(frames) == [24000,24000,pytest.approx(30000,abs=900)]
    stream = json.loads(run(["ffprobe","-v","error","-show_streams","-of","json",
                             "output/all.mp3"],capture_output=True,check=True).stdout)["streams"][0]
    assert (stream["codec_name"],stream["channels"],stream["sample_rate"]) == ("mp3",1,"24000")
    assert int(stream["bit_rate"]) == 128000


@pytest.mark.parametrize(("error", "hint"), [
    ("An error occurred (UnrecognizedClientException) when calling the SynthesizeSpeech operation", "認証情報が無効"),
    ("An error occurred (ExpiredTokenException)", "期限切れ"),
    ("Your session has expired. Please run aws login", "aws login"),
    ("Could not connect to the endpoint URL: https://ap-northeast-1.signin.aws.amazon.com/v1/token", "認証先"),
    ("Unable to locate credentials", "AWS_PROFILE"),
    ("An error occurred (ServiceFailureException)", "ServiceFailureException"),
    ("unexpected", "CLI exit 255"),
])
def test_diagnose(monkeypatch, error, hint):
    monkeypatch.delenv("AWS_DEFAULT_PROFILE", raising=False)
    monkeypatch.setenv("AWS_PROFILE", "personal")
    result = subprocess.CompletedProcess([], 255, b"", (error + " private-text").encode())
    message = polly.diagnose(result, "ap-northeast-1")
    assert hint in message and "private-text" not in message
    assert "profile=personal" in message and "region=ap-northeast-1" in message
