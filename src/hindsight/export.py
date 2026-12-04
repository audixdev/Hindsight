# SPDX-License-Identifier: GPL-3.0-or-later
"""Trimmed clips and shareable copies, made with ffmpeg in the background.

Everything is re-encoded with libx264 on the CPU: cuts land on the exact
frame (a stream copy can only cut on keyframes, every 2 s in Hindsight's
clips), and it works the same on AMD, Intel and NVIDIA systems.
"""

from __future__ import annotations

import logging
import shutil
from dataclasses import dataclass, field
from pathlib import Path

from PySide6.QtCore import QObject, QProcess, Signal

log = logging.getLogger(__name__)

SHARED_SUBDIR = "Shared"
DISCORD_LIMIT = 10_000_000  # bytes; Discord's upload limit without Nitro
DISCORD_TARGET = 9_500_000  # aim a little under it
MIN_VIDEO_KBPS = 400
CONTAINER_OVERHEAD = 0.97


class ExportError(Exception):
    """A user-facing reason an export can't start."""


@dataclass(frozen=True)
class Preset:
    id: str
    label: str
    detail: str
    height: int  # maximum output height
    crf: int | None = None  # constant quality, or
    target_bytes: int | None = None  # a size budget
    max_bytes: int | None = None  # hard limit, checked after encoding
    audio_kbps: int = 128
    suffix: str = ""


PRESETS = [
    Preset(
        "discord", "Discord", "Under 10 MB, 720p. Fits Discord without Nitro.",
        height=720, target_bytes=DISCORD_TARGET, max_bytes=DISCORD_LIMIT, audio_kbps=96, suffix="Discord",
    ),
    Preset("720p", "720p", "Good quality, small file. Fine for chats and socials.", height=720, crf=23, suffix="720p"),
    Preset("1080p", "1080p", "Full HD at high quality. Bigger file.", height=1080, crf=20, audio_kbps=160, suffix="1080p"),
]  # fmt: skip
PRESETS_BY_ID = {p.id: p for p in PRESETS}

TRIM = Preset("trim", "Trimmed clip", "", height=100_000, crf=18, audio_kbps=160, suffix="trimmed")


@dataclass(frozen=True)
class Range:
    start: float  # seconds
    end: float

    @property
    def duration(self) -> float:
        return max(0.0, self.end - self.start)


def clamp_range(start: float, end: float, clip_duration: float | None) -> Range:
    """Sanitise a selection from the UI. A missing or empty end means the whole clip."""
    total = clip_duration if clip_duration and clip_duration > 0 else None
    start = max(0.0, start)
    if end <= 0 or (total is not None and end > total):
        end = total if total is not None else end
    if total is not None:
        start = min(start, total)
    if end and end - start < 0.5:
        raise ExportError("The selection is too short. Pick at least half a second.")
    return Range(round(start, 3), round(end, 3))


def video_kbps_for_size(target_bytes: int, seconds: float, audio_kbps: int) -> int:
    total_kbps = target_bytes * 8 / 1000 / seconds * CONTAINER_OVERHEAD
    return int(total_kbps - audio_kbps)


def max_seconds_for_size(target_bytes: int, audio_kbps: int) -> int:
    return int(target_bytes * 8 / 1000 * CONTAINER_OVERHEAD / (MIN_VIDEO_KBPS + audio_kbps))


def unique_path(folder: Path, stem: str, suffix: str = ".mp4") -> Path:
    candidate = folder / f"{stem}{suffix}"
    n = 2
    while candidate.exists():
        candidate = folder / f"{stem} ({n}){suffix}"
        n += 1
    return candidate


def output_path(preset: Preset, title: str, clips_dir: Path, source_folder: Path | None = None) -> Path:
    """Trims go next to the original (so into its game folder); shareable
    copies into <clips>/Shared."""
    folder = (source_folder or clips_dir) if preset is TRIM else clips_dir / SHARED_SUBDIR
    return unique_path(folder, f"{title} ({preset.suffix})")


def build_command(
    src: Path,
    dst: Path,
    selection: Range,
    preset: Preset,
    *,
    bitrate_scale: float = 1.0,
    binary: str = "ffmpeg",
) -> list[str]:
    """The ffmpeg command for one export. Raises ExportError if the preset can't fit."""
    filters = [f"scale=-2:'min({preset.height},ih)'"] if preset.height < 100_000 else []
    video: list[str]
    if preset.target_bytes:
        kbps = int(video_kbps_for_size(preset.target_bytes, selection.duration, preset.audio_kbps) * bitrate_scale)
        if kbps < MIN_VIDEO_KBPS:
            limit = max_seconds_for_size(preset.target_bytes, preset.audio_kbps)
            raise ExportError(
                f"{selection.duration:.0f} s is too long to fit in {preset.target_bytes // 1_000_000} MB "
                f"at a watchable quality. Trim it to {limit} s or less."
            )
        if kbps < 2500:
            filters.append("fps='min(30,source_fps)'")  # spend a small budget on fewer, sharper frames
        video = ["-b:v", f"{kbps}k", "-maxrate", f"{int(kbps * 1.5)}k", "-bufsize", f"{kbps * 2}k"]
    else:
        video = ["-crf", str(preset.crf)]
    cmd = [
        binary, "-hide_banner", "-nostdin", "-y",
        "-ss", f"{selection.start:.3f}",
        "-i", str(src),
        "-t", f"{selection.duration:.3f}",
        "-map", "0:v:0", "-map", "0:a?",
        "-c:v", "libx264", "-preset", "veryfast", *video,
        "-pix_fmt", "yuv420p",
    ]  # fmt: skip
    if filters:
        cmd += ["-vf", ",".join(filters)]
    cmd += [
        "-c:a", "aac", "-b:a", f"{preset.audio_kbps}k",
        "-movflags", "+faststart",
        "-progress", "pipe:1", "-nostats",
        str(dst),
    ]  # fmt: skip
    return cmd


