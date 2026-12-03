# SPDX-License-Identifier: GPL-3.0-or-later
"""File-transfer portal: how Hindsight hands clips to Flatpak apps such as Discord."""

import os
import threading

import pytest
from jeepney import HeaderFields, MessageType, message_bus, new_error, new_method_return
from jeepney.io.blocking import open_dbus_connection

from hindsight import filetransfer
from hindsight.filetransfer import DOCUMENTS_NAME, MIME_TYPES, FileTransfer


class FakeDocuments(threading.Thread):
    """Answers StartTransfer/AddFiles like xdg-document-portal and records the files."""

    def __init__(self, address, fail=False):
        super().__init__(daemon=True)
        self.address, self.fail = address, fail
        self.started, self.files, self.stopped = [], {}, []
        self.ready = threading.Event()
        self.stopping = threading.Event()

    def run(self):
        conn = open_dbus_connection(bus=self.address, enable_fds=True)
        conn.send_and_get_reply(message_bus.RequestName(DOCUMENTS_NAME))
        self.ready.set()
        while not self.stopping.is_set():
            try:
                msg = conn.receive(timeout=0.05)
            except TimeoutError:
                continue
            if msg.header.message_type != MessageType.method_call:
                continue
            member = msg.header.fields[HeaderFields.member]
            if self.fail:
                conn.send(new_error(msg, "org.freedesktop.DBus.Error.AccessDenied", "s", ("no",)))
            elif member == "StartTransfer":
                self.started.append(msg.body[0])
                conn.send(new_method_return(msg, "s", (f"key{len(self.started)}",)))
            elif member == "AddFiles":
                key, fds, _options = msg.body
                # What the portal would export: the file each descriptor points at.
                paths = []
                for fd in fds:
                    raw = fd.to_raw_fd()
                    paths.append(os.readlink(f"/proc/self/fd/{raw}"))
                    os.close(raw)
                self.files[key] = paths
                conn.send(new_method_return(msg))
            elif member == "StopTransfer":
                self.stopped.append(msg.body[0])
                conn.send(new_method_return(msg))
        conn.close()


@pytest.fixture
def documents(private_bus):
    made = []

    def make(**kw):
        d = FakeDocuments(private_bus, **kw)
        d.start()
        assert d.ready.wait(5)
        made.append(d)
        return d

    yield make
    for d in made:
        d.stopping.set()
        d.join(5)


def wait(cond, timeout=3.0):
    import time

    end = time.monotonic() + timeout
    while time.monotonic() < end and not cond():
        time.sleep(0.02)
    return cond()


def test_offers_the_file(private_bus, documents, tmp_path):
    fake = documents()
    clip = tmp_path / "Hindsight_2026-12-03_20-29-58 (Discord).mp4"
    clip.write_bytes(b"video")
    ft = FileTransfer(bus=private_bus)
    key = ft.key_for(clip)
    assert key == "key1"
    assert fake.started == [{"writable": ("b", False), "autostop": ("b", False)}]
    assert fake.files == {"key1": [str(clip)]}
    assert ft.key_for(clip) == "key1"  # reused for the next drag or paste
    ft.close()


def test_old_transfers_are_stopped(private_bus, documents, tmp_path, monkeypatch):
    monkeypatch.setattr(filetransfer, "MAX_TRANSFERS", 2)
    fake = documents()
    ft = FileTransfer(bus=private_bus)
    for i in range(3):
        f = tmp_path / f"{i}.mp4"
        f.write_bytes(b"x")
        ft.key_for(f)
    assert fake.stopped == ["key1"]
    ft.close()


def test_portal_refuses(private_bus, documents, tmp_path):
    documents(fail=True)
    clip = tmp_path / "a.mp4"
    clip.write_bytes(b"x")
    ft = FileTransfer(bus=private_bus)
    assert ft.key_for(clip) == ""
    assert ft.key_for(clip) == ""  # gave up; doesn't retry every time
    ft.close()


def test_no_portal(private_bus, tmp_path):
    clip = tmp_path / "a.mp4"
    clip.write_bytes(b"x")
    assert FileTransfer(bus=private_bus).key_for(clip) == ""


def test_drag_and_clipboard_carry_the_key(qapp, private_bus, documents, tmp_path):
    from PySide6.QtGui import QGuiApplication

    from hindsight.library import Library
    from hindsight.libraryui import LibraryController
    from hindsight.media import MediaWorker

    documents()
    library = Library(tmp_path / "db", tmp_path)
    c = LibraryController(library, MediaWorker(tmp_path / "thumbs"))
    c.transfers = FileTransfer(bus=private_bus)
    clip = tmp_path / "Shared" / "Ace (Discord).mp4"
    clip.parent.mkdir()
    clip.write_bytes(b"x")

    data = c.dragData(str(clip))
    assert data["text/uri-list"] == clip.as_uri().replace(" ", "%20") + "\r\n"
    for mime in MIME_TYPES:
        assert data[mime] == "key1"

    assert c.copyFile(str(clip)) == ""
    mime = QGuiApplication.clipboard().mimeData()
    assert bytes(mime.data("application/vnd.portal.filetransfer")).decode() == "key1"
    assert mime.urls()[0].toLocalFile() == str(clip)
    c.release_clipboard()
    c.transfers.close()
    library.close()
