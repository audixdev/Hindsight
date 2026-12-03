# SPDX-License-Identifier: GPL-3.0-or-later
"""The background instance: replay buffer plus D-Bus service. No UI yet (milestone 1)."""

from __future__ import annotations

import logging
import signal
import sys

from PySide6.QtCore import QCoreApplication, QTimer

from hindsight import APP_NAME, __version__
from hindsight.recorder import Recorder
from hindsight.service import AlreadyRunning, BusUnavailable, Controller, DBusService, publish
from hindsight.settings import Settings

log = logging.getLogger(__name__)


def run(settings: Settings | None = None) -> int:
    settings = settings or Settings()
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
    app.exec()
    recorder.stop()
    return exit_code
