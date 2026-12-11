# SPDX-License-Identifier: GPL-3.0-or-later
import datetime as dt
import json
from pathlib import Path

import pytest

from hindsight.library import Clip, Library
from hindsight.libraryui import (
    ClipModel,
    LibraryController,
    LibraryWindow,
    format_duration,
    format_resolution,
    format_size,
    format_when,
    load_theme,
    matches,
    select_clips,
    theme_from_tokens,
)
from hindsight.media import MediaInfo, MediaWorker
from hindsight.resources import brand_dir


def test_format_duration():
    assert format_duration(None) == ""
    assert format_duration(29.6) == "0:30"
    assert format_duration(61) == "1:01"
    assert format_duration(3725) == "1:02:05"


def test_format_size():
    assert format_size(None) == ""
    assert format_size(512) == "512 B"
    assert format_size(3_275_345) == "3.3 MB"
    assert format_size(2_500_000_000) == "2.5 GB"


def test_format_when():
    now = dt.datetime(2026, 12, 3, 20, 0)
    ts = lambda *a: dt.datetime(*a).timestamp()  # noqa: E731
    assert format_when(ts(2026, 12, 3, 19, 24), now) == "Today, 19:24"
    assert format_when(ts(2026, 12, 2, 8, 5), now) == "Yesterday, 08:05"
    assert format_when(ts(2026, 11, 30, 21, 0), now).endswith(", 21:00")  # weekday name
    assert "2025" in format_when(ts(2025, 6, 1, 12, 0), now)


def test_format_resolution():
    assert format_resolution(1920, 1080) == "1920×1080"
    assert format_resolution(None, None) == ""


def test_theme_uses_dark_brand_tokens():
    tokens = json.loads((brand_dir() / "tokens.json").read_text())
    theme = theme_from_tokens(tokens)
    assert theme["bg"] == "#0B0C0F"
    assert theme["accent"] == "#FFB020"
    assert theme["onAccent"] == "#0B0C0F"
    assert theme["surfaceRaised"] == "#1A1C23"
    assert theme["amber500"] == "#FFB020"  # single-value token


@pytest.fixture
def controller(qapp, tmp_path):
    clips = tmp_path / "clips"
    clips.mkdir()
    library = Library(tmp_path / "db", clips, trash=lambda p: (p.unlink(), True)[1])
    c = LibraryController(library, MediaWorker(tmp_path / "thumbs"))
    yield c
    c.worker.stop()
    library.close()


def roles(model, row):
    index = model.index(row)
    names = {bytes(v).decode(): k for k, v in model.roleNames().items()}
    return {name: model.data(index, role) for name, role in names.items()}


def test_model_and_controller(controller, tmp_path):
    clips = controller.library.clips_dir
    (clips / "Replay_1.mp4").write_bytes(b"\0" * 2000)
    controller.refresh()
    model = controller.model
    assert model.rowCount() == 1 and model.count == 1
    row = roles(model, 0)
    assert row["title"] == "Replay_1"
    assert row["size"] == "2.0 KB"
    assert row["fileUrl"].startswith("file://") and row["fileUrl"].endswith("Replay_1.mp4")
    assert row["thumbnail"] == "" and row["duration"] == ""

    clip_id = row["clipId"]
    controller._on_info(clip_id, MediaInfo(30.0, 1920, 1080))
    assert roles(model, 0)["duration"] == "0:30"
    assert roles(model, 0)["resolution"] == "1920×1080"

    assert controller.rename(clip_id, "Ace") == ""
    assert roles(model, 0)["title"] == "Ace"
    assert controller.rename(clip_id, "a/b") == "The name can't contain “/”."
    assert controller.clip(clip_id)["title"] == "Ace"

    removed = []
    controller.clipRemoved.connect(removed.append)
    assert controller.remove(clip_id) == ""
    assert removed == [clip_id] and model.rowCount() == 0


def test_saved_clip_appears(controller):
    path = controller.library.clips_dir / "Replay_2.mp4"
    path.write_bytes(b"x")
    controller.add_saved_clip(path)
    assert roles(controller.model, 0)["title"] == "Replay_2"


def test_status(controller):
    controller.set_status("Buffer running · 30 s", True, "F8", 30)
    assert (controller.status, controller.live, controller.hotkey, controller.bufferSeconds) == (
        "Buffer running · 30 s", True, "F8", 30
    )


def test_window_loads_without_qml_errors(controller, wait_until):
    (controller.library.clips_dir / "Replay_1.mp4").write_bytes(b"x")
    window = LibraryWindow(controller)
    window.show()
    wait_until(lambda: False, timeout=0.3)
    assert window.window is not None
    assert window.errors == []
    window.window.setProperty("currentClip", -1)
    window.close()
    wait_until(lambda: False, timeout=0.1)


def test_load_theme_has_brand_dir():
    assert load_theme()["brandDir"].startswith("file://")



def test_every_icon_the_qml_uses_exists():
    """Every icon named on an `iconName:` or `svg/ui/` line must be in the brand set."""
    import re

    from hindsight.libraryui import QML_DIR

    names = set()
    for qml in QML_DIR.glob("*.qml"):
        for line in qml.read_text().splitlines():
            for expr in re.findall(r"iconName:\s*([^;\n]+)", line):
                names |= set(re.findall(r'"([a-z][a-z-]*)"', expr))
            if "/svg/ui/" in line:
                names |= set(re.findall(r'"([a-z][a-z-]*)"', line.split("/svg/ui/", 1)[1]))
                names |= set(re.findall(r"svg/ui/([a-z-]+)\.svg", line))
    assert {"back", "pause", "play", "volume", "volume-muted", "folder", "delete"} <= names
    missing = [n for n in sorted(names) if not (brand_dir() / "svg" / "ui" / f"{n}.svg").is_file()]
    assert missing == []


