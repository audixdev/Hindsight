# SPDX-License-Identifier: GPL-3.0-or-later
"""Settings and standard paths. No Qt here, so it's easy to test.

Milestone 1 only uses the defaults; the Settings page (milestone 6) will load
and save them.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from pathlib import Path

CLIPS_SUBDIR = "Hindsight"

# gpu-screen-recorder accepts 2-86400 seconds for -r.
MIN_BUFFER_SECONDS = 2
MAX_BUFFER_SECONDS = 86400

QUALITIES = ("medium", "high", "very_high", "ultra")
CONTAINERS = ("mp4", "mkv")
AUDIO_CODECS = ("aac", "opus")


def _home() -> Path:
    return Path(os.environ.get("HOME") or Path.home())


def config_home() -> Path:
    return Path(os.environ.get("XDG_CONFIG_HOME") or _home() / ".config")


def config_dir() -> Path:
    return config_home() / "hindsight"


def data_dir() -> Path:
    """Where the clip library database lives."""
    return Path(os.environ.get("XDG_DATA_HOME") or _home() / ".local" / "share") / "hindsight"


def cache_dir() -> Path:
    """Thumbnails and other files that can be rebuilt."""
    return Path(os.environ.get("XDG_CACHE_HOME") or _home() / ".cache") / "hindsight"


def runtime_dir() -> Path:
    """Per-user runtime directory for small files like the save hook."""
    base = os.environ.get("XDG_RUNTIME_DIR")
    if base:
        return Path(base) / "hindsight"
    return Path(f"/tmp/hindsight-{os.getuid()}")


def videos_dir(home: Path | None = None, user_dirs_file: Path | None = None) -> Path:
    """The user's Videos folder, read from user-dirs.dirs like xdg-user-dir does."""
    home = home or _home()
    user_dirs_file = user_dirs_file or config_home() / "user-dirs.dirs"
    try:
        text = user_dirs_file.read_text(encoding="utf-8")
    except OSError:
        return home / "Videos"
    for line in text.splitlines():
        m = re.match(r'\s*XDG_VIDEOS_DIR\s*=\s*"(.*)"\s*$', line)
        if not m:
            continue
        value = m.group(1)
        if value.startswith("$HOME"):
            value = str(home) + value[len("$HOME") :]
        path = Path(value)
        # xdg-user-dirs ignores relative paths and paths equal to $HOME.
        if path.is_absolute() and path != home:
            return path
    return home / "Videos"


def default_save_dir() -> Path:
    return videos_dir() / CLIPS_SUBDIR


@dataclass(frozen=True)
class Settings:
    buffer_seconds: int = 30
    fps: int = 60
    quality: str = "very_high"
    codec: str = "h264"
    container: str = "mp4"
    # AAC rather than gpu-screen-recorder's default (Opus) so mp4 clips play
    # everywhere people share them.
    audio_codec: str = "aac"
    desktop_audio: bool = True
    microphone: bool = False
    show_cursor: bool = True
    # "auto" picks a monitor when KMS capture works and the portal otherwise.
    # Also accepts "portal", "screen" or a monitor name such as "eDP-1".
    capture: str = "auto"
    save_dir: Path = field(default_factory=default_save_dir)
    # Key suggested to the desktop the first time. After that the desktop owns
    # the binding and the user changes it in its shortcut settings.
    hotkey: str = "F8"
    use_global_shortcut: bool = True

    def validate(self) -> list[str]:
        """Return a list of problems; empty means the settings are usable."""
        problems = []
        if not MIN_BUFFER_SECONDS <= self.buffer_seconds <= MAX_BUFFER_SECONDS:
            problems.append(
                f"Buffer length must be {MIN_BUFFER_SECONDS}-{MAX_BUFFER_SECONDS} seconds, "
                f"not {self.buffer_seconds}."
            )
        if not 1 <= self.fps <= 500:
            problems.append(f"Frame rate must be 1-500, not {self.fps}.")
        if self.quality not in QUALITIES:
            problems.append(f"Unknown quality {self.quality!r}.")
        if self.container not in CONTAINERS:
            problems.append(f"Unknown container {self.container!r}.")
        if self.audio_codec not in AUDIO_CODECS:
            problems.append(f"Unknown audio codec {self.audio_codec!r}.")
        if not self.capture:
            problems.append("Capture target can't be empty.")
        return problems
