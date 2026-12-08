# SPDX-License-Identifier: GPL-3.0-or-later
"""Clip details and thumbnails through ffprobe/ffmpeg, run in the background."""

from __future__ import annotations

import json
import logging
import shutil
from collections import deque
from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QObject, QProcess, Signal

log = logging.getLogger(__name__)

THUMBNAIL_WIDTH = 480


@dataclass(frozen=True)
class MediaInfo:
    duration: float | None = None
    width: int | None = None
    height: int | None = None


def probe_command(path: Path, binary: str = "ffprobe") -> list[str]:
    return [
        binary,
        "-v", "error",
        "-print_format", "json",
        "-show_entries", "format=duration:stream=codec_type,width,height",
        str(path),
    ]  # fmt: skip


def parse_probe(text: str) -> MediaInfo:
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        return MediaInfo()
    duration = None
    try:
        duration = float(data.get("format", {}).get("duration"))
    except (TypeError, ValueError):
        pass
    width = height = None
    for stream in data.get("streams", []):
        if stream.get("codec_type") == "video":
            width, height = stream.get("width"), stream.get("height")
            break
    return MediaInfo(duration, width, height)


def thumbnail_time(duration: float | None) -> float:
    """A frame a little way in: the first frames are often black or mid-transition."""
    if not duration:
        return 0.0
    return round(min(2.0, duration / 3), 2)


def thumbnail_command(src: Path, dst: Path, at: float, binary: str = "ffmpeg") -> list[str]:
    return [
        binary,
        "-y",
        "-v", "error",
        "-threads", "1",  # a game may be running
        "-ss", str(at),
        "-i", str(src),
        "-frames:v", "1",
        "-vf", f"scale={THUMBNAIL_WIDTH}:-2",
        "-q:v", "4",
        str(dst),
    ]  # fmt: skip


class MediaWorker(QObject):
    """Probes clips and makes thumbnails one at a time, without blocking the UI."""

    infoReady = Signal(int, object)  # clip id, MediaInfo
    thumbnailReady = Signal(int, str)  # clip id, thumbnail path

    def __init__(self, thumbnails_dir: Path, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._thumbs = thumbnails_dir
        self._ffprobe = shutil.which("ffprobe")
        self._ffmpeg = shutil.which("ffmpeg")
        self._queue: deque[tuple[int, Path]] = deque()
        self._process: QProcess | None = None
        self._current: tuple[int, Path] | None = None
        self._step = ""
        self._info = MediaInfo()
        self._warned = False

    @property
    def busy(self) -> bool:
        return self._current is not None or bool(self._queue)

    def add(self, clip_id: int, path: Path) -> None:
        if not (self._ffprobe and self._ffmpeg):
            if not self._warned:
                log.warning("ffmpeg isn't installed, so clips get no thumbnails or durations.")
                self._warned = True
            return
        if (clip_id, path) not in self._queue and self._current != (clip_id, path):
            self._queue.append((clip_id, path))
            if self._current is None:
                self._next()

    def stop(self) -> None:
        self._queue.clear()
        if self._process is not None:
            self._process.kill()
            self._process.waitForFinished(1000)
        self._process = None
        self._current = None

    def _next(self) -> None:
        if not self._queue:
            self._current = None
            self._process = None  # it's being deleted
            return
        self._current = self._queue.popleft()
        self._step = "probe"
        self._run(probe_command(self._current[1], self._ffprobe))

    def _run(self, command: list[str]) -> None:
        proc = QProcess(self)
        proc.setProgram(command[0])
        proc.setArguments(command[1:])
        proc.finished.connect(self._on_finished)
        proc.errorOccurred.connect(self._on_error)
        self._process = proc
        proc.start()

    def _on_error(self, error: QProcess.ProcessError) -> None:
        if error == QProcess.ProcessError.FailedToStart:
            log.warning("Couldn't run ffmpeg: %s", self._process.errorString() if self._process else error)
            self._next()

    def _on_finished(self, exit_code: int, _status: QProcess.ExitStatus) -> None:
        proc, current = self._process, self._current
        if proc is None or current is None or self.sender() is not proc:
            return
        proc.deleteLater()
        clip_id, path = current
        if self._step == "probe":
            self._info = parse_probe(bytes(proc.readAllStandardOutput().data()).decode(errors="replace"))
            if exit_code != 0:
                log.debug("ffprobe failed for %s: %s", path, bytes(proc.readAllStandardError().data()).decode(errors="replace"))
            self.infoReady.emit(clip_id, self._info)
            self._thumbs.mkdir(parents=True, exist_ok=True)
            self._step = "thumbnail"
            dst = self._thumbs / f"{clip_id}.jpg"
            self._run(thumbnail_command(path, dst, thumbnail_time(self._info.duration), self._ffmpeg))
            return
        dst = self._thumbs / f"{clip_id}.jpg"
        if exit_code == 0 and dst.is_file():
            self.thumbnailReady.emit(clip_id, str(dst))
        else:
            log.debug("No thumbnail for %s: %s", path, bytes(proc.readAllStandardError().data()).decode(errors="replace"))
        self._next()
