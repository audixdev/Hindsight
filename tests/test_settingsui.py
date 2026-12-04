# SPDX-License-Identifier: GPL-3.0-or-later
from pathlib import Path

import pytest

from hindsight import gsr
from hindsight.settings import Settings
from hindsight.settingsui import (
    SettingsController,
    buffer_label,
    choices,
    shortcut_settings_command,
    writable_folder_problem,
)
from test_gsr import AUDIO_DEVICES, INFO


@pytest.fixture
def ctl(qapp, tmp_path):
    applied = []

    def apply(new):
        if new.buffer_seconds == 999:
            return "Nope."
        applied.append(new)
        c.set_settings(new)
        return ""

    previews = []

    def run(cmd):
        return AUDIO_DEVICES if "--list-audio-devices" in cmd else INFO

    c = SettingsController(Settings(save_dir=tmp_path / "clips"), apply, preview_sound=previews.append, run=run)
    c.applied, c.previews = applied, previews
    return c


def test_values(ctl, tmp_path):
    v = ctl.values
    assert v["bufferSeconds"] == 30 and v["quality"] == "very_high" and v["soundEnabled"] is True
    assert v["saveDir"] == str(tmp_path / "clips")


def test_set_applies_a_copy(ctl):
    assert ctl.set("bufferSeconds", 60.0) == ""  # QML numbers arrive as floats
    assert ctl.set("microphone", True) == ""
    assert ctl.set("soundVolume", 35) == ""
    assert [(s.buffer_seconds, s.microphone, s.sound_volume) for s in ctl.applied][-1] == (60, True, 35)
    assert ctl.set("bufferSeconds", 60) == ""  # unchanged: not applied again
    assert len(ctl.applied) == 3


def test_set_errors(ctl):
    changed = []
    ctl.changed.connect(lambda: changed.append(1))
    assert ctl.set("bufferSeconds", 999) == "Nope."
    assert changed  # the page snaps back to the stored value
    assert ctl.set("nope", 1) == "Unknown setting nope."
    assert ctl.set("soundVolume", "loud") == "That isn't a number."


def test_folder_is_a_path(ctl, tmp_path):
    assert ctl.set("saveDir", str(tmp_path / "other")) == ""
    assert ctl.applied[-1].save_dir == tmp_path / "other"


def test_choices_keep_hand_edited_values():
    assert [c["value"] for c in choices((15, 30), 45, buffer_label)] == [15, 30, 45]
    assert buffer_label(30) == "30 seconds" and buffer_label(60) == "1 minute" and buffer_label(300) == "5 minutes"


def test_devices(ctl, monkeypatch):
    monkeypatch.setattr("hindsight.gsr.find_recorder", lambda: gsr.RecorderCommand(["gpu-screen-recorder"]))
    ctl.refreshDevices()
    assert [o["label"] for o in ctl.outputs] == ["Default output", "Monitor of Ryzen HD Audio Controller Headphones"]
    assert ctl.inputs[0] == {"value": "default_input", "label": "Default microphone"}
    assert [c["value"] for c in ctl.captures] == ["auto", "eDP-1", "portal"]


def test_unplugged_device_stays_listed(ctl, monkeypatch):
    monkeypatch.setattr("hindsight.gsr.find_recorder", lambda: gsr.RecorderCommand(["gpu-screen-recorder"]))
    ctl.set("microphoneDevice", "alsa_input.usb-headset")
    ctl.refreshDevices()
    assert ctl.inputs[-1] == {"value": "alsa_input.usb-headset", "label": "alsa_input.usb-headset (not connected)"}


def test_test_sound(ctl):
    ctl.testSound(70)
    assert ctl.previews == [70]


def test_shortcut_command():
    assert shortcut_settings_command(lambda n: "/x" if n == "systemsettings" else None) == ["systemsettings", "kcm_keys"]
    assert shortcut_settings_command(lambda n: "/x" if n == "kcmshell6" else None) == ["kcmshell6", "kcm_keys"]
    assert shortcut_settings_command(lambda n: None) is None


def test_writable_folder_problem(tmp_path):
    assert writable_folder_problem(tmp_path / "new" / "clips") is None
    assert (tmp_path / "new" / "clips").is_dir()
    assert writable_folder_problem(Path("relative")) == "Pick a full folder path."
    locked = tmp_path / "locked"
    locked.mkdir(mode=0o500)
    problem = writable_folder_problem(locked)
    assert problem is None or "can't write" in problem  # root ignores file modes
