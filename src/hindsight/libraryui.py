# SPDX-License-Identifier: GPL-3.0-or-later
"""The library window: list model, the controller QML talks to, and the window itself."""

from __future__ import annotations

import datetime as dt
import json
import logging
import re
from pathlib import Path

import shiboken6
from PySide6.QtCore import (
    QMimeData,
    Property,
    QAbstractListModel,
    QByteArray,
    QMetaObject,
    QModelIndex,
    QObject,
    Qt,
    QUrl,
    Signal,
    Slot,
)
from PySide6.QtGui import QDesktopServices, QFontDatabase, QGuiApplication
from PySide6.QtQml import QQmlApplicationEngine

from hindsight import export, filetransfer
from hindsight.export import ExportError, ExportJob, Exporter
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


def qml_color(value: str) -> str:
    """CSS `rgba(r,g,b,a)` -> Qt's `#AARRGGBB`; QML can't read rgba() strings."""
    m = re.fullmatch(r"\s*rgba?\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*(?:,\s*([\d.]+)\s*)?\)\s*", value)
    if not m:
        return value
    r, g, b = (int(m.group(i)) for i in (1, 2, 3))
    a = round(float(m.group(4)) * 255) if m.group(4) is not None else 255
    return f"#{a:02X}{r:02X}{g:02X}{b:02X}"


def theme_from_tokens(tokens: dict, theme: str = "dark") -> dict:
    """Brand colour tokens as a flat dict for QML: `surface-raised` -> `surfaceRaised`."""

    def camel(name: str) -> str:
        first, *rest = name.split("-")
        return first + "".join(part.capitalize() for part in rest)

    colors = {}
    for token in tokens["color"]["tokens"]:
        value = token["value"]
        value = value.get(theme, next(iter(value.values()))) if isinstance(value, dict) else value
        colors[camel(token["name"])] = qml_color(value)
    return colors


# ---- search and sort (pure) ----

# (id, label); the first is the default.
SORTS = [
    ("newest", "Newest first"),
    ("oldest", "Oldest first"),
    ("largest", "Largest first"),
    ("longest", "Longest first"),
]
SORT_IDS = {sort_id for sort_id, _ in SORTS}


def matches(clip: Clip, query: str) -> bool:
    """Every word of the query is in the clip's name, game or note (any case)."""
    haystack = " ".join((clip.title, clip.game or "", clip.note)).casefold()
    return all(word in haystack for word in query.casefold().split())


