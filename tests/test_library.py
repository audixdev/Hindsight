# SPDX-License-Identifier: GPL-3.0-or-later
import os
import sqlite3

import pytest

from hindsight.library import SCHEMA, Library, LibraryError, clean_title


@pytest.fixture
def clips_dir(tmp_path):
    d = tmp_path / "clips"
    d.mkdir()
    return d


@pytest.fixture
def trashed():
    return []


@pytest.fixture
def lib(tmp_path, clips_dir, trashed):
    def trash(path):
        trashed.append(path.name)
        path.unlink()
        return True

    library = Library(tmp_path / "data" / "library.db", clips_dir, trash=trash)
    yield library
    library.close()


def make_clip(folder, name, mtime=None):
    path = folder / name
    path.write_bytes(b"\0" * 100)
    if mtime is not None:
        os.utime(path, (mtime, mtime))
    return path


def test_add_and_list_newest_first(lib, clips_dir):
    old = lib.add(make_clip(clips_dir, "Replay_old.mp4", 1000))
    new = lib.add(make_clip(clips_dir, "Replay_new.mp4", 2000))
    assert [c.title for c in lib.clips()] == ["Replay_new", "Replay_old"]
    assert new.size == 100 and new.created_at == 2000
    assert lib.add(clips_dir / "Replay_old.mp4") == old  # no duplicates


def test_sync_finds_new_files_and_forgets_deleted_ones(lib, clips_dir):
    gone = lib.add(make_clip(clips_dir, "gone.mp4"))
    (clips_dir / "gone.mp4").unlink()
    make_clip(clips_dir, "a.mp4")
    make_clip(clips_dir, "b.mkv")
    make_clip(clips_dir, "notes.txt")
    make_clip(clips_dir, ".hidden.mp4")
    added, removed = lib.sync()
    assert sorted(c.title for c in added) == ["a", "b"]
    assert removed == [gone]
    assert lib.sync() == ([], [])


def test_sync_without_folder(tmp_path):
    library = Library(tmp_path / "db", tmp_path / "missing")
    assert library.sync() == ([], [])


def test_info_and_thumbnail(lib, clips_dir, tmp_path):
    clip = lib.add(make_clip(clips_dir, "a.mp4"))
    lib.set_info(clip.id, duration=30.2, width=1920, height=1080)
    thumb = tmp_path / "1.jpg"
    thumb.write_bytes(b"jpg")
    lib.set_thumbnail(clip.id, thumb)
    got = lib.get(clip.id)
    assert (got.duration, got.width, got.height, got.thumbnail) == (30.2, 1920, 1080, thumb)


def test_rename_renames_the_file(lib, clips_dir):
    clip = lib.add(make_clip(clips_dir, "Replay_1.mp4"))
    renamed = lib.rename(clip.id, "  Clutch   ace ")
    assert renamed.title == "Clutch ace"
    assert renamed.path == clips_dir / "Clutch ace.mp4"
    assert renamed.path.is_file() and not (clips_dir / "Replay_1.mp4").exists()
    assert lib.rename(clip.id, "Clutch ace") == renamed  # same name: nothing to do


def test_rename_refuses_existing_name(lib, clips_dir):
    a = lib.add(make_clip(clips_dir, "a.mp4"))
    make_clip(clips_dir, "b.mp4")
    with pytest.raises(LibraryError, match="already exists"):
        lib.rename(a.id, "b")


def test_rename_missing_file(lib, clips_dir):
    a = lib.add(make_clip(clips_dir, "a.mp4"))
    (clips_dir / "a.mp4").unlink()
    with pytest.raises(LibraryError, match="file is gone"):
        lib.rename(a.id, "c")


@pytest.mark.parametrize("bad, reason", [("", "empty"), ("   ", "empty"), ("a/b", "/"), (".x", "dot"), ("x" * 201, "at most")])
def test_clean_title_rejects(bad, reason):
    with pytest.raises(LibraryError, match=reason):
        clean_title(bad)


def test_remove_trashes_file_and_thumbnail(lib, clips_dir, trashed, tmp_path):
    clip = lib.add(make_clip(clips_dir, "a.mp4"))
    thumb = tmp_path / "t.jpg"
    thumb.write_bytes(b"x")
    lib.set_thumbnail(clip.id, thumb)
    lib.remove(clip.id)
    assert trashed == ["a.mp4"]
    assert not thumb.exists()
    assert lib.clips() == []


def test_remove_when_trash_fails(tmp_path, clips_dir):
    library = Library(tmp_path / "db", clips_dir, trash=lambda _p: False)
    clip = library.add(make_clip(clips_dir, "a.mp4"))
    with pytest.raises(LibraryError, match="trash"):
        library.remove(clip.id)
    assert library.get(clip.id) is not None


def test_database_survives_reopen(tmp_path, clips_dir):
    db = tmp_path / "db"
    first = Library(db, clips_dir)
    first.add(make_clip(clips_dir, "a.mp4"))
    first.close()
    second = Library(db, clips_dir)
    assert [c.title for c in second.clips()] == ["a"]
    assert second._db.execute("PRAGMA user_version").fetchone()[0] == len(SCHEMA)


def test_newer_database_is_refused(tmp_path, clips_dir):
    db = tmp_path / "db"
    conn = sqlite3.connect(db)
    conn.execute(f"PRAGMA user_version = {len(SCHEMA) + 1}")
    conn.close()
    with pytest.raises(LibraryError, match="newer Hindsight"):
        Library(db, clips_dir)


