# SPDX-License-Identifier: GPL-3.0-or-later
"""The Settings page's controller (QML's `settings`)."""

from __future__ import annotations

import logging
import os
import shutil
import subprocess
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path

from PySide6.QtCore import Property, QObject, QProcess, Signal, Slot

from hindsight import __version__, gsr
from hindsight.settings import BUFFER_CHOICES, FPS_CHOICES, Settings

log = logging.getLogger(__name__)

# QML name -> Settings field
KEYS = {
    "bufferSeconds": "buffer_seconds",
    "quality": "quality",
    "fps": "fps",
    "capture": "capture",
    "desktopAudio": "desktop_audio",
    "desktopAudioDevice": "desktop_audio_device",
    "microphone": "microphone",
    "microphoneDevice": "microphone_device",
    "saveDir": "save_dir",
    "soundEnabled": "sound_enabled",
    "soundVolume": "sound_volume",
    "gameFolders": "game_folders",
    "onlyGames": "only_games",
}

QUALITY_LABELS = {"medium": "Medium", "high": "High", "very_high": "Very high", "ultra": "Ultra"}


def buffer_label(seconds: int) -> str:
    return f"{seconds} seconds" if seconds < 60 else f"{seconds // 60} minute" + ("s" if seconds >= 120 else "")


def choices(values, current, label) -> list[dict]:
    """Options for a combo box. A hand-edited value that isn't one of the
    choices is kept, so opening Settings never changes it by itself."""
    items = [{"value": v, "label": label(v)} for v in values]
    if current not in values:
        items.append({"value": current, "label": label(current)})
    return items


def shortcut_settings_command(which: Callable[[str], str | None] = shutil.which) -> list[str] | None:
    """How to open the desktop's keyboard shortcut settings, if we know one."""
    if which("systemsettings"):
        return ["systemsettings", "kcm_keys"]
    if which("kcmshell6"):
        return ["kcmshell6", "kcm_keys"]
    return None


def writable_folder_problem(path: Path) -> str | None:
    if not path.is_absolute():
        return "Pick a full folder path."
    try:
        path.mkdir(parents=True, exist_ok=True)
    except OSError as e:
        return f"Can't use {path}: {e.strerror or e}"
    if not os.access(path, os.W_OK | os.X_OK):
        return f"Hindsight can't write to {path}."
    return None


def _run(command: list[str]) -> str:
    try:
        return subprocess.run(command, capture_output=True, text=True, timeout=10, check=False).stdout
    except (OSError, subprocess.TimeoutExpired) as e:
        log.warning("Couldn't run %s: %s", command[0], e)
        return ""


