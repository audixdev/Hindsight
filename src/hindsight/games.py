# SPDX-License-Identifier: GPL-3.0-or-later
"""Which game is the clip from?

When a save starts, Hindsight asks KWin for the focused window (a tiny KWin
script that reports its pid, app class and title back over D-Bus; this works
on Wayland, where apps can't see other windows). Then it looks at that
process and its parents:

1. Steam starts games through `reaper SteamLaunch AppId=<id> -- ...`, so the
   app ID is in a parent's command line. The name comes from the game's
   appmanifest_<id>.acf in one of the Steam library folders.
2. A `steamapps/common/<folder>/` path in the game's command line (Proton
   games run the .exe from there) is matched against the manifests too.
   Proton and the Steam Linux Runtime are Steam "apps" as well and show up in
   every Proton game's chain, so they're skipped.
3. Games started from Lutris, Heroic, Bottles or Wine are named after their
   window title.
4. Any other full-screen window is taken to be a game and named after its
   title (native and Flatpak games, Roblox clients), unless it's a browser,
   video player or other everyday app (`_NOT_FULLSCREEN_GAMES`).

Anything else (a windowed browser, the desktop) has no game. Without KWin, a single
running Steam game is used.

Command lines are readable for any process; environments usually are too,
for our own user, but aren't needed.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from pathlib import Path

log = logging.getLogger(__name__)

MAX_FOLDER_NAME = 80
RESERVED_FOLDERS = {"shared"}  # where shareable copies go

# Steam "apps" that are tools every Proton game runs through, not games.
_TOOL_PREFIXES = ("proton", "steamlinuxruntime", "steam linux runtime", "steamworks shared", "steamvr")
# Launchers whose children are games; the window title names the game.
_LAUNCHERS = {
    "lutris", "heroic", "legendary", "gogdl", "nile", "bottles", "bottles-cli",
    "umu-run", "wine", "wine64", "wine-preloader", "wine64-preloader", "wineserver",
}  # fmt: skip
_NOT_GAMES = {"steam", "steamwebhelper", "plasmashell", "kwin_wayland", "kwin_x11", "krunner"}
# Full screen but not games: matched against the words of the window's app
# class (`org.mozilla.firefox` -> firefox; not substrings: "CoderDayton" isn't "code").
_NOT_FULLSCREEN_GAMES = frozenset({
    "firefox", "chromium", "chrome", "brave", "vivaldi", "opera", "edge", "librewolf", "zen", "floorp", "epiphany",
    "mpv", "vlc", "celluloid", "haruna", "totem", "smplayer", "dragonplayer", "kodi", "jellyfin", "plex",
    "freetube", "obs", "dolphin", "okular", "gwenview", "libreoffice", "konsole", "kitty", "alacritty",
    "wezterm", "foot", "code", "codium", "discord", "vesktop", "spotify", "hindsight",
    "systemsettings", "krita", "gimp", "blender", "kdenlive", "shotcut", "msedge", "thorium",
})  # fmt: skip


def everyday_app(resource_class: str) -> bool:
    return any(word in _NOT_FULLSCREEN_GAMES for word in re.split(r"[^a-z0-9]+", resource_class.lower()))

_APPID = re.compile(r"(?:^|\s)AppId=(\d+)(?:\s|$)")
_STEAM_CLASS = re.compile(r"^steam_app_(\d+)$")  # Proton games' window class
_COMMON = re.compile(r"steamapps[/\\]common[/\\]([^/\\]+)[/\\]", re.IGNORECASE)


@dataclass(frozen=True)
class Game:
    name: str
    source: str  # "steam", "launcher"


@dataclass(frozen=True)
class ActiveWindow:
    pid: int
    resource_class: str = ""
    caption: str = ""
    fullscreen: bool = False


# ---- Steam data ----


def parse_vdf(text: str) -> dict:
    """Valve's KeyValues text format (libraryfolders.vdf, appmanifest_*.acf)."""
    tokens = re.findall(r'"((?:[^"\\]|\\.)*)"|([{}])', text)
    root: dict = {}
    stack = [root]
    key = None
    for quoted, brace in tokens:
        if brace == "{":
            child: dict = {}
            if key is not None:
                stack[-1][key] = child
            stack.append(child)
            key = None
        elif brace == "}":
            if len(stack) > 1:
                stack.pop()
            key = None
        elif key is None:
            key = quoted.replace('\\"', '"').replace("\\\\", "\\")
        else:
            stack[-1][key] = quoted.replace('\\"', '"').replace("\\\\", "\\")
            key = None
    return root


