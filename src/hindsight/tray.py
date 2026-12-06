# SPDX-License-Identifier: GPL-3.0-or-later
"""System tray icon and menu.

On Plasma, Qt publishes QSystemTrayIcon as a StatusNotifierItem. Icons come
from assets/brand/svg/tray (22 px symbolic SVGs), recoloured to the current
palette's text colour because Qt sends Plasma pixels, not icon names.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass

from pathlib import Path

from PySide6.QtCore import QByteArray, QFileSystemWatcher, QObject, QRectF, Qt, Signal
from PySide6.QtGui import QAction, QGuiApplication, QIcon, QPainter, QPalette, QPixmap
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QMenu, QSystemTrayIcon

from hindsight import APP_NAME, __version__
from hindsight.recorder import State
from hindsight.resources import (
    MissingAssets,
    kde_text_color,
    kdeglobals_path,
    recolor_symbolic,
    tray_svg,
)

log = logging.getLogger(__name__)

ICON_SIZES = (16, 22, 24, 32, 44, 48, 64)


@dataclass(frozen=True)
class TrayView:
    icon: str  # tray icon state, as in assets/brand/svg/tray/hindsight-tray-<icon>.svg
    status: str  # first, disabled menu line
    tooltip: str
    can_save: bool
    can_retry: bool


def tray_view(state: State, *, flashing: bool, buffer_seconds: int, hotkey: str, error: str) -> TrayView:
    how = f"Press {hotkey} to save a clip." if hotkey else "Run `hindsight save` to save a clip."
    if state == State.ERROR:
        return TrayView("error", "Buffer stopped", error or "The replay buffer stopped.", False, True)
    if state == State.SAVING:
        return TrayView("saving", "Saving clip…", "Saving clip…", False, False)
    if state == State.RUNNING:
        icon = "saving" if flashing else "active"
        return TrayView(icon, f"Buffer running · {buffer_seconds} s", f"Buffer running ({buffer_seconds} s). {how}", True, False)
    if state == State.STARTING:
        return TrayView("idle", "Starting the buffer…", "Starting the replay buffer…", False, False)
    return TrayView("idle", "Buffer off", "The replay buffer is off.", False, False)


def render_icon(svg: str, color: str) -> QIcon:
    renderer = QSvgRenderer(QByteArray(recolor_symbolic(svg, color).encode()))
    icon = QIcon()
    for size in ICON_SIZES:
        pixmap = QPixmap(size, size)
        pixmap.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pixmap)
        renderer.render(painter, QRectF(0, 0, size, size))
        painter.end()
        icon.addPixmap(pixmap)
    return icon


class Tray(QObject):
    saveRequested = Signal()
    libraryRequested = Signal()
    settingsRequested = Signal()
    retryRequested = Signal()
    openFolderRequested = Signal()
    quitRequested = Signal()

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._icons: dict[tuple[str, str], QIcon] = {}
        self._view: TrayView | None = None

        self._menu = QMenu()
        self._status = self._menu.addAction("")
        self._status.setEnabled(False)
        self._menu.addSeparator()
        self._add("Open library", self.libraryRequested)
        self._save = self._add("Save clip", self.saveRequested)
        self._retry = self._add("Retry", self.retryRequested)
        self._add("Open clips folder", self.openFolderRequested)
        self._add("Settings…", self.settingsRequested)
        self._menu.addSeparator()
        version = self._menu.addAction(f"Hindsight {__version__}")
        version.setEnabled(False)
        self._add("Quit Hindsight", self.quitRequested)

        self._icon = QSystemTrayIcon(self)
        self._icon.setContextMenu(self._menu)
        self._icon.activated.connect(self._on_activated)

        # Follow light/dark switches: through Qt when KDE's platform theme is
        # loaded, and by watching kdeglobals for when it isn't.
        QGuiApplication.styleHints().colorSchemeChanged.connect(lambda _scheme: self._refresh_icon())
        self._watcher = QFileSystemWatcher(self)
        self._watch_kdeglobals()
        self._watcher.fileChanged.connect(self._on_kdeglobals_changed)

    @staticmethod
    def available() -> bool:
        return QSystemTrayIcon.isSystemTrayAvailable()

    def show(self) -> None:
        self._icon.show()

    def hide(self) -> None:
        self._icon.hide()

    def set_hotkey_label(self, hotkey: str) -> None:
        self._save.setText(f"Save clip\t{hotkey}" if hotkey else "Save clip")

    def update(self, view: TrayView) -> None:
        self._view = view
        self._status.setText(view.status)
        self._save.setEnabled(view.can_save)
        self._retry.setVisible(view.can_retry)
        self._icon.setToolTip(f"{APP_NAME}\n{view.tooltip}")
        self._refresh_icon()

    # ---- internals ----

    def _add(self, text: str, signal) -> QAction:
        action = self._menu.addAction(text)
        action.triggered.connect(lambda _checked=False: signal.emit())
        return action

    def _on_activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        # Left click opens the library.
        if reason == QSystemTrayIcon.ActivationReason.Trigger:
            self.libraryRequested.emit()

    def _watch_kdeglobals(self) -> None:
        path = str(kdeglobals_path())
        if Path(path).exists() and path not in self._watcher.files():
            self._watcher.addPath(path)

    def _on_kdeglobals_changed(self, _path: str) -> None:
        # KDE replaces the file on save, which drops the watch: add it again.
        self._watch_kdeglobals()
        self._refresh_icon()

    def _refresh_icon(self) -> None:
        if self._view is None:
            return
        color = kde_text_color() or QGuiApplication.palette().color(QPalette.ColorRole.WindowText).name()
        key = (self._view.icon, color)
        if key not in self._icons:
            try:
                svg = tray_svg(self._view.icon).read_text(encoding="utf-8")
            except (OSError, MissingAssets) as e:
                log.warning("Tray icon missing: %s", e)
                return
            self._icons[key] = render_icon(svg, color)
        self._icon.setIcon(self._icons[key])
