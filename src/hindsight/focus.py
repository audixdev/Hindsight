# SPDX-License-Identifier: GPL-3.0-or-later
"""What "only buffer while gaming" knows: which game is running, whether it has
focus, and when it didn't. No Qt here, so it's easy to test. Times are
time.monotonic() seconds.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from hindsight.games import ActiveWindow, Game

LINGER = 10.0  # keep the buffer this long after the game closes (crashes, restarts)
# Hide a little more than the report says: the alt-tab switcher appears before
# the window changes, and the report takes a moment.
PAD_BEFORE = 1.0
PAD_AFTER = 0.5
MAX_HISTORY = 86400.0  # the longest buffer there can be

Gaps = list[tuple[float, float]]


def process_alive(pid: int, proc: Path = Path("/proc")) -> bool:
    try:
        stat = (proc / str(pid) / "stat").read_text()
    except OSError:
        return False
    return stat.rsplit(")", 1)[-1].split()[0] not in ("Z", "X")


class FocusTracker:
    def __init__(self, alive: Callable[[int], bool] = process_alive) -> None:
        self._alive = alive
        self.reset()

    def reset(self) -> None:
        self.game: Game | None = None  # the running game; None means nothing to buffer
        self.focused = False
        self._pid = 0
        self._gone_since: float | None = None
        self._away_since: float | None = None
        self._gaps: Gaps = []

    def window(self, window: ActiveWindow | None, game: Game | None, now: float) -> None:
        """The focused window changed."""
        pid = window.pid if window else 0
        same = self.game is not None and pid == self._pid
        # A merely full-screen app doesn't take over from a game that's still
        # running: it may be something private.
        switch = game is not None and pid > 0 and (
            self.game is None or self._gone_since is not None or game.source != "fullscreen"
        )
        if switch or same:
            if switch:
                self.game, self._pid = game, pid
            self._gone_since = None
            self._back(now)
        elif self.game is not None:
            self._away(now)

    def tick(self, now: float) -> None:
        """Notice that the game has closed. Call every couple of seconds."""
        self._gaps = [g for g in self._gaps if g[1] > now - MAX_HISTORY]
        if self.game is None:
            return
        if self._gone_since is None:
            if not self._alive(self._pid):
                self._gone_since = now
                self._away(now)
        elif now - self._gone_since >= LINGER:
            self.reset()

    def gaps(self, now: float) -> Gaps:
        """When the game didn't have focus, up to now."""
        open_gap = [(self._away_since, now)] if self._away_since is not None else []
        return self._gaps + open_gap

    def _away(self, now: float) -> None:
        self.focused = False
        if self._away_since is None:
            self._away_since = now

    def _back(self, now: float) -> None:
        self.focused = True
        if self._away_since is not None:
            self._gaps.append((self._away_since, now))
            self._away_since = None


def clip_ranges(gaps: Gaps, saved_at: float, duration: float) -> Gaps:
    """The gaps as seconds into a clip of `duration` that ends at `saved_at`."""
    start_of_clip = saved_at - duration
    ranges: Gaps = []
    for begin, end in sorted(gaps):
        a = max(0.0, begin - PAD_BEFORE - start_of_clip)
        b = min(duration, end + PAD_AFTER - start_of_clip)
        if b <= a:
            continue
        if ranges and a <= ranges[-1][1]:
            ranges[-1] = (ranges[-1][0], max(ranges[-1][1], b))
        else:
            ranges.append((a, b))
    return [(round(a, 3), round(b, 3)) for a, b in ranges]
