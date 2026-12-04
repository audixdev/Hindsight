# SPDX-License-Identifier: GPL-3.0-or-later
import json
import shutil
import subprocess
from dataclasses import replace
from pathlib import Path

import pytest

from hindsight import export
from hindsight.export import (
    PRESETS_BY_ID,
    TRIM,
    ExportError,
    ExportJob,
    Exporter,
    Range,
    build_command,
    clamp_range,
    max_seconds_for_size,
    output_path,
    parse_progress,
    unique_path,
    video_kbps_for_size,
)

DISCORD = PRESETS_BY_ID["discord"]


def arg(cmd, flag):
    return cmd[cmd.index(flag) + 1]


# ---- pure parts ----


def test_clamp_range():
    assert clamp_range(0, 0, 30.0) == Range(0, 30.0)  # whole clip
    assert clamp_range(-1, 50, 30.0) == Range(0, 30.0)
    assert clamp_range(4.2, 18.75, 30.0) == Range(4.2, 18.75)
    assert clamp_range(0, 12.5, None) == Range(0, 12.5)  # length not probed yet
    with pytest.raises(ExportError, match="too short"):
        clamp_range(10, 10.2, 30.0)


def test_bitrate_budget():
    # 30 s into 9.5 MB with 96 kbit/s audio
    assert video_kbps_for_size(9_500_000, 30, 96) == 2361
    assert max_seconds_for_size(9_500_000, 96) == 148


def test_trim_command_is_frame_accurate_and_full_size():
    cmd = build_command(Path("/c/a.mp4"), Path("/c/a (trimmed).mp4"), Range(4.2, 18.75), TRIM)
    assert arg(cmd, "-ss") == "4.200" and arg(cmd, "-t") == "14.550"
    assert cmd.index("-ss") < cmd.index("-i")  # fast seek; exact because we re-encode
    assert arg(cmd, "-c:v") == "libx264" and arg(cmd, "-crf") == "18"
    assert "-vf" not in cmd  # keeps resolution and frame rate
    assert arg(cmd, "-movflags") == "+faststart"
    assert cmd[-1] == "/c/a (trimmed).mp4"


def test_discord_command_targets_size():
    cmd = build_command(Path("a.mp4"), Path("b.mp4"), Range(0, 30), DISCORD)
    assert arg(cmd, "-b:v") == "2361k"
    assert arg(cmd, "-maxrate") == "3541k"
    vf = arg(cmd, "-vf")
    assert "min(720,ih)" in vf
    assert "fps='min(30,source_fps)'" in vf  # small budget: 30 fps
    assert arg(cmd, "-b:a") == "96k"


def test_discord_short_clip_keeps_frame_rate():
    vf = arg(build_command(Path("a.mp4"), Path("b.mp4"), Range(0, 10), DISCORD), "-vf")
    assert "fps" not in vf


def test_discord_too_long():
    with pytest.raises(ExportError, match="Trim it to 148 s"):
        build_command(Path("a.mp4"), Path("b.mp4"), Range(0, 600), DISCORD)


def test_crf_presets():
    cmd = build_command(Path("a.mp4"), Path("b.mp4"), Range(0, 30), PRESETS_BY_ID["1080p"])
    assert arg(cmd, "-crf") == "20" and "min(1080,ih)" in arg(cmd, "-vf")


def test_parse_progress():
    assert parse_progress("frame=10\nout_time_us=15000000\nprogress=continue\n", 30) == 0.5
    assert parse_progress("out_time_ms=30000000\n", 30) == 1.0  # misnamed: microseconds
    assert parse_progress("out_time_us=N/A\n", 30) is None
    assert parse_progress("progress=end\n", 30) == 1.0
    assert parse_progress("bitrate=1k\n", 30) is None


def test_output_paths(tmp_path):
    assert output_path(TRIM, "Ace", tmp_path) == tmp_path / "Ace (trimmed).mp4"
    assert output_path(DISCORD, "Ace", tmp_path) == tmp_path / "Shared" / "Ace (Discord).mp4"
    (tmp_path / "x.mp4").write_bytes(b"")
    (tmp_path / "x (2).mp4").write_bytes(b"")
    assert unique_path(tmp_path, "x") == tmp_path / "x (3).mp4"


# ---- real encodes ----


@pytest.fixture(scope="session")
def long_clip(tmp_path_factory):
    if not shutil.which("ffmpeg"):
        pytest.skip("ffmpeg not installed")
    path = tmp_path_factory.mktemp("export") / "Replay_long.mp4"
    subprocess.run(
        ["ffmpeg", "-v", "error", "-y",
         "-f", "lavfi", "-i", "testsrc2=duration=20:size=1280x720:rate=60",
         "-f", "lavfi", "-i", "sine=frequency=440:duration=20",
         "-c:v", "libx264", "-preset", "ultrafast", "-crf", "20", "-c:a", "aac", "-shortest", str(path)],
        check=True,
    )  # fmt: skip
    return path


def probe(path):
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-print_format", "json", "-show_format", "-show_streams", str(path)],
        capture_output=True, text=True, check=True,
    ).stdout  # fmt: skip
    data = json.loads(out)
    video = next(s for s in data["streams"] if s["codec_type"] == "video")
    return float(data["format"]["duration"]), video["height"], video["avg_frame_rate"], int(data["format"]["size"])


def run_export(qapp, wait_until, job):
    exporter = Exporter()
    results, progress = [], []
    exporter.finished.connect(lambda *a: results.append(("ok", *a)))
    exporter.failed.connect(lambda m: results.append(("failed", m)))
    exporter.progress.connect(progress.append)
    exporter.start(job)
    assert exporter.busy
    assert wait_until(lambda: results, timeout=60)
    return results[0], progress, exporter


