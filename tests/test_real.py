import json
import os
from pathlib import Path
import subprocess
import sys

import pytest


@pytest.mark.skipif(os.getenv("REAL_TTS") != "1", reason="要 prepare")
def test_real(tmp_path):
    root = Path.cwd()
    (tmp_path / ".models").symlink_to(root / ".models", target_is_directory=True)
    env = dict(os.environ, PYTHONPATH=str(root), HF_HUB_OFFLINE="1")

    def build(source, folder, *options):
        subprocess.run([sys.executable, "-m", "study_audio", "build", source,
                        "--out", folder, *options], cwd=tmp_path, env=env, check=True)
        return sorted((tmp_path / folder).glob("*.mp3"))

    new = tmp_path / "new.csv"
    new.write_text("ja,en\n鳥が庭にいます。,A bird is in the garden.\n", encoding="utf8")
    assert len(build(new, "new")) == 1
    sample = root / "sample.csv"
    durations = {}
    for mode, count in [("all", 1), ("chapter", 2), ("row", 5)]:
        paths = build(sample, mode, "--split", mode)
        assert len(paths) == count
        durations[mode] = []
        for path in paths:
            stream = json.loads(subprocess.check_output(
                ["ffprobe", "-v", "error", "-show_streams", "-of", "json", path]
            ))["streams"][0]
            assert stream["codec_name"] == "mp3"
            assert int(stream["sample_rate"]) == 24000
            assert stream["channels"] == 1
            assert int(stream["bit_rate"]) == 128000
            duration = float(stream["duration"])
            assert duration > 2.3
            print(path.name, duration)
            durations[mode].append(duration)
    assert len(list((tmp_path / ".cache/wav").glob("*.wav"))) == 12
    for mode in ("row", "chapter"):
        assert sum(durations[mode]) == pytest.approx(durations["all"][0], abs=.5)
