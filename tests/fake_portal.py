# SPDX-License-Identifier: GPL-3.0-or-later
"""A stand-in for xdg-desktop-portal's GlobalShortcuts (version 1) on a private bus.

Runs in a thread with its own jeepney connection. It answers Registry.Register,
CreateSession and BindShortcuts the way the portal spec describes, and can fire
Activated / ShortcutsChanged on request.
"""

from __future__ import annotations

import queue
import threading

from jeepney import (
    DBusAddress,
    HeaderFields,
    MessageType,
    message_bus,
    new_error,
    new_method_return,
    new_signal,
)
from jeepney.io.blocking import open_dbus_connection

from hindsight.portal import (
    PORTAL_NAME,
    PORTAL_PATH,
    REGISTRY_IFACE,
    REQUEST_IFACE,
    SESSION_IFACE,
    SHORTCUTS_IFACE,
    request_path,
    sender_path_part,
)


class FakePortal(threading.Thread):
    def __init__(
        self,
        address: str,
        *,
        trigger: str = "F8",
        bind_response: int = 0,
        registry: bool = True,
        shortcuts: bool = True,
    ) -> None:
        super().__init__(daemon=True)
        self.address = address
        self.trigger = trigger
        self.bind_response = bind_response
        self.registry = registry
        self.shortcuts_supported = shortcuts
        self.app_ids: list[str] = []
        self.bound: list = []  # what BindShortcuts received
        self.sessions: dict[str, str] = {}  # session path -> client unique name
        self.closed: list[str] = []
        self.ready = threading.Event()
        self._outbox: queue.Queue = queue.Queue()
        self._stopping = threading.Event()

    # ---- called from the test ----

    def activate(self, shortcut_id: str) -> None:
        self._outbox.put(("Activated", shortcut_id))

    def change_trigger(self, trigger: str) -> None:
        self._outbox.put(("ShortcutsChanged", trigger))

    def stop(self) -> None:
        self._stopping.set()
        self.join(5)

    # ---- the thread ----

    def run(self) -> None:
        conn = open_dbus_connection(bus=self.address)
        conn.send_and_get_reply(message_bus.RequestName(PORTAL_NAME))
        self.ready.set()
        try:
            while not self._stopping.is_set():
                self._flush_outbox(conn)
                try:
                    msg = conn.receive(timeout=0.05)
                except TimeoutError:
                    continue
                if msg.header.message_type == MessageType.method_call:
                    self._on_call(conn, msg)
        finally:
            conn.close()

    def _on_call(self, conn, msg) -> None:
        f = msg.header.fields
        iface, member, sender = f.get(HeaderFields.interface), f.get(HeaderFields.member), f[HeaderFields.sender]
        if iface == REGISTRY_IFACE and member == "Register" and self.registry:
            self.app_ids.append(msg.body[0])
            conn.send(new_method_return(msg))
        elif iface == SHORTCUTS_IFACE and self.shortcuts_supported and member == "CreateSession":
            options = msg.body[0]
            req = request_path(sender, options["handle_token"][1])
            session = f"{PORTAL_PATH}/session/{sender_path_part(sender)}/{options['session_handle_token'][1]}"
            self.sessions[session] = sender
            conn.send(new_method_return(msg, "o", (req,)))
            self._respond(conn, sender, req, 0, {"session_handle": ("s", session)})
        elif iface == SHORTCUTS_IFACE and self.shortcuts_supported and member == "BindShortcuts":
            session, shortcuts, _parent, options = msg.body
            self.bound.append(shortcuts)
            req = request_path(sender, options["handle_token"][1])
            conn.send(new_method_return(msg, "o", (req,)))
            self._respond(conn, sender, req, self.bind_response, {"shortcuts": ("a(sa{sv})", self._described(shortcuts, self.trigger))})
        elif iface == SESSION_IFACE and member == "Close":
            self.closed.append(f[HeaderFields.path])
            conn.send(new_method_return(msg))
        else:
            conn.send(new_error(msg, "org.freedesktop.DBus.Error.UnknownMethod", "s", (f"No {iface}.{member}",)))

    @staticmethod
    def _described(shortcuts, trigger: str) -> list:
        return [
            (sid, {"description": opts["description"], "trigger_description": ("s", trigger)})
            for sid, opts in shortcuts
        ]

    def _respond(self, conn, dest, path, code, results) -> None:
        sig = new_signal(DBusAddress(path, interface=REQUEST_IFACE), "Response", "ua{sv}", (code, results))
        sig.header.fields[HeaderFields.destination] = dest
        conn.send(sig)

    def _flush_outbox(self, conn) -> None:
        while True:
            try:
                kind, value = self._outbox.get_nowait()
            except queue.Empty:
                return
            emitter = DBusAddress(PORTAL_PATH, interface=SHORTCUTS_IFACE)
            for session, client in self.sessions.items():
                if kind == "Activated":
                    sig = new_signal(emitter, "Activated", "osta{sv}", (session, value, 0, {}))
                else:
                    shortcuts = self._described(self.bound[-1], value) if self.bound else []
                    sig = new_signal(emitter, "ShortcutsChanged", "oa(sa{sv})", (session, shortcuts))
                sig.header.fields[HeaderFields.destination] = client
                conn.send(sig)
