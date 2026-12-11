# SPDX-License-Identifier: GPL-3.0-or-later
"""The clip library: an SQLite index of the clips folder.

The files are the truth. The database adds what's slow to work out (duration,
resolution, thumbnail) and what the files can't hold (game, favourite, note).
`sync()` brings it in line with the folder, so clips added or deleted outside
Hindsight show up correctly.
"""

from __future__ import annotations

import logging
import sqlite3
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

log = logging.getLogger(__name__)

VIDEO_SUFFIXES = (".mp4", ".mkv")
SKIPPED_FOLDERS = {"shared"}  # shareable copies, not clips
MAX_TITLE_LENGTH = 200
MAX_NOTE_LENGTH = 200

SCHEMA = [
    # version 1
    """
    CREATE TABLE clips (
        id          INTEGER PRIMARY KEY,
        path        TEXT NOT NULL UNIQUE,
        title       TEXT NOT NULL,
        created_at  REAL NOT NULL,
        duration    REAL,
        width       INTEGER,
        height      INTEGER,
        size        INTEGER,
        thumbnail   TEXT,
        game        TEXT
    );
    CREATE INDEX clips_created ON clips (created_at DESC);
    """,
    # version 2: favourites and notes
    """
    ALTER TABLE clips ADD COLUMN favourite INTEGER NOT NULL DEFAULT 0;
    ALTER TABLE clips ADD COLUMN note TEXT NOT NULL DEFAULT '';
    """,
]


class LibraryError(Exception):
    """A user-facing reason an action on a clip didn't work."""


@dataclass(frozen=True)
class Clip:
    id: int
    path: Path
    title: str
    created_at: float
    duration: float | None = None
    width: int | None = None
    height: int | None = None
    size: int | None = None
    thumbnail: Path | None = None
    game: str | None = None
    favourite: bool = False
    note: str = ""

    @classmethod
    def from_row(cls, row: sqlite3.Row) -> Clip:
        return cls(
            id=row["id"],
            path=Path(row["path"]),
            title=row["title"],
            created_at=row["created_at"],
            duration=row["duration"],
            width=row["width"],
            height=row["height"],
            size=row["size"],
            thumbnail=Path(row["thumbnail"]) if row["thumbnail"] else None,
            game=row["game"],
            favourite=bool(row["favourite"]),
            note=row["note"],
        )


def is_clip_file(path: Path) -> bool:
    return path.suffix.lower() in VIDEO_SUFFIXES and path.is_file() and not path.name.startswith(".")


def clean_title(title: str) -> str:
    """Validate a new clip name; it becomes the file name."""
    title = " ".join(title.split())
    if not title:
        raise LibraryError("The name can't be empty.")
    if "/" in title or "\0" in title:
        raise LibraryError("The name can't contain “/”.")
    if title in (".", "..") or title.startswith("."):
        raise LibraryError("The name can't start with a dot.")
    if len(title) > MAX_TITLE_LENGTH:
        raise LibraryError(f"The name can be at most {MAX_TITLE_LENGTH} characters.")
    return title


def clean_note(note: str) -> str:
    """A short, single-line note. Empty clears it."""
    note = " ".join(note.split())
    if len(note) > MAX_NOTE_LENGTH:
        raise LibraryError(f"The note can be at most {MAX_NOTE_LENGTH} characters.")
    return note


def move_to_trash(path: Path) -> bool:
    from PySide6.QtCore import QFile

    if not path.exists():
        return True
    # PySide6 returns a plain bool for this overload; some versions return
    # (ok, path_in_trash). Accept both.
    result = QFile.moveToTrash(str(path))
    return bool(result[0] if isinstance(result, tuple) else result)


