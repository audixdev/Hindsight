# SPDX-License-Identifier: GPL-3.0-or-later
import shutil
import subprocess

import pytest

from hindsight.media import MediaInfo, MediaWorker, parse_probe, probe_command, thumbnail_command, thumbnail_time

# Real ffprobe output for the dev laptop's first clip (trimmed).
PROBE = """{
    "programs": [],
    "streams": [
        {"codec_type": "video", "width": 1920, "height": 1080},
        {"codec_type": "audio"}
    ],
    "format": {"duration": "21.802667"}
}"""


def test_parse_probe():
    assert parse_probe(PROBE) == MediaInfo(21.802667, 1920, 1080)


def test_parse_probe_bad_input():
    assert parse_probe("not json") == MediaInfo()
    assert parse_probe('{"format": {"duration": "N/A"}, "streams": [{"codec_type": "audio"}]}') == MediaInfo()


def test_thumbnail_time():
    assert thumbnail_time(None) == 0.0
    assert thumbnail_time(3.0) == 1.0
    assert thumbnail_time(30.0) == 2.0


def test_commands(tmp_path):
    assert probe_command(tmp_path / "a b.mp4")[-1] == str(tmp_path / "a b.mp4")
    cmd = thumbnail_command(tmp_path / "a.mp4", tmp_path / "1.jpg", 2.0)
    assert cmd[cmd.index("-ss") + 1] == "2.0"
    assert cmd[cmd.index("-i") + 1] == str(tmp_path / "a.mp4")
    assert cmd[-1] == str(tmp_path / "1.jpg")


needs_ffmpeg = pytest.mark.skipif(not (shutil.which("ffmpeg") and shutil.which("ffprobe")), reason="ffmpeg not installed")


@pytest.fixture(scope="session")
def sample_clip(tmp_path_factory):
    if not shutil.which("ffmpeg"):
        pytest.skip("ffmpeg not installed")
    path = tmp_path_factory.mktemp("media") / "Replay_sample.mp4"
    subprocess.run(
        ["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc=duration=3:size=320x180:rate=30",
         "-c:v", "mpeg4", str(path)],
        check=True,
    )  # fmt: skip
    return path


@needs_ffmpeg
def test_worker_probes_and_makes_thumbnail(qapp, wait_until, tmp_path, sample_clip):
    worker = MediaWorker(tmp_path / "thumbs")
    infos, thumbs = [], []
    worker.infoReady.connect(lambda cid, info: infos.append((cid, info)))
    worker.thumbnailReady.connect(lambda cid, path: thumbs.append((cid, path)))
    worker.add(7, sample_clip)
    worker.add(7, sample_clip)  # queued once
    assert wait_until(lambda: thumbs, timeout=15)
    assert infos == [(7, MediaInfo(3.0, 320, 180))]
    assert thumbs == [(7, str(tmp_path / "thumbs" / "7.jpg"))]
    assert (tmp_path / "thumbs" / "7.jpg").stat().st_size > 0
    assert not worker.busy


@needs_ffmpeg
def test_worker_survives_a_broken_file(qapp, wait_until, tmp_path, sample_clip):
    broken = tmp_path / "broken.mp4"
    broken.write_bytes(b"not a video")
    worker = MediaWorker(tmp_path / "thumbs")
    thumbs = []
    worker.thumbnailReady.connect(lambda cid, path: thumbs.append(cid))
    worker.add(1, broken)
    worker.add(2, sample_clip)
    assert wait_until(lambda: thumbs, timeout=15)
    assert thumbs == [2]