def parse_progress(text: str, duration: float) -> float | None:
    """Fraction done from ffmpeg's `-progress` key=value lines, or None if none in `text`."""
    fraction = None
    for line in text.splitlines():
        key, _, value = line.partition("=")
        if key in ("out_time_us", "out_time_ms") and value.strip().isdigit():
            # Both are microseconds (out_time_ms is misnamed in ffmpeg).
            fraction = int(value) / 1_000_000 / duration if duration else None
        elif key == "progress" and value.strip() == "end":
            fraction = 1.0
    return None if fraction is None else max(0.0, min(1.0, fraction))


def format_bytes(size: int) -> str:
    return f"{size / 1_000_000:.1f} MB" if size >= 1_000_000 else f"{size / 1000:.0f} KB"


@dataclass
class ExportJob:
    kind: str  # "trim" or "share"
    src: Path
    dst: Path
    selection: Range
    preset: Preset
    clip_id: int
    attempt: int = 0
    stderr: list[str] = field(default_factory=list)


class Exporter(QObject):
    """Runs one export at a time."""

    progress = Signal(float)
    finished = Signal(str, str, int)  # kind, path, size in bytes
    failed = Signal(str)  # user-facing message
    busyChanged = Signal(bool)

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._ffmpeg = shutil.which("ffmpeg")
        self._process: QProcess | None = None
        self._job: ExportJob | None = None
        self._cancelled = False

    @property
    def busy(self) -> bool:
        return self._job is not None

    def start(self, job: ExportJob) -> None:
        """Raises ExportError if it can't start."""
        if self._job is not None:
            raise ExportError("Another export is still running.")
        if not self._ffmpeg:
            raise ExportError("ffmpeg isn't installed, so clips can't be trimmed or exported.")
        try:
            job.dst.parent.mkdir(parents=True, exist_ok=True)
        except OSError as e:
            raise ExportError(f"Can't create {job.dst.parent}: {e.strerror or e}") from None
        command = build_command(job.src, job.dst, job.selection, job.preset, binary=self._ffmpeg)
        self._job = job
        self._cancelled = False
        self.busyChanged.emit(True)
        self.progress.emit(0.0)
        self._run(command)

    def cancel(self) -> None:
        if self._process is not None and self._job is not None:
            self._cancelled = True
            self._process.kill()

    def _run(self, command: list[str]) -> None:
        log.debug("Export: %s", " ".join(command))
        proc = QProcess(self)
        proc.setProgram(command[0])
        proc.setArguments(command[1:])
        proc.readyReadStandardOutput.connect(self._on_stdout)
        proc.readyReadStandardError.connect(self._on_stderr)
        proc.finished.connect(self._on_finished)
        proc.errorOccurred.connect(self._on_error)
        self._process = proc
        proc.start()

    def _on_stdout(self) -> None:
        if self._process is None or self._job is None:
            return
        text = bytes(self._process.readAllStandardOutput().data()).decode(errors="replace")
        fraction = parse_progress(text, self._job.selection.duration)
        if fraction is not None:
            # A second attempt (to get under the size limit) reports from 50 %.
            if self._job.attempt:
                fraction = 0.5 + fraction / 2
            elif self._job.preset.max_bytes:
                fraction = fraction * 0.98
            self.progress.emit(fraction)

    def _on_stderr(self) -> None:
        if self._process is None or self._job is None:
            return
        text = bytes(self._process.readAllStandardError().data()).decode(errors="replace")
        self._job.stderr = (self._job.stderr + text.splitlines())[-20:]

    def _on_error(self, error: QProcess.ProcessError) -> None:
        if error == QProcess.ProcessError.FailedToStart:
            self._finish_failed(f"Couldn't run ffmpeg: {self._process.errorString() if self._process else error}")

    def _on_finished(self, exit_code: int, _status: QProcess.ExitStatus) -> None:
        job = self._job
        if job is None or self.sender() is not self._process:
            return
        self._process = None
        if self._cancelled:
            job.dst.unlink(missing_ok=True)
            self._done()
            self.failed.emit("Export cancelled.")
            return
        if exit_code != 0 or not job.dst.is_file():
            job.dst.unlink(missing_ok=True)
            detail = next((l for l in reversed(job.stderr) if l.strip()), f"exit code {exit_code}")
            if "No space left" in detail:
                detail = "the disk is full"
            self._finish_failed(f"ffmpeg couldn't export the clip: {detail}")
            return
        size = job.dst.stat().st_size
        if job.preset.max_bytes and size > job.preset.max_bytes:
            if job.attempt == 0:
                log.info("Export came out at %s, over the limit; trying again smaller.", format_bytes(size))
                job.attempt = 1
                job.stderr = []
                self._run(build_command(job.src, job.dst, job.selection, job.preset, bitrate_scale=0.8, binary=self._ffmpeg))
                return
            job.dst.unlink(missing_ok=True)
            self._finish_failed(
                f"Couldn't get the copy under {format_bytes(job.preset.max_bytes)}. Trim the clip and try again."
            )
            return
        self.progress.emit(1.0)
        self._done()
        self.finished.emit(job.kind, str(job.dst), size)

    def _finish_failed(self, message: str) -> None:
        if self._job is not None:
            self._job.dst.unlink(missing_ok=True)
        self._process = None
        self._done()
        log.error("%s", message)
        self.failed.emit(message)

    def _done(self) -> None:
        self._job = None
        self.busyChanged.emit(False)