def steam_roots(home: Path) -> list[Path]:
    candidates = [
        home / ".local/share/Steam",
        home / ".steam/steam",
        home / ".steam/root",
        home / ".var/app/com.valvesoftware.Steam/.local/share/Steam",  # Flatpak Steam
        home / ".var/app/com.valvesoftware.Steam/data/Steam",
    ]
    seen, roots = set(), []
    for c in candidates:
        try:
            resolved = c.resolve()
        except OSError:
            continue
        if resolved not in seen and (resolved / "steamapps").is_dir():
            seen.add(resolved)
            roots.append(resolved)
    return roots


def is_tool(name: str) -> bool:
    return name.strip().lower().startswith(_TOOL_PREFIXES)


class SteamLibrary:
    """App names by ID and by install folder, from every Steam library folder."""

    def __init__(self, roots: list[Path]) -> None:
        self._roots = roots
        self._by_id: dict[str, str] | None = None
        self._by_dir: dict[str, str] = {}

    def _load(self) -> None:
        self._by_id = {}
        folders: list[Path] = []
        for root in self._roots:
            folders.append(root / "steamapps")
            try:
                data = parse_vdf((root / "steamapps" / "libraryfolders.vdf").read_text(errors="replace"))
            except OSError:
                continue
            for entry in data.get("libraryfolders", {}).values():
                if isinstance(entry, dict) and entry.get("path"):
                    folders.append(Path(entry["path"]) / "steamapps")
        seen = set()
        for folder in folders:
            if folder in seen:
                continue
            seen.add(folder)
            try:
                manifests = list(folder.glob("appmanifest_*.acf"))
            except OSError:  # an unplugged drive
                continue
            for manifest in manifests:
                try:
                    app = parse_vdf(manifest.read_text(errors="replace")).get("AppState", {})
                except OSError:
                    continue
                appid, name, installdir = app.get("appid"), app.get("name"), app.get("installdir")
                if appid and name:
                    self._by_id[appid] = name
                    if installdir:
                        self._by_dir[installdir.lower()] = name

    def name_for_id(self, appid: str) -> str | None:
        if self._by_id is None:
            self._load()
        return self._by_id.get(appid)

    def name_for_dir(self, installdir: str) -> str | None:
        if self._by_id is None:
            self._load()
        return self._by_dir.get(installdir.lower())

    def reload(self) -> None:
        self._by_id = None
        self._by_dir = {}


# ---- processes ----


@dataclass(frozen=True)
class Proc:
    pid: int
    comm: str
    cmdline: list[str]


def read_proc(pid: int, proc: Path = Path("/proc")) -> tuple[Proc, int] | None:
    """The process and its parent's pid."""
    base = proc / str(pid)
    try:
        stat = (base / "stat").read_text()
        cmdline = (base / "cmdline").read_bytes().decode(errors="replace").split("\0")
        comm = (base / "comm").read_text().strip()
    except OSError:
        return None
    ppid = int(stat.rsplit(")", 1)[1].split()[1])
    return Proc(pid, comm, [a for a in cmdline if a]), ppid


def process_chain(pid: int, proc: Path = Path("/proc"), limit: int = 16) -> list[Proc]:
    """The process and its ancestors, nearest first, stopping before pid 1."""
    chain = []
    while pid > 1 and len(chain) < limit:
        found = read_proc(pid, proc)
        if found is None:
            break
        p, pid = found
        chain.append(p)
    return chain


def _basename(arg: str) -> str:
    return re.split(r"[/\\]", arg)[-1].lower()


def steam_appid(chain: list[Proc]) -> str | None:
    for p in chain:
        if "SteamLaunch" in p.cmdline:
            m = _APPID.search(" ".join(p.cmdline))
            if m:
                return m.group(1)
    return None


def common_dirs(chain: list[Proc]) -> list[str]:
    """steamapps/common/<folder> names in the chain's command lines, nearest first."""
    found = []
    for p in chain:
        for arg in p.cmdline:
            for folder in _COMMON.findall(arg):
                if not is_tool(folder) and folder not in found:
                    found.append(folder)
    return found


