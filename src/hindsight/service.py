# SPDX-License-Identifier: GPL-3.0-or-later
"""The running instance's D-Bus interface and the client `hindsight save` uses.

Bus name and interface: io.github.audixdev.Hindsight
Object path:            /io/github/audixdev/Hindsight

Methods:
  Save() -> s        Empty string if the save started, otherwise an error message.
  Status() -> s      JSON: {"state", "error", "save": {"serial", "ok", "path", "message"}}
  ShowLibrary() -> s Opens the library window. Empty string, or an error message.
  ReportActiveWindow(token s, pid s, class s, caption s, fullscreen s)
                     Used by Hindsight's own KWin script (game detection).

Owning the bus name also keeps a second instance from starting.
"""

from __future__ import annotations

import json
import time
from dataclasses import asdict, dataclass

from PySide6.QtCore import ClassInfo, QObject, Slot
from PySide6.QtDBus import QDBusConnection, QDBusInterface, QDBusMessage

from hindsight import APP_ID

BUS_NAME = APP_ID
OBJECT_PATH = "/io/github/audixdev/Hindsight"
INTERFACE = BUS_NAME


@dataclass
class SaveResult:
    serial: int = 0
    ok: bool = False
    path: str = ""
    message: str = ""


class Controller:
    """What the D-Bus object exposes, separated from D-Bus so it can be tested."""

    def __init__(self, recorder, show_library=None, *, save=None, saved_signal=None, active_window=None) -> None:
        """`save` starts a save the way the hotkey does (game detection
        included); `saved_signal` reports the clip's final path (after it was
        moved into a game folder). Both default to the recorder's own."""
        self.recorder = recorder
        self.show_library_callback = show_library
        self.save_callback = save or recorder.save
        self.active_window_callback = active_window
        self.last_save = SaveResult()
        (saved_signal or recorder.clipSaved).connect(self._on_saved)
        recorder.saveFailed.connect(self._on_failed)

    def save(self) -> str:
        return self.save_callback() or ""

    def report_active_window(self, *args: str) -> None:
        if self.active_window_callback is not None:
            self.active_window_callback(*args)

    def show_library(self) -> str:
        if self.show_library_callback is None:
            return "The library isn't available."
        self.show_library_callback()
        return ""

    def status(self) -> dict:
        return {
            "state": self.recorder.state.value,
            "error": self.recorder.error,
            "save": asdict(self.last_save),
        }

    def _on_saved(self, path: str) -> None:
        self.last_save = SaveResult(self.last_save.serial + 1, True, path, "")

    def _on_failed(self, message: str) -> None:
        self.last_save = SaveResult(self.last_save.serial + 1, False, "", message)


@ClassInfo({"D-Bus Interface": INTERFACE})
class DBusService(QObject):
    def __init__(self, controller: Controller, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._controller = controller

    @Slot(result=str)
    def Save(self) -> str:  # noqa: N802 (D-Bus method name)
        return self._controller.save()

    @Slot(result=str)
    def Status(self) -> str:  # noqa: N802
        return json.dumps(self._controller.status())

    @Slot(result=str)
    def ShowLibrary(self) -> str:  # noqa: N802
        return self._controller.show_library()

    @Slot(str, str, str, str, str)
    def ReportActiveWindow(self, token: str, pid: str, resource_class: str, caption: str, fullscreen: str) -> None:  # noqa: N802
        self._controller.report_active_window(token, pid, resource_class, caption, fullscreen)


class AlreadyRunning(Exception):
    pass


class BusUnavailable(Exception):
    pass


def publish(service: DBusService, bus: QDBusConnection | None = None) -> QDBusConnection:
    bus = bus or QDBusConnection.sessionBus()
    if not bus.isConnected():
        raise BusUnavailable(
            "Can't reach the D-Bus session bus, which Hindsight needs. "
            "Start Hindsight from your desktop session."
        )
    if not bus.registerService(BUS_NAME):
        raise AlreadyRunning("Hindsight is already running.")
    if not bus.registerObject(OBJECT_PATH, service, QDBusConnection.RegisterOption.ExportAllSlots):
        bus.unregisterService(BUS_NAME)
        raise BusUnavailable("Couldn't publish Hindsight on D-Bus.")
    return bus


class ClientError(Exception):
    pass


class Client:
    """Talks to the running instance. Needs a QCoreApplication."""

    def __init__(self, bus: QDBusConnection | None = None) -> None:
        self._bus = bus or QDBusConnection.sessionBus()
        if not self._bus.isConnected():
            raise ClientError("Can't reach the D-Bus session bus.")
        self._iface = QDBusInterface(BUS_NAME, OBJECT_PATH, INTERFACE, self._bus)
        if not self._iface.isValid():
            raise ClientError("Hindsight isn't running. Start it with `hindsight`.")

    def _call(self, method: str) -> str:
        reply = self._iface.call(method)
        if reply.type() != QDBusMessage.MessageType.ReplyMessage:
            raise ClientError(f"Hindsight didn't answer: {reply.errorMessage() or 'no reply'}")
        args = reply.arguments()
        return str(args[0]) if args else ""

    def show_library(self) -> str:
        if self.show_library_callback is None:
            return "The library isn't available."
        self.show_library_callback()
        return ""

    def show_library(self) -> None:
        error = self._call("ShowLibrary")
        if error:
            raise ClientError(error)

    def status(self) -> dict:
        try:
            return json.loads(self._call("Status"))
        except json.JSONDecodeError as e:
            raise ClientError(f"Hindsight sent an unreadable status: {e}") from e

    def save(self, timeout: float = 180.0, poll: float = 0.1) -> str:
        """Save a clip and wait for the result. Returns the clip path or raises ClientError."""
        before = self.status()["save"]["serial"]
        error = self._call("Save")
        if error:
            raise ClientError(error)
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            result = self.status()["save"]
            if result["serial"] != before:
                if result["ok"]:
                    return result["path"]
                raise ClientError(result["message"] or "Saving the clip failed.")
            time.sleep(poll)
        raise ClientError("Hindsight is still saving. Check the clips folder in a moment.")
