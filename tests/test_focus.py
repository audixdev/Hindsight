# SPDX-License-Identifier: GPL-3.0-or-later
from hindsight.focus import LINGER, FocusTracker, clip_ranges, process_alive
from hindsight.games import ActiveWindow, Game

GAME = Game("Deadlock", "steam")
GAME_WINDOW = ActiveWindow(100, "steam_app_1", "Deadlock", True)
BROWSER = ActiveWindow(200, "firefox", "Mail", False)


def tracker(alive=lambda pid: True):
    return FocusTracker(alive)


def test_no_game_until_one_gets_focus():
    t = tracker()
    t.window(BROWSER, None, 1)
    assert t.game is None and t.gaps(2) == []


def test_alt_tab_and_back():
    t = tracker()
    t.window(GAME_WINDOW, GAME, 10)
    t.window(BROWSER, None, 20)
    assert t.game == GAME and not t.focused
    assert t.gaps(25) == [(20, 25)]
    # The same process counts even if it isn't recognised this time (windowed).
    t.window(GAME_WINDOW, None, 30)
    assert t.focused and t.gaps(40) == [(20, 30)]


def test_a_fullscreen_app_doesnt_take_over_from_a_running_game():
    t = tracker()
    t.window(GAME_WINDOW, GAME, 1)
    t.window(ActiveWindow(300, "passwords", "Vault", True), Game("Vault", "fullscreen"), 2)
    assert t.game == GAME and not t.focused


def test_another_steam_game_takes_over():
    t = tracker()
    t.window(GAME_WINDOW, GAME, 1)
    t.window(ActiveWindow(400, "x", "Other", True), Game("Other", "steam"), 2)
    assert t.game.name == "Other" and t.focused


def test_the_session_ends_a_while_after_the_game_closes():
    running = {100}
    t = tracker(lambda pid: pid in running)
    t.window(GAME_WINDOW, GAME, 1)
    running.clear()
    t.tick(5)
    assert t.game == GAME and not t.focused
    t.tick(5 + LINGER - 1)
    assert t.game == GAME
    t.tick(5 + LINGER)
    assert t.game is None and t.gaps(100) == []


def test_clip_ranges_are_relative_padded_and_merged():
    # A 30 s clip saved at t=100 covers 70..100.
    assert clip_ranges([(80, 85)], 100, 30) == [(9.0, 15.5)]
    assert clip_ranges([(10, 20)], 100, 30) == []  # before the clip
    assert clip_ranges([(60, 75), (99, 100)], 100, 30) == [(0.0, 5.5), (28.0, 30.0)]
    assert clip_ranges([(80, 85), (86, 90)], 100, 30) == [(9.0, 20.5)]


def test_process_alive(tmp_path):
    (tmp_path / "5").mkdir()
    (tmp_path / "5" / "stat").write_text("5 (a game) S 1 5")
    assert process_alive(5, tmp_path)
    (tmp_path / "5" / "stat").write_text("5 (a game) Z 1 5")
    assert not process_alive(5, tmp_path)
    assert not process_alive(6, tmp_path)
