# SPDX-License-Identifier: GPL-3.0-or-later
import threading
import time
from pathlib import Path

import pytest
from jeepney import HeaderFields, MessageType, message_bus, new_error, new_method_return
from jeepney.io.blocking import open_dbus_connection

from hindsight import games
from hindsight.games import ActiveWindow, Game, SteamLibrary, folder_name, identify, parse_vdf

# Shapes of the dev laptop's real files (paths shortened).
LIBRARYFOLDERS = """"libraryfolders"
{
	"0"
	{
		"path"		"%s"
		"label"		""
		"apps"
		{
			"1070560"		"223012461"
			"1422450"		"1"
		}
	}
	"1"
	{
		"path"		"%s"
	}
	"2"
	{
		"path"		"/run/media/nobody/Unplugged/SteamLibrary"
	}
}
"""


def manifest(appid, name, installdir):
    return f'"AppState"\n{{\n\t"appid"\t\t"{appid}"\n\t"name"\t\t"{name}"\n\t"installdir"\t\t"{installdir}"\n}}\n'


@pytest.fixture
def steam(tmp_path):
    root = tmp_path / "home" / ".local/share/Steam"
    other = tmp_path / "ssd" / "SteamLibrary"
    (root / "steamapps").mkdir(parents=True)
    (other / "steamapps").mkdir(parents=True)
    (root / "steamapps/libraryfolders.vdf").write_text(LIBRARYFOLDERS % (root, other))
    (root / "steamapps/appmanifest_1070560.acf").write_text(manifest(1070560, "Steam Linux Runtime 1.0 (scout)", "SteamLinuxRuntime"))
    (root / "steamapps/appmanifest_2805060.acf").write_text(manifest(2805060, "Proton 9.0", "Proton 9.0"))
    (root / "steamapps/appmanifest_1422450.acf").write_text(manifest(1422450, "Deadlock", "Deadlock"))
    (other / "steamapps/appmanifest_730.acf").write_text(manifest(730, "Counter-Strike 2", "Counter-Strike Global Offensive"))
    return SteamLibrary(games.steam_roots(tmp_path / "home") + [])


def test_parse_vdf_nested():
    data = parse_vdf('"a"\n{\n\t"b"\t\t"1"\n\t"c"\n\t{\n\t\t"d"\t"x \\"y\\""\n\t}\n}\n')
    assert data == {"a": {"b": "1", "c": {"d": 'x "y"'}}}


def test_steam_library_spans_library_folders(steam):
    assert steam.name_for_id("1422450") == "Deadlock"
    assert steam.name_for_id("730") == "Counter-Strike 2"  # on the second drive
    assert steam.name_for_dir("counter-strike global offensive") == "Counter-Strike 2"
    assert steam.name_for_id("999") is None


def make_proc(tmp_path, tree):
    """tree: {pid: (ppid, comm, [argv])} -> a fake /proc."""
    proc = tmp_path / "proc"
    for pid, (ppid, comm, argv) in tree.items():
        d = proc / str(pid)
        d.mkdir(parents=True)
        (d / "comm").write_text(comm + "\n")
        (d / "stat").write_text(f"{pid} ({comm}) S {ppid} 1 1 0\n")
        (d / "cmdline").write_bytes(("\0".join(argv) + "\0").encode())
    return proc


STEAM = (1, "steam", ["/home/q/.local/share/Steam/ubuntu12_32/steam"])
REAPER = (100, "reaper", ["/home/q/.local/share/Steam/ubuntu12_32/reaper", "SteamLaunch", "AppId=730", "--",
                          "/home/q/.local/share/Steam/steamapps/common/SteamLinuxRuntime_sniper/_v2-entry-point"])  # fmt: skip


def test_native_steam_game(tmp_path, steam):
    proc = make_proc(tmp_path, {
        100: STEAM, 200: REAPER,
        300: (200, "cs2", ["/ssd/SteamLibrary/steamapps/common/Counter-Strike Global Offensive/game/bin/linuxsteamrt64/cs2"]),
    })  # fmt: skip
    assert identify(ActiveWindow(300, "cs2", "Counter-Strike 2", True), steam, proc) == Game("Counter-Strike 2", "steam")


