# SPDX-License-Identifier: GPL-3.0-or-later
import shutil
import subprocess

import pytest

from hindsight.mask import Masker, background_time, full_command, plan_segments

needs_ffmpeg = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg not installed")


def test_full_command(tmp_path):
    cards = [(1, 2, tmp_path / "a.png"), (4, 5, tmp_path / "b.png")]
    cmd = full_command(tmp_path / "a", cards, tmp_path / "b", "mkv")
    graph = cmd[cmd.index("-filter_complex") + 1]
    assert "[0:v:0][1:v]" in graph and "between(t,1,2)" in graph and "[v1][2:v]" in graph
    assert cmd[-3:] == ["-f", "matroska", str(tmp_path / "b")]


def test_only_pieces_with_a_card_are_reencoded():
    assert plan_segments([0, 2, 4, 6, 8], [(4.5, 5.0)], 10) == [(0, 4, False), (4, 6, True), (6, 10, False)]
    assert plan_segments([0, 2, 4], [(0, 6)], 6) == [(0, 6, True)]


def test_background_is_a_game_frame():
    assert background_time(5, 8, 30) == 5  # the last frame before tabbing out
    assert background_time(0, 8, 30) == 8  # started tabbed out: the first one back
    assert background_time(0, 30, 30) is None


def white_clip(path):
    subprocess.run(
        ["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=white:s=320x180:r=10:d=4",
         "-f", "lavfi", "-i", "sine=d=4", "-c:v", "libx264", "-g", "10", "-keyint_min", "10", "-sc_threshold", "0",
         "-pix_fmt", "yuv420p", "-c:a", "aac", str(path)],
        check=True,
    )  # fmt: skip


def corner(path, at):
    """Brightness of the top left pixel."""
    return subprocess.run(
        ["ffmpeg", "-v", "error", "-ss", str(at), "-i", str(path), "-frames:v", "1",
         "-vf", "crop=2:2:0:0,format=gray", "-f", "rawvideo", "-"],
        check=True, capture_output=True,
    ).stdout[0]  # fmt: skip


def video_frames(path):
    """A checksum per decoded frame."""
    out = subprocess.run(
        ["ffmpeg", "-v", "error", "-i", str(path), "-map", "0:v", "-fps_mode", "passthrough", "-f", "framemd5", "-"],
        check=True, capture_output=True, text=True,
    ).stdout  # fmt: skip
    return [line.split(",")[-1].strip() for line in out.splitlines() if not line.startswith("#")]


@needs_ffmpeg
def test_the_rest_of_the_video_is_copied_untouched(qapp, tmp_path, wait_until):
    clip = tmp_path / "a.mp4"
    subprocess.run(
        ["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=320x180:r=10:d=10",
         "-f", "lavfi", "-i", "sine=d=10", "-c:v", "libx264", "-g", "20", "-keyint_min", "20",
         "-sc_threshold", "0", "-bf", "0", "-pix_fmt", "yuv420p", "-c:a", "aac", str(clip)],
        check=True,
    )  # fmt: skip
    before = video_frames(clip)
    assert mask(clip, [(4.5, 5.5)], wait_until) == (clip, "")
    after = video_frames(clip)
    # The two seconds from keyframe to keyframe became 8 still frames.
    assert len(after) == len(before) - 20 + 8
    assert after[:40] == before[:40] and after[48:] == before[60:]
    assert not set(after[40:48]) & set(before)
    for at in (4.1, 5.0, 5.6, 5.9, 6.0, 8.3):  # seeking must work everywhere
        seek = subprocess.run(
            ["ffmpeg", "-v", "error", "-ss", str(at), "-i", str(clip), "-frames:v", "2", "-f", "null", "-"],
            capture_output=True, text=True,
        )  # fmt: skip
        assert seek.returncode == 0 and seek.stderr == "", at
    assert sorted(p.name for p in tmp_path.iterdir() if "a.mp4" in p.name) == ["a.mp4"]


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
    assert corner(clip, 0.5) > 200 and corner(clip, 3.0) > 200
    assert 60 < corner(clip, 1.5) < 190  # the blurred, shaded game frame
    assert [p.name for p in tmp_path.iterdir() if "a.mp4" in p.name] == ["a.mp4"]


@needs_ffmpeg
def test_failure_keeps_the_original(qapp, tmp_path, wait_until):
    clip = tmp_path / "a.mp4"
    clip.write_bytes(b"not a video")
    path, error = mask(clip, [(0, 1)], wait_until)
    assert path == clip and error and clip.read_bytes() == b"not a video"


@needs_ffmpeg
def test_clips_are_covered_one_at_a_time(qapp, tmp_path, wait_until):
    first, second = tmp_path / "a.mp4", tmp_path / "b.mp4"
    white_clip(first)
    white_clip(second)
    done = []
    masker = Masker()
    for clip in (first, second):
        masker.run(clip, lambda d: [(1.0, 2.0)], lambda *a: done.append(a))
    # The waiting one is hidden too, and nothing has started on it.
    assert second.with_name("b.mp4.unmasked").exists() and not second.exists()
    assert not (tmp_path / ".b.mp4.mask").exists()
    assert wait_until(lambda: len(done) == 2, timeout=60)
    assert done == [(first, ""), (second, "")] and not masker.busy
    assert 60 < corner(second, 1.5) < 190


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
