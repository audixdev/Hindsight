# SPDX-License-Identifier: GPL-3.0-or-later
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import pytest
from PySide6.QtCore import QObject, Signal

from hindsight.recorder import State
from hindsight.service import Controller

SRC = Path(__file__).resolve().parent.parent / "src"


class StubRecorder(QObject):
    clipSaved = Signal(str)
    saveFailed = Signal(str)

    def __init__(self):
        super().__init__()
        self.state = State.RUNNING
        self.error = ""
        self.answer = None

    def save(self):
        return self.answer


def test_controller_tracks_results(qapp):
    r = StubRecorder()
    c = Controller(r)
    assert c.save() == ""
    r.clipSaved.emit("/clips/a.mp4")
    assert c.status()["save"] == {"serial": 1, "ok": True, "path": "/clips/a.mp4", "message": ""}
    r.saveFailed.emit("Disk full")
    assert c.status()["save"]["serial"] == 2
    assert c.status()["save"]["ok"] is False
    r.answer = "Already saving a clip."
    assert c.save() == "Already saving a clip."
    assert c.status()["state"] == "running"


# ---- end to end: `hindsight` + `hindsight save` on a private session bus ----


BUS_CONFIG = """<!DOCTYPE busconfig PUBLIC "-//freedesktop//DTD D-Bus Bus Configuration 1.0//EN"
 "http://www.freedesktop.org/standards/dbus/1.0/busconfig.dtd">
<busconfig>
  <type>session</type>
  <listen>unix:dir={dir}</listen>
  <policy context="default">
    <allow send_destination="*" eavesdrop="true"/>
    <allow eavesdrop="true"/>
    <allow own="*"/>
  </policy>
</busconfig>
"""


@pytest.fixture
def private_bus(tmp_path):
    daemon = shutil.which("dbus-daemon")
    if not daemon:
        pytest.skip("dbus-daemon not installed")
    # Unix socket paths are limited to 108 bytes, too short for pytest's tmp_path.
    bus_dir = Path(tempfile.mkdtemp(prefix="hs-"))
    config = tmp_path / "bus.conf"
    config.write_text(BUS_CONFIG.format(dir=bus_dir))
    proc = subprocess.Popen(
        [daemon, f"--config-file={config}", "--nofork", "--print-address=1"],
        stdout=subprocess.PIPE,
        text=True,
    )
    address = proc.stdout.readline().strip()
    if not address:
        proc.kill()
        pytest.skip("couldn't start a private dbus-daemon")
    yield address
    proc.terminate()
    proc.wait(5)
    shutil.rmtree(bus_dir, ignore_errors=True)


@pytest.fixture
def env(tmp_path, fake_gsr, private_bus):
    e = dict(os.environ)
    e.update(
        HOME=str(tmp_path / "home"),
        XDG_CONFIG_HOME=str(tmp_path / "home" / ".config"),
        XDG_RUNTIME_DIR=str(tmp_path / "run"),
        DBUS_SESSION_BUS_ADDRESS=private_bus,
        PATH=f"{fake_gsr.parent}{os.pathsep}{e.get('PATH', '')}",
        PYTHONPATH=os.pathsep.join(p for p in (str(SRC), e.get("PYTHONPATH")) if p),
        FAKE_GSR_MODE="ok",
        FAKE_GSR_CAPTURE="portal",
    )
    (tmp_path / "run").mkdir(mode=0o700)
    return e


def hindsight(*args, env, **kw):
    return subprocess.run(
        [sys.executable, "-m", "hindsight", *args],
        env=env,
        capture_output=True,
        text=True,
        timeout=30,
        **kw,
    )


def test_save_without_running_instance(env):
    result = hindsight("save", env=env)
    assert result.returncode == 1
    assert "isn't running" in result.stderr


def test_end_to_end(env, tmp_path):
    app = subprocess.Popen(
        [sys.executable, "-m", "hindsight"],
        env=env,
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        # Wait for the instance to come up and the buffer to start.
        deadline = time.monotonic() + 15
        while time.monotonic() < deadline:
            line = app.stderr.readline()
            if "Replay buffer running" in line or app.poll() is not None:
                break
        assert app.poll() is None, app.stderr.read()
        time.sleep(0.3)

        second = hindsight(env=env)
        assert second.returncode == 1
        assert "already running" in second.stderr

        result = hindsight("save", env=env)
        assert result.returncode == 0, result.stderr
        clip = Path(result.stdout.strip().removeprefix("Clip saved: "))
        assert clip.parent == tmp_path / "home" / "Videos" / "Hindsight"
        assert clip.is_file()
    finally:
        app.terminate()
        app.wait(10)
    assert app.returncode == 0
