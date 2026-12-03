# SPDX-License-Identifier: GPL-3.0-or-later
import configparser
import logging
import os
import threading
from pathlib import Path

import pytest
from jeepney import HeaderFields, MessageType, message_bus, new_error, new_method_return
from jeepney.io.blocking import open_dbus_connection

from hindsight import APP_ID, scope
from hindsight.scope import current_unit, ensure_own_scope, scope_name, unit_app_id

DATA = Path(__file__).resolve().parent.parent / "data"


def cgroup(unit):
    return f"0::/user.slice/user-1000.slice/user@1000.service/app.slice/{unit}\n"


def test_current_unit():
    assert current_unit(cgroup("app-org.chromium.Chromium-45609.scope")) == (
        "app-org.chromium.Chromium-45609.scope"
    )
    assert current_unit("") == ""


@pytest.mark.parametrize(
    "unit, app_id",
    [
        # Real units from the dev machine: VS Code's terminal, the Claude app.
        ("app-org.chromium.Chromium-45609.scope", "org.chromium.Chromium"),
        ("app-com.anthropic.Claude-16260.scope", "com.anthropic.Claude"),
        ("app-code@1ec51fe8ec7e4a3fb789977621083f06.service", "code"),
        ("app-io.github.audixdev.Hindsight-1234.scope", APP_ID),
        ("app-gnome-org.gnome.Terminal-99.scope", "org.gnome.Terminal"),
        ("app-io.github.audixdev.Hindsight@abc.service", APP_ID),
        ("init.scope", ""),
        ("session-2.scope", ""),
    ],
)
def test_unit_app_id(unit, app_id):
    assert unit_app_id(unit) == app_id


def test_scope_name_round_trips():
    assert unit_app_id(scope_name(APP_ID, 4242)) == APP_ID


def test_desktop_file_matches_app_id():
    path = DATA / f"{APP_ID}.desktop"
    entry = configparser.ConfigParser(interpolation=None)
    entry.optionxform = str
    entry.read(path)
    d = entry["Desktop Entry"]
    assert d["Name"] == "Hindsight"
    assert d["Exec"] == "hindsight"
    assert d["Type"] == "Application"


# ---- against a fake systemd on a private bus ----


class FakeSystemd(threading.Thread):
    def __init__(self, address, refuse=False):
        super().__init__(daemon=True)
        self.address, self.refuse = address, refuse
        self.calls = []
        self.ready = threading.Event()
        self.stopping = threading.Event()

    def run(self):
        conn = open_dbus_connection(bus=self.address)
        conn.send_and_get_reply(message_bus.RequestName(scope.SYSTEMD_NAME))
        self.ready.set()
        while not self.stopping.is_set():
            try:
                msg = conn.receive(timeout=0.05)
            except TimeoutError:
                continue
            if msg.header.message_type != MessageType.method_call:
                continue
            self.calls.append((msg.header.fields[HeaderFields.member], msg.body))
            if self.refuse:
                conn.send(new_error(msg, "org.freedesktop.DBus.Error.AccessDenied", "s", ("nope",)))
            else:
                conn.send(new_method_return(msg, "o", ("/org/freedesktop/systemd1/job/1",)))
        conn.close()


@pytest.fixture
def systemd(private_bus):
    made = []

    def make(**kw):
        s = FakeSystemd(private_bus, **kw)
        s.start()
        assert s.ready.wait(5)
        made.append(s)
        return s

    yield make
    for s in made:
        s.stopping.set()
        s.join(5)


def test_already_in_own_scope(monkeypatch, private_bus, systemd):
    fake = systemd()
    monkeypatch.setattr(scope, "_read_cgroup", lambda _pid: cgroup(scope_name(APP_ID, 1)))
    assert ensure_own_scope(APP_ID, bus=private_bus) == scope_name(APP_ID, 1)
    assert fake.calls == []


def test_moves_out_of_terminal_scope(monkeypatch, private_bus, systemd):
    fake = systemd()
    wanted = scope_name(APP_ID, os.getpid())
    units = iter(["app-org.chromium.Chromium-45609.scope", "app-org.chromium.Chromium-45609.scope"])
    monkeypatch.setattr(scope, "_read_cgroup", lambda _pid: cgroup(next(units, wanted)))
    assert ensure_own_scope(APP_ID, bus=private_bus) == wanted
    (member, (name, mode, props, aux)), = fake.calls
    assert member == "StartTransientUnit"
    assert name == wanted and mode == "fail" and aux == []
    assert ("PIDs", ("au", [os.getpid()])) in props


def test_systemd_refuses(monkeypatch, private_bus, systemd, caplog):
    systemd(refuse=True)
    monkeypatch.setattr(scope, "_read_cgroup", lambda _pid: cgroup("app-org.chromium.Chromium-1.scope"))
    with caplog.at_level(logging.WARNING):
        assert ensure_own_scope(APP_ID, bus=private_bus) == "app-org.chromium.Chromium-1.scope"
    assert "under 'org.chromium.Chromium'" in caplog.text


def test_no_systemd(monkeypatch, private_bus, caplog):
    monkeypatch.setattr(scope, "_read_cgroup", lambda _pid: cgroup("session-2.scope"))
    with caplog.at_level(logging.WARNING):
        ensure_own_scope(APP_ID, bus=private_bus)
    assert "Couldn't give Hindsight its own systemd scope" in caplog.text