class Library:
    def __init__(
        self,
        db_path: Path,
        clips_dir: Path,
        *,
        trash: Callable[[Path], bool] = move_to_trash,
    ) -> None:
        self.clips_dir = clips_dir
        self._trash = trash
        db_path.parent.mkdir(parents=True, exist_ok=True)
        self._db = sqlite3.connect(str(db_path))
        self._db.row_factory = sqlite3.Row
        self._db.execute("PRAGMA journal_mode=WAL")
        self._migrate()

    def close(self) -> None:
        self._db.close()

    def _migrate(self) -> None:
        version = self._db.execute("PRAGMA user_version").fetchone()[0]
        if version > len(SCHEMA):
            raise LibraryError(
                "The clip library was made by a newer Hindsight. Update Hindsight to open it."
            )
        for number, script in enumerate(SCHEMA[version:], start=version + 1):
            with self._db:
                self._db.executescript(script)
                self._db.execute(f"PRAGMA user_version = {number}")

    # ---- reading ----

    def clips(self) -> list[Clip]:
        rows = self._db.execute("SELECT * FROM clips ORDER BY created_at DESC, id DESC")
        return [Clip.from_row(r) for r in rows]

    def get(self, clip_id: int) -> Clip | None:
        row = self._db.execute("SELECT * FROM clips WHERE id = ?", (clip_id,)).fetchone()
        return Clip.from_row(row) if row else None

    def find(self, path: Path) -> Clip | None:
        row = self._db.execute("SELECT * FROM clips WHERE path = ?", (str(path),)).fetchone()
        return Clip.from_row(row) if row else None

    # ---- writing ----

    def game_folder(self, path: Path) -> str | None:
        """The game a clip belongs to by its folder: <clips>/<game>/clip.mp4."""
        parent = path.absolute().parent
        if parent != self.clips_dir.absolute() and parent.parent == self.clips_dir.absolute():
            if parent.name.lower() not in SKIPPED_FOLDERS:
                return parent.name
        return None

    def clip_files(self) -> list[Path]:
        """Clips in the clips folder and in its game folders (one level down)."""
        files = []
        try:
            entries = sorted(self.clips_dir.iterdir())
        except OSError:
            return files
        for entry in entries:
            if is_clip_file(entry):
                files.append(entry)
            elif entry.is_dir() and not entry.name.startswith(".") and entry.name.lower() not in SKIPPED_FOLDERS:
                try:
                    files += sorted(p for p in entry.iterdir() if is_clip_file(p))
                except OSError:
                    continue
        return files

    def add(self, path: Path, created_at: float | None = None, game: str | None = None) -> Clip:
        """Add a clip file (or return the existing entry for it). Without a
        game, a clip in a game folder belongs to that game."""
        path = path.absolute()
        game = game or self.game_folder(path)
        existing = self.find(path)
        if existing:
            return existing
        if created_at is None:
            try:
                created_at = path.stat().st_mtime
            except OSError:
                created_at = time.time()
        try:
            size = path.stat().st_size
        except OSError:
            size = None
        with self._db:
            cur = self._db.execute(
                "INSERT INTO clips (path, title, created_at, size, game) VALUES (?, ?, ?, ?, ?)",
                (str(path), path.stem, created_at, size, game),
            )
        return self.get(cur.lastrowid)

    def set_info(self, clip_id: int, *, duration: float | None, width: int | None, height: int | None) -> None:
        with self._db:
            self._db.execute(
                "UPDATE clips SET duration = ?, width = ?, height = ? WHERE id = ?",
                (duration, width, height, clip_id),
            )

    def set_thumbnail(self, clip_id: int, thumbnail: Path | None) -> None:
        with self._db:
            self._db.execute(
                "UPDATE clips SET thumbnail = ? WHERE id = ?",
                (str(thumbnail) if thumbnail else None, clip_id),
            )

    def rename(self, clip_id: int, title: str) -> Clip:
        """Rename the clip and its file. Raises LibraryError with a reason."""
        clip = self.get(clip_id)
        if clip is None:
            raise LibraryError("That clip is no longer in the library.")
        title = clean_title(title)
        new_path = clip.path.with_name(title + clip.path.suffix)
        if new_path == clip.path:
            return clip
        if new_path.exists() or self.find(new_path):
            raise LibraryError("A clip with that name already exists.")
        try:
            clip.path.rename(new_path)
        except FileNotFoundError:
            raise LibraryError("The clip's file is gone. It may have been moved or deleted.") from None
        except OSError as e:
            raise LibraryError(f"Couldn't rename the file: {e.strerror or e}") from None
        with self._db:
            self._db.execute(
                "UPDATE clips SET path = ?, title = ? WHERE id = ?", (str(new_path), title, clip_id)
            )
        return self.get(clip_id)

    def set_favourite(self, clip_id: int, favourite: bool) -> Clip:
        return self._update(clip_id, "favourite", int(bool(favourite)))

    def set_note(self, clip_id: int, note: str) -> Clip:
        """Raises LibraryError if the note is too long."""
        return self._update(clip_id, "note", clean_note(note))

    def _update(self, clip_id: int, column: str, value) -> Clip:
        with self._db:
            cur = self._db.execute(f"UPDATE clips SET {column} = ? WHERE id = ?", (value, clip_id))
        if cur.rowcount == 0:
            raise LibraryError("That clip is no longer in the library.")
        return self.get(clip_id)

    def games(self) -> list[str]:
        rows = self._db.execute("SELECT DISTINCT game FROM clips WHERE game IS NOT NULL ORDER BY game COLLATE NOCASE")
        return [r[0] for r in rows]

    def remove(self, clip_id: int) -> None:
        """Move the clip's file to the trash and forget it. Raises LibraryError."""
        clip = self.get(clip_id)
        if clip is None:
            return
        if clip.path.exists() and not self._trash(clip.path):
            raise LibraryError("Couldn't move the clip to the trash.")
        self._forget(clip)

    def rename_replays(self) -> int:
        """Rename gpu-screen-recorder's `Replay_<date>_<time>` files in the clips
        folder to `Hindsight_<date>_<time>`, keeping their library entries.
        Titles the user changed are kept. Returns how many were renamed."""
        from hindsight.gsr import hindsight_name

        renamed = 0
        try:
            files = sorted(p for p in self.clips_dir.iterdir() if is_clip_file(p))
        except OSError:
            return 0
        for path in files:
            new = hindsight_name(path)
            if new is None:
                continue
            try:
                path.rename(new)
            except OSError as e:
                log.warning("Couldn't rename %s: %s", path.name, e.strerror or e)
                continue
            renamed += 1
            clip = self.find(path.absolute())
            if clip is not None:
                title = new.stem if clip.title == path.stem else clip.title
                with self._db:
                    self._db.execute(
                        "UPDATE clips SET path = ?, title = ? WHERE id = ?",
                        (str(new.absolute()), title, clip.id),
                    )
        if renamed:
            log.info("Renamed %d clip(s) from Replay_… to Hindsight_….", renamed)
        return renamed

    def sync(self) -> tuple[list[Clip], list[Clip]]:
        """Match the library to the clips folder. Returns (added, removed)."""
        removed = [c for c in self.clips() if not c.path.exists()]
        for clip in removed:
            self._forget(clip)
        added = []
        for path in self.clip_files():
            if self.find(path.absolute()) is None:
                added.append(self.add(path))
        if added or removed:
            log.info("Library: %d new clip(s), %d gone.", len(added), len(removed))
        return added, removed

    def _forget(self, clip: Clip) -> None:
        if clip.thumbnail:
            clip.thumbnail.unlink(missing_ok=True)
        with self._db:
            self._db.execute("DELETE FROM clips WHERE id = ?", (clip.id,))
