# SPDX-License-Identifier: GPL-3.0-or-later
"""Everything Hindsight knows about gpu-screen-recorder's command line and output.

Pure functions only (no Qt, no processes), so they can be tested without a GPU.
Flags are checked against gpu-screen-recorder 5.13.8 (`--help` and its man page).
"""

from __future__ import annotations

import re
import shutil
import subprocess
import stat
from dataclasses import dataclass, field
from pathlib import Path

from hindsight.settings import Settings

BINARY = "gpu-screen-recorder"
# Seconds between keyframes. Covering tabbed-out parts (mask.py) works in whole
# keyframe stretches, so this is how much extra it may hide on each side.
KEYINT = 1

# Marker the save hook prints. gpu-screen-recorder runs the -sc script after a
# save with "<file path> <type>"; the script inherits gpu-screen-recorder's
# stdout, which Hindsight reads.
SAVED_MARKER = "hindsight-saved"

SAVE_HOOK = f"""#!/bin/sh
# Written by Hindsight. gpu-screen-recorder runs this after saving a video
# with the file path and the type ("replay", "regular" or "screenshot").
printf '{SAVED_MARKER}\\t%s\\t%s\\n' "$2" "$1"
"""

# Non-monitor entries in --list-capture-options.
_NON_MONITOR_OPTIONS = {"portal", "region", "focused", "screen", "screen-direct"}


class CaptureError(Exception):
    """No usable capture target."""


FLATPAK_APP = "com.dec05eba.gpu_screen_recorder"
FLATPAK_PREFIX = ["flatpak", "run", f"--command={BINARY}", FLATPAK_APP]


def find_binary() -> str | None:
    return shutil.which(BINARY)


@dataclass(frozen=True)
class RecorderCommand:
    """How to run gpu-screen-recorder: a native binary, or the Flathub app."""

    prefix: list[str]
    flatpak: bool = False


def find_recorder(which=shutil.which, run=subprocess.run) -> RecorderCommand | None:
    """The native gpu-screen-recorder if it's installed, else the Flathub app.

    Debian 13 doesn't package gpu-screen-recorder (Debian 14 and newer Ubuntu
    do, as gpu-screen-recorder-cli), so there the Flathub app is the way in.
    """
    native = which(BINARY)
    if native:
        return RecorderCommand([native])
    flatpak = which("flatpak")
    if flatpak:
        try:
            found = run([flatpak, "info", FLATPAK_APP], capture_output=True, timeout=10).returncode == 0
        except (OSError, subprocess.TimeoutExpired):
            found = False
        if found:
            return RecorderCommand([flatpak, *FLATPAK_PREFIX[1:]], flatpak=True)
    return None


def recorder_pid(root_pid: int, proc: Path = Path("/proc")) -> int:
    """The gpu-screen-recorder process to signal, starting from the process we started.

    Natively that's the same process. With the Flathub app we start
    `flatpak run`, and the recorder is a descendant inside the sandbox (still
    visible in the host's /proc). Falls back to root_pid.
    """

    def comm(pid: int) -> str:
        try:
            return (proc / str(pid) / "comm").read_text().strip()
        except OSError:
            return ""

    if comm(root_pid).startswith("gpu-screen-reco"):  # comm is cut at 15 characters
        return root_pid
    children: dict[int, list[int]] = {}
    try:
        entries = [e for e in proc.iterdir() if e.name.isdigit()]
    except OSError:
        return root_pid
    for entry in entries:
        try:
            stat = (entry / "stat").read_text()
        except OSError:
            continue
        # "pid (comm) state ppid ...": comm may contain spaces, so split after ')'
        ppid = int(stat.rsplit(")", 1)[1].split()[1])
        children.setdefault(ppid, []).append(int(entry.name))
    queue = list(children.get(root_pid, []))
    while queue:
        pid = queue.pop(0)
        if comm(pid).startswith("gpu-screen-reco"):
            return pid
        queue += children.get(pid, [])
    return root_pid


@dataclass(frozen=True)
class CaptureOptions:
    monitors: list[str] = field(default_factory=list)
    portal: bool = False


