# SPDX-License-Identifier: GPL-3.0-or-later
"""The background instance: replay buffer, tray, library, notifications, hotkey, D-Bus service."""

from __future__ import annotations

import logging
import signal
import sys
from pathlib import Path

from PySide6.QtCore import QLoggingCategory, QObject, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QApplication

from hindsight import APP_ID, APP_NAME, __version__, games, graphics, notify
from hindsight.gamedetect import GameDetector
from hindsight.bus import AsyncBus, BusError
from hindsight.library import Library, LibraryError
from hindsight.libraryui import LibraryController, LibraryWindow
from hindsight.media import MediaWorker
from hindsight.portal import GlobalShortcuts, Shortcut
from hindsight.recorder import Recorder, State
from hindsight.resources import MissingAssets, app_icon_png
from hindsight.scope import ensure_own_scope
from hindsight.service import (
    BUS_NAME,
    INTERFACE,
    OBJECT_PATH,
    AlreadyRunning,
    BusUnavailable,
    Client,
    ClientError,
    Controller,
    DBusService,
    publish,
)
from hindsight.settings import Settings, cache_dir, data_dir, load_settings, runtime_dir, save_settings
from hindsight.settingsui import SettingsController, writable_folder_problem
from hindsight.sounds import SaveSounds
from hindsight.tray import Tray, tray_view

log = logging.getLogger(__name__)

SAVE_SHORTCUT = "save-clip"
SAVED_FLASH_MS = 1500  # the tray shows the "saving" icon this long after a save
GAME_WAIT_MS = 1000  # longest a saved clip waits for game detection (it takes ~15 ms)
_DETECTING = object()


