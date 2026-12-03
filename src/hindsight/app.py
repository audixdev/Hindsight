# SPDX-License-Identifier: GPL-3.0-or-later
"""The background instance: replay buffer, tray, notifications, hotkey and D-Bus service."""

from __future__ import annotations

import logging
import signal
import sys
from pathlib import Path

from PySide6.QtCore import QLoggingCategory, QObject, QTimer, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QApplication

from hindsight import APP_ID, APP_NAME, __version__, notify
from hindsight.bus import AsyncBus, BusError
from hindsight.portal import GlobalShortcuts, Shortcut
from hindsight.recorder import Recorder
from hindsight.resources import MissingAssets, app_icon_png
from hindsight.scope import ensure_own_scope
from hindsight.service import AlreadyRunning, BusUnavailable, Controller, DBusService, publish
from hindsight.settings import Settings
from hindsight.tray import Tray, tray_view

log = logging.getLogger(__name__)

SAVE_SHORTCUT = "save-clip"
SAVED_FLASH_MS = 1500  # the tray shows the "saving" icon this long after a save


def hotkey_message(triggers: dict[str, str], requested: str) -> tuple[int, str]:
    """Log level and message for the shortcut the desktop assigned."""
    trigger = triggers.get(SAVE_SHORTCUT, "")
    if not trigger:
        return logging.WARNING, (
            f"The desktop didn't assign a key for saving clips ({requested} may already be in use). "
            "Set one in System Settings > Keyboard > Shortcuts > Hindsight, "
            "or bind `hindsight save` to a key yourself."
        )
    return logging.INFO, f"Press {trigger} to save a clip."


def show_in_file_manager(bus: AsyncBus, path: Path) -> None:
    """Select the file in the file manager, or open its folder if that isn't possible."""

    def fallback(_name: str = "", _text: str = "") -> None:
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(path.parent)))

    if not bus.connected:
        fallback()
        return
    bus.call(
        "org.freedesktop.FileManager1",
        "/org/freedesktop/FileManager1",
        "org.freedesktop.FileManager1",
        "ShowItems",
        "ass",
        ([path.absolute().as_uri()], ""),
        on_error=fallback,
    )


