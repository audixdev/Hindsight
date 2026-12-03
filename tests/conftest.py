# SPDX-License-Identifier: GPL-3.0-or-later
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

TESTS = Path(__file__).resolve().parent
SRC = TESTS.parent / "src"
FAKE_GSR = TESTS / "fake_gsr.py"


@pytest.fixture(scope="session")
def qapp():
    # QApplication (offscreen) so tray icons and pixmaps can be rendered.
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


@pytest.fixture
def notifications(private_bus):
    from fake_notifications import FakeNotifications

    fake = FakeNotifications(private_bus)
    fake.start()
    assert fake.ready.wait(5)
    yield fake
    fake.stop()


@pytest.fixture
def wait_until(qapp):
    def wait(condition, timeout=5.0):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            qapp.processEvents()
            if condition():
                return True
            time.sleep(0.01)
        return condition()

    return wait


@pytest.fixture
def fake_gsr(tmp_path):
    """Path to an executable named gpu-screen-recorder that runs fake_gsr.py."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    exe = bin_dir / "gpu-screen-recorder"
    exe.write_text(f'#!/bin/sh\nexec "{sys.executable}" "{FAKE_GSR}" "$@"\n')
    exe.chmod(exe.stat().st_mode | stat.S_IXUSR)
    return exe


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
    """Address of a throwaway D-Bus session bus, so tests never touch the real one."""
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
def app_env(tmp_path, fake_gsr, private_bus):
    """Environment for running `python -m hindsight` against fakes on a private bus."""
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


def run_hindsight(*args, env):
    return subprocess.run(
        [sys.executable, "-m", "hindsight", *args],
        env=env,
        capture_output=True,
        text=True,
        timeout=30,
    )


class RunningApp:
    """`python -m hindsight` in the background, with its log collected."""

    def __init__(self, env, *args):
        self.proc = subprocess.Popen(
            [sys.executable, "-m", "hindsight", *args],
            env=env,
            stderr=subprocess.PIPE,
            text=True,
        )
        self.log: list[str] = []

    def wait_for(self, text: str, timeout: float = 15) -> bool:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if any(text in line for line in self.log):
                return True
            line = self.proc.stderr.readline()
            if not line and self.proc.poll() is not None:
                return False
            self.log.append(line)
        return False

    def stop(self) -> int:
        if self.proc.poll() is None:
            self.proc.terminate()
        self.proc.wait(10)
        return self.proc.returncode