def test_rename_replays_keeps_library_entries(lib, clips_dir, tmp_path):
    plain = lib.add(make_clip(clips_dir, "Replay_2026-12-03_20-29-58.mp4"))
    titled = lib.add(make_clip(clips_dir, "Replay_2026-12-03_21-00-00.mp4"))
    with lib._db:  # a title the user set (as a DB-only title) must survive
        lib._db.execute("UPDATE clips SET title = 'Clutch' WHERE id = ?", (titled.id,))
    thumb = tmp_path / "t.jpg"
    thumb.write_bytes(b"x")
    lib.set_thumbnail(plain.id, thumb)
    untouched = make_clip(clips_dir, "Ace.mp4")
    new_file = make_clip(clips_dir, "Replay_2026-12-04_08-00-00.mkv")  # not in the library yet

    assert lib.rename_replays() == 3
    got = lib.get(plain.id)
    assert got.path == clips_dir / "Hindsight_2026-12-03_20-29-58.mp4"
    assert got.title == "Hindsight_2026-12-03_20-29-58"
    assert got.thumbnail == thumb
    assert lib.get(titled.id).title == "Clutch"
    assert untouched.exists()
    assert not new_file.exists() and (clips_dir / "Hindsight_2026-12-04_08-00-00.mkv").exists()
    assert lib.rename_replays() == 0  # nothing left to do
    added, removed = lib.sync()
    assert sorted(c.path.name for c in added) == ["Ace.mp4", "Hindsight_2026-12-04_08-00-00.mkv"]
    assert removed == []


@pytest.mark.parametrize("returned, expected", [(True, True), (False, False), ((True, "/t/a.mp4"), True), ((False, ""), False)])
def test_move_to_trash_handles_both_return_shapes(tmp_path, monkeypatch, returned, expected):
    """The real QFile.moveToTrash, as PySide6 6.11 returns it (a bool), and the
    tuple form. Patched so the test never touches your real trash."""
    from PySide6.QtCore import QFile

    from hindsight.library import move_to_trash

    clip = tmp_path / "a.mp4"
    clip.write_bytes(b"x")
    calls = []
    monkeypatch.setattr(QFile, "moveToTrash", staticmethod(lambda p: calls.append(p) or returned))
    assert move_to_trash(clip) is expected
    assert calls == [str(clip)]
    assert move_to_trash(tmp_path / "gone.mp4") is True  # already gone: nothing to do


def test_real_movetotrash_returns_a_bool(qapp):
    """Pins down what this PySide6 actually returns, without trashing anything."""
    from PySide6.QtCore import QFile

    assert QFile.moveToTrash("/nonexistent/hindsight-test.mp4") in (False, (False, ""))


def test_game_folders(lib, clips_dir):
    (clips_dir / "Deadlock").mkdir()
    (clips_dir / "Shared").mkdir()
    (clips_dir / ".cache").mkdir()
    make_clip(clips_dir, "root.mp4")
    make_clip(clips_dir / "Deadlock", "a.mp4")
    make_clip(clips_dir / "Shared", "copy (Discord).mp4")
    make_clip(clips_dir / ".cache", "x.mp4")
    added, _ = lib.sync()
    assert sorted((c.path.parent.name, c.game) for c in added) == [("Deadlock", "Deadlock"), ("clips", None)]
    assert lib.games() == ["Deadlock"]
    explicit = lib.add(make_clip(clips_dir, "b.mp4"), game="Roblox")
    assert explicit.game == "Roblox"
    assert lib.games() == ["Deadlock", "Roblox"]


def test_favourite_and_note(lib, clips_dir):
    clip = lib.add(make_clip(clips_dir, "a.mp4"))
    assert clip.favourite is False and clip.note == ""
    assert lib.set_favourite(clip.id, True).favourite is True
    assert lib.set_note(clip.id, "  clutch\n 1v3  ").note == "clutch 1v3"
    renamed = lib.rename(clip.id, "Ace")
    assert renamed.favourite is True and renamed.note == "clutch 1v3"  # survive a rename
    assert lib.set_note(clip.id, "").note == ""
    assert lib.set_favourite(clip.id, False).favourite is False


def test_note_too_long(lib, clips_dir):
    clip = lib.add(make_clip(clips_dir, "a.mp4"))
    with pytest.raises(LibraryError, match="at most 200"):
        lib.set_note(clip.id, "x" * 201)
    assert lib.get(clip.id).note == ""


def test_marks_on_a_missing_clip(lib):
    with pytest.raises(LibraryError, match="no longer in the library"):
        lib.set_favourite(999, True)
    with pytest.raises(LibraryError, match="no longer in the library"):
        lib.set_note(999, "x")


def test_version_1_database_is_upgraded(tmp_path, clips_dir):
    """A 0.2 library keeps its clips and gains favourite and note."""
    db = tmp_path / "db"
    conn = sqlite3.connect(db)
    conn.executescript(SCHEMA[0])
    conn.execute("INSERT INTO clips (path, title, created_at, game) VALUES (?, 'a', 1, 'Deadlock')",
                 (str(clips_dir / "a.mp4"),))
    conn.execute("PRAGMA user_version = 1")
    conn.commit()
    conn.close()
    library = Library(db, clips_dir)
    [clip] = library.clips()
    assert (clip.title, clip.game, clip.favourite, clip.note) == ("a", "Deadlock", False, "")
    assert library._db.execute("PRAGMA user_version").fetchone()[0] == len(SCHEMA)
    library.close()
