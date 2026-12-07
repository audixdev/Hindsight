# SPDX-License-Identifier: GPL-3.0-or-later
"""Settings and standard paths. No Qt here, so it's easy to test.

Settings are stored as JSON in ~/.config/hindsight/settings.json. Unknown keys
are ignored and invalid values fall back to the default, so a hand-edited or
older file never stops Hindsight from starting.
"""

from __future__ import annotations

import json
import logging
import os
import re
import tempfile
from dataclasses import asdict, dataclass, field, fields, replace
from pathlib import Path

log = logging.getLogger(__name__)

CLIPS_SUBDIR = "Hindsight"

# gpu-screen-recorder accepts 2-86400 seconds for -r.
MIN_BUFFER_SECONDS = 2
MAX_BUFFER_SECONDS = 86400

QUALITIES = ("medium", "high", "very_high", "ultra")
# What the Settings page offers. Hand-edited values in between still work.
BUFFER_CHOICES = (15, 30, 60, 120, 180, 300)
FPS_CHOICES = (30, 60, 120)
DEFAULT_OUTPUT = "default_output"
DEFAULT_INPUT = "default_input"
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
    # Audio devices: gpu-screen-recorder's default_output/default_input, or a
    # PipeWire/PulseAudio device name from `--list-audio-devices`.
    desktop_audio_device: str = DEFAULT_OUTPUT
    microphone_device: str = DEFAULT_INPUT
    # The sound played when a clip is saved (or fails to save).
    sound_enabled: bool = True
    sound_volume: int = 60  # percent
    # Put clips into <save_dir>/<game>/ when Hindsight recognises the game.
    game_folders: bool = True
    # Run the replay buffer only while a game is running, and hide the parts of
    # clips where the game didn't have focus.
    only_games: bool = False
    # Command line only (--no-hotkey), never saved.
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
        if not 0 <= self.sound_volume <= 100:
            problems.append(f"Sound volume must be 0-100, not {self.sound_volume}.")
        if not self.desktop_audio_device or not self.microphone_device:
            problems.append("Audio device can't be empty.")
        return problems


# Fields that change gpu-screen-recorder's command line. Changing one of these
# restarts the replay buffer.
RECORDER_FIELDS = (
    "buffer_seconds", "fps", "quality", "codec", "container", "audio_codec",
    "desktop_audio", "microphone", "desktop_audio_device", "microphone_device",
    "show_cursor", "capture", "save_dir",
)  # fmt: skip
_NOT_SAVED = {"use_global_shortcut"}


def settings_file() -> Path:
    return config_dir() / "settings.json"


def to_json(settings: Settings) -> dict:
    data = {k: v for k, v in asdict(settings).items() if k not in _NOT_SAVED}
    data["save_dir"] = str(settings.save_dir)
    return data


def from_json(data: dict, base: Settings | None = None) -> tuple[Settings, list[str]]:
    """Settings from a JSON object, plus a list of the keys that were ignored."""
    settings = base or Settings()
    ignored = []
    types = {f.name: f.type for f in fields(Settings)}
    for key, value in data.items():
        if key not in types or key in _NOT_SAVED:
            ignored.append(key)
            continue
        if key == "save_dir":
            if not isinstance(value, str) or not value:
                ignored.append(key)
                continue
            value = Path(value).expanduser()
        elif isinstance(getattr(settings, key), bool):
            if not isinstance(value, bool):
                ignored.append(key)
                continue
        elif isinstance(getattr(settings, key), int):
            if isinstance(value, bool) or not isinstance(value, int):
                ignored.append(key)
                continue
        elif isinstance(getattr(settings, key), str) and not isinstance(value, str):
            ignored.append(key)
            continue
        candidate = replace(settings, **{key: value})
        if len(candidate.validate()) > len(settings.validate()):
            ignored.append(key)
            continue
        settings = candidate
    return settings, ignored


def load_settings(path: Path | None = None) -> Settings:
    path = path or settings_file()
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return Settings()
    except OSError as e:
        log.warning("Couldn't read %s (%s); using the defaults.", path, e.strerror or e)
        return Settings()
    try:
        data = json.loads(text)
        if not isinstance(data, dict):
            raise ValueError("not a JSON object")
    except ValueError as e:
        log.warning("%s isn't valid settings (%s); using the defaults.", path, e)
        return Settings()
    settings, ignored = from_json(data)
    if ignored:
        log.warning("Ignored invalid settings in %s: %s", path, ", ".join(sorted(ignored)))
    return settings


def save_settings(settings: Settings, path: Path | None = None) -> None:
    """Write the settings atomically. Raises OSError."""
    path = path or settings_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".settings-", suffix=".json", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(to_json(settings), f, indent=2, sort_keys=True)
            f.write("\n")
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def recorder_changed(old: Settings, new: Settings) -> bool:
    return any(getattr(old, f) != getattr(new, f) for f in RECORDER_FIELDS)