def clean_caption(caption: str) -> str:
    return " ".join(caption.split())[:MAX_FOLDER_NAME]


def identify(window: ActiveWindow, steam: SteamLibrary, proc: Path = Path("/proc")) -> Game | None:
    if window.resource_class.lower() in _NOT_GAMES:
        return None
    chain = process_chain(window.pid, proc)
    if not chain or chain[0].comm.lower() in _NOT_GAMES:
        return None
    appid = steam_appid(chain)
    m = _STEAM_CLASS.match(window.resource_class.lower())
    if appid is None and m and m.group(1) != "0":
        appid = m.group(1)
    if appid:
        name = steam.name_for_id(appid)
        if name and not is_tool(name):
            return Game(name, "steam")
    for folder in common_dirs(chain):
        return Game(steam.name_for_dir(folder) or folder, "steam")
    if appid:  # a Steam game whose manifest we couldn't read
        return Game(clean_caption(window.caption) or f"Steam app {appid}", "steam")
    launched = any(_basename(p.comm) in _LAUNCHERS or (p.cmdline and _basename(p.cmdline[0]) in _LAUNCHERS) for p in chain)
    exe = any(arg.lower().endswith(".exe") for p in chain[:1] for arg in p.cmdline[:2])
    if (launched or exe) and window.caption.strip():
        return Game(clean_caption(window.caption), "launcher")
    if window.fullscreen and window.caption.strip() and not everyday_app(window.resource_class):
        return Game(clean_caption(window.caption), "fullscreen")
    return None


def running_steam_game(steam: SteamLibrary, proc: Path = Path("/proc")) -> Game | None:
    """Without a focused window: the Steam game that's running, if there's exactly one."""
    names = set()
    try:
        entries = [e for e in proc.iterdir() if e.name.isdigit()]
    except OSError:
        return None
    for entry in entries:
        found = read_proc(int(entry.name), proc)
        if found is None:
            continue
        p, _ = found
        if "SteamLaunch" in p.cmdline:
            appid = steam_appid([p])
            name = steam.name_for_id(appid) if appid else None
            if name and not is_tool(name):
                names.add(name)
    return Game(names.pop(), "steam") if len(names) == 1 else None


def folder_name(game: str) -> str:
    """A safe folder name for a game."""
    name = re.sub(r"[/\\\x00-\x1f\x7f]", " ", game)
    name = re.sub(r'[<>:"|?*]', "", name)  # awkward on shared drives and in other OSes
    name = " ".join(name.split()).strip(" .")
    name = name[:MAX_FOLDER_NAME].rstrip(" .")
    if not name:
        return "Unknown game"
    if name.lower() in RESERVED_FOLDERS:
        return f"{name} (game)"
    return name


KWIN_SCRIPT = """// Written by Hindsight: report the focused window once, then stop.
const w = workspace.activeWindow;
callDBus("{service}", "{path}", "{interface}", "ReportActiveWindow",
         "{token}",
         w ? String(w.pid) : "0",
         w ? String(w.resourceClass) : "",
         w ? String(w.caption) : "",
         w ? String(w.fullScreen) : "false");
"""


def kwin_script(token: str, service: str, path: str, interface: str) -> str:
    return KWIN_SCRIPT.format(token=token, service=service, path=path, interface=interface)


# Stays loaded while "only buffer while gaming" is on: reports every focus change.
KWIN_WATCH_SCRIPT = """// Written by Hindsight: report the focused window whenever it changes.
let current = null;
function report() {{
    const w = workspace.activeWindow;
    callDBus("{service}", "{path}", "{interface}", "ReportActiveWindow",
             "{token}",
             w ? String(w.pid) : "0",
             w ? String(w.resourceClass) : "",
             w ? String(w.caption) : "",
             w ? String(w.fullScreen) : "false");
}}
function follow() {{
    if (current) {{
        try {{ current.fullScreenChanged.disconnect(report); }} catch (e) {{}}
    }}
    current = workspace.activeWindow;
    if (current) current.fullScreenChanged.connect(report);
    report();
}}
workspace.windowActivated.connect(follow);
follow();
"""


def kwin_watch_script(token: str, service: str, path: str, interface: str) -> str:
    return KWIN_WATCH_SCRIPT.format(token=token, service=service, path=path, interface=interface)
