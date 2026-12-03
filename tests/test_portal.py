# SPDX-License-Identifier: GPL-3.0-or-later
"""GlobalShortcuts portal client against a fake portal on a private bus."""

import logging

import pytest
from conftest import RunningApp
from fake_portal import FakePortal

from hindsight import APP_ID
from hindsight.app import SAVE_SHORTCUT, hotkey_message
from hindsight.portal import (
    GlobalShortcuts,
    Shortcut,
    request_path,
    sender_path_part,
    shortcuts_body,
    triggers_from,
)

SAVE = Shortcut("save-clip", "Save a clip", "F8")


def test_request_path():
    assert sender_path_part(":1.42") == "1_42"
    assert request_path(":1.42", "tok") == "/org/freedesktop/portal/desktop/request/1_42/tok"


def test_shortcuts_body():
    assert shortcuts_body([SAVE]) == [
        ("save-clip", {"description": ("s", "Save a clip"), "preferred_trigger": ("s", "F8")})
    ]


def test_triggers_from():
    shortcuts = [
        ("save-clip", {"description": ("s", "Save a clip"), "trigger_description": ("s", "F8")}),
        ("other", {"description": ("s", "Other")}),
    ]
    assert triggers_from(shortcuts) == {"save-clip": "F8", "other": ""}
    assert triggers_from(None) == {}


def test_hotkey_message():
    assert hotkey_message({SAVE_SHORTCUT: "F8"}, "F8") == (logging.INFO, "Press F8 to save a clip.")
    level, msg = hotkey_message({SAVE_SHORTCUT: ""}, "F8")
    assert level == logging.WARNING and "F8 may already be in use" in msg


# ---- against the fake portal ----


@pytest.fixture
def portal(private_bus):
    made = []

    def make(**kw):
        p = FakePortal(private_bus, **kw)
        p.start()
        assert p.ready.wait(5)
        made.append(p)
        return p

    yield make
    for p in made:
        p.stop()


@pytest.fixture
def client(qapp, private_bus):
    made = []

    def make():
        c = GlobalShortcuts(APP_ID, [SAVE], bus=private_bus)
        made.append(c)
        return c

    yield make
    for c in made:
        c.close()


def collect(signal):
    got = []
    signal.connect(got.append)
    return got


def test_bind_and_activate(portal, client, wait_until):
    fake = portal()
    gs = client()
    bound, pressed = collect(gs.bound), collect(gs.activated)
    gs.start()
    assert wait_until(lambda: bound)
    assert bound[0] == {"save-clip": "F8"}
    assert fake.app_ids == [APP_ID]
    sid, opts = fake.bound[0][0]
    assert sid == "save-clip" and opts["preferred_trigger"] == ("s", "F8")

    fake.activate("save-clip")
    assert wait_until(lambda: pressed)
    assert pressed == ["save-clip"]


def test_user_changes_key(portal, client, wait_until):
    fake = portal()
    gs = client()
    bound, changed = collect(gs.bound), collect(gs.triggersChanged)
    gs.start()
    assert wait_until(lambda: bound)
    fake.change_trigger("Ctrl+F9")
    assert wait_until(lambda: changed)
    assert changed[0] == {"save-clip": "Ctrl+F9"}
    assert gs.triggers == {"save-clip": "Ctrl+F9"}


def test_close_closes_session(portal, client, wait_until):
    fake = portal()
    gs = client()
    bound = collect(gs.bound)
    gs.start()
    assert wait_until(lambda: bound)
    session = gs.session
    gs.close()
    assert wait_until(lambda: fake.closed == [session])


def test_works_without_registry(portal, client, wait_until):
    portal(registry=False)
    gs = client()
    bound = collect(gs.bound)
    gs.start()
    assert wait_until(lambda: bound)


def test_user_cancels(portal, client, wait_until):
    portal(bind_response=1)
    gs = client()
    failed = collect(gs.failed)
    gs.start()
    assert wait_until(lambda: failed)
    assert "cancelled" in failed[0]


def test_key_already_taken(portal, client, wait_until):
    portal(trigger="")
    gs = client()
    bound = collect(gs.bound)
    gs.start()
    assert wait_until(lambda: bound)
    assert bound[0] == {"save-clip": ""}


def test_portal_without_global_shortcuts(portal, client, wait_until):
    portal(shortcuts=False)
    gs = client()
    failed = collect(gs.failed)
    gs.start()
    assert wait_until(lambda: failed)
    assert "doesn't support global shortcuts" in failed[0]


def test_no_portal_running(client, wait_until):
    gs = client()
    failed = collect(gs.failed)
    gs.start()
    assert wait_until(lambda: failed)
    assert "isn't running" in failed[0]


def test_no_bus(qapp):
    gs = GlobalShortcuts(APP_ID, [SAVE], bus="unix:path=/nonexistent/bus")
    failed = collect(gs.failed)
    gs.start()
    assert failed and "session bus" in failed[0]


def test_hotkey_saves_a_clip(portal, app_env, tmp_path):
    """The whole app: the fake portal fires the shortcut, a clip appears."""
    fake = portal()
    app = RunningApp(app_env)
    try:
        assert app.wait_for("Replay buffer running"), "".join(app.log)
        assert app.wait_for("Press F8 to save a clip."), "".join(app.log)
        fake.activate("save-clip")
        assert app.wait_for("Clip saved:"), "".join(app.log)
    finally:
        assert app.stop() == 0
    clips = list((tmp_path / "home" / "Videos" / "Hindsight").iterdir())
    assert len(clips) == 1 and clips[0].suffix == ".mp4"
    assert fake.closed  # session closed on exit


def test_no_hotkey_flag(portal, app_env):
    fake = portal()
    app = RunningApp(app_env, "--no-hotkey")
    try:
        assert app.wait_for("Replay buffer running"), "".join(app.log)
    finally:
        app.stop()
    assert not fake.sessions
    assert not any("Press F8" in line for line in app.log)

