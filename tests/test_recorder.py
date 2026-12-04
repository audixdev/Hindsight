# SPDX-License-Identifier: GPL-3.0-or-later
"""Recorder supervision against a fake gpu-screen-recorder (no GPU needed)."""

import os
import time
from collections import namedtuple
from pathlib import Path

import pytest

from hindsight import recorder as rec
from hindsight.recorder import Recorder, RestartPolicy, State
from hindsight.settings import Settings


def test_restart_policy_backs_off_then_gives_up():
    p = RestartPolicy(max_crashes=3, window_seconds=60)
    assert p.on_crash(0) == 1
    assert p.on_crash(1) == 2
    assert p.on_crash(2) is None


def test_restart_policy_forgets_old_crashes():
    p = RestartPolicy(max_crashes=2, window_seconds=60)
    assert p.on_crash(0) == 1
    assert p.on_crash(100) == 1


Usage = namedtuple("Usage", "total used free")


def test_disk_space_problem(monkeypatch, tmp_path):
    monkeypatch.setattr(rec.shutil, "disk_usage", lambda _p: Usage(0, 0, 10 * rec.MiB))
    msg = rec.disk_space_problem(tmp_path, 256 * rec.MiB)
    assert "Not enough disk space" in msg and "10 MiB free" in msg
    monkeypatch.setattr(rec.shutil, "disk_usage", lambda _p: Usage(0, 0, 10_000 * rec.MiB))
    assert rec.disk_space_problem(tmp_path, 256 * rec.MiB) is None


def test_newest_clip_since(tmp_path):
    old = tmp_path / "old.mp4"
    old.write_bytes(b"")
    os.utime(old, (1, 1))
    new = tmp_path / "new.mp4"
    new.write_bytes(b"")
    (tmp_path / "other.mkv").write_bytes(b"")
    assert rec.newest_clip_since(tmp_path, time.time() - 60, "mp4") == new


# ---- against the fake recorder ----


@pytest.fixture
def make_recorder(qapp, tmp_path, fake_gsr):
    made = []

    def make(mode="ok", capture="portal", policy=None, binary=None, **kw):
        os.environ["FAKE_GSR_MODE"] = mode
        os.environ["FAKE_GSR_CAPTURE"] = capture
        r = Recorder(
            Settings(save_dir=tmp_path / "clips"),
            binary=binary or str(fake_gsr),
            hook_dir=tmp_path / "run",
            portal_token=tmp_path / "cfg" / "token",
            restart_policy=policy,
            **kw,
        )
        made.append(r)
        return r

    yield make
    for r in made:
        r.stop()
    os.environ.pop("FAKE_GSR_MODE", None)
    os.environ.pop("FAKE_GSR_CAPTURE", None)


def collect(signal):
    got = []
    signal.connect(got.append)
    return got


def test_start_and_save(make_recorder, wait_until):
    r = make_recorder()
    saved = collect(r.clipSaved)
    assert r.start()
    assert wait_until(lambda: r.state == State.RUNNING)
    assert r.command[r.command.index("-w") + 1] == "portal"
    time.sleep(0.3)  # let the fake install its signal handlers
    assert r.save() is None
    assert r.state == State.SAVING
    assert r.save() == "Already saving a clip."
    assert wait_until(lambda: saved)
    assert Path(saved[0]).is_file()
    assert Path(saved[0]).name == "Hindsight_2026-12-03_20-29-01.mp4"  # not Replay_…
    assert not list(Path(saved[0]).parent.glob("Replay_*"))
    assert r.state == State.RUNNING


def test_save_failure_is_reported(make_recorder, wait_until):
    r = make_recorder(mode="fail-save")
    failed = collect(r.saveFailed)
    r.start()
    assert wait_until(lambda: r.state == State.RUNNING)
    time.sleep(0.3)
    assert r.save() is None
    assert wait_until(lambda: failed)
    assert "Couldn't save the clip" in failed[0]
    assert r.state == State.RUNNING


def test_save_falls_back_to_newest_file(make_recorder, wait_until):
    r = make_recorder(mode="no-hook", save_timeout_ms=500)
    saved = collect(r.clipSaved)
    r.start()
    assert wait_until(lambda: r.state == State.RUNNING)
    time.sleep(0.3)
    r.save()
    assert wait_until(lambda: saved, timeout=3)
    assert saved[0].endswith("Hindsight_2026-12-03_20-29-01.mp4")  # renamed from Replay_…


def test_save_before_running(make_recorder):
    r = make_recorder()
    assert r.save() == "The replay buffer isn't running yet."


def test_save_refused_when_disk_full(make_recorder, wait_until, monkeypatch):
    r = make_recorder()
    r.start()
    assert wait_until(lambda: r.state == State.RUNNING)
    monkeypatch.setattr(rec.shutil, "disk_usage", lambda _p: Usage(0, 0, rec.MiB))
    assert "Not enough disk space" in r.save()


def test_crash_restarts_then_gives_up(make_recorder, wait_until):
    r = make_recorder(mode="crash", policy=RestartPolicy(max_crashes=2))
    states = collect(r.stateChanged)
    fatal = collect(r.fatalError)
    r.start()
    assert wait_until(lambda: fatal, timeout=8)
    assert "keeps stopping" in fatal[0]
    assert "something broke (helper said nope)" in fatal[0]
    assert r.state == State.ERROR
    assert states.count("running") == 2  # first start plus one restart
    assert r.save() == fatal[0]


MONITOR_AND_PORTAL = "eDP-1|1920x1080\nportal"


