# SPDX-License-Identifier: GPL-3.0-or-later
"""The library window: list model, the controller QML talks to, and the window itself."""

from __future__ import annotations

import datetime as dt
import json
import logging
from pathlib import Path

from PySide6.QtCore import (
    Property,
    QAbstractListModel,
    QByteArray,
    QModelIndex,
    QObject,
    Qt,
    QUrl,
    Signal,
    Slot,
)
from PySide6.QtGui import QDesktopServices, QFontDatabase
from PySide6.QtQml import QQmlApplicationEngine

from hindsight.library import Clip, Library, LibraryError
from hindsight.media import MediaInfo, MediaWorker
from hindsight.resources import MissingAssets, brand_dir

log = logging.getLogger(__name__)

QML_DIR = Path(__file__).resolve().parent / "qml"


# ---- display formatting (pure) ----


def format_duration(seconds: float | None) -> str:
    if seconds is None:
        return ""
    total = max(0, int(round(seconds)))
    hours, rest = divmod(total, 3600)
    minutes, secs = divmod(rest, 60)
    return f"{hours}:{minutes:02d}:{secs:02d}" if hours else f"{minutes}:{secs:02d}"


def format_size(size: int | None) -> str:
    if size is None:
        return ""
    value = float(size)
    for unit in ("B", "KB", "MB", "GB"):
        if value < 1000 or unit == "GB":
            return f"{value:.0f} {unit}" if unit == "B" else f"{value:.1f} {unit}"
        value /= 1000
    return ""


def format_when(timestamp: float, now: dt.datetime | None = None) -> str:
    when = dt.datetime.fromtimestamp(timestamp)
    now = now or dt.datetime.now()
    days = (now.date() - when.date()).days
    clock = when.strftime("%H:%M")
    if days == 0:
        return f"Today, {clock}"
    if days == 1:
        return f"Yesterday, {clock}"
    if 0 < days < 7:
        return f"{when.strftime('%A')}, {clock}"
    if when.year == now.year:
        return f"{when.day} {when.strftime('%b')}, {clock}"
    return f"{when.day} {when.strftime('%b %Y')}"


def format_resolution(width: int | None, height: int | None) -> str:
    return f"{width}×{height}" if width and height else ""


def theme_from_tokens(tokens: dict, theme: str = "dark") -> dict:
    """Brand colour tokens as a flat dict for QML: `surface-raised` -> `surfaceRaised`."""

    def camel(name: str) -> str:
        first, *rest = name.split("-")
        return first + "".join(part.capitalize() for part in rest)

    colors = {}
    for token in tokens["color"]["tokens"]:
        value = token["value"]
        colors[camel(token["name"])] = value.get(theme, next(iter(value.values()))) if isinstance(value, dict) else value
    return colors


# ---- model ----


class ClipModel(QAbstractListModel):
    ROLES = [
        "clipId",
        "title",
        "fileUrl",
        "path",
        "thumbnail",
        "duration",
        "durationSeconds",
        "size",
        "when",
        "resolution",
    ]

    countChanged = Signal()

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._clips: list[Clip] = []
        self._role_ids = {Qt.ItemDataRole.UserRole + 1 + i: name for i, name in enumerate(self.ROLES)}

    def roleNames(self) -> dict:
        return {role: QByteArray(name.encode()) for role, name in self._role_ids.items()}

    def rowCount(self, parent: QModelIndex = QModelIndex()) -> int:
        return 0 if parent.isValid() else len(self._clips)

    def data(self, index: QModelIndex, role: int = Qt.ItemDataRole.DisplayRole):
        if not index.isValid() or not 0 <= index.row() < len(self._clips):
            return None
        return self.value(self._clips[index.row()], self._role_ids.get(role, ""))

    @staticmethod
    def value(clip: Clip, name: str):
        match name:
            case "clipId":
                return clip.id
            case "title":
                return clip.title
            case "fileUrl":
                return QUrl.fromLocalFile(str(clip.path)).toString()
            case "path":
                return str(clip.path)
            case "thumbnail":
                return QUrl.fromLocalFile(str(clip.thumbnail)).toString() if clip.thumbnail else ""
            case "duration":
                return format_duration(clip.duration)
            case "durationSeconds":
                return clip.duration or 0.0
            case "size":
                return format_size(clip.size)
            case "when":
                return format_when(clip.created_at)
            case "resolution":
                return format_resolution(clip.width, clip.height)
        return None

    @Property(int, notify=countChanged)
    def count(self) -> int:
        return len(self._clips)

    def set_clips(self, clips: list[Clip]) -> None:
        self.beginResetModel()
        self._clips = list(clips)
        self.endResetModel()
        self.countChanged.emit()

    def update_clip(self, clip: Clip) -> None:
        for row, existing in enumerate(self._clips):
            if existing.id == clip.id:
                self._clips[row] = clip
                index = self.index(row)
                self.dataChanged.emit(index, index)
                return

    def row_of(self, clip_id: int) -> int:
        return next((i for i, c in enumerate(self._clips) if c.id == clip_id), -1)


# ---- controller ----


