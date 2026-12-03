# SPDX-License-Identifier: GPL-3.0-or-later
"""A stand-in for the desktop notification service on a private bus."""

from __future__ import annotations

import itertools
import queue
import threading

from jeepney import DBusAddress, HeaderFields, MessageType, message_bus, new_method_return, new_signal
from jeepney.io.blocking import open_dbus_connection

from hindsight.notify import NOTIFY_IFACE, NOTIFY_NAME, NOTIFY_PATH


class FakeNotifications(threading.Thread):
    def __init__(self, address: str) -> None:
        super().__init__(daemon=True)
        self.address = address
        self.shown: list[dict] = []
        self.ready = threading.Event()
        self._ids = itertools.count(1)
        self._outbox: queue.Queue = queue.Queue()
        self._stopping = threading.Event()

    def invoke(self, notification_id: int, key: str) -> None:
        self._outbox.put((notification_id, key))

    def stop(self) -> None:
        self._stopping.set()
        self.join(5)

    def run(self) -> None:
        conn = open_dbus_connection(bus=self.address)
        conn.send_and_get_reply(message_bus.RequestName(NOTIFY_NAME))
        self.ready.set()
        emitter = DBusAddress(NOTIFY_PATH, interface=NOTIFY_IFACE)
        try:
            while not self._stopping.is_set():
                while not self._outbox.empty():
                    nid, key = self._outbox.get()
                    conn.send(new_signal(emitter, "ActionInvoked", "us", (nid, key)))
                try:
                    msg = conn.receive(timeout=0.05)
                except TimeoutError:
                    continue
                if msg.header.message_type != MessageType.method_call:
                    continue
                if msg.header.fields.get(HeaderFields.member) == "Notify":
                    app, replaces, icon, summary, body, actions, hints, timeout = msg.body
                    nid = next(self._ids)
                    self.shown.append(
                        {
                            "id": nid,
                            "app": app,
                            "icon": icon,
                            "summary": summary,
                            "body": body,
                            "actions": actions,
                            "hints": hints,
                        }
                    )
                    conn.send(new_method_return(msg, "u", (nid,)))
                else:
                    conn.send(new_method_return(msg))
        finally:
            conn.close()