@dataclass(frozen=True)
class GpuInfo:
    vendor: str = ""
    card_path: str = ""


def _section(text: str, name: str) -> list[str]:
    """Lines of one `section=<name>` block of `--info` output."""
    lines: list[str] = []
    inside = False
    for raw in text.splitlines():
        line = raw.strip()
        if line.startswith("section="):
            inside = line == f"section={name}"
        elif inside and line:
            lines.append(line)
    return lines


def parse_gpu_info(info: str) -> GpuInfo:
    fields = dict(line.split("|", 1) for line in _section(info, "gpu_info") if "|" in line)
    return GpuInfo(vendor=fields.get("vendor", ""), card_path=fields.get("card_path", ""))


def parse_capture_options(text: str) -> CaptureOptions:
    """Parse the capture options from `gpu-screen-recorder --info`.

    Use `--info`, not `--list-capture-options`: in 5.13.8 the latter needs a
    card path argument and lists no monitors without one.

    Example section:
        section=capture_options
        eDP-1|1920x1080
        region
        /dev/video0|640x480@30hz|yuyv
        portal
    Text without `section=` lines is read as a bare list of options.
    """
    if any(line.startswith("section=") for line in text.splitlines()):
        text = "\n".join(_section(text, "capture_options"))
    monitors: list[str] = []
    portal = False
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("gsr "):
            continue
        name = line.split("|", 1)[0]
        if name == "portal":
            portal = True
        elif name.startswith("/") or name in _NON_MONITOR_OPTIONS:
            continue  # cameras, region etc.
        elif "|" in line:
            monitors.append(name)
    return CaptureOptions(monitors=monitors, portal=portal)


def choose_capture_target(requested: str, options: CaptureOptions) -> str:
    """Turn the capture setting into a -w value, or raise CaptureError."""
    if requested == "auto":
        if options.monitors:
            return "screen"
        if options.portal:
            return "portal"
        raise CaptureError(
            "No screen to capture. gpu-screen-recorder found no monitor and no "
            "desktop portal. On NixOS, set programs.gpu-screen-recorder.enable = true;"
        )
    if requested == "portal" and not options.portal:
        raise CaptureError(
            "The desktop portal isn't available for screen capture. "
            "Install xdg-desktop-portal-kde (or your desktop's portal)."
        )
    if requested not in ("portal", "screen") and requested not in options.monitors:
        known = ", ".join(options.monitors) or "none"
        raise CaptureError(f"Monitor {requested!r} not found (found: {known}).")
    return requested


def audio_source(device: str) -> str:
    """A device setting as an -a value: defaults as they are, others as device:<name>."""
    if device in ("default_output", "default_input") or ":" in device:
        return device
    return f"device:{device}"


@dataclass(frozen=True)
class AudioDevice:
    name: str
    label: str


def parse_audio_devices(text: str) -> tuple[list[AudioDevice], list[AudioDevice]]:
    """Split `--list-audio-devices` into (outputs, inputs).

    Lines are `name|description`. Outputs are monitor sources (`….monitor`)
    and default_output; everything else is an input.
    """
    outputs, inputs = [], []
    for raw in text.splitlines():
        line = raw.strip()
        if not line or "|" not in line or line.startswith("gsr "):
            continue
        name, label = line.split("|", 1)
        device = AudioDevice(name, label or name)
        if name == "default_output" or name.endswith(".monitor"):
            outputs.append(device)
        else:
            inputs.append(device)
    return outputs, inputs


def audio_args(settings: Settings) -> list[str]:
    sources = []
    if settings.desktop_audio:
        sources.append(audio_source(settings.desktop_audio_device))
    if settings.microphone:
        sources.append(audio_source(settings.microphone_device))
    if not sources:
        return []
    # One merged track: shareable copies and most players expect one track.
    return ["-a", "|".join(sources), "-ac", settings.audio_codec]


