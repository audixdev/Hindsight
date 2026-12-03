# SPDX-License-Identifier: GPL-3.0-or-later
"""Give Hindsight its own systemd scope, so desktops know which app it is.

xdg-desktop-portal identifies unsandboxed apps by their systemd unit name
(`app-<app id>-<random>.scope`). A process started from a terminal inherits the
terminal's scope: run from VS Code's terminal, Hindsight looks like
`org.chromium.Chromium`, and Plasma files its global shortcut under that name.

Desktop launchers solve this by moving each app into its own scope. Hindsight
does the same at startup, through systemd's user D-Bus API, unless it's
already in a scope of its own (for example when started from its .desktop file).
"""

from __future__ import annotations

import logging
import os
import re
import time
from pathlib import Path

from jeepney import DBusAddress, MessageType, new_method_call
from jeepney.io.blocking import open_dbus_connection

log = logging.getLogger(__name__)

SYSTEMD_NAME = "org.freedesktop.systemd1"
SYSTEMD_PATH = "/org/freedesktop/systemd1"
SYSTEMD_MANAGER = "org.freedesktop.systemd1.Manager"

# systemd's XDG app unit names: app[-<launcher>]-<app id>[@<random>].service
# or app[-<launcher>]-<app id>-<random>.scope
_APP_UNIT = re.compile(r"^app-(?:.+-)?(?P<id>[^-@]+?)(?:@[^.]*\.service|-[^-]*\.scope|\.service)$")


def current_unit(cgroup_text: str) -> str:
    """The systemd unit (last path part) from /proc/<pid>/cgroup (cgroup v2)."""
    for line in cgroup_text.splitlines():
        if line.startswith("0::"):
            return line[3:].rstrip("/").rsplit("/", 1)[-1]
    return ""


def unit_app_id(unit: str) -> str:
    """The app ID a desktop portal would derive from a unit name, or ""."""
    m = _APP_UNIT.match(unit)
    return m.group("id") if m else ""


def scope_name(app_id: str, pid: int) -> str:
    return f"app-{app_id}-{pid}.scope"


def _read_cgroup(pid: int) -> str:
    try:
        return Path(f"/proc/{pid}/cgroup").read_text()
    except OSError:
        return ""


def ensure_own_scope(app_id: str, *, bus: str = "SESSION", timeout: float = 2.0) -> str:
    """Move this process into `app-<app_id>-<pid>.scope` if it isn't in one already.

    Returns the unit it ends up in. Failures are logged, never raised: the app
    still works, but the desktop may file its shortcut under another app.
    """
    pid = os.getpid()
    unit = current_unit(_read_cgroup(pid))
    if unit_app_id(unit) == app_id:
        log.debug("Already in our own systemd unit %s.", unit)
        return unit
    wanted = scope_name(app_id, pid)
    try:
        conn = open_dbus_connection(bus=bus)
    except Exception as e:  # noqa: BLE001
        _warn_scope(unit, f"no session bus ({e})")
        return unit
    try:
        msg = new_method_call(
            DBusAddress(SYSTEMD_PATH, SYSTEMD_NAME, SYSTEMD_MANAGER),
            "StartTransientUnit",
            "ssa(sv)a(sa(sv))",
            (
                wanted,
                "fail",
                [
                    ("PIDs", ("au", [pid])),
                    ("Description", ("s", "Hindsight")),
                    ("CollectMode", ("s", "inactive-or-failed")),
                ],
                [],
            ),
        )
        reply = conn.send_and_get_reply(msg, timeout=timeout)
        if reply.header.message_type == MessageType.error:
            _warn_scope(unit, reply.body[0] if reply.body else "systemd refused")
            return unit
    except Exception as e:  # noqa: BLE001 (timeouts, no systemd)
        _warn_scope(unit, str(e) or type(e).__name__)
        return unit
    finally:
        conn.close()
    # The move happens when systemd runs the job; it's quick.
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        unit_now = current_unit(_read_cgroup(pid))
        if unit_now == wanted:
            log.debug("Moved into systemd scope %s.", wanted)
            return unit_now
        time.sleep(0.02)
    _warn_scope(unit, "systemd didn't move the process in time")
    return current_unit(_read_cgroup(pid))


def _warn_scope(unit: str, reason: str) -> None:
    other = unit_app_id(unit)
    where = f" under {other!r}" if other else ""
    log.warning(
        "Couldn't give Hindsight its own systemd scope (%s). The desktop may file "
        "the hotkey%s instead of under Hindsight.",
        reason,
        where,
    )
