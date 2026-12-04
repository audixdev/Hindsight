# SPDX-License-Identifier: GPL-3.0-or-later
import time
from pathlib import Path

from conftest import RunningApp, run_hindsight

from hindsight import APP_ID, notify
from hindsight.notify import Notifier, clip_saved, display_path, notify_args


def test_display_path():
    assert display_path(Path("/home/q/Videos/Hindsight"), Path("/home/q")) == "~/Videos/Hindsight"
    assert display_path(Path("/data/clips"), Path("/home/q")) == "/data/clips"


def test_clip_saved():
    n = clip_saved(Path.home() / "Videos" / "Hindsight" / "Replay 1.mp4", 30)
    assert n.summary == "Clip saved"
    assert n.body == "Last 30 s saved to ~/Videos/Hindsight"
    assert n.urls == ("file://" + str(Path.home()) + "/Videos/Hindsight/Replay%201.mp4",)
    assert dict(n.actions)[notify.SHOW_IN_FOLDER] == "Show in folder"
    assert clip_saved(Path("/x/a.mp4"), None).body == "Saved to /x"


def test_notify_args():
    n = notify.buffer_stopped("Can't start the buffer: <gpu-screen-recorder> isn't installed.")
    app, replaces, icon, summary, body, actions, hints, timeout = notify_args(n, "/icon.png")
    assert (app, replaces, icon, summary) == ("Hindsight", 0, "/icon.png", "Replay buffer stopped")
    assert body == "Can't start the buffer: &lt;gpu-screen-recorder&gt; isn't installed."
    assert actions == ["retry", "Retry"]
    assert hints["desktop-entry"] == ("s", APP_ID)
    assert hints["urgency"] == ("y", notify.URGENCY_CRITICAL)
    assert "x-kde-urls" not in hints
    assert timeout == -1


def test_notifier_shows_and_reports_actions(qapp, private_bus, notifications, wait_until):
    n = Notifier(app_icon="/icon.png", bus=private_bus)
    assert n.start()
    clicked = []
    n.show(clip_saved(Path("/clips/a.mp4"), 12), lambda key, note: clicked.append((key, note.data["path"])))
    assert wait_until(lambda: notifications.shown)
    shown = notifications.shown[0]
    assert shown["summary"] == "Clip saved"
    assert shown["hints"]["x-kde-urls"] == ("as", ["file:///clips/a.mp4"])
    wait_until(lambda: False, timeout=0.2)  # let the reply with the id arrive
    notifications.invoke(shown["id"], notify.SHOW_IN_FOLDER)
    assert wait_until(lambda: clicked)
    assert clicked == [("show", "/clips/a.mp4")]
    n.close()


def test_notifier_without_service(qapp, private_bus):
    n = Notifier(bus=private_bus)
    assert n.start()
    n.show(notify.save_failed("x"))  # no service on the bus: dropped quietly
    n.close()


def test_notifier_without_bus(qapp):
    assert not Notifier(bus="unix:path=/nonexistent/bus").start()


# ---- the whole app ----


def test_app_notifies_clip_saved(app_env, notifications, tmp_path):
    app = RunningApp(app_env)
    try:
        assert app.wait_for("Replay buffer running"), "".join(app.log)
        time.sleep(0.3)
        result = run_hindsight("save", env=app_env)
        assert result.returncode == 0, result.stderr
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline and not any(n["summary"] == "Clip saved" for n in notifications.shown):
            time.sleep(0.05)
    finally:
        app.stop()
    saved = [n for n in notifications.shown if n["summary"] == "Clip saved"]
    assert saved, notifications.shown
    clip = result.stdout.strip().removeprefix("Clip saved: ")
    assert saved[0]["hints"]["x-kde-urls"][1] == [Path(clip).as_uri()]
    assert saved[0]["body"].startswith("Last ")
    assert saved[0]["icon"].endswith("hindsight.png")


def test_app_without_tray_exits_on_fatal_error(app_env, notifications):
    app_env["FAKE_GSR_MODE"] = "crash"
    app = RunningApp(app_env)
    assert app.wait_for("keeps stopping", timeout=20), "".join(app.log)
    assert app.proc.wait(10) == 1


def test_clip_saved_mentions_the_game():
    path = Path.home() / "Videos" / "Hindsight" / "Deadlock" / "a.mp4"
    assert clip_saved(path, 30, "Deadlock").body == "Last 30 s of Deadlock saved to ~/Videos/Hindsight/Deadlock"
    assert clip_saved(path, None, "Deadlock").body == "Deadlock clip saved to ~/Videos/Hindsight/Deadlock"
