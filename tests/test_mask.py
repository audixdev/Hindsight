# SPDX-License-Identifier: GPL-3.0-or-later
import shutil
import subprocess

import pytest

from hindsight.mask import Masker, build_command

needs_ffmpeg = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg not installed")


def test_build_command(tmp_path):
    cmd = build_command(tmp_path / "a", tmp_path / "c.png", tmp_path / "b", [(1, 2), (4, 5)], "mkv")
    graph = cmd[cmd.index("-filter_complex") + 1]
    assert "enable='between(t,1,2)+between(t,4,5)'" in graph
    assert cmd[-3:] == ["-f", "matroska", str(tmp_path / "b")]


def white_clip(path):
    subprocess.run(
        ["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=white:s=320x180:r=10:d=4",
         "-f", "lavfi", "-i", "sine=d=4", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", str(path)],
        check=True,
    )  # fmt: skip


def corner(path, at):
    """Brightness of the top left pixel."""
    return subprocess.run(
        ["ffmpeg", "-v", "error", "-ss", str(at), "-i", str(path), "-frames:v", "1",
         "-vf", "crop=2:2:0:0,format=gray", "-f", "rawvideo", "-"],
        check=True, capture_output=True,
    ).stdout[0]  # fmt: skip


def mask(path, ranges, wait_until):
    done = []
    Masker_ = Masker()
    Masker_.run(path, lambda duration: ranges, lambda *a: done.append(a))
    assert wait_until(lambda: done, timeout=30)
    return done[0]


@needs_ffmpeg
def test_covers_only_the_given_part(qapp, tmp_path, wait_until):
    clip = tmp_path / "a.mp4"
    white_clip(clip)
    assert mask(clip, [(1.0, 2.0)], wait_until) == (clip, "")
    assert corner(clip, 0.5) > 200 and corner(clip, 1.5) < 40 and corner(clip, 3.0) > 200
    assert [p.name for p in tmp_path.iterdir() if "a.mp4" in p.name] == ["a.mp4"]


@needs_ffmpeg
def test_failure_keeps_the_original(qapp, tmp_path, wait_until):
    clip = tmp_path / "a.mp4"
    clip.write_bytes(b"not a video")
    path, error = mask(clip, [(0, 1)], wait_until)
    assert path == clip and error and clip.read_bytes() == b"not a video"


@needs_ffmpeg
def test_stop_gives_the_original_back(qapp, tmp_path, wait_until):
    clip = tmp_path / "a.mp4"
    white_clip(clip)
    original = clip.read_bytes()
    done = []
    masker = Masker()
    masker.run(clip, lambda d: [(0, 1)], lambda *a: done.append(a))
    assert wait_until(lambda: clip.with_name("a.mp4.unmasked").exists())
    masker.stop()
    assert done and clip.read_bytes() == original and not masker.busy