class HindsightApp(QObject):
    """Connects the recorder to the tray, notifications and hotkey."""

    def __init__(self, app: QApplication, settings: Settings) -> None:
        super().__init__()
        self.app = app
        self.settings = settings
        self.exit_code = 0
        self.recorder = Recorder(settings, parent=self)
        self.hotkey_text = ""
        self.flashing = False

        try:
            icon = str(app_icon_png(64))
        except MissingAssets:
            icon = ""
        self.notifier = notify.Notifier(app_icon=icon, parent=self)
        self.desktop_bus = AsyncBus(parent=self)  # file manager calls

        self.tray: Tray | None = Tray(parent=self) if Tray.available() else None
        self._flash_timer = QTimer(self, singleShot=True, interval=SAVED_FLASH_MS)
        self._flash_timer.timeout.connect(self._end_flash)

        r = self.recorder
        r.stateChanged.connect(lambda _s: self.refresh())
        r.clipSaved.connect(self._on_clip_saved)
        r.saveFailed.connect(lambda msg: self.notifier.show(notify.save_failed(msg)))
        r.fatalError.connect(self._on_fatal)

        if self.tray is not None:
            self.tray.saveRequested.connect(self.save)
            self.tray.retryRequested.connect(self.retry)
            self.tray.openFolderRequested.connect(self.open_folder)
            self.tray.quitRequested.connect(lambda: self.quit(0))

        self.hotkey: GlobalShortcuts | None = None
        if settings.use_global_shortcut:
            self.hotkey = GlobalShortcuts(APP_ID, [Shortcut(SAVE_SHORTCUT, "Save a clip", settings.hotkey)], parent=self)
            self.hotkey.activated.connect(self._on_hotkey)
            self.hotkey.bound.connect(self._on_triggers)
            self.hotkey.triggersChanged.connect(self._on_triggers)
            self.hotkey.failed.connect(self._on_hotkey_failed)

    # ---- lifecycle ----

    def start(self) -> bool:
        self.notifier.start()
        try:
            self.desktop_bus.open()
        except BusError as e:
            log.debug("No desktop bus for the file manager: %s", e)
        if self.tray is not None:
            self.refresh()
            self.tray.show()
        else:
            log.warning("No system tray found, so Hindsight runs without an icon.")
        started = self.recorder.start()
        if not started and self.tray is None:
            return False  # nothing to retry from
        if self.hotkey is not None:
            self.hotkey.start()
        return True

    def stop(self) -> None:
        if self.hotkey is not None:
            self.hotkey.close()
        self.recorder.stop()
        if self.tray is not None:
            self.tray.hide()
        self.notifier.close()
        self.desktop_bus.close()

    def quit(self, code: int) -> None:
        self.exit_code = code
        self.app.quit()

    # ---- actions ----

    def save(self) -> None:
        error = self.recorder.save()
        if error:
            log.warning("Couldn't save: %s", error)
            if error != "Already saving a clip.":
                self.notifier.show(notify.save_failed(error))

    def retry(self) -> None:
        log.info("Retrying the replay buffer.")
        self.recorder.start()

    def open_folder(self) -> None:
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.settings.save_dir)))

    def refresh(self) -> None:
        if self.tray is None:
            return
        self.tray.update(
            tray_view(
                self.recorder.state,
                flashing=self.flashing,
                buffer_seconds=self.settings.buffer_seconds,
                hotkey=self.hotkey_text,
                error=self.recorder.error,
            )
        )

    # ---- events ----

    def _on_clip_saved(self, path: str) -> None:
        self.flashing = True
        self._flash_timer.start()
        self.refresh()
        self.notifier.show(notify.clip_saved(Path(path), self.recorder.buffered_seconds()), self._on_clip_action)

    def _on_clip_action(self, key: str, n: notify.Notification) -> None:
        path = Path(n.data["path"])
        if key in (notify.DEFAULT, notify.OPEN):
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))
        elif key == notify.SHOW_IN_FOLDER:
            show_in_file_manager(self.desktop_bus, path)

    def _end_flash(self) -> None:
        self.flashing = False
        self.refresh()

    def _on_fatal(self, message: str) -> None:
        self.refresh()
        if self.tray is None:
            # No icon to retry from: report it and exit.
            self.quit(1)
            return
        self.notifier.show(
            notify.buffer_stopped(message),
            lambda key, _n: self.retry() if key in (notify.RETRY, notify.DEFAULT) else None,
        )

    def _on_hotkey(self, shortcut_id: str) -> None:
        if shortcut_id == SAVE_SHORTCUT:
            self.save()

    def _on_triggers(self, triggers: dict) -> None:
        level, message = hotkey_message(triggers, self.settings.hotkey)
        log.log(level, "%s", message)
        self.hotkey_text = triggers.get(SAVE_SHORTCUT, "")
        if self.tray is not None:
            self.tray.set_hotkey_label(self.hotkey_text)
        self.refresh()
        if level >= logging.WARNING:
            self.notifier.show(notify.hotkey_problem(message))

    def _on_hotkey_failed(self, message: str) -> None:
        log.warning("Hotkey unavailable: %s `hindsight save` still works.", message)
        self.notifier.show(notify.hotkey_problem(message))


def run(settings: Settings | None = None) -> int:
    settings = settings or Settings()
    # Before any portal call: the portal reads our app ID from the systemd scope.
    ensure_own_scope(APP_ID)

    # Newer Qt registers with the portal's host registry by itself, which fails
    # ("App info not found") until the .desktop file is installed. scope.py
    # already gives us the right app ID, so that warning is only noise.
    QLoggingCategory.setFilterRules("qt.qpa.services.warning=false")
    app = QApplication.instance() or QApplication(sys.argv[:1])
    app.setApplicationName(APP_NAME)
    app.setApplicationVersion(__version__)
    app.setDesktopFileName(APP_ID)
    app.setQuitOnLastWindowClosed(False)  # lives in the tray

    hindsight = HindsightApp(app, settings)
    service = DBusService(Controller(hindsight.recorder))
    try:
        publish(service)
    except (AlreadyRunning, BusUnavailable) as e:
        log.error("%s", e)
        return 1

    # Let Python run its signal handlers while Qt's event loop is busy.
    for sig in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
        signal.signal(sig, lambda *_: hindsight.quit(0))
    tick = QTimer(interval=250)
    tick.timeout.connect(lambda: None)
    tick.start()

    log.info("%s %s started. Clips go to %s", APP_NAME, __version__, settings.save_dir)
    log.info("Run `hindsight save` to save the last %d seconds.", settings.buffer_seconds)
    if not hindsight.start():
        hindsight.stop()
        return 1
    app.exec()
    hindsight.stop()
    return hindsight.exit_code