def test_proton_game_skips_runtime_and_proton(tmp_path, steam):
    proc = make_proc(tmp_path, {
        100: STEAM,
        200: (100, "reaper", ["reaper", "SteamLaunch", "AppId=1422450", "--", "x"]),
        300: (200, "pv-adverb", ["/s/steamapps/common/SteamLinuxRuntime_sniper/pressure-vessel/bin/pv-adverb"]),
        400: (300, "python3", ["python3", "/s/steamapps/common/Proton 9.0/proton", "waitforexitandrun"]),
        500: (400, "project8.exe", ["Z:\\home\\q\\.local\\share\\Steam\\steamapps\\common\\Deadlock\\game\\bin\\win64\\project8.exe"]),
    })  # fmt: skip
    assert identify(ActiveWindow(500, "steam_app_1422450", "Deadlock", True), steam, proc) == Game("Deadlock", "steam")


def test_proton_game_without_appid_uses_install_folder(tmp_path, steam):
    proc = make_proc(tmp_path, {
        400: (1, "python3", ["python3", "/s/steamapps/common/Proton 9.0/proton", "run"]),
        500: (400, "game.exe", ["Z:\\s\\steamapps\\common\\Counter-Strike Global Offensive\\game.exe"]),
    })  # fmt: skip
    assert identify(ActiveWindow(500, "game.exe", "x", False), steam, proc) == Game("Counter-Strike 2", "steam")


def test_steam_app_window_class(tmp_path, steam):
    proc = make_proc(tmp_path, {500: (1, "wine64-preload", ["C:\\game.exe"])})
    assert identify(ActiveWindow(500, "steam_app_1422450", "", True), steam, proc) == Game("Deadlock", "steam")


def test_unknown_steam_install_folder(tmp_path, steam):
    proc = make_proc(tmp_path, {500: (1, "game", ["/s/steamapps/common/Some Indie Game/game.x86_64"])})
    assert identify(ActiveWindow(500, "game", "Indie", False), steam, proc) == Game("Some Indie Game", "steam")


def test_lutris_game_uses_window_title(tmp_path, steam):
    proc = make_proc(tmp_path, {
        100: (1, "lutris", ["/usr/bin/python3", "/usr/bin/lutris"]),
        200: (100, "wine64-preload", ["/x/wine64-preloader", "C:\\Games\\Osu\\osu!.exe"]),
    })  # fmt: skip
    assert identify(ActiveWindow(200, "osu!.exe", "osu!  ", False), steam, proc) == Game("osu!", "launcher")


def test_fullscreen_game_and_everyday_apps(tmp_path, steam):
    proc = make_proc(tmp_path, {
        100: (1, "sober", ["/app/bin/sober"]),
        200: (1, "brave", ["/opt/brave/brave"]),
    })  # fmt: skip
    roblox = ActiveWindow(100, "io.github.CoderDayton.nightcap", "Roblox", True)
    assert identify(roblox, steam, proc) == Game("Roblox", "fullscreen")
    assert identify(ActiveWindow(100, "org.vinegarhq.Sober", "Roblox", False), steam, proc) is None  # windowed
    assert identify(ActiveWindow(200, "brave-browser", "YouTube", True), steam, proc) is None
    assert identify(ActiveWindow(200, "org.mozilla.firefox", "Video", True), steam, proc) is None


def test_steam_client_and_desktop(tmp_path, steam):
    proc = make_proc(tmp_path, {100: STEAM, 200: (1, "plasmashell", ["plasmashell"])})
    assert identify(ActiveWindow(100, "steam", "Steam", True), steam, proc) is None
    assert identify(ActiveWindow(200, "plasmashell", "Desktop", True), steam, proc) is None
    assert identify(ActiveWindow(999, "gone", "x", True), steam, proc) is None  # process already exited


def test_running_steam_game(tmp_path, steam):
    proc = make_proc(tmp_path, {100: STEAM, 200: REAPER})
    assert games.running_steam_game(steam, proc) == Game("Counter-Strike 2", "steam")
    two = make_proc(tmp_path / "b", {
        100: STEAM, 200: REAPER, 300: (100, "reaper", ["reaper", "SteamLaunch", "AppId=1422450", "--", "x"]),
    })  # fmt: skip
    assert games.running_steam_game(steam, two) is None  # two games: can't tell


@pytest.mark.parametrize("name, folder", [
    ("Counter-Strike 2", "Counter-Strike 2"),
    ("Tom Clancy's Rainbow Six® Siege", "Tom Clancy's Rainbow Six® Siege"),
    ("AC/DC: Rock Band", "AC DC Rock Band"),
    ('Who? "Me"', "Who Me"),
    ("..hidden.", "hidden"),
    ("Shared", "Shared (game)"),
    ("", "Unknown game"),
    ("x" * 200, "x" * 80),
])  # fmt: skip
def test_folder_name(name, folder):
    assert folder_name(name) == folder