def build_command(
    settings: Settings,
    capture_target: str,
    save_hook: Path,
    portal_token: Path,
    binary: str | list[str] = BINARY,
) -> list[str]:
    prefix = [binary] if isinstance(binary, str) else list(binary)
    cmd = [
        *prefix,
        "-w", capture_target,
        "-c", settings.container,
        "-k", settings.codec,
        "-f", str(settings.fps),
        "-q", settings.quality,
        "-r", str(settings.buffer_seconds),
        "-replay-storage", "ram",
        "-keyint", str(KEYINT),
        "-cursor", "yes" if settings.show_cursor else "no",
    ]  # fmt: skip
    cmd += audio_args(settings)
    if capture_target == "portal":
        cmd += [
            "-restore-portal-session", "yes",
            "-portal-session-token-filepath", str(portal_token),
        ]  # fmt: skip
    cmd += [
        "-sc", str(save_hook),
        "-v", "no",  # no per-second FPS lines
        "-o", str(settings.save_dir),
    ]  # fmt: skip
    return cmd


def write_save_hook(directory: Path) -> Path:
    directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    hook = directory / "on-save.sh"
    hook.write_text(SAVE_HOOK, encoding="utf-8")
    hook.chmod(stat.S_IRWXU)
    return hook


def parse_saved_line(line: str) -> tuple[str, str] | None:
    """Return (type, path) for a line printed by the save hook, else None."""
    parts = line.rstrip("\n").split("\t")
    if len(parts) == 3 and parts[0] == SAVED_MARKER and parts[2]:
        return parts[1], parts[2]
    return None


_SAVE_FAILURE = re.compile(r"(failed to save replay|save_replay_async)", re.IGNORECASE)
_NO_KEYFRAME = re.compile(r"failed to find a video keyframe", re.IGNORECASE)


def save_failure_message(stderr_line: str) -> str | None:
    """A user-facing message if this stderr line reports a failed save."""
    if _NO_KEYFRAME.search(stderr_line):
        return "Nothing is in the buffer yet. Try again in a second."
    if _SAVE_FAILURE.search(stderr_line):
        detail = stderr_line.strip()
        if detail.startswith("gsr error:"):
            detail = detail[len("gsr error:") :].strip()
        return f"Couldn't save the clip: {detail}"
    return None


# gpu-screen-recorder names replays Replay_%Y-%m-%d_%H-%M-%S.<ext>
_REPLAY_NAME = re.compile(r"^Replay_(\d{4}-\d{2}-\d{2}_\d{2}-\d{2}-\d{2})$")
CLIP_PREFIX = "Hindsight_"


def hindsight_name(path: Path) -> Path | None:
    """`Replay_2026-12-03_20-29-58.mp4` -> `Hindsight_2026-12-03_20-29-58.mp4` (same folder).

    None if the file isn't named like a gpu-screen-recorder replay. Adds " (2)",
    " (3)"... if the name is taken.
    """
    m = _REPLAY_NAME.match(path.stem)
    if not m:
        return None
    stem = CLIP_PREFIX + m.group(1)
    candidate = path.with_name(stem + path.suffix)
    n = 2
    while candidate.exists():
        candidate = path.with_name(f"{stem} ({n}){path.suffix}")
        n += 1
    return candidate


def rename_replay(path: Path) -> Path:
    """Give a freshly saved replay Hindsight's name. Returns the path it ends up at."""
    new = hindsight_name(path)
    if new is None:
        return path
    try:
        path.rename(new)
    except OSError:
        return path
    return new


def is_error_line(stderr_line: str) -> bool:
    # Not startswith: helper processes print without a trailing newline, so an
    # error can arrive glued to the end of their output.
    return "gsr error" in stderr_line


def is_kms_failure(error: str) -> bool:
    """Direct (KMS) capture couldn't start, e.g. gsr-kms-server lacks its capabilities."""
    return "gsr_kms_client" in error or "kms server" in error


def error_text(stderr_line: str) -> str:
    """The message part of a `gsr error: <where>: <message>` line, or the line itself."""
    _, sep, rest = stderr_line.rpartition("gsr error:")
    text = rest if sep else stderr_line
    return text.strip()