class SettingsController(QObject):
    changed = Signal()
    devicesChanged = Signal()
    hotkeyChanged = Signal()

    def __init__(
        self,
        settings: Settings,
        apply: Callable[[Settings], str],
        *,
        preview_sound: Callable[[int], None] = lambda _volume: None,
        run: Callable[[list[str]], str] = _run,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._settings = settings
        self._apply = apply
        self._preview = preview_sound
        self._run = run
        self._hotkey = ""
        self._outputs: list[dict] = []
        self._inputs: list[dict] = []
        self._captures: list[dict] = []

    # ---- state from the app ----

    def set_settings(self, settings: Settings) -> None:
        self._settings = settings
        self.changed.emit()

    def set_hotkey(self, text: str) -> None:
        self._hotkey = text
        self.hotkeyChanged.emit()

    # ---- what QML reads ----

    @Property("QVariantMap", notify=changed)
    def values(self) -> dict:
        s = self._settings
        data = {qml: getattr(s, field) for qml, field in KEYS.items()}
        data["saveDir"] = str(s.save_dir)
        home = Path.home()
        data["saveDirShort"] = (
            "~/" + str(s.save_dir.relative_to(home)) if s.save_dir.is_relative_to(home) else str(s.save_dir)
        )
        return data

    @Property("QVariantList", notify=changed)
    def bufferChoices(self) -> list:  # noqa: N802
        return choices(BUFFER_CHOICES, self._settings.buffer_seconds, buffer_label)

    @Property("QVariantList", notify=changed)
    def qualityChoices(self) -> list:  # noqa: N802
        return choices(tuple(QUALITY_LABELS), self._settings.quality, lambda q: QUALITY_LABELS.get(q, q))

    @Property("QVariantList", notify=changed)
    def fpsChoices(self) -> list:  # noqa: N802
        return choices(FPS_CHOICES, self._settings.fps, lambda f: f"{f} fps")

    @Property("QVariantList", notify=devicesChanged)
    def outputs(self) -> list:
        return self._with_current(self._outputs, self._settings.desktop_audio_device, "Default output")

    @Property("QVariantList", notify=devicesChanged)
    def inputs(self) -> list:
        return self._with_current(self._inputs, self._settings.microphone_device, "Default microphone")

    @Property("QVariantList", notify=devicesChanged)
    def captures(self) -> list:
        items = list(self._captures) or [{"value": "auto", "label": "Automatic"}]
        current = self._settings.capture
        if all(i["value"] != current for i in items):
            items.append({"value": current, "label": f"{current} (not connected)"})
        return items

    @Property(str, notify=hotkeyChanged)
    def hotkey(self) -> str:
        return self._hotkey

    @Property(str, constant=True)
    def version(self) -> str:
        return __version__

    @Property(bool, constant=True)
    def canChangeShortcut(self) -> bool:  # noqa: N802
        return shortcut_settings_command() is not None

    @staticmethod
    def _with_current(devices: list[dict], current: str, default_label: str) -> list:
        items = [d if not d["value"].startswith("default_") else {**d, "label": default_label} for d in devices]
        if not items:
            items = [{"value": current, "label": default_label if current.startswith("default_") else current}]
        if all(i["value"] != current for i in items):
            items.append({"value": current, "label": f"{current} (not connected)"})
        return items

    # ---- actions ----

    @Slot(str, "QVariant", result=str)
    def set(self, key: str, value) -> str:  # noqa: A003
        field = KEYS.get(key)
        if field is None:
            return f"Unknown setting {key}."
        current = getattr(self._settings, field)
        if field == "save_dir":
            value = Path(str(value)).expanduser()
        elif isinstance(current, bool):
            value = bool(value)
        elif isinstance(current, int):
            try:
                value = int(value)
            except (TypeError, ValueError):
                return "That isn't a number."
        else:
            value = str(value)
        if value == current:
            return ""
        error = self._apply(replace(self._settings, **{field: value}))
        if error:
            self.changed.emit()  # put the control back to the stored value
        return error

    @Slot()
    def refreshDevices(self) -> None:  # noqa: N802
        found = gsr.find_recorder()
        if found:
            binary = found.prefix
            outputs, inputs = gsr.parse_audio_devices(self._run([*binary, "--list-audio-devices"]))
            self._outputs = [{"value": d.name, "label": d.label} for d in outputs]
            self._inputs = [{"value": d.name, "label": d.label} for d in inputs]
            options = gsr.parse_capture_options(self._run([*binary, "--info"]))
        else:
            options = gsr.CaptureOptions()
        self._captures = [{"value": "auto", "label": "Automatic"}]
        self._captures += [{"value": m, "label": f"Monitor {m}"} for m in options.monitors]
        if options.portal:
            self._captures.append({"value": "portal", "label": "Ask the desktop (portal)"})
        self.devicesChanged.emit()

    @Slot(result=str)
    def chooseFolder(self) -> str:  # noqa: N802
        from PySide6.QtWidgets import QFileDialog

        folder = QFileDialog.getExistingDirectory(None, "Choose where clips are saved", str(self._settings.save_dir))
        if not folder:
            return ""
        return self.set("saveDir", folder)

    @Slot(result=str)
    def changeShortcut(self) -> str:  # noqa: N802
        command = shortcut_settings_command()
        if command is None:
            return "Open your desktop's keyboard shortcut settings and look for Hindsight."
        result = QProcess.startDetached(command[0], command[1:])
        ok = result[0] if isinstance(result, tuple) else bool(result)
        return "" if ok else f"Couldn't open {command[0]}."

    @Slot(int)
    def testSound(self, volume: int) -> None:  # noqa: N802
        self._preview(volume)
