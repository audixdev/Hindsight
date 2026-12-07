# SPDX-License-Identifier: GPL-3.0-or-later
"""Find the game behind the focused window, without blocking anything.

detect() loads a one-shot KWin script (org.kde.kwin.Scripting) that calls our
own D-Bus service back with the active window (DBusService.ReportActiveWindow
-> report()). If KWin isn't there or doesn't answer in time, it falls back to
"the one Steam game that's running".

watch() instead leaves a script loaded that reports every focus change, for
"only buffer while gaming". That needs KWin; there is no fallback.
"""

from __future__ import annotations

import itertools
import logging
import secrets
from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import QObject, QTimer

from hindsight import games
from hindsight.bus import AsyncBus, BusError

log = logging.getLogger(__name__)

KWIN_NAME = "org.kde.KWin"
SCRIPTING_PATH = "/Scripting"
SCRIPTING_IFACE = "org.kde.kwin.Scripting"
SCRIPT_IFACE = "org.kde.kwin.Script"

WATCH_PLUGIN = "hindsight-focus-watch"
WATCH_CHECK_MS = 5000  # KWin forgets scripts when it restarts

Callback = Callable[["games.Game | None"], None]
FocusCallback = Callable[["games.ActiveWindow | None", "games.Game | None"], None]


class GameDetector(QObject):
    def __init__(
        self,
        *,
        service: str,
        object_path: str,
        interface: str,
        script_dir: Path,
        steam: games.SteamLibrary,
        proc: Path = Path("/proc"),
        bus: str = "SESSION",
        timeout_ms: int = 700,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._service, self._path, self._iface = service, object_path, interface
        self._script_dir = script_dir
        self.steam = steam
        self._proc = proc
        self._address = bus
        self._timeout_ms = timeout_ms
        self._bus = AsyncBus(parent=self)
        self._kwin = True  # until KWin says otherwise
        self._tokens = itertools.count(1)
        self._pending: dict[str, tuple[Callback, QTimer, str]] = {}
        self._watch: tuple[FocusCallback, Callable[[str], None]] | None = None
        self._watch_token = ""
        self._watch_timer = QTimer(self, interval=WATCH_CHECK_MS)
        self._watch_timer.timeout.connect(self._check_watch)

    def start(self) -> None:
        try:
            self._bus.open(self._address)
        except BusError as e:
            log.info("Game detection without KWin: %s", e)
            self._kwin = False

    def close(self) -> None:
        self.unwatch()
        for token in list(self._pending):
            self._finish(token, None, fallback=False)
        self._bus.close()

    def detect(self, callback: Callback) -> None:
        """Calls back exactly once, with a Game or None."""
        if not self._kwin or not self._bus.connected:
            callback(self._fallback())
            return
        token = f"h{next(self._tokens)}"
        plugin = f"hindsight-active-window-{token}"
        try:
            self._script_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
            script = self._script_dir / f"{plugin}.js"
            script.write_text(games.kwin_script(token, self._service, self._path, self._iface))
        except OSError as e:
            log.warning("Can't write the KWin script: %s", e.strerror or e)
            callback(self._fallback())
            return
        timer = QTimer(self, singleShot=True, interval=self._timeout_ms)
        timer.timeout.connect(lambda: self._finish(token, None, fallback=True))
        self._pending[token] = (callback, timer, plugin)
        timer.start()

        def loaded(body) -> None:
            script_id = int(body[0]) if body else -1
            if script_id < 0:
                self._finish(token, None, fallback=True)
                return
            self._bus.call(KWIN_NAME, f"{SCRIPTING_PATH}/Script{script_id}", SCRIPT_IFACE, "run",
                           on_error=lambda n, t: self._finish(token, None, fallback=True))  # fmt: skip

        def failed(name: str, text: str) -> None:
            if name in ("org.freedesktop.DBus.Error.ServiceUnknown", "org.freedesktop.DBus.Error.UnknownObject"):
                log.info("KWin isn't running, so games are found by looking for a running Steam game.")
                self._kwin = False
            else:
                log.debug("KWin script failed: %s %s", name, text)
            self._finish(token, None, fallback=True)

        self._bus.call(KWIN_NAME, SCRIPTING_PATH, SCRIPTING_IFACE, "loadScript", "ss",
                       (str(script), plugin), on_reply=loaded, on_error=failed)  # fmt: skip

    def watch(self, on_focus: FocusCallback, on_problem: Callable[[str], None]) -> None:
        """Report the focused window now and on every change, until unwatch()."""
        self.unwatch()
        self._watch = (on_focus, on_problem)
        self._load_watch()
        self._watch_timer.start()

    def unwatch(self) -> None:
        if self._watch is None:
            return
        self._watch = None
        self._watch_token = ""
        self._watch_timer.stop()
        if self._bus.connected:
            self._bus.call(KWIN_NAME, SCRIPTING_PATH, SCRIPTING_IFACE, "unloadScript", "s", (WATCH_PLUGIN,))
        try:
            (self._script_dir / f"{WATCH_PLUGIN}.js").unlink(missing_ok=True)
        except OSError:
            pass

    def _watch_problem(self, reason: str) -> None:
        if self._watch is not None:
            log.debug("Focus watching failed: %s", reason)
            self._watch[1](reason)

    def _load_watch(self) -> None:
        if not self._bus.connected:
            self._watch_problem("There's no D-Bus session bus.")
            return
        self._watch_token = token = f"w{secrets.token_hex(8)}"
        script = self._script_dir / f"{WATCH_PLUGIN}.js"
        try:
            self._script_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
            script.write_text(games.kwin_watch_script(token, self._service, self._path, self._iface))
        except OSError as e:
            self._watch_problem(f"Can't write the KWin script: {e.strerror or e}")
            return

        def failed(name: str, text: str) -> None:
            self._watch_problem("Hindsight needs KWin (KDE Plasma) to see which window has focus.")

        def loaded(body) -> None:
            script_id = int(body[0]) if body else -1
            if token != self._watch_token:
                return
            if script_id < 0:
                self._watch_problem("KWin wouldn't load Hindsight's script.")
                return
            self._bus.call(KWIN_NAME, f"{SCRIPTING_PATH}/Script{script_id}", SCRIPT_IFACE, "run", on_error=failed)

        def load(*_) -> None:
            if token == self._watch_token:
                self._bus.call(KWIN_NAME, SCRIPTING_PATH, SCRIPTING_IFACE, "loadScript", "ss",
                               (str(script), WATCH_PLUGIN), on_reply=loaded, on_error=failed)  # fmt: skip

        # One may be left over from a Hindsight that was killed.
        self._bus.call(KWIN_NAME, SCRIPTING_PATH, SCRIPTING_IFACE, "unloadScript", "s", (WATCH_PLUGIN,),
                       on_reply=load, on_error=failed)  # fmt: skip

    def _check_watch(self) -> None:
        def checked(body) -> None:
            if self._watch is not None and body and not body[0]:
                self._load_watch()

        if not self._bus.connected:
            return
        self._bus.call(KWIN_NAME, SCRIPTING_PATH, SCRIPTING_IFACE, "isScriptLoaded", "s", (WATCH_PLUGIN,),
                       on_reply=checked, on_error=lambda n, t: self._watch_problem("KWin isn't answering."))  # fmt: skip

    def report(self, token: str, pid: str, resource_class: str, caption: str, fullscreen: str) -> None:
        """Called by the D-Bus service when a KWin script reports the active window."""
        watching = self._watch is not None and token == self._watch_token
        if not watching and token not in self._pending:
            return
        try:
            window = games.ActiveWindow(int(pid), resource_class, caption, fullscreen == "true")
        except ValueError:
            window = None
        game = games.identify(window, self.steam, self._proc) if window and window.pid > 0 else None
        log.debug("Active window %s -> %s", window, game)
        if watching:
            self._watch[0](window, game)
            return
        self._finish(token, game, fallback=False)

    def _finish(self, token: str, game, *, fallback: bool) -> None:
        entry = self._pending.pop(token, None)
        if entry is None:
            return
        callback, timer, plugin = entry
        timer.stop()
        if self._bus.connected:
            self._bus.call(KWIN_NAME, SCRIPTING_PATH, SCRIPTING_IFACE, "unloadScript", "s", (plugin,))
        try:
            (self._script_dir / f"{plugin}.js").unlink(missing_ok=True)
        except OSError:
            pass
        callback(self._fallback() if fallback else game)

    def _fallback(self) -> games.Game | None:
        return games.running_steam_game(self.steam, self._proc)
