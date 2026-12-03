# SPDX-License-Identifier: GPL-3.0-or-later
import os
import stat
import sys
import time
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

FAKE_GSR = Path(__file__).resolve().parent / "fake_gsr.py"


@pytest.fixture(scope="session")
def qapp():
    from PySide6.QtCore import QCoreApplication

    return QCoreApplication.instance() or QCoreApplication([])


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