def test_kwin_script_reports_back():
    js = games.kwin_script("h7", "io.github.audixdev.Hindsight", "/io/github/audixdev/Hindsight", "io.github.audixdev.Hindsight")
    assert '"ReportActiveWindow"' in js and '"h7"' in js and "workspace.activeWindow" in js


# ---- the detector against a fake KWin ----


class FakeKWin(threading.Thread):
    def __init__(self, address, *, answer=True):
        super().__init__(daemon=True)
        self.address, self.answer = address, answer
        self.calls = []
        self.ready = threading.Event()
        self.stopping = threading.Event()

    def run(self):
        conn = open_dbus_connection(bus=self.address)
        conn.send_and_get_reply(message_bus.RequestName("org.kde.KWin"))
        self.ready.set()
        while not self.stopping.is_set():
            try:
                msg = conn.receive(timeout=0.05)
            except TimeoutError:
                continue
            if msg.header.message_type != MessageType.method_call:
                continue
            member = msg.header.fields[HeaderFields.member]
            self.calls.append((member, msg.header.fields[HeaderFields.path], msg.body))
            if member == "loadScript":
                conn.send(new_method_return(msg, "i", (3,)) if self.answer else new_error(msg, "org.kde.Error", "s", ("no",)))
            elif member == "unloadScript":
                conn.send(new_method_return(msg, "b", (True,)))
            else:
                conn.send(new_method_return(msg))
        conn.close()


@pytest.fixture
def kwin(private_bus):
    made = []

    def make(**kw):
        k = FakeKWin(private_bus, **kw)
        k.start()
        assert k.ready.wait(5)
        made.append(k)
        return k

    yield make
    for k in made:
        k.stopping.set()
        k.join(5)


def make_detector(tmp_path, private_bus, steam, proc, timeout_ms=700):
    from hindsight.gamedetect import GameDetector

    d = GameDetector(service="x.y", object_path="/x", interface="x.y", script_dir=tmp_path / "kwin",
                     steam=steam, proc=proc, bus=private_bus, timeout_ms=timeout_ms)  # fmt: skip
    d.start()
    return d


def test_detector_runs_the_kwin_script(qapp, wait_until, tmp_path, private_bus, steam, kwin):
    fake = kwin()
    proc = make_proc(tmp_path, {100: STEAM, 200: REAPER, 300: (200, "cs2", ["cs2"])})
    det = make_detector(tmp_path, private_bus, steam, proc)
    got = []
    det.detect(got.append)
    assert wait_until(lambda: any(c[0] == "run" for c in fake.calls))
    (load,) = [c for c in fake.calls if c[0] == "loadScript"]
    script_path, plugin = load[2]
    token = plugin.rsplit("-", 1)[1]
    assert f'"{token}"' in Path(script_path).read_text()
    assert ("run", "/Scripting/Script3", ()) in fake.calls
    det.report(token, "300", "cs2", "Counter-Strike 2", "true")
    assert got == [Game("Counter-Strike 2", "steam")]
    assert wait_until(lambda: any(c[0] == "unloadScript" for c in fake.calls))
    assert not Path(script_path).exists()  # cleaned up
    det.report(token, "300", "cs2", "x", "true")  # a late duplicate is ignored
    assert len(got) == 1
    det.close()


def test_detector_times_out_to_fallback(qapp, wait_until, tmp_path, private_bus, steam, kwin):
    kwin()
    proc = make_proc(tmp_path, {100: STEAM, 200: REAPER})
    det = make_detector(tmp_path, private_bus, steam, proc, timeout_ms=200)
    got = []
    det.detect(got.append)  # nobody reports back
    assert wait_until(lambda: got, timeout=3)
    assert got == [Game("Counter-Strike 2", "steam")]  # the one running Steam game
    det.close()


def test_detector_without_kwin(qapp, wait_until, tmp_path, private_bus, steam):
    proc = make_proc(tmp_path, {100: STEAM})
    det = make_detector(tmp_path, private_bus, steam, proc)
    got = []
    det.detect(got.append)
    assert wait_until(lambda: got)
    assert got == [None]
    t0 = time.monotonic()
    det.detect(got.append)  # KWin known missing now: answers at once
    assert got == [None, None] and time.monotonic() - t0 < 0.1
    det.close()