def move_to_game_folder(path: Path, save_dir: Path, game: str) -> Path:
    """Move a freshly saved clip into <save_dir>/<game>/. Returns where it ended up."""
    folder = save_dir / games.folder_name(game)
    try:
        folder.mkdir(parents=True, exist_ok=True)
    except OSError as e:
        log.warning("Couldn't create the game folder %s: %s", folder, e.strerror or e)
        return path
    target = folder / path.name
    n = 2
    while target.exists():
        target = folder / f"{path.stem} ({n}){path.suffix}"
        n += 1
    try:
        path.rename(target)
    except OSError as e:
        log.warning("Couldn't move the clip into %s: %s", folder, e.strerror or e)
        return path
    return target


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

    clipStored = Signal(str)  # a saved clip's final path (after any move into a game folder)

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
        self.sounds = SaveSounds(enabled=settings.sound_enabled, volume=settings.sound_volume, parent=self)
        self.settings_controller = SettingsController(
            settings, self.apply_settings, preview_sound=self.sounds.preview, parent=self
        )

        # Clip library
        self.library: Library | None = None
        self.library_window: LibraryWindow | None = None
        self.library_controller: LibraryController | None = None
        try:
            self.library = Library(data_dir() / "library.db", settings.save_dir)
        except (LibraryError, OSError) as e:
            log.error("The clip library is off: %s", e)
        if self.library is not None:
            self.library.rename_replays()  # older clips named Replay_… by gpu-screen-recorder
            worker = MediaWorker(cache_dir() / "thumbnails", parent=self)
            self.library_controller = LibraryController(self.library, worker, parent=self)
            self.library_controller.show_in_folder = lambda path: show_in_file_manager(self.desktop_bus, path)
            self.library_window = LibraryWindow(self.library_controller, self.settings_controller, parent=self)

        self.detector = GameDetector(
            service=BUS_NAME,
            object_path=OBJECT_PATH,
            interface=INTERFACE,
            script_dir=runtime_dir() / "kwin",
            steam=games.SteamLibrary(games.steam_roots(Path.home())),
            parent=self,
        )
        self._game = None  # _DETECTING, a Game, or None
        self._saved_path: Path | None = None
        self._game_timer = QTimer(self, singleShot=True, interval=GAME_WAIT_MS)
        self._game_timer.timeout.connect(self._game_timed_out)

        self.tray: Tray | None = Tray(parent=self) if Tray.available() else None
        self._flash_timer = QTimer(self, singleShot=True, interval=SAVED_FLASH_MS)
        self._flash_timer.timeout.connect(self._end_flash)

        r = self.recorder
        r.stateChanged.connect(lambda _s: self.refresh())
        # The sound first: it's the instant "got it". play() doesn't wait for anything.
        r.clipSaved.connect(lambda _path: self.sounds.saved())
        r.clipSaved.connect(self._on_clip_saved)
        r.saveFailed.connect(lambda _msg: self.sounds.failed())
        r.saveFailed.connect(lambda msg: self.notifier.show(notify.save_failed(msg)))
        r.fatalError.connect(self._on_fatal)

        if self.tray is not None:
            self.tray.saveRequested.connect(self.save)
            self.tray.libraryRequested.connect(self.show_library)
            self.tray.settingsRequested.connect(self.show_settings)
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
        self.detector.start()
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
        self.detector.close()
        if self.hotkey is not None:
            self.hotkey.close()
        if self.library_window is not None:
            self.library_window.close()
        if self.library_controller is not None:
            self.library_controller.worker.stop()
            self.library_controller.exporter.cancel()
            self.library_controller.release_clipboard()
            self.library_controller.transfers.close()
        if self.library is not None:
            self.library.close()
            self.library = None
        self.recorder.stop()
        if self.tray is not None:
            self.tray.hide()
        self.notifier.close()
        self.desktop_bus.close()

    def quit(self, code: int) -> None:
        self.exit_code = code
        self.app.quit()

    # ---- actions ----

    def save(self) -> str | None:
        """Save a clip (hotkey, tray, `hindsight save`). Returns an error message or None."""
        error = self.recorder.save()
        if error:
            log.warning("Couldn't save: %s", error)
            if error != "Already saving a clip.":
                self.sounds.failed()
                self.notifier.show(notify.save_failed(error))
            return error
        # Which game? Asked now, while the game still has focus; it's back
        # long before the recorder has written the file.
        self._game = _DETECTING
        self._saved_path = None
        self.detector.detect(self._on_game)
        return None

    def apply_settings(self, new: Settings) -> str:
        """Save and apply settings from the Settings page. Returns an error message or ""."""
        problems = new.validate()
        if problems:
            return problems[0]
        if new.save_dir != self.settings.save_dir:
            problem = writable_folder_problem(new.save_dir)
            if problem:
                return problem
        try:
            save_settings(new)
        except OSError as e:
            return f"Couldn't save the settings: {e.strerror or e}"
        old, self.settings = self.settings, new
        self.settings_controller.set_settings(new)
        self.sounds.configure(new.sound_enabled, new.sound_volume)
        self.recorder.apply(new)  # restarts the buffer if needed; the page says so
        if new.save_dir != old.save_dir and self.library_controller is not None:
            self.library_controller.set_clips_dir(new.save_dir)
        self.refresh()
        return ""

    def show_settings(self) -> None:
        if self.library_window is None:
            self.notifier.show(notify.Notification("Settings aren't available", "See Hindsight's log for why."))
            return
        self.library_window.show("settings")

    def retry(self) -> None:
        log.info("Retrying the replay buffer.")
        self.recorder.start()

    def show_library(self) -> None:
        if self.library_window is None:
            self.notifier.show(notify.Notification("The clip library is off", "See Hindsight's log for why."))
            return
        self.library_window.show()

    def open_folder(self) -> None:
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.settings.save_dir)))

    def refresh(self) -> None:
        view = tray_view(
            self.recorder.state,
            flashing=self.flashing,
            buffer_seconds=self.settings.buffer_seconds,
            hotkey=self.hotkey_text,
            error=self.recorder.error,
        )
        if self.tray is not None:
            self.tray.update(view)
        if self.library_controller is not None:
            self.library_controller.set_status(
                view.status,
                self.recorder.state in (State.RUNNING, State.SAVING),
                self.hotkey_text,
                self.settings.buffer_seconds,
            )

    # ---- events ----

    def _on_game(self, game) -> None:
        if self._game is not _DETECTING:
            return
        self._game = game
        if game is not None:
            log.info("Game: %s", game.name)
        if self._saved_path is not None:
            self._store(self._saved_path)

    def _on_clip_saved(self, path: str) -> None:
        self._saved_path = Path(path)
        if self._game is _DETECTING:
            self._game_timer.start()  # detection hasn't answered yet (it nearly always has)
        else:
            self._store(self._saved_path)

    def _game_timed_out(self) -> None:
        if self._game is _DETECTING and self._saved_path is not None:
            log.warning("Game detection didn't answer in time; saving the clip without a game.")
            self._game = None
            self._store(self._saved_path)

    def _store(self, path: Path) -> None:
        """Put a saved clip where it belongs and tell everyone about it."""
        self._game_timer.stop()
        game = self._game if isinstance(self._game, games.Game) else None
        self._game = None
        self._saved_path = None
        if game is not None and self.settings.game_folders:
            path = move_to_game_folder(path, self.settings.save_dir, game.name)
        if self.library_controller is not None:
            self.library_controller.add_saved_clip(path, game.name if game else None)
        self.flashing = True
        self._flash_timer.start()
        self.refresh()
        self.notifier.show(
            notify.clip_saved(path, self.recorder.buffered_seconds(), game.name if game else None),
            self._on_clip_action,
        )
        self.clipStored.emit(str(path))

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
        self.settings_controller.set_hotkey(self.hotkey_text)
        if self.tray is not None:
            self.tray.set_hotkey_label(self.hotkey_text)
        self.refresh()
        if level >= logging.WARNING:
            self.notifier.show(notify.hotkey_problem(message))

    def _on_hotkey_failed(self, message: str) -> None:
        log.warning("Hotkey unavailable: %s `hindsight save` still works.", message)
        self.notifier.show(notify.hotkey_problem(message))


def run(settings: Settings | None = None) -> int:
    settings = settings or load_settings()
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
    log.debug("Qt Quick graphics: %s", graphics.choose_backend())

    hindsight = HindsightApp(app, settings)
    service = DBusService(
        Controller(
            hindsight.recorder,
            show_library=hindsight.show_library,
            save=hindsight.save,
            saved_signal=hindsight.clipStored,
            active_window=hindsight.detector.report,
        )
    )
    try:
        publish(service)
    except AlreadyRunning:
        hindsight.stop()
        # Started again (from a launcher, say): show the running instance's library.
        try:
            Client().show_library()
        except ClientError as e:
            log.error("Hindsight is already running, but didn't answer: %s", e)
            return 1
        log.info("Hindsight is already running, so its library was opened.")
        return 0
    except BusUnavailable as e:
        hindsight.stop()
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