def test_release_clipboard_only_clears_our_file(controller, tmp_path):
    from PySide6.QtGui import QGuiApplication

    clip = tmp_path / "a.mp4"
    clip.write_bytes(b"x")
    clipboard = QGuiApplication.clipboard()
    assert controller.copyFile(str(clip)) == ""
    assert clipboard.mimeData().urls()[0].toLocalFile() == str(clip)
    clipboard.setText("copied later in another app")
    controller.release_clipboard()
    assert clipboard.text() == "copied later in another app"
    assert controller.copyFile(str(clip)) == ""
    controller.release_clipboard()
    data = clipboard.mimeData()
    assert data is None or not data.hasUrls()


def test_qml_color():
    from hindsight.libraryui import qml_color

    assert qml_color("rgba(255,176,32,0.14)") == "#24FFB020"
    assert qml_color("#FFB020") == "#FFB020"


def test_game_filter(controller):
    clips = controller.library.clips_dir
    (clips / "Deadlock").mkdir()
    (clips / "Deadlock" / "a.mp4").write_bytes(b"x")
    (clips / "b.mp4").write_bytes(b"x")
    controller.refresh()
    assert controller.games == ["Deadlock"] and controller.totalCount == 2
    controller.setGameFilter("Deadlock")
    assert controller.model.rowCount() == 1 and roles(controller.model, 0)["game"] == "Deadlock"
    (clips / "Deadlock" / "a.mp4").unlink()  # last clip of that game gone
    controller.refresh()
    assert controller.gameFilter == "" and controller.model.rowCount() == 1


def make(id, title, created_at, *, size=None, duration=None, game=None, favourite=False, note=""):
    return Clip(id, Path(f"/c/{title}.mp4"), title, created_at, duration=duration, size=size,
                game=game, favourite=favourite, note=note)


def test_matches_name_game_and_note_in_any_case():
    clip = make(1, "Hindsight_2026-12-01", 0, game="Counter-Strike 2", note="Clutch 1v3 on Mirage")
    assert matches(clip, "")
    assert matches(clip, "counter")
    assert matches(clip, "MIRAGE clutch")  # every word, any order
    assert matches(clip, "2026-12")
    assert not matches(clip, "mirage ace")


def test_select_clips_filters_and_sorts():
    a = make(1, "a", 100, size=500, duration=30, game="Deadlock", favourite=True)
    b = make(2, "b", 300, size=900, duration=10, note="deadlock ace")
    c = make(3, "c", 200, size=None, duration=None)
    d = make(4, "d", 300, size=100, duration=60, favourite=True)  # same time as b
    clips = [a, b, c, d]
    ids = lambda **kw: [x.id for x in select_clips(clips, **kw)]  # noqa: E731
    assert ids() == [4, 2, 3, 1]  # newest first; ties: higher id first
    assert ids(sort="oldest") == [1, 3, 2, 4]
    assert ids(sort="largest") == [2, 1, 4, 3]  # unknown size last
    assert ids(sort="longest") == [4, 1, 2, 3]  # unknown length last
    assert ids(favourites=True) == [4, 1]
    assert ids(query="deadlock") == [2, 1]  # b's note, a's game
    assert ids(game="Deadlock") == [1]
    assert ids(query="deadlock", favourites=True, sort="oldest") == [1]


def test_controller_favourites_notes_search_and_sort(controller):
    clips = controller.library.clips_dir
    (clips / "small.mp4").write_bytes(b"x" * 10)
    (clips / "big.mp4").write_bytes(b"x" * 1000)
    controller.refresh()
    by_title = {roles(controller.model, r)["title"]: roles(controller.model, r) for r in range(2)}
    small, big = by_title["small"]["clipId"], by_title["big"]["clipId"]
    assert by_title["small"]["favourite"] is False and by_title["small"]["note"] == ""
    assert [s["value"] for s in controller.sorts] == ["newest", "oldest", "largest", "longest"]

    assert controller.setFavourite(small, True) == ""
    assert controller.setNote(small, "first win") == ""
    assert controller.setNote(big, "x" * 300) == "The note can be at most 200 characters."
    row = roles(controller.model, controller.model.row_of(small))
    assert row["favourite"] is True and row["note"] == "first win"
    assert controller.clip(small)["favourite"] is True

    controller.setSort("largest")
    assert [roles(controller.model, r)["title"] for r in range(2)] == ["big", "small"]
    controller.setSort("nonsense")
    assert controller.sort == "largest"

    controller.setQuery("WIN")
    assert controller.filtered and controller.model.rowCount() == 1
    controller.setQuery("")
    controller.setFavouritesOnly(True)
    assert controller.model.rowCount() == 1 and controller.totalCount == 2
    # Unstarring keeps the clip in view until the filters change.
    assert controller.setFavourite(small, False) == ""
    assert controller.model.rowCount() == 1
    controller.refresh()
    assert controller.model.rowCount() == 0

    controller.setQuery("first")
    controller.clearFilters()
    assert (controller.query, controller.favouritesOnly, controller.filtered) == ("", False, False)
    assert controller.model.rowCount() == 2
    assert controller.setFavourite(9999, True) == "That clip is no longer in the library."
