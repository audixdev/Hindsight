# SPDX-License-Identifier: GPL-3.0-or-later
from pathlib import Path

from hindsight.settings import Settings, runtime_dir, videos_dir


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
