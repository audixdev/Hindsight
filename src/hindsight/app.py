# SPDX-License-Identifier: GPL-3.0-or-later
"""The background instance: replay buffer, global hotkey and D-Bus service. No UI yet."""

from __future__ import annotations

import logging
import signal
import sys

from PySide6.QtCore import QCoreApplication, QTimer

from hindsight import APP_ID, APP_NAME, __version__
from hindsight.portal import GlobalShortcuts, Shortcut
from hindsight.recorder import Recorder
from hindsight.scope import ensure_own_scope
from hindsight.service import AlreadyRunning, BusUnavailable, Controller, DBusService, publish
from hindsight.settings import Settings

log = logging.getLogger(__name__)

SAVE_SHORTCUT = "save-clip"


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


def make_hotkey(settings: Settings, recorder: Recorder) -> GlobalShortcuts:
    hotkey = GlobalShortcuts(
        APP_ID, [Shortcut(SAVE_SHORTCUT, "Save a clip", settings.hotkey)]
    )

    def on_activated(shortcut_id: str) -> None:
        if shortcut_id != SAVE_SHORTCUT:
            return
        error = recorder.save()
        if error:
            log.warning("Couldn't save: %s", error)

    def on_triggers(triggers: dict) -> None:
        level, message = hotkey_message(triggers, settings.hotkey)
        log.log(level, "%s", message)

    hotkey.activated.connect(on_activated)
    hotkey.bound.connect(on_triggers)
    hotkey.triggersChanged.connect(on_triggers)
    hotkey.failed.connect(
        lambda msg: log.warning("Hotkey unavailable: %s `hindsight save` still works.", msg)
    )
    return hotkey


def run(settings: Settings | None = None) -> int:
    settings = settings or Settings()
    # Before any portal call: the portal reads our app ID from the systemd scope.
    ensure_own_scope(APP_ID)
    app = QCoreApplication.instance() or QCoreApplication(sys.argv[:1])
    app.setApplicationName(APP_NAME)
    app.setApplicationVersion(__version__)

    recorder = Recorder(settings)
    controller = Controller(recorder)
    service = DBusService(controller)
    try:
        publish(service)
    except (AlreadyRunning, BusUnavailable) as e:
        log.error("%s", e)
        return 1

    exit_code = 0

    def quit_with(code: int) -> None:
        nonlocal exit_code
        exit_code = code
        app.quit()

    # Without a tray yet (milestone 3), a buffer that can't run means there's
    # nothing to do: report it and exit.
    recorder.fatalError.connect(lambda _msg: quit_with(1))
    app.aboutToQuit.connect(recorder.stop)

    # Let Python run its signal handlers while Qt's event loop is busy.
    for sig in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
        signal.signal(sig, lambda *_: quit_with(0))
    tick = QTimer(interval=250)
    tick.timeout.connect(lambda: None)
    tick.start()

    log.info("%s %s started. Clips go to %s", APP_NAME, __version__, settings.save_dir)
    log.info("Run `hindsight save` to save the last %d seconds.", settings.buffer_seconds)
    if not recorder.start():
        return 1

    hotkey = None
    if settings.use_global_shortcut:
        hotkey = make_hotkey(settings, recorder)
        app.aboutToQuit.connect(hotkey.close)
        hotkey.start()

    app.exec()
    if hotkey is not None:
        hotkey.close()
    recorder.stop()
    return exit_code
