# SPDX-License-Identifier: GPL-3.0-or-later
"""Desktop notifications (org.freedesktop.Notifications) with actions.

Uses jeepney (hindsight.bus) because QtDBus can't send the `as` actions list.
If no notification service is running, notifications are skipped; the log
still has every message.
"""

from __future__ import annotations

import html
import logging
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from jeepney import HeaderFields, MatchRule
from PySide6.QtCore import QObject

from hindsight import APP_ID, APP_NAME
from hindsight.bus import AsyncBus, BusError

log = logging.getLogger(__name__)

NOTIFY_NAME = "org.freedesktop.Notifications"
NOTIFY_PATH = "/org/freedesktop/Notifications"
NOTIFY_IFACE = "org.freedesktop.Notifications"

URGENCY_LOW, URGENCY_NORMAL, URGENCY_CRITICAL = 0, 1, 2

# Action keys
OPEN = "open"
SHOW_IN_FOLDER = "show"
RETRY = "retry"
DEFAULT = "default"  # clicking the notification itself


@dataclass(frozen=True)
class Notification:
    summary: str
    body: str = ""
    actions: tuple[tuple[str, str], ...] = ()  # (key, label)
    urls: tuple[str, ...] = ()
    urgency: int = URGENCY_NORMAL
    timeout_ms: int = -1  # server default
    data: dict = field(default_factory=dict, compare=False)


def display_path(path: Path, home: Path | None = None) -> str:
    home = home or Path.home()
    try:
        return "~/" + str(path.relative_to(home))
    except ValueError:
        return str(path)


def clip_saved(path: Path, seconds: int | None, game: str | None = None) -> Notification:
    folder = display_path(path.parent)
    if seconds and game:
        body = f"Last {seconds} s of {game} saved to {folder}"
    elif seconds:
        body = f"Last {seconds} s saved to {folder}"
    elif game:
        body = f"{game} clip saved to {folder}"
    else:
        body = f"Saved to {folder}"
    return Notification(
        "Clip saved",
        body,
        actions=((DEFAULT, "Open clip"), (OPEN, "Open clip"), (SHOW_IN_FOLDER, "Show in folder")),
        urls=(path.absolute().as_uri(),),
        data={"path": str(path)},
    )


def save_failed(message: str) -> Notification:
    return Notification("Couldn't save the clip", message)


def buffer_stopped(message: str) -> Notification:
    return Notification(
        "Replay buffer stopped",
        message,
        actions=((RETRY, "Retry"),),
        urgency=URGENCY_CRITICAL,
    )


def games_unavailable(message: str) -> Notification:
    return Notification("Can't detect games", f"{message} The buffer stays off. Turn off Only while gaming in Settings.")


def mask_failed(message: str) -> Notification:
    return Notification(
        "This clip shows your screen while tabbed out",
        f"Couldn't hide those parts: {message}",
        urgency=URGENCY_CRITICAL,
    )


def hotkey_problem(message: str) -> Notification:
    return Notification("Hotkey isn't working", f"{message} `hindsight save` still works.")


def notify_args(n: Notification, app_icon: str, replaces_id: int = 0) -> tuple:
    """Arguments of Notifications.Notify (susssasa{sv}i)."""
    actions: list[str] = []
    for key, label in n.actions:
        actions += [key, label]
    hints = {
        "desktop-entry": ("s", APP_ID),
        "x-kde-display-appname": ("s", APP_NAME),
        "urgency": ("y", n.urgency),
    }
    if n.urls:
        hints["x-kde-urls"] = ("as", list(n.urls))
    return (
        APP_NAME,
        replaces_id,
        app_icon,
        n.summary,
        html.escape(n.body, quote=False),  # servers may treat the body as markup
        actions,
        hints,
        n.timeout_ms,
    )


ActionHandler = Callable[[str, Notification], None]


class Notifier(QObject):
    def __init__(self, *, app_icon: str = "", bus: str = "SESSION", parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._app_icon = app_icon
        self._address = bus
        self._bus = AsyncBus(parent=self)
        self._bus.on_signal(self._on_signal)
        self._bus.lost.connect(lambda msg: log.warning("Notifications are off: %s", msg))
        self._shown: dict[int, tuple[Notification, ActionHandler | None]] = {}

    def start(self) -> bool:
        try:
            self._bus.open(self._address)
        except BusError as e:
            log.warning("Notifications are off: %s", e)
            return False
        self._bus.add_match(MatchRule(type="signal", interface=NOTIFY_IFACE, path=NOTIFY_PATH))
        return True

    def close(self) -> None:
        self._bus.close()

    def show(self, n: Notification, on_action: ActionHandler | None = None) -> None:
        if not self._bus.connected:
            return

        def on_reply(body) -> None:
            self._shown[int(body[0])] = (n, on_action)

        def on_error(name: str, text: str) -> None:
            log.debug("Couldn't show a notification: %s", text or name)

        self._bus.call(
            NOTIFY_NAME,
            NOTIFY_PATH,
            NOTIFY_IFACE,
            "Notify",
            "susssasa{sv}i",
            notify_args(n, self._app_icon),
            on_reply=on_reply,
            on_error=on_error,
        )

    def _on_signal(self, msg) -> None:
        member = msg.header.fields.get(HeaderFields.member)
        if member == "ActionInvoked":
            notification_id, key = msg.body
            n, handler = self._shown.get(int(notification_id), (None, None))
            if handler and n:
                handler(str(key), n)
        elif member == "NotificationClosed":
            self._shown.pop(int(msg.body[0]), None)
