# SPDX-License-Identifier: GPL-3.0-or-later
"""Hand files to sandboxed apps (Flatpak Discord, browsers) through the XDG
file-transfer portal (org.freedesktop.portal.FileTransfer).

A plain file:// URL in a drag or on the clipboard is useless to a Flatpak app
without access to ~/Videos: it reads nothing and, for example, Discord says
"cannot send empty file". Dolphin and GTK apps also offer a transfer key under
`application/vnd.portal.filetransfer`; the receiving app trades the key for a
copy it can read. Hindsight does the same.

Transfers live as long as the D-Bus connection that made them, so this keeps
one connection open for the app's lifetime.
"""

from __future__ import annotations

import logging
import os
from collections import OrderedDict
from pathlib import Path

from jeepney import DBusAddress, MessageType, new_method_call
from jeepney.io.blocking import DBusConnection, open_dbus_connection

log = logging.getLogger(__name__)

DOCUMENTS_NAME = "org.freedesktop.portal.Documents"
DOCUMENTS_PATH = "/org/freedesktop/portal/documents"
FILE_TRANSFER_IFACE = "org.freedesktop.portal.FileTransfer"

# Current name, and the older one GTK 3 and some Chromium versions read.
MIME_TYPES = ("application/vnd.portal.filetransfer", "application/vnd.portal.files")

MAX_TRANSFERS = 16


class FileTransfer:
    def __init__(self, bus: str = "SESSION") -> None:
        self._bus = bus
        self._conn: DBusConnection | None = None
        self._keys: OrderedDict[str, str] = OrderedDict()  # path -> key
        self._unavailable = False
        self._address = DBusAddress(DOCUMENTS_PATH, DOCUMENTS_NAME, FILE_TRANSFER_IFACE)

    def key_for(self, path: Path) -> str:
        """A transfer key for the file, or "" if the portal isn't available."""
        path = path.absolute()
        cached = self._keys.get(str(path))
        if cached:
            self._keys.move_to_end(str(path))
            return cached
        key = self._offer(path)
        if key:
            self._keys[str(path)] = key
            while len(self._keys) > MAX_TRANSFERS:
                _old_path, old_key = self._keys.popitem(last=False)
                self._call("StopTransfer", "s", (old_key,))
        return key

    def close(self) -> None:
        if self._conn is not None:
            self._conn.close()  # the portal ends our transfers with the connection
            self._conn = None
        self._keys.clear()

    def _offer(self, path: Path) -> str:
        # Not autostop: a key must survive several drags and pastes of the same file.
        reply = self._call("StartTransfer", "a{sv}", ({"writable": ("b", False), "autostop": ("b", False)},))
        if not reply:
            return ""
        key = str(reply[0])
        try:
            fd = os.open(path, os.O_PATH | os.O_CLOEXEC)
        except OSError as e:
            log.warning("Can't offer %s to other apps: %s", path, e.strerror or e)
            return ""
        try:
            if self._call("AddFiles", "saha{sv}", (key, [fd], {})) is None:
                return ""
        finally:
            os.close(fd)
        return key

    def _call(self, method: str, signature: str, body: tuple) -> tuple | None:
        if self._unavailable:
            return None
        try:
            if self._conn is None:
                self._conn = open_dbus_connection(bus=self._bus, enable_fds=True)
            reply = self._conn.send_and_get_reply(
                new_method_call(self._address, method, signature, body), timeout=3
            )
        except Exception as e:  # noqa: BLE001 (no bus, timeout)
            self._give_up(f"{method}: {e}")
            return None
        if reply.header.message_type == MessageType.error:
            self._give_up(f"{method}: {reply.body[0] if reply.body else 'error'}")
            return None
        return reply.body

    def _give_up(self, reason: str) -> None:
        log.info(
            "The file-transfer portal isn't available (%s). Sandboxed apps like Flatpak "
            "Discord may not be able to read dragged or copied clips.",
            reason,
        )
        self._unavailable = True
        if self._conn is not None:
            self._conn.close()
            self._conn = None
