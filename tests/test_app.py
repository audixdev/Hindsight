# SPDX-License-Identifier: GPL-3.0-or-later
"""The app object in-process, with the fake recorder on a private bus."""

import json
import time
from dataclasses import replace
from pathlib import Path

import pytest

from hindsight.recorder import State
from hindsight.settings import Settings


class FakeSounds:
    def __init__(self):
        self.played = []
        self.config = None

    def saved(self):
        self.played.append(("saved", time.monotonic()))

    def failed(self):
        self.played.append(("failed", time.monotonic()))

    def configure(self, enabled, volume):
        self.config = (enabled, volume)

    def preview(self, volume):
        self.played.append(("preview", volume))


@pytest.fixture
def make_app(qapp, monkeypatch, tmp_path, fake_gsr, private_bus):
    monkeypatch.setenv("PATH", f"{fake_gsr.parent}:{__import__('os').environ['PATH']}")
    monkeypatch.setenv("DBUS_SESSION_BUS_ADDRESS", private_bus)
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    for var, sub in (("XDG_CONFIG_HOME", ".config"), ("XDG_DATA_HOME", ".local/share"), ("XDG_CACHE_HOME", ".cache")):
        monkeypatch.setenv(var, str(tmp_path / "home" / sub))
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path / "run"))
    monkeypatch.setenv("FAKE_GSR_CAPTURE", "portal")
    made = []

    def make(mode="ok"):
        from hindsight.app import HindsightApp

        monkeypatch.setenv("FAKE_GSR_MODE", mode)
        settings = Settings(save_dir=tmp_path / "home" / "Videos" / "Hindsight", use_global_shortcut=False)
        app = HindsightApp(qapp, settings)
        app.sounds = FakeSounds()
        app.tray = None  # no tray in the test platform; keep fatal errors from quitting
        made.append(app)
        return app

    yield make
    for app in made:
        app.stop()


def running(app, wait_until):
    app.start()
    assert wait_until(lambda: app.recorder.state == State.RUNNING)
    time.sleep(0.3)  # let the fake recorder install its signal handlers


def test_saved_sound_plays_after_the_file_exists(make_app, wait_until):
    app = make_app()
    running(app, wait_until)
    saved = []
    app.recorder.clipSaved.connect(saved.append)
    before = time.monotonic()
    app.save()
    assert app.sounds.played == []  # not on the key press itself
    assert wait_until(lambda: app.sounds.played)
    assert app.sounds.played[0][0] == "saved" and app.sounds.played[0][1] >= before
    assert Path(saved[0]).is_file()


def test_failed_save_plays_the_error_sound(make_app, wait_until):
    app = make_app("fail-save")
    running(app, wait_until)
    app.save()
    assert wait_until(lambda: app.sounds.played)
    assert [kind for kind, _ in app.sounds.played] == ["failed"]


def test_refused_save_plays_the_error_sound(make_app, wait_until):
    app = make_app()
    app.save()  # buffer not running yet
    assert [kind for kind, _ in app.sounds.played] == ["failed"]


def test_double_press_while_saving_is_silent(make_app, wait_until):
    app = make_app()
    running(app, wait_until)
    app.save()
    app.save()  # "Already saving a clip."
    assert wait_until(lambda: app.sounds.played)
    time.sleep(0.2)
    assert [kind for kind, _ in app.sounds.played] == ["saved"]


def test_apply_settings_saves_and_applies(make_app, wait_until, tmp_path):
    app = make_app()
    running(app, wait_until)
    new = replace(app.settings, buffer_seconds=60, sound_volume=25, sound_enabled=False)
    assert app.apply_settings(new) == ""
    stored = json.loads((tmp_path / "home" / ".config" / "hindsight" / "settings.json").read_text())
    assert stored["buffer_seconds"] == 60 and stored["sound_volume"] == 25
    assert app.sounds.config == (False, 25)
    assert wait_until(lambda: app.recorder.state == State.RUNNING)
    assert app.recorder.command[app.recorder.command.index("-r") + 1] == "60"
    assert app.settings_controller.values["bufferSeconds"] == 60


def test_apply_settings_new_folder(make_app, wait_until, tmp_path):
    app = make_app()
    running(app, wait_until)
    other = tmp_path / "elsewhere"
    assert app.apply_settings(replace(app.settings, save_dir=other)) == ""
    assert other.is_dir()
    assert app.library.clips_dir == other
    assert wait_until(lambda: app.recorder.state == State.RUNNING)
    assert app.recorder.command[app.recorder.command.index("-o") + 1] == str(other)


def test_apply_settings_refuses_bad_values(make_app, tmp_path):
    app = make_app()
    assert app.apply_settings(replace(app.settings, sound_volume=300)).startswith("Sound volume")
    assert app.apply_settings(replace(app.settings, save_dir=Path("relative"))) == "Pick a full folder path."
    assert not (tmp_path / "home" / ".config" / "hindsight" / "settings.json").exists()