class LibraryController(QObject):
    """What QML calls. Slots return "" on success or a user-facing error."""

    statusChanged = Signal()
    clipRemoved = Signal(int)

    def __init__(self, library: Library, worker: MediaWorker, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.library = library
        self.worker = worker
        self.model = ClipModel(self)
        self._status = ""
        self._live = False
        self._hotkey = "F8"
        self._buffer_seconds = 30
        worker.infoReady.connect(self._on_info)
        worker.thumbnailReady.connect(self._on_thumbnail)

    # ---- status shown in the window ----

    def set_status(self, status: str, live: bool, hotkey: str, buffer_seconds: int) -> None:
        self._status, self._live, self._hotkey, self._buffer_seconds = status, live, hotkey, buffer_seconds
        self.statusChanged.emit()

    @Property(str, notify=statusChanged)
    def status(self) -> str:
        return self._status

    @Property(bool, notify=statusChanged)
    def live(self) -> bool:
        return self._live

    @Property(str, notify=statusChanged)
    def hotkey(self) -> str:
        return self._hotkey

    @Property(int, notify=statusChanged)
    def bufferSeconds(self) -> int:  # noqa: N802
        return self._buffer_seconds

    @Property(str, constant=True)
    def clipsFolder(self) -> str:  # noqa: N802
        home = Path.home()
        folder = self.library.clips_dir
        return "~/" + str(folder.relative_to(home)) if folder.is_relative_to(home) else str(folder)

    # ---- data ----

    def refresh(self) -> None:
        self.library.sync()
        clips = self.library.clips()
        self.model.set_clips(clips)
        for clip in clips:
            if clip.duration is None or clip.thumbnail is None or not clip.thumbnail.is_file():
                self.worker.add(clip.id, clip.path)

    def add_saved_clip(self, path: Path) -> None:
        clip = self.library.add(path)
        self.model.set_clips(self.library.clips())
        self.worker.add(clip.id, clip.path)

    def _on_info(self, clip_id: int, info: MediaInfo) -> None:
        self.library.set_info(clip_id, duration=info.duration, width=info.width, height=info.height)
        self._changed(clip_id)

    def _on_thumbnail(self, clip_id: int, path: str) -> None:
        self.library.set_thumbnail(clip_id, Path(path))
        self._changed(clip_id)

    def _changed(self, clip_id: int) -> None:
        clip = self.library.get(clip_id)
        if clip:
            self.model.update_clip(clip)

    # ---- slots ----

    @Slot()
    def reload(self) -> None:
        self.refresh()

    @Slot(int, str, result=str)
    def rename(self, clip_id: int, title: str) -> str:
        try:
            clip = self.library.rename(clip_id, title)
        except LibraryError as e:
            return str(e)
        self.model.update_clip(clip)
        return ""

    @Slot(int, result=str)
    def remove(self, clip_id: int) -> str:
        try:
            self.library.remove(clip_id)
        except LibraryError as e:
            return str(e)
        self.model.set_clips(self.library.clips())
        self.clipRemoved.emit(clip_id)
        return ""

    @Slot(int)
    def showInFolder(self, clip_id: int) -> None:  # noqa: N802
        clip = self.library.get(clip_id)
        if clip:
            self.show_in_folder(clip.path)

    @Slot()
    def openFolder(self) -> None:  # noqa: N802
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.library.clips_dir)))

    @Slot(int, result="QVariantMap")
    def clip(self, clip_id: int) -> dict:
        clip = self.library.get(clip_id)
        if clip is None:
            return {}
        return {name: ClipModel.value(clip, name) for name in ClipModel.ROLES}

    # Replaced by the app with a file-manager-aware version.
    def show_in_folder(self, path: Path) -> None:
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(path.parent)))


# ---- window ----


def load_fonts() -> list[str]:
    families = []
    try:
        tokens = json.loads((brand_dir() / "tokens.json").read_text())
    except (OSError, MissingAssets, ValueError):
        return families
    for font in tokens["type"]["fonts"]:
        font_id = QFontDatabase.addApplicationFont(str(brand_dir() / font["file"]))
        if font_id >= 0:
            families += QFontDatabase.applicationFontFamilies(font_id)
    return sorted(set(families))


def load_theme() -> dict:
    try:
        tokens = json.loads((brand_dir() / "tokens.json").read_text())
    except (OSError, MissingAssets, ValueError):
        tokens = {"color": {"tokens": []}}
    theme = theme_from_tokens(tokens)
    try:
        theme["brandDir"] = QUrl.fromLocalFile(str(brand_dir())).toString()
    except MissingAssets:
        theme["brandDir"] = ""
    return theme


class LibraryWindow(QObject):
    """Creates the QML window the first time it's shown, then reuses it."""

    def __init__(self, controller: LibraryController, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.controller = controller
        self._engine: QQmlApplicationEngine | None = None
        self.errors: list[str] = []

    @property
    def window(self):
        if self._engine is None or not self._engine.rootObjects():
            return None
        return self._engine.rootObjects()[0]

    def load(self) -> bool:
        if self._engine is not None:
            return self.window is not None
        load_fonts()
        engine = QQmlApplicationEngine(self)
        engine.warnings.connect(self._on_warnings)
        ctx = engine.rootContext()
        ctx.setContextProperty("theme", load_theme())
        ctx.setContextProperty("library", self.controller)
        ctx.setContextProperty("clips", self.controller.model)
        engine.load(QUrl.fromLocalFile(str(QML_DIR / "Library.qml")))
        self._engine = engine
        if self.window is None:
            log.error("The library window couldn't be loaded: %s", "; ".join(self.errors) or "unknown error")
            return False
        return True

    def show(self) -> None:
        if not self.load():
            return
        self.controller.refresh()
        window = self.window
        window.show()
        window.raise_()
        window.requestActivate()

    def close(self) -> None:
        """Destroy the QML side first, while the objects it binds to still exist."""
        if self._engine is not None:
            for root in self._engine.rootObjects():
                root.setProperty("visible", False)
            self._engine.deleteLater()
            self._engine = None

    def _on_warnings(self, warnings) -> None:
        for w in warnings:
            self.errors.append(w.toString())
            log.warning("QML: %s", w.toString())
