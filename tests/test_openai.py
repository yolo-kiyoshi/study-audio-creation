import json
import sys
from unittest.mock import MagicMock

import pytest

from study_audio import openai_engine as api
from study_audio.__main__ import main, parse


@pytest.fixture
def connection(monkeypatch):
    conn = MagicMock()
    monkeypatch.setattr(api, "HTTPSConnection", lambda host, timeout: conn)
    monkeypatch.setenv("OPENAI_API_KEY", "dummy")
    response = conn.getresponse.return_value.__enter__.return_value
    response.status = 200
    response.getheader.return_value = "application/octet-stream"
    response.read.return_value = b"ab"*24000
    return conn


def test_mixed(tmp_path, monkeypatch, connection):
    import study_audio.__main__ as cli
    monkeypatch.chdir(tmp_path)
    local = MagicMock(return_value=[b"ja"])
    monkeypatch.setattr(cli, "initialize", lambda _: local)
    monkeypatch.setattr(cli, "encode", lambda path, data: list(data))
    (tmp_path / "x.csv").write_text("ja,en\n非公開,Hello\n")
    argv = ["study_audio","build","x.csv","--en-engine","openai","--repeat-en","2"]
    monkeypatch.setattr(sys, "argv", argv)
    main()
    local.assert_called_once_with("ja","非公開","jf_alpha",1.)
    method, url, body, headers = connection.request.call_args.args
    assert (method,url) == ("POST","/v1/audio/speech")
    assert headers["Authorization"] == "Bearer dummy"
    assert json.loads(body) == dict(input="Hello", model="gpt-4o-mini-tts", voice="marin",
                                    instructions=api.INSTRUCTIONS, speed=1, response_format="pcm")
    monkeypatch.delenv("OPENAI_API_KEY")
    main()
    assert connection.request.call_count == 1
    argv.extend(["--en-voice","cedar"])
    with pytest.raises(api.SpeechError, match="2行 en.*OPENAI_API_KEY"):
        main()
    assert len(list((tmp_path/".cache/wav").glob("*.wav"))) == 2


@pytest.mark.parametrize("status",[401,403,404,429,500])
def test_safe_errors(status, connection):
    connection.getresponse.return_value.__enter__.return_value.status = status
    with pytest.raises(api.SpeechError, match=str(status)) as err:
        list(api.synthesize("private","marin",1))
    assert "private" not in str(err.value) and "dummy" not in str(err.value)
    assert connection.request.call_count == 1
    assert not api.connecting.get()


def test_long(connection):
    text = "Try this. " * 350
    list(api.synthesize(text,"cedar",.9))
    parts = [json.loads(c.args[2])["input"] for c in connection.request.call_args_list]
    assert " ".join(parts).split() == text.split()
    assert max(map(len,parts)) <= 1500


def test_voice():
    assert parse(["build","x"]).en_voice == "af_heart"
    with pytest.raises(SystemExit):
        parse("build x --en-engine openai --en-voice af_heart".split())