def test_kms_failure_falls_back_to_portal(make_recorder, wait_until):
    r = make_recorder(mode="kms-fail", capture=MONITOR_AND_PORTAL)
    fatal = collect(r.fatalError)
    r.start()
    assert r.command[r.command.index("-w") + 1] == "screen"
    assert wait_until(lambda: "portal" in r.command, timeout=5)
    assert wait_until(lambda: r.state == State.RUNNING)
    time.sleep(1.0)  # stays up on the portal
    assert r.state == State.RUNNING and not fatal


def test_kms_failure_without_portal_is_fatal(make_recorder, wait_until):
    r = make_recorder(mode="kms-fail", capture="eDP-1|1920x1080", policy=RestartPolicy(max_crashes=1))
    fatal = collect(r.fatalError)
    r.start()
    assert wait_until(lambda: fatal)
    assert "kms server died" in fatal[0]


def test_missing_recorder(qapp, tmp_path, monkeypatch):
    monkeypatch.setenv("PATH", str(tmp_path))
    r = Recorder(Settings(save_dir=tmp_path / "clips"), hook_dir=tmp_path / "run")
    fatal = collect(r.fatalError)
    assert not r.start()
    assert "isn't installed" in fatal[0]


def test_no_capture_target(make_recorder):
    r = make_recorder(capture="/dev/video0|640x480@30hz|yuyv")
    fatal = collect(r.fatalError)
    assert not r.start()
    assert "No screen to capture" in fatal[0]


def test_stop(make_recorder, wait_until):
    r = make_recorder()
    r.start()
    assert wait_until(lambda: r.state == State.RUNNING)
    r.stop()
    assert r.state == State.STOPPED


def test_stale_recorders(tmp_path):
    hook = Path("/run/user/1000/hindsight/on-save.sh")
    proc = tmp_path / "proc"
    for pid, args in {
        "100": ["gpu-screen-recorder", "-w", "screen", "-sc", str(hook), "-o", "/clips"],
        "101": ["gpu-screen-recorder", "-w", "screen", "-sc", "/other/hook.sh"],
        "102": ["bash"],
        "103": ["python", "-m", "hindsight", "-sc", str(hook)],  # ourselves
        "self": ["ignored"],
    }.items():
        (proc / pid).mkdir(parents=True)
        (proc / pid / "cmdline").write_bytes(("\0".join(args) + "\0").encode())
    assert rec.stale_recorders(hook, proc, own_pid=103) == [100]


def test_buffered_seconds(make_recorder, wait_until):
    r = make_recorder()
    assert r.buffered_seconds() is None
    r.start()
    assert wait_until(lambda: r.state == State.RUNNING)
    assert r.buffered_seconds() == 1  # just started
    r._running_since -= 100
    assert r.buffered_seconds() == 30  # capped at the buffer length


def test_retry_after_error(make_recorder, wait_until, monkeypatch):
    r = make_recorder(mode="crash", policy=RestartPolicy(max_crashes=1))
    fatal = collect(r.fatalError)
    r.start()
    assert wait_until(lambda: fatal)
    monkeypatch.setenv("FAKE_GSR_MODE", "ok")
    assert r.start()
    assert r.error == ""
    assert wait_until(lambda: r.state == State.RUNNING)


def test_apply_restarts_only_for_recording_changes(make_recorder, wait_until, tmp_path):
    from dataclasses import replace

    r = make_recorder()
    r.start()
    assert wait_until(lambda: r.state == State.RUNNING)
    first = r._process
    assert not r.apply(replace(r.settings, sound_volume=10))
    assert r._process is first
    assert r.apply(replace(r.settings, buffer_seconds=60))
    assert wait_until(lambda: r.state == State.RUNNING)
    assert r._process is not first
    assert r.command[r.command.index("-r") + 1] == "60"


def test_apply_waits_for_a_save(make_recorder, wait_until):
    from dataclasses import replace

    r = make_recorder()
    saved = collect(r.clipSaved)
    r.start()
    assert wait_until(lambda: r.state == State.RUNNING)
    time.sleep(0.3)
    assert r.save() is None
    first = r._process
    assert r.apply(replace(r.settings, fps=30))
    assert r._process is first  # not killed mid-save
    assert wait_until(lambda: saved)
    assert wait_until(lambda: r._process is not first and r.state == State.RUNNING)
    assert r.command[r.command.index("-f") + 1] == "30"


def test_apply_before_start(make_recorder):
    from dataclasses import replace

    r = make_recorder()
    assert not r.apply(replace(r.settings, buffer_seconds=60))
    assert r.settings.buffer_seconds == 60


def test_save_reaches_a_recorder_started_by_a_wrapper(make_recorder, wait_until, fake_gsr):
    """Like `flatpak run`: the process we start isn't the recorder itself, and
    the wrapper would die from SIGUSR1. The signal must reach the child."""
    wrapper = ["sh", "-c", '"$0" "$@"; exit $?', str(fake_gsr)]
    r = make_recorder(binary=wrapper)
    saved = collect(r.clipSaved)
    r.start()
    assert wait_until(lambda: r.state == State.RUNNING)
    time.sleep(0.5)
    assert gsr_pid_differs(r)
    assert r.save() is None
    assert wait_until(lambda: saved)
    assert r.state == State.RUNNING  # the wrapper survived
    r.stop()
    assert r.state == State.STOPPED


def gsr_pid_differs(r):
    from hindsight import gsr

    root = r._process.processId()
    return gsr.recorder_pid(root) != root
