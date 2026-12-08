# SPDX-License-Identifier: GPL-3.0-or-later
"""Cover the tabbed-out parts of a saved clip with a "Game not in focus" card:
the last game frame, blurred, with a pause mark and the words.

No game video is decoded or re-encoded: a game is usually running, and that
cost it frames. Whole stretches from one keyframe to the next (a second, see
gsr.KEYINT) that touch a covered part are swapped for the still card, at a few
frames a second; the rest of the video and all audio are copied. So up to a
second more than asked is covered on each side. The pieces are MPEG-TS with
their original timestamps, which can simply be joined byte for byte. If that
isn't possible (not H.264, say) the whole video is re-encoded instead.

While it waits and runs, the original is renamed to <name>.unmasked so the library doesn't
pick it up. If masking fails, the original comes back and the caller is told.
"""

from __future__ import annotations

import json
import logging
import math
import shutil
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QByteArray, QObject, QProcess, QRect, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QFontDatabase, QImage, QPainter
from PySide6.QtSvg import QSvgRenderer

from hindsight.focus import Gaps
from hindsight.libraryui import theme_from_tokens
from hindsight.media import parse_probe
from hindsight.resources import MissingAssets, brand_dir

log = logging.getLogger(__name__)

TEXT = "Game not in focus"
Done = Callable[[Path, str], None]  # the clip's path, and "" or why it wasn't masked


_font_family: str | None = None


def _heading_family(brand: Path) -> str:
    """Space Grotesk, registered with Qt once, not for every card."""
    global _font_family
    if _font_family is None:
        font_id = QFontDatabase.addApplicationFont(str(brand / "fonts" / "SpaceGrotesk-Variable.ttf"))
        families = QFontDatabase.applicationFontFamilies(font_id)
        _font_family = families[0] if families else ""
    return _font_family


