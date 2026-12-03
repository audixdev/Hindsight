# SPDX-License-Identifier: GPL-3.0-or-later
"""A jeepney D-Bus connection driven by Qt's event loop.

QtDBus can't send some argument types from Python (`as`, `a(sa{sv})`, ...),
so Hindsight talks to other desktop services (the global shortcuts portal,
notifications, the file manager) through jeepney. Replies and signals are read
through a QSocketNotifier, so there are no threads and callbacks run on the Qt
main thread.
"""

from __future__ import annotations

import logging
from collections.abc import Callable

from jeepney import DBusAddress, HeaderFields, MatchRule, MessageType, message_bus, new_method_call
from jeepney.io.blocking import DBusConnection, open_dbus_connection
from PySide6.QtCore import QObject, QSocketNotifier, Signal

log = logging.getLogger(__name__)

ReplyHandler = Callable[[tuple], None]
ErrorHandler = Callable[[str, str], None]  # (error name, message)
SignalHandler = Callable[[object], None]  # jeepney Message


class BusError(Exception):
    pass


class AsyncBus(QObject):
    lost = Signal(str)  # the connection dropped; user-facing message

    def __init__(
        self,
        *,
        connect: Callable[..., DBusConnection] = open_dbus_connection,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._connect = connect
        self._conn: DBusConnection | None = None
        self._notifier: QSocketNotifier | None = None
        self._pending: dict[int, tuple[ReplyHandler | None, ErrorHandler | None]] = {}
        self._signal_handlers: list[SignalHandler] = []

    @property
    def connected(self) -> bool:
        return self._conn is not None

    @property
    def unique_name(self) -> str:
        return self._conn.unique_name if self._conn else ""

    def open(self, bus: str = "SESSION") -> None:
        try:
            self._conn = self._connect(bus=bus)
        except Exception as e:  # noqa: BLE001 (jeepney raises several kinds)
            raise BusError(f"Can't reach the D-Bus session bus: {e}") from e
        self._notifier = QSocketNotifier(self._conn.sock.fileno(), QSocketNotifier.Type.Read, self)
        self._notifier.activated.connect(self._drain)

    def close(self) -> None:
        if self._notifier is not None:
            self._notifier.setEnabled(False)
            self._notifier = None
        if self._conn is not None:
            self._conn.close()
            self._conn = None
        self._pending.clear()

    def on_signal(self, handler: SignalHandler) -> None:
        self._signal_handlers.append(handler)

    def add_match(self, rule: MatchRule) -> None:
        self.send(message_bus.AddMatch(rule), on_reply=lambda _body: None)

    def call(
        self,
        destination: str,
        path: str,
        interface: str,
        method: str,
        signature: str | None = None,
        body: tuple = (),
        *,
        on_reply: ReplyHandler | None = None,
        on_error: ErrorHandler | None = None,
    ) -> None:
        msg = new_method_call(DBusAddress(path, destination, interface), method, signature, body)
        self.send(msg, on_reply=on_reply, on_error=on_error)

    def send(self, msg, *, on_reply: ReplyHandler | None = None, on_error: ErrorHandler | None = None) -> None:
        if self._conn is None:
            if on_error:
                on_error("org.freedesktop.DBus.Error.Disconnected", "Not connected to D-Bus.")
            return
        serial = next(self._conn.outgoing_serial)
        if on_reply or on_error:
            self._pending[serial] = (on_reply, on_error)
        try:
            self._conn.send(msg, serial=serial)
        except OSError as e:
            self._pending.pop(serial, None)
            self._lose(f"Lost the D-Bus connection: {e}")

    def _drain(self) -> None:
        conn = self._conn
        while conn is not None and conn is self._conn:
            try:
                msg = conn.receive(timeout=0)
            except TimeoutError:
                return
            except Exception as e:  # noqa: BLE001 (connection lost, parse errors)
                self._lose(f"Lost the D-Bus connection: {e}")
                return
            self._dispatch(msg)

    def _dispatch(self, msg) -> None:
        kind = msg.header.message_type
        fields = msg.header.fields
        if kind in (MessageType.method_return, MessageType.error):
            on_reply, on_error = self._pending.pop(fields.get(HeaderFields.reply_serial), (None, None))
            if kind == MessageType.method_return:
                if on_reply:
                    on_reply(msg.body)
                return
            name = fields.get(HeaderFields.error_name, "")
            text = msg.body[0] if msg.body and isinstance(msg.body[0], str) else ""
            if on_error:
                on_error(name, text)
            else:
                log.debug("D-Bus error %s: %s", name, text)
        elif kind == MessageType.signal:
            for handler in list(self._signal_handlers):
                handler(msg)

    def _lose(self, message: str) -> None:
        self.close()
        self.lost.emit(message)
