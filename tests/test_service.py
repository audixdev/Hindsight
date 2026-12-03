# SPDX-License-Identifier: GPL-3.0-or-later
import time
from pathlib import Path

from conftest import RunningApp, run_hindsight
from PySide6.QtCore import QObject, Signal

from hindsight.recorder import State
from hindsight.service import Controller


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


def test_save_without_running_instance(app_env):
    result = run_hindsight("save", env=app_env)
    assert result.returncode == 1
    assert "isn't running" in result.stderr


def test_end_to_end(app_env, tmp_path):
    # No portal on the private bus: the hotkey fails, `hindsight save` still works.
    app = RunningApp(app_env)
    try:
        assert app.wait_for("Replay buffer running"), "".join(app.log)
        assert app.wait_for("Hotkey unavailable"), "".join(app.log)
        assert "xdg-desktop-portal" in app.log[-1]
        time.sleep(0.3)

        # A second start opens the running instance's library instead.
        second = run_hindsight(env=app_env)
        assert second.returncode == 0, second.stderr
        assert "already running, so its library was opened" in second.stderr

        result = run_hindsight("save", env=app_env)
        assert result.returncode == 0, result.stderr
        clip = Path(result.stdout.strip().removeprefix("Clip saved: "))
        assert clip.parent == tmp_path / "home" / "Videos" / "Hindsight"
        assert clip.is_file()
    finally:
        assert app.stop() == 0
