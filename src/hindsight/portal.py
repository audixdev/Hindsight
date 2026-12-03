# SPDX-License-Identifier: GPL-3.0-or-later
"""Global shortcuts through the XDG desktop portal (org.freedesktop.portal.GlobalShortcuts).

The portal owns the key binding: Hindsight suggests a key (F8), the desktop
asks the user to confirm it and stores it, and the user can change it in the
desktop's shortcut settings. Hindsight is told when the shortcut fires.

Written against GlobalShortcuts version 1 (Plasma 6.6). QtDBus can't send the
portal's `a(sa{sv})` shortcut list from Python, so this uses jeepney on its own
session-bus connection (hindsight.bus), driven by Qt's event loop.
Portal sessions belong to the connection that made them, so every call here
goes over that one connection.

Flow: Registry.Register (gives an unsandboxed app its app ID) -> CreateSession
-> BindShortcuts -> listen for Activated / ShortcutsChanged.
"""

from __future__ import annotations

import itertools
import logging
from dataclasses import dataclass

from jeepney import HeaderFields, MatchRule
from PySide6.QtCore import QObject, Signal

from hindsight.bus import AsyncBus, BusError

log = logging.getLogger(__name__)

PORTAL_NAME = "org.freedesktop.portal.Desktop"
PORTAL_PATH = "/org/freedesktop/portal/desktop"
SHORTCUTS_IFACE = "org.freedesktop.portal.GlobalShortcuts"
REQUEST_IFACE = "org.freedesktop.portal.Request"
SESSION_IFACE = "org.freedesktop.portal.Session"
REGISTRY_IFACE = "org.freedesktop.host.portal.Registry"

# Request.Response codes
RESPONSE_SUCCESS = 0
RESPONSE_CANCELLED = 1

_UNSUPPORTED_ERRORS = {
    "org.freedesktop.DBus.Error.UnknownMethod",
    "org.freedesktop.DBus.Error.UnknownInterface",
    "org.freedesktop.DBus.Error.UnknownObject",
}
_NO_PORTAL_ERRORS = {
    "org.freedesktop.DBus.Error.ServiceUnknown",
    "org.freedesktop.DBus.Error.NameHasNoOwner",
}


@dataclass(frozen=True)
class Shortcut:
    id: str
    description: str
    preferred_trigger: str


def sender_path_part(unique_name: str) -> str:
    """`:1.42` -> `1_42`, as the portal spec builds request and session paths."""
    return unique_name.lstrip(":").replace(".", "_")


def request_path(unique_name: str, token: str) -> str:
    return f"{PORTAL_PATH}/request/{sender_path_part(unique_name)}/{token}"


def shortcuts_body(shortcuts: list[Shortcut]) -> list:
    """The a(sa{sv}) argument of BindShortcuts, in jeepney's form."""
    return [
        (
            s.id,
            {
                "description": ("s", s.description),
                "preferred_trigger": ("s", s.preferred_trigger),
            },
        )
        for s in shortcuts
    ]


def triggers_from(shortcuts) -> dict[str, str]:
    """Map shortcut id -> the desktop's description of its key (e.g. "F8").

    An empty description means the desktop didn't assign a key, for example
    because it's already taken.
    """
    triggers = {}
    for shortcut_id, options in shortcuts or []:
        _sig, value = options.get("trigger_description", ("s", ""))
        triggers[shortcut_id] = str(value)
    return triggers


def _variant(results: dict, key: str, default=None):
    item = results.get(key)
    return item[1] if isinstance(item, tuple) and len(item) == 2 else default


