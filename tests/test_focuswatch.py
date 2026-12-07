# SPDX-License-Identifier: GPL-3.0-or-later
"""The persistent KWin script. KWin itself can't run here."""

from hindsight import games
from hindsight.gamedetect import GameDetector


def detector(tmp_path, bus):
    d = GameDetector(
        service="a.b", object_path="/a", interface="a.b", script_dir=tmp_path,
        steam=games.SteamLibrary([]), proc=tmp_path / "proc", bus=bus,
    )  # fmt: skip
    d.start()
    return d


def test_without_kwin_the_problem_is_reported(qapp, tmp_path, private_bus, wait_until):
    d = detector(tmp_path, private_bus)
    problems = []
    d.watch(lambda *a: None, problems.append)
    assert wait_until(lambda: problems)
    assert "KWin" in problems[0]
    d.close()


def test_reports_need_the_watch_token(qapp, tmp_path, private_bus):
    d = detector(tmp_path, private_bus)
    seen = []
    d.watch(lambda window, game: seen.append(window), lambda m: None)
    script = (tmp_path / "hindsight-focus-watch.js").read_text()
    assert "windowActivated.connect" in script and d._watch_token in script
    d.report("wrong", "5", "x", "y", "false")
    d.report(d._watch_token, "5", "x", "y", "true")
    assert [(w.pid, w.fullscreen) for w in seen] == [(5, True)]
    d.unwatch()
    assert not (tmp_path / "hindsight-focus-watch.js").exists()
    d.close()