def render_card(path: Path, width: int, height: int, background: Path | None = None) -> bool:
    """The card as a PNG. `background` is an already blurred frame, if there is one."""
    colors = {"bg": "#0B0C0F", "ink": "#F5F6F8", "accent": "#FFB020"}
    family, icon = "", ""
    try:
        brand = brand_dir()
        colors.update(theme_from_tokens(json.loads((brand / "tokens.json").read_text())))
        family = _heading_family(brand)
        icon = (brand / "svg" / "ui" / "pause.svg").read_text()
    except (OSError, ValueError, KeyError, TypeError, MissingAssets) as e:
        log.debug("Plain card, brand assets not read: %s", e)

    image = QImage(width, height, QImage.Format.Format_RGB32)
    image.fill(QColor(colors["bg"]))
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    frame = QImage(str(background)) if background else QImage()
    if not frame.isNull():
        painter.drawImage(QRect(0, 0, width, height), frame)
        shade = QColor(colors["bg"])
        shade.setAlphaF(0.45)  # keeps the words readable on bright games
        painter.fillRect(image.rect(), shade)

    # A pause mark in a dark disc, the words under it, both centred.
    disc = max(32, height // 7)
    text_size = max(12, height // 20)
    gap = disc // 3
    top = (height - disc - gap - text_size * 2) // 2
    circle = QRectF((width - disc) / 2, top, disc, disc)
    fill = QColor(colors["bg"])
    fill.setAlphaF(0.7)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(fill)
    painter.drawEllipse(circle)
    if icon:
        renderer = QSvgRenderer(QByteArray(icon.replace("currentColor", colors["accent"]).encode()))
        inset = disc * 0.26
        renderer.render(painter, circle.adjusted(inset, inset, -inset, -inset))

    font = QFont(family) if family else QFont()
    font.setPixelSize(text_size)
    font.setWeight(QFont.Weight.DemiBold)
    try:  # Space Grotesk is a variable font: the weight alone isn't enough
        font.setVariableAxis(QFont.Tag("wght"), 600)
    except (AttributeError, TypeError) as e:
        log.debug("No variable font axes: %s", e)
    painter.setFont(font)
    painter.setPen(QColor(colors["ink"]))
    painter.drawText(QRect(0, top + disc + gap, width, text_size * 2), Qt.AlignmentFlag.AlignCenter, TEXT)
    painter.end()
    return image.save(str(path), "PNG")


# Left alone, ffmpeg takes every core, and a running game stutters.
_THREADS = ["-threads", "2"]
_FILTER_THREADS = ["-filter_complex_threads", "1"]


def background_time(start: float, end: float, duration: float) -> float | None:
    """Which frame goes behind a card: the last one before the covered part, or
    the first one after it if the clip starts covered. None if all is covered
    (any frame could be the desktop then)."""
    if start > 0:
        return start
    if end < duration - 0.05:
        return end
    return None


def frame_command(src: Path, dst: Path, at: float, width: int, height: int, binary: str = "ffmpeg") -> list[str]:
    # Shrinking first makes the blur both stronger and much cheaper.
    blur = f"scale={max(2, width // 8)}:{max(2, height // 8)},gblur=sigma=5,scale={width}:{height}:flags=bicubic"
    return [binary, "-v", "error", "-nostdin", "-y", *_THREADS, "-ss", f"{at:.3f}", "-i", str(src),
            "-frames:v", "1", "-vf", blur, str(dst)]  # fmt: skip


def plan_segments(keyframes: list[float], ranges: Gaps, duration: float) -> list[tuple[float, float, bool]]:
    """(start, end, covered) pieces on keyframes, neighbours of a kind merged."""
    edges = [*keyframes, max(duration, keyframes[-1] + 0.001)]
    pieces: list[tuple[float, float, bool]] = []
    for start, end in zip(edges, edges[1:]):
        covered = any(a < end and b > start for a, b in ranges)
        if pieces and pieces[-1][2] == covered:
            pieces[-1] = (pieces[-1][0], end, covered)
        else:
            pieces.append((start, end, covered))
    return pieces


def _filter(cards: list[tuple[float, float, Path]]) -> tuple[list[str], str]:
    """Extra inputs and the filter graph that lays each card over its range."""
    inputs, chain, last = [], [], "0:v:0"
    for n, (a, b, card) in enumerate(cards, 1):
        inputs += ["-i", str(card)]
        out = "v" if n == len(cards) else f"v{n}"
        chain.append(f"[{last}][{n}:v]overlay=0:0:enable='between(t,{a},{b})'[{out}]")
        last = out
    return inputs, ";".join(chain)


_X264 = ["-c:v", "libx264", *_THREADS, "-preset", "superfast", "-crf", "18", "-pix_fmt", "yuv420p", "-bf", "0",
         # No extra keyframes where the card appears or goes: ones that aren't
         # IDR get marked as seek points anyway, and seeking there shows gray.
         "-sc_threshold", "0"]
_TS = ["-muxdelay", "0", "-muxpreload", "0", "-f", "mpegts"]


def split_command(src: Path, folder: Path, cuts: list[float], binary: str = "ffmpeg") -> list[str]:
    """Cut the video at keyframes into folder/000.ts, 001.ts, ... without re-encoding."""
    # The segment muxer cuts at the first keyframe at or after each time.
    times = ",".join(f"{t - 0.01:.3f}" for t in cuts)
    return [binary, "-v", "error", "-nostdin", "-y", "-i", str(src), "-map", "0:v:0", "-c", "copy",
            "-f", "segment", "-segment_times", times, "-segment_format", "mpegts", str(folder / "%03d.ts")]  # fmt: skip


CARD_FPS = 4  # it's a still picture


def card_command(card: Path, dst: Path, start: float, duration: float, binary: str = "ffmpeg") -> list[str]:
    """The card as a piece of video that takes the place of `duration` seconds at `start`."""
    # Tagged like gpu-screen-recorder's video (BT.709, limited range), so the
    # colours don't shift where the pieces meet.
    colors = "scale=out_color_matrix=bt709:out_range=tv,format=yuv420p"
    return [binary, "-v", "error", "-nostdin", "-y", "-loop", "1", "-framerate", str(CARD_FPS), "-i", str(card),
            "-vf", colors, "-frames:v", str(max(1, math.ceil(duration * CARD_FPS - 0.01))), *_X264,
            "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", "-color_range", "tv",
            "-output_ts_offset", f"{start:.6f}", *_TS, str(dst)]  # fmt: skip


def _container(container: str) -> list[str]:
    return ["-movflags", "+faststart", "-f", "mp4"] if container == "mp4" else ["-f", "matroska"]


def join_command(video: Path, original: Path, dst: Path, container: str, binary: str = "ffmpeg") -> list[str]:
    """The joined video with the original's audio."""
    return [binary, "-v", "error", "-nostdin", "-y", "-i", str(video), "-i", str(original),
            "-map", "0:v:0", "-map", "1:a?", "-c", "copy", *_container(container), str(dst)]  # fmt: skip


def full_command(
    src: Path, cards: list[tuple[float, float, Path]], dst: Path, container: str, binary: str = "ffmpeg"
) -> list[str]:
    """Re-encode everything: for clips that can't be spliced."""
    inputs, graph = _filter(cards)
    return [binary, "-v", "error", "-nostdin", "-y", *_FILTER_THREADS, *_THREADS, "-i", str(src), *inputs,
            "-filter_complex", graph, "-map", "[v]", "-map", "0:a?",
            *_X264, "-c:a", "copy", *_container(container), str(dst)]  # fmt: skip


@dataclass
class _Job:
    path: Path
    ranges_for: Callable[[float], Gaps]
    done: Done
    process: QProcess | None = None
    held: Path | None = None  # where the original is while ffmpeg runs
    work: Path | None = None  # folder for the pieces


class Masker(QObject):
    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._jobs: list[_Job] = []  # the first one is running, the rest wait
        self._stopping = False
        nice = shutil.which("nice")
        self._low_priority = [nice, "-n", "19"] if nice else []

    @property
    def busy(self) -> bool:
        return bool(self._jobs)

    def run(self, path: Path, ranges_for: Callable[[float], Gaps], done: Done) -> None:
        """Calls `done` once. `ranges_for` maps the clip's length to what to cover."""
        job = _Job(path, ranges_for, done)
        self._jobs.append(job)
        # Hidden at once, even while it waits: it still shows the desktop.
        held = path.with_name(f"{path.name}.unmasked")
        try:
            path.rename(held)
        except OSError as e:
            self._finish(job, e.strerror or str(e))
            return
        job.held = held
        if self._jobs[0] is job:
            self._start(job)

    def _start(self, job: _Job) -> None:
        ffmpeg, ffprobe = shutil.which("ffmpeg"), shutil.which("ffprobe")
        if not (ffmpeg and ffprobe):
            self._finish(job, "ffmpeg isn't installed.")
            return
        steps = self._steps(job, ffmpeg, ffprobe)
        self._advance(job, steps, None)

    def stop(self) -> None:
        """Quitting: give every unfinished clip its original back."""
        self._stopping = True
        for job in list(self._jobs):
            if job.process is not None:
                job.process.finished.disconnect()
                job.process.kill()
                job.process.waitForFinished(1000)
            self._finish(job, "Hindsight quit before it was done.")
        self._stopping = False

    def _advance(self, job: _Job, steps, result) -> None:
        """Run the next command `steps` asks for, and hand it the result."""
        try:
            command = steps.send(result)
        except StopIteration as stop:
            self._finish(job, stop.value or "")
            return
        except OSError as e:
            self._finish(job, e.strerror or str(e))
            return
        proc = QProcess(self)
        job.process = proc

        def finished(code: int, _status) -> None:
            out = bytes(proc.readAllStandardOutput().data()).decode(errors="replace")
            err = bytes(proc.readAllStandardError().data()).decode(errors="replace")
            # Free it, or every step of every save leaves a process object behind.
            # Disconnect first: deleting one with closures attached crashes PySide.
            proc.finished.disconnect()
            proc.errorOccurred.disconnect()
            proc.deleteLater()
            self._advance(job, steps, (code, out, err))

        def error(kind) -> None:
            if kind == QProcess.ProcessError.FailedToStart:
                self._finish(job, f"Couldn't run {command[0]}: {proc.errorString()}")

        proc.finished.connect(finished)
        proc.errorOccurred.connect(error)
        full = [*self._low_priority, *command]
        proc.start(full[0], full[1:])

    def _steps(self, job: _Job, ffmpeg: str, ffprobe: str):
        """Yields commands, receives (exit code, stdout, stderr), returns "" or an error."""
        code, out, err = yield [ffprobe, "-v", "error", "-print_format", "json", "-show_entries",
                                "format=duration:stream=codec_type,codec_name,width,height", str(job.held)]  # fmt: skip
        info = parse_probe(out)
        if code != 0 or not (info.duration and info.width and info.height):
            return f"Couldn't read the clip. {err.strip()}".strip()
        ranges = job.ranges_for(info.duration)
        if not ranges:
            return ""
        h264 = any(s.get("codec_name") == "h264" for s in json.loads(out).get("streams", []))

        name = job.path.name
        job.work = job.path.with_name(f".{name}.mask")
        job.work.mkdir(exist_ok=True)
        held = job.held
        log.info("Hiding %d tabbed-out part(s) of %s.", len(ranges), name)

        cards = []
        for n, (a, b) in enumerate(ranges):
            frame = None
            at = background_time(a, b, info.duration)
            if at is not None:
                frame = job.work / f"frame{n}.png"
                code, _, _ = yield frame_command(held, frame, at, info.width, info.height, ffmpeg)
                if code != 0:
                    frame = None  # a plain card still hides the screen
            card = job.work / f"card{n}.png"
            if not render_card(card, info.width, info.height, frame):
                return "Couldn't draw the card (is the disk full?)."
            cards.append((a, b, card))

        container = job.path.suffix.lstrip(".")
        part = job.work / "result.part"
        spliced = False
        if h264:
            spliced = yield from self._splice(job.work, held, part, cards, info.duration, container, ffmpeg, ffprobe)
        if not spliced:
            log.info("Can't splice this clip, so re-encoding all of it.")
            code, _, err = yield full_command(held, cards, part, container, ffmpeg)
            if code != 0 or not part.is_file():
                lines = err.strip().splitlines()
                return lines[-1] if lines else f"ffmpeg stopped with code {code}."
        part.replace(job.path)
        held.unlink()
        job.held = None
        return ""

    def _splice(self, work, src, dst, cards, duration, container, ffmpeg, ffprobe):
        """Swap the covered stretches for the card. False if that didn't work out."""
        code, out, _ = yield [ffprobe, "-v", "error", "-select_streams", "v:0",
                              "-show_entries", "packet=pts_time,flags", "-of", "csv=p=0", str(src)]  # fmt: skip
        keyframes = []
        for line in out.splitlines():
            time_, _, flags = line.partition(",")
            if "K" in flags:
                try:
                    keyframes.append(float(time_))
                except ValueError:
                    return False
        if code != 0 or not keyframes:
            return False
        pieces = plan_segments(keyframes, [(a, b) for a, b, _ in cards], duration)
        if len(pieces) == 1:
            files = [work / "000.ts"]
            code, _, _ = yield [ffmpeg, "-v", "error", "-nostdin", "-y", "-i", str(src),
                                "-map", "0:v:0", "-c", "copy", "-f", "mpegts", str(files[0])]  # fmt: skip
        else:
            files = [work / f"{n:03d}.ts" for n in range(len(pieces))]
            code, _, _ = yield split_command(src, work, [p[0] for p in pieces[1:]], ffmpeg)
        if code != 0 or not all(f.is_file() for f in files):
            return False
        # MPEG-TS doesn't start at zero (1.4 s by default), and the card pieces
        # have to fit in between, so their timestamps move along.
        code, out, _ = yield [ffprobe, "-v", "error", "-show_entries", "format=start_time", "-of", "csv=p=0", str(files[0])]
        try:
            offset = float(out.strip())
        except ValueError:
            return False
        for n, (start, end, covered) in enumerate(pieces):
            if not covered:
                continue
            encoded = work / f"card{n:03d}.ts"
            card = next(card for a, b, card in cards if a < end and b > start)
            code, _, _ = yield card_command(card, encoded, start + offset, end - start, ffmpeg)
            if code != 0:
                return False
            files[n] = encoded
        video = work / "video.ts"
        with video.open("wb") as joined:
            for piece in files:
                with piece.open("rb") as f:
                    shutil.copyfileobj(f, joined)
        code, _, _ = yield join_command(video, src, dst, container, ffmpeg)
        return code == 0 and dst.is_file()

    def _finish(self, job: _Job, error: str) -> None:
        if job not in self._jobs:
            return
        was_running = self._jobs[0] is job
        self._jobs.remove(job)
        path = job.path
        if job.held is not None and job.held.exists():
            try:
                job.held.replace(path)
            except OSError as e:
                log.error("The clip is at %s: %s", job.held, e)
                path = job.held
        if job.work is not None:
            shutil.rmtree(job.work, ignore_errors=True)
        if error:
            log.error("Couldn't hide the tabbed-out parts of %s: %s", path.name, error)
        job.done(path, error)
        if was_running and self._jobs and not self._stopping:
            self._start(self._jobs[0])