class GlobalShortcuts(QObject):
    """Bind shortcuts through the portal and report when they're pressed."""

    activated = Signal(str)  # shortcut id
    bound = Signal(dict)  # {shortcut id: trigger description}
    triggersChanged = Signal(dict)  # same, when the user changes the key
    failed = Signal(str)  # user-facing message; the hotkey won't work

    def __init__(
        self,
        app_id: str,
        shortcuts: list[Shortcut],
        *,
        bus: str = "SESSION",
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._app_id = app_id
        self._shortcuts = list(shortcuts)
        self._address = bus
        # Portal sessions belong to the connection that made them: one per client.
        self._bus = AsyncBus(parent=self)
        self._bus.on_signal(self._on_signal)
        self._bus.lost.connect(self._fail)
        self._requests: dict[str, object] = {}
        self._tokens = itertools.count(1)
        self._session = ""
        self._triggers: dict[str, str] = {}
        self._failed = False

    @property
    def triggers(self) -> dict[str, str]:
        return dict(self._triggers)

    @property
    def session(self) -> str:
        return self._session

    # ---- lifecycle ----

    def start(self) -> None:
        try:
            self._bus.open(self._address)
        except BusError as e:
            self._fail(str(e))
            return
        sender = sender_path_part(self._bus.unique_name)
        self._bus.add_match(
            MatchRule(
                type="signal",
                interface=REQUEST_IFACE,
                member="Response",
                path_namespace=f"{PORTAL_PATH}/request/{sender}",
            )
        )
        self._bus.add_match(MatchRule(type="signal", interface=SHORTCUTS_IFACE, path=PORTAL_PATH))
        # Must be the first portal call on this connection. Older portals
        # don't have the registry; that's fine.
        self._bus.call(
            PORTAL_NAME,
            PORTAL_PATH,
            REGISTRY_IFACE,
            "Register",
            "sa{sv}",
            (self._app_id, {}),
            on_reply=lambda _body: self._create_session(),
            on_error=self._on_register_error,
        )

    def close(self) -> None:
        if self._session and self._bus.connected:
            self._bus.call(PORTAL_NAME, self._session, SESSION_IFACE, "Close")
        self._bus.close()
        self._session = ""

    # ---- portal conversation ----

    def _on_register_error(self, name: str, text: str) -> None:
        # Expected until the .desktop file is installed ("App info not found"):
        # the portal then takes the app ID from our systemd scope (see scope.py).
        log.debug("Portal registry refused the app ID: %s", text or name)
        self._create_session()

    def _create_session(self) -> None:
        session_token = f"hindsight_session{next(self._tokens)}"
        self._request(
            "CreateSession",
            "a{sv}",
            lambda token: ({"handle_token": ("s", token), "session_handle_token": ("s", session_token)},),
            self._on_session_created,
        )

    def _on_session_created(self, code: int, results: dict) -> None:
        if code != RESPONSE_SUCCESS:
            self._fail(f"The desktop refused a global shortcuts session (response {code}).")
            return
        self._session = str(_variant(results, "session_handle", ""))
        if not self._session:
            self._fail("The desktop portal didn't return a shortcuts session.")
            return
        log.debug("Global shortcuts session: %s", self._session)
        self._request(
            "BindShortcuts",
            "oa(sa{sv})sa{sv}",
            lambda token: (
                self._session,
                shortcuts_body(self._shortcuts),
                "",  # no parent window yet
                {"handle_token": ("s", token)},
            ),
            self._on_bound,
        )

    def _on_bound(self, code: int, results: dict) -> None:
        if code == RESPONSE_CANCELLED:
            self._fail(
                "The shortcut setup was cancelled, so the hotkey is off. "
                "Restart Hindsight to be asked again."
            )
            return
        if code != RESPONSE_SUCCESS:
            self._fail(f"The desktop couldn't set up the shortcut (response {code}).")
            return
        self._triggers = triggers_from(_variant(results, "shortcuts", []))
        self.bound.emit(dict(self._triggers))

    # ---- signals ----

    def _on_signal(self, msg) -> None:
        fields = msg.header.fields
        interface = fields.get(HeaderFields.interface)
        member = fields.get(HeaderFields.member)
        if interface == REQUEST_IFACE and member == "Response":
            handler = self._requests.pop(fields.get(HeaderFields.path), None)
            if handler:
                code, results = msg.body
                handler(int(code), results)
        elif interface == SHORTCUTS_IFACE and msg.body and msg.body[0] == self._session:
            if member == "Activated":
                self.activated.emit(str(msg.body[1]))
            elif member == "ShortcutsChanged":
                self._triggers = triggers_from(msg.body[1])
                self.triggersChanged.emit(dict(self._triggers))

    # ---- helpers ----

    def _request(self, method: str, signature: str, make_body, on_response) -> None:
        """Call a portal method that answers with a Request.Response signal."""
        token = f"hindsight{next(self._tokens)}"
        expected = request_path(self._bus.unique_name, token)
        self._requests[expected] = on_response

        def on_reply(body) -> None:
            actual = body[0] if body else expected
            if actual != expected and expected in self._requests:
                # Very old portals ignore handle_token.
                self._requests[actual] = self._requests.pop(expected)

        def on_error(name: str, text: str) -> None:
            self._requests.pop(expected, None)
            self._fail(self._error_message(name, text))

        self._bus.call(
            PORTAL_NAME,
            PORTAL_PATH,
            SHORTCUTS_IFACE,
            method,
            signature,
            make_body(token),
            on_reply=on_reply,
            on_error=on_error,
        )

    @staticmethod
    def _error_message(name: str, text: str) -> str:
        if name in _NO_PORTAL_ERRORS:
            return "The desktop portal (xdg-desktop-portal) isn't running."
        if name in _UNSUPPORTED_ERRORS:
            return "Your desktop's portal doesn't support global shortcuts."
        return f"The desktop portal returned an error: {text or name}"

    def _fail(self, message: str) -> None:
        if self._failed:
            return
        self._failed = True
        log.debug("Global shortcuts failed: %s", message)
        self.failed.emit(message)