def test_trim_is_exact(qapp, wait_until, long_clip, tmp_path):
    dst = tmp_path / "trimmed.mp4"
    result, progress, exporter = run_export(qapp, wait_until, ExportJob("trim", long_clip, dst, Range(4.2, 11.7), TRIM, 1))
    assert result[:3] == ("ok", "trim", str(dst))
    duration, height, fps, _size = probe(dst)
    assert abs(duration - 7.5) < 0.05
    assert height == 720 and fps == "60/1"
    assert progress[-1] == 1.0 and not exporter.busy


def test_discord_copy_fits(qapp, wait_until, long_clip, tmp_path):
    small = replace(DISCORD, target_bytes=1_500_000, max_bytes=1_600_000)  # scaled down to keep the test fast
    dst = tmp_path / "Shared" / "copy.mp4"
    result, _, _ = run_export(qapp, wait_until, ExportJob("share", long_clip, dst, Range(0, 20), small, 1))
    assert result[0] == "ok", result
    duration, height, _fps, size = probe(dst)
    assert size <= 1_600_000 and size == result[3]
    assert height == 720 and abs(duration - 20) < 0.1


def test_over_the_limit_retries_then_fails(qapp, wait_until, long_clip, tmp_path):
    impossible = replace(DISCORD, target_bytes=9_500_000, max_bytes=1000)
    dst = tmp_path / "copy.mp4"
    result, progress, _ = run_export(qapp, wait_until, ExportJob("share", long_clip, dst, Range(0, 5), impossible, 1))
    assert result[0] == "failed" and "Couldn't get the copy under" in result[1]
    assert any(p >= 0.5 for p in progress)  # second, smaller attempt ran
    assert not dst.exists()


def test_cancel_removes_partial_file(qapp, wait_until, long_clip, tmp_path):
    exporter = Exporter()
    failed = []
    exporter.failed.connect(failed.append)
    dst = tmp_path / "c.mp4"
    exporter.start(ExportJob("share", long_clip, dst, Range(0, 20), PRESETS_BY_ID["1080p"], 1))
    exporter.cancel()
    assert wait_until(lambda: failed)
    assert failed == ["Export cancelled."] and not dst.exists() and not exporter.busy


def test_broken_source(qapp, wait_until, tmp_path):
    if not shutil.which("ffmpeg"):
        pytest.skip("ffmpeg not installed")
    src = tmp_path / "broken.mp4"
    src.write_bytes(b"nope")
    result, _, _ = run_export(qapp, wait_until, ExportJob("trim", src, tmp_path / "o.mp4", Range(0, 2), TRIM, 1))
    assert result[0] == "failed" and result[1].startswith("ffmpeg couldn't export the clip:")


def test_one_export_at_a_time(qapp, long_clip, tmp_path):
    exporter = Exporter()
    exporter.start(ExportJob("trim", long_clip, tmp_path / "a.mp4", Range(0, 5), TRIM, 1))
    with pytest.raises(ExportError, match="still running"):
        exporter.start(ExportJob("trim", long_clip, tmp_path / "b.mp4", Range(0, 5), TRIM, 1))
    exporter.cancel()


def test_no_ffmpeg(qapp, monkeypatch, tmp_path):
    monkeypatch.setattr(export.shutil, "which", lambda _name: None)
    with pytest.raises(ExportError, match="ffmpeg isn't installed"):
        Exporter().start(ExportJob("trim", tmp_path / "a.mp4", tmp_path / "b.mp4", Range(0, 5), TRIM, 1))


# ---- through the library controller ----


def test_controller_trim_adds_a_clip(qapp, wait_until, long_clip, tmp_path):
    from hindsight.library import Library
    from hindsight.libraryui import LibraryController
    from hindsight.media import MediaWorker

    clips = tmp_path / "clips"
    clips.mkdir()
    shutil.copy(long_clip, clips / "Replay_long.mp4")
    library = Library(tmp_path / "db", clips)
    c = LibraryController(library, MediaWorker(tmp_path / "thumbs"))
    c.refresh()
    clip = library.clips()[0]
    library.set_info(clip.id, duration=20.0, width=1280, height=720)

    finished = []
    c.exportFinished.connect(lambda *a: finished.append(a))
    assert c.trim(clip.id, 1000, 3000) == ""
    assert c.exporting and c.exportKind == "trim"
    assert c.trim(clip.id, 1000, 3000) == "Another export is still running."
    assert wait_until(lambda: finished, timeout=60)
    kind, path, url, size, new_id = finished[0]
    assert kind == "trim" and Path(path).name == "Replay_long (trimmed).mp4"
    assert new_id != clip.id and library.get(new_id).title == "Replay_long (trimmed)"
    assert c.model.rowCount() == 2

    assert c.share(clip.id, "nope", 0, 0) == "Unknown export preset."
    assert c.trim(clip.id, 5000, 5100) == "The selection is too short. Pick at least half a second."
    assert c.copyFile(path) == ""
    assert c.copyFile(str(tmp_path / "missing.mp4")) == "The file is gone."
    assert [p["id"] for p in c.sharePresets()] == ["discord", "720p", "1080p"]
    c.release_clipboard()
    c.worker.stop()
    library.close()


def test_trim_goes_next_to_the_original(tmp_path):
    assert output_path(TRIM, "Ace", tmp_path, tmp_path / "Deadlock") == tmp_path / "Deadlock" / "Ace (trimmed).mp4"
    assert output_path(DISCORD, "Ace", tmp_path, tmp_path / "Deadlock") == tmp_path / "Shared" / "Ace (Discord).mp4"
