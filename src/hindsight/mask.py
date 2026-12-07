# SPDX-License-Identifier: GPL-3.0-or-later
"""Cover the tabbed-out parts of a saved clip with a "Game not in focus" card.

The video is re-encoded with libx264 like trims are; audio is copied. While it
runs, the original is renamed to <name>.unmasked so the library doesn't pick it
up. If masking fails, the original comes back and the caller is told.
"""

from __future__ import annotations

import json
import logging
import shutil
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from PySide6.QtCore import QObject, QProcess, QRect, Qt
from PySide6.QtGui import QColor, QFont, QFontDatabase, QImage, QPainter

from hindsight.focus import Gaps
from hindsight.libraryui import theme_from_tokens
from hindsight.media import parse_probe, probe_command
from hindsight.resources import MissingAssets, brand_dir

log = logging.getLogger(__name__)

TEXT = "Game not in focus"
Done = Callable[[Path, str], None]  # the clip's path, and "" or why it wasn't masked


def render_card(path: Path, width: int, height: int) -> bool:
    background, ink, family = "#0B0C0F", "#F5F6F8", ""
    try:
        brand = brand_dir()
        colors = theme_from_tokens(json.loads((brand / "tokens.json").read_text()))
        background, ink = colors.get("bg", background), colors.get("ink", ink)
        font_id = QFontDatabase.addApplicationFont(str(brand / "fonts" / "SpaceGrotesk-Variable.ttf"))
        families = QFontDatabase.applicationFontFamilies(font_id)
        family = families[0] if families else ""
    except (OSError, ValueError, KeyError, TypeError, MissingAssets) as e:
        log.debug("Plain card, brand assets not read: %s", e)
    image = QImage(width, height, QImage.Format.Format_RGB32)
    image.fill(QColor(background))
    painter = QPainter(image)
    font = QFont(family) if family else QFont()
    font.setPixelSize(max(12, height // 18))
    font.setWeight(QFont.Weight.DemiBold)
    try:  # Space Grotesk is a variable font: the weight alone isn't enough
        font.setVariableAxis(QFont.Tag("wght"), 600)
    except (AttributeError, TypeError) as e:
        log.debug("No variable font axes: %s", e)
    painter.setFont(font)
    painter.setPen(QColor(ink))
    painter.drawText(QRect(0, 0, width, height), Qt.AlignmentFlag.AlignCenter, TEXT)
    painter.end()
    return image.save(str(path), "PNG")


def build_command(src: Path, card: Path, dst: Path, ranges: Gaps, container: str, binary: str = "ffmpeg") -> list[str]:
    when = "+".join(f"between(t,{a},{b})" for a, b in ranges)
    return [
        binary, "-hide_banner", "-nostdin", "-y", "-v", "error",
        "-i", str(src),
        "-i", str(card),
        "-filter_complex", f"[0:v:0][1:v]overlay=0:0:enable='{when}'[v]",
        "-map", "[v]", "-map", "0:a?",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-pix_fmt", "yuv420p",
        "-c:a", "copy",
        *(["-movflags", "+faststart", "-f", "mp4"] if container == "mp4" else ["-f", "matroska"]),
        str(dst),
    ]  # fmt: skip


@dataclass
class _Job:
    path: Path
    ranges_for: Callable[[float], Gaps]
    done: Done
    process: QProcess | None = None
    held: Path | None = None  # where the original is while ffmpeg runs
    temp: list[Path] = field(default_factory=list)


class Masker(QObject):
    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._jobs: list[_Job] = []

    @property
    def busy(self) -> bool:
        return bool(self._jobs)

    def run(self, path: Path, ranges_for: Callable[[float], Gaps], done: Done) -> None:
        """Calls `done` once. `ranges_for` maps the clip's length to what to cover."""
        job = _Job(path, ranges_for, done)
        self._jobs.append(job)
        ffmpeg, ffprobe = shutil.which("ffmpeg"), shutil.which("ffprobe")
        if not (ffmpeg and ffprobe):
            self._finish(job, "ffmpeg isn't installed.")
            return
        self._start(job, probe_command(path, ffprobe), lambda code, out, err: self._probed(job, ffmpeg, code, out, err))

    def stop(self) -> None:
        """Quitting: give every unfinished clip its original back."""
        for job in list(self._jobs):
            if job.process is not None:
                job.process.finished.disconnect()
                job.process.kill()
                job.process.waitForFinished(1000)
            self._finish(job, "Hindsight quit before it was done.")

    def _start(self, job: _Job, command: list[str], then) -> None:
        proc = QProcess(self)
        job.process = proc

        def finished(code: int, _status) -> None:
            out = bytes(proc.readAllStandardOutput().data()).decode(errors="replace")
            err = bytes(proc.readAllStandardError().data()).decode(errors="replace")
            then(code, out, err)

        def error(kind) -> None:
            if kind == QProcess.ProcessError.FailedToStart:
                self._finish(job, f"Couldn't run {command[0]}: {proc.errorString()}")

        proc.finished.connect(finished)
        proc.errorOccurred.connect(error)
        proc.start(command[0], command[1:])

    def _probed(self, job: _Job, ffmpeg: str, code: int, out: str, err: str) -> None:
        info = parse_probe(out)
        if code != 0 or not (info.duration and info.width and info.height):
            self._finish(job, f"Couldn't read the clip. {err.strip()}".strip())
            return
        ranges = job.ranges_for(info.duration)
        if not ranges:
            self._finish(job, "")
            return
        name = job.path.name
        card = job.path.with_name(f".{name}.card.png")
        part = job.path.with_name(f"{name}.part")
        job.temp = [card, part]
        if not render_card(card, info.width, info.height):
            self._finish(job, "Couldn't draw the card (is the disk full?).")
            return
        held = job.path.with_name(f"{name}.unmasked")
        try:
            job.path.rename(held)
        except OSError as e:
            self._finish(job, e.strerror or str(e))
            return
        job.held = held
        log.info("Hiding %d tabbed-out part(s) of %s.", len(ranges), name)
        command = build_command(held, card, part, ranges, job.path.suffix.lstrip("."), ffmpeg)
        self._start(job, command, lambda c, _o, e: self._encoded(job, part, c, e))

    def _encoded(self, job: _Job, part: Path, code: int, err: str) -> None:
        if code != 0 or not part.is_file():
            lines = err.strip().splitlines()
            self._finish(job, lines[-1] if lines else f"ffmpeg stopped with code {code}.")
            return
        try:
            part.replace(job.path)
            if job.held is not None:
                job.held.unlink()
                job.held = None
        except OSError as e:
            self._finish(job, e.strerror or str(e))
            return
        self._finish(job, "")

    def _finish(self, job: _Job, error: str) -> None:
        if job not in self._jobs:
            return
        self._jobs.remove(job)
        path = job.path
        if job.held is not None and job.held.exists():
            try:
                job.held.replace(path)
            except OSError as e:
                log.error("The clip is at %s: %s", job.held, e)
                path = job.held
        for temp in job.temp:
            temp.unlink(missing_ok=True)
        if error:
            log.error("Couldn't hide the tabbed-out parts of %s: %s", path.name, error)
        job.done(path, error)
