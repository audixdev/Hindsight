# SPDX-License-Identifier: GPL-3.0-or-later
import json
from dataclasses import replace
from pathlib import Path

import pytest

from hindsight.settings import (
    Settings,
    load_settings,
    recorder_changed,
    runtime_dir,
    save_settings,
    videos_dir,
)


def test_defaults_match_the_plan(monkeypatch, tmp_path):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "cfg"))
    s = Settings()
    assert s.buffer_seconds == 30
    assert s.desktop_audio is True
    assert s.microphone is False
    assert s.save_dir == tmp_path / "Videos" / "Hindsight"
    assert s.validate() == []


def test_videos_dir_from_user_dirs(tmp_path):
    f = tmp_path / "user-dirs.dirs"
    f.write_text('# comment\nXDG_VIDEOS_DIR="$HOME/Vids"\n')
    assert videos_dir(Path("/home/a"), f) == Path("/home/a/Vids")


def test_videos_dir_absolute(tmp_path):
    f = tmp_path / "user-dirs.dirs"
    f.write_text('XDG_VIDEOS_DIR="/data/videos"\n')
    assert videos_dir(Path("/home/a"), f) == Path("/data/videos")


def test_videos_dir_ignores_home_itself(tmp_path):
    f = tmp_path / "user-dirs.dirs"
    f.write_text('XDG_VIDEOS_DIR="$HOME/"\n')
    assert videos_dir(Path("/home/a"), f) == Path("/home/a/Videos")


def test_videos_dir_missing_file(tmp_path):
    assert videos_dir(Path("/home/a"), tmp_path / "nope") == Path("/home/a/Videos")


def test_validate_catches_bad_values():
    problems = Settings(buffer_seconds=1, quality="best", container="avi").validate()
    assert len(problems) == 3


def test_runtime_dir(monkeypatch):
    monkeypatch.setenv("XDG_RUNTIME_DIR", "/run/user/1000")
    assert runtime_dir() == Path("/run/user/1000/hindsight")


# ---- saving and loading ----


def test_missing_file_gives_defaults(tmp_path):
    assert load_settings(tmp_path / "nope.json") == Settings()


def test_round_trip(tmp_path):
    path = tmp_path / "cfg" / "settings.json"
    s = replace(Settings(), buffer_seconds=120, quality="ultra", microphone=True,
                microphone_device="alsa_input.usb-mic", sound_volume=35,
                save_dir=tmp_path / "Clips")  # fmt: skip
    save_settings(s, path)
    assert load_settings(path) == s
    data = json.loads(path.read_text())
    assert data["save_dir"] == str(tmp_path / "Clips")
    assert "use_global_shortcut" not in data  # command line only
    assert [p.name for p in path.parent.iterdir()] == ["settings.json"]  # no temp files left


def test_bad_values_fall_back(tmp_path, caplog):
    path = tmp_path / "settings.json"
    path.write_text(json.dumps({
        "buffer_seconds": 60, "quality": "insane", "fps": "60", "sound_volume": 400,
        "microphone": "yes", "future_option": 1, "save_dir": "",
    }))  # fmt: skip
    s = load_settings(path)
    assert s.buffer_seconds == 60
    assert (s.quality, s.fps, s.sound_volume, s.microphone) == ("very_high", 60, 60, False)
    assert "future_option" in caplog.text and "quality" in caplog.text


def test_save_dir_expands_home(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    path = tmp_path / "settings.json"
    path.write_text('{"save_dir": "~/Clips"}')
    assert load_settings(path).save_dir == Path.home() / "Clips"


@pytest.mark.parametrize("text", ["not json", "[1, 2]", ""])
def test_broken_file_gives_defaults(tmp_path, text, caplog):
    path = tmp_path / "settings.json"
    path.write_text(text)
    assert load_settings(path) == Settings()
    assert "using the defaults" in caplog.text


def test_recorder_changed():
    s = Settings()
    assert not recorder_changed(s, replace(s, sound_volume=10, sound_enabled=False))
    assert recorder_changed(s, replace(s, buffer_seconds=60))
    assert recorder_changed(s, replace(s, microphone_device="x"))