def select_clips(
    clips: list[Clip], *, query: str = "", game: str = "", favourites: bool = False, sort: str = "newest"
) -> list[Clip]:
    """The clips the grid shows, in order. Clips whose size or length isn't
    known yet go last; ties are newest first."""
    shown = [
        c
        for c in clips
        if (not game or c.game == game) and (not favourites or c.favourite) and matches(c, query)
    ]
    shown.sort(key=lambda c: (c.created_at, c.id), reverse=sort != "oldest")
    if sort == "largest":
        shown.sort(key=lambda c: -(c.size or 0) if c.size is not None else 1)
    elif sort == "longest":
        shown.sort(key=lambda c: -(c.duration or 0) if c.duration is not None else 1)
    return shown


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
        "game",
        "favourite",
        "note",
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
            case "game":
                return clip.game or ""
            case "favourite":
                return clip.favourite
            case "note":
                return clip.note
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
    gamesChanged = Signal()
    filterChanged = Signal()
    folderChanged = Signal()
    clipRemoved = Signal(int)
    exportChanged = Signal()
    # kind ("trim"/"share"), path, file URL, size text; for a trim also the new clip's id
    exportFinished = Signal(str, str, str, str, int)
    exportFailed = Signal(str)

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
        self._game_filter = ""
        self._query = ""
        self._sort = SORTS[0][0]
        self._favourites_only = False
        self._total = 0
        self._export_clip_id = -1
        self.exporter = Exporter(self)
        self._clipboard_url: QUrl | None = None
        self.transfers = filetransfer.FileTransfer()
        self._export_progress = 0.0
        self._export_kind = ""
        self.exporter.progress.connect(self._on_export_progress)
        self.exporter.busyChanged.connect(lambda _busy: self.exportChanged.emit())
        self.exporter.finished.connect(self._on_export_finished)
        self.exporter.failed.connect(self.exportFailed)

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

    @Property(str, notify=folderChanged)
    def clipsFolder(self) -> str:  # noqa: N802
        home = Path.home()
        folder = self.library.clips_dir
        return "~/" + str(folder.relative_to(home)) if folder.is_relative_to(home) else str(folder)

    # ---- data ----

    # ---- games ----

    @Property("QVariantList", notify=gamesChanged)
    def games(self) -> list:
        return self.library.games()

    @Property(str, notify=gamesChanged)
    def gameFilter(self) -> str:  # noqa: N802
        return self._game_filter

    @Property(int, notify=gamesChanged)
    def totalCount(self) -> int:  # noqa: N802
        return self._total

    @Slot(str)
    def setGameFilter(self, game: str) -> None:  # noqa: N802
        """Show one game's clips ("" for all)."""
        self._game_filter = game
        self._show()

    # ---- search, favourites and sort ----

    @Property(str, notify=filterChanged)
    def query(self) -> str:
        return self._query

    @Slot(str)
    def setQuery(self, query: str) -> None:  # noqa: N802
        if query != self._query:
            self._query = query
            self._show()

    @Property(bool, notify=filterChanged)
    def favouritesOnly(self) -> bool:  # noqa: N802
        return self._favourites_only

    @Slot(bool)
    def setFavouritesOnly(self, on: bool) -> None:  # noqa: N802
        self._favourites_only = on
        self._show()

    @Property(str, notify=filterChanged)
    def sort(self) -> str:
        return self._sort

    @Property("QVariantList", constant=True)
    def sorts(self) -> list:
        return [{"value": sort_id, "label": label} for sort_id, label in SORTS]

    @Slot(str)
    def setSort(self, sort: str) -> None:  # noqa: N802
        if sort in SORT_IDS:
            self._sort = sort
            self._show()

    @Property(bool, notify=filterChanged)
    def filtered(self) -> bool:
        """Whether the grid shows fewer than all clips."""
        return bool(self._game_filter or self._query.strip() or self._favourites_only)

    @Slot()
    def clearFilters(self) -> None:  # noqa: N802
        self._game_filter, self._query, self._favourites_only = "", "", False
        self._show()

    def _show(self) -> None:
        """Refill the grid from the library, applying the filters and the sort."""
        clips = self.library.clips()
        self._total = len(clips)
        if self._game_filter and self._game_filter not in self.library.games():
            self._game_filter = ""  # its last clip is gone
        self.model.set_clips(
            select_clips(
                clips,
                query=self._query,
                game=self._game_filter,
                favourites=self._favourites_only,
                sort=self._sort,
            )
        )
        self.gamesChanged.emit()
        self.filterChanged.emit()

    def refresh(self) -> None:
        self.library.sync()
        self._show()
        clips = self.library.clips()
        for clip in clips:
            if clip.duration is None or clip.thumbnail is None or not clip.thumbnail.is_file():
                self.worker.add(clip.id, clip.path)

    def set_clips_dir(self, folder: Path) -> None:
        """Point the library at another clips folder (Settings)."""
        self.library.clips_dir = folder
        self.library.rename_replays()
        self.folderChanged.emit()
        self.refresh()

    def add_saved_clip(self, path: Path, game: str | None = None) -> None:
        clip = self.library.add(path, game=game)
        self._show()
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

    @Slot(int, bool, result=str)
    def setFavourite(self, clip_id: int, favourite: bool) -> str:  # noqa: N802
        """Star or unstar. The clip stays in view until the filters change,
        so an accidental unstar in Favourites can be undone."""
        try:
            clip = self.library.set_favourite(clip_id, favourite)
        except LibraryError as e:
            return str(e)
        self.model.update_clip(clip)
        return ""

    @Slot(int, str, result=str)
    def setNote(self, clip_id: int, note: str) -> str:  # noqa: N802
        try:
            clip = self.library.set_note(clip_id, note)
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
        self._show()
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

    # ---- trimming and sharing ----

    @Property(bool, notify=exportChanged)
    def exporting(self) -> bool:
        return self.exporter.busy

    @Property(float, notify=exportChanged)
    def exportProgress(self) -> float:  # noqa: N802
        return self._export_progress

    @Property(str, notify=exportChanged)
    def exportKind(self) -> str:  # noqa: N802
        return self._export_kind

    @Slot(result="QVariantList")
    def sharePresets(self) -> list:  # noqa: N802
        return [{"id": p.id, "label": p.label, "detail": p.detail} for p in export.PRESETS]

    @Slot(int, int, int, result=str)
    def trim(self, clip_id: int, start_ms: int, end_ms: int) -> str:
        return self._start_export("trim", clip_id, export.TRIM, start_ms, end_ms)

    @Slot(int, str, int, int, result=str)
    def share(self, clip_id: int, preset_id: str, start_ms: int, end_ms: int) -> str:
        preset = export.PRESETS_BY_ID.get(preset_id)
        if preset is None:
            return "Unknown export preset."
        return self._start_export("share", clip_id, preset, start_ms, end_ms)

    @Slot()
    def cancelExport(self) -> None:  # noqa: N802
        self.exporter.cancel()

    @Slot(str, result=str)
    def copyFile(self, path: str) -> str:  # noqa: N802
        """Put the file on the clipboard, for pasting into a file manager or chat."""
        if not Path(path).is_file():
            return "The file is gone."
        url = QUrl.fromLocalFile(path)
        data = QMimeData()
        data.setUrls([url])
        # GTK file managers read this one.
        data.setData("x-special/gnome-copied-files", f"copy\n{url.toString()}".encode())
        # Sandboxed apps (Flatpak Discord) can't read the path; they use this key.
        key = self.transfers.key_for(Path(path))
        if key:
            for mime in filetransfer.MIME_TYPES:
                data.setData(mime, key.encode())
        QGuiApplication.clipboard().setMimeData(data)
        self._clipboard_url = url
        return ""

    def release_clipboard(self) -> None:
        """Call before quitting. If our file is still on the clipboard, PySide
        crashes while destroying the QApplication. Klipper keeps its own copy."""
        if self._clipboard_url is None:
            return
        clipboard = QGuiApplication.clipboard()
        current = clipboard.mimeData()
        # Only clear it if it still holds our file, not something copied since.
        if clipboard.ownsClipboard() or (current is not None and self._clipboard_url in current.urls()):
            clipboard.clear()
        self._clipboard_url = None

    @Slot(str, result="QVariantMap")
    def dragData(self, path: str) -> dict:  # noqa: N802
        """MIME data for dragging the file out of Hindsight (QML's Drag.mimeData)."""
        # text/uri-list must be percent-encoded (RFC 2483); spaces break receivers.
        data = {"text/uri-list": Path(path).absolute().as_uri() + "\r\n"}
        key = self.transfers.key_for(Path(path)) if Path(path).is_file() else ""
        if key:
            for mime in filetransfer.MIME_TYPES:
                data[mime] = key
        return data

    @Slot(str)
    def showFile(self, path: str) -> None:  # noqa: N802
        self.show_in_folder(Path(path))

    def _start_export(self, kind: str, clip_id: int, preset: export.Preset, start_ms: int, end_ms: int) -> str:
        clip = self.library.get(clip_id)
        if clip is None:
            return "That clip is no longer in the library."
        if not clip.path.is_file():
            return "The clip's file is gone. It may have been moved or deleted."
        try:
            selection = export.clamp_range(start_ms / 1000, end_ms / 1000, clip.duration)
            if not selection.end:
                return "Hindsight doesn't know this clip's length yet. Try again in a moment."
            from hindsight.recorder import MiB, disk_space_problem

            problem = disk_space_problem(self.library.clips_dir, max(64 * MiB, 2 * (clip.size or 0)))
            if problem:
                return problem
            dst = export.output_path(preset, clip.title, self.library.clips_dir, clip.path.parent)
            self._export_kind = kind
            self._export_clip_id = clip_id
            self._export_progress = 0.0
            self.exporter.start(ExportJob(kind, clip.path, dst, selection, preset, clip_id))
        except ExportError as e:
            return str(e)
        self.exportChanged.emit()
        return ""

    def _on_export_progress(self, fraction: float) -> None:
        self._export_progress = fraction
        self.exportChanged.emit()

    def _on_export_finished(self, kind: str, path: str, size: int) -> None:
        new_id = -1
        if kind == "trim":
            source = self.library.get(self._export_clip_id)
            clip = self.library.add(Path(path), game=source.game if source else None)
            self._show()
            self.worker.add(clip.id, clip.path)
            new_id = clip.id
        self.exportFinished.emit(kind, path, QUrl.fromLocalFile(path).toString(), export.format_bytes(size), new_id)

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

    def __init__(self, controller: LibraryController, settings=None, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.controller = controller
        if settings is None:  # a window without a running app (tests)
            from hindsight.settings import Settings
            from hindsight.settingsui import SettingsController

            settings = SettingsController(Settings(), apply=lambda _s: "", parent=self)
        self.settings = settings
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
        ctx.setContextProperty("settings", self.settings)
        engine.load(QUrl.fromLocalFile(str(QML_DIR / "Library.qml")))
        self._engine = engine
        if self.window is None:
            log.error("The library window couldn't be loaded: %s", "; ".join(self.errors) or "unknown error")
            return False
        return True

    def show(self, page: str = "library") -> None:
        if not self.load():
            return
        self.controller.refresh()
        window = self.window
        if page == "settings":
            QMetaObject.invokeMethod(window, "openSettings")
        window.show()
        window.raise_()
        window.requestActivate()

    def close(self) -> None:
        """Destroy the QML side first, while the objects it binds to still exist."""
        if self._engine is not None:
            for root in self._engine.rootObjects():
                root.setProperty("visible", False)
            # Delete now, not with deleteLater(): Python may destroy the
            # controller before a deferred delete runs, and every binding
            # would then report "null".
            shiboken6.delete(self._engine)
            self._engine = None

    def _on_warnings(self, warnings) -> None:
        for w in warnings:
            self.errors.append(w.toString())
            log.warning("QML: %s", w.toString())
