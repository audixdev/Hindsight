# SPDX-License-Identifier: GPL-3.0-or-later
"""Runs gpu-screen-recorder as a replay buffer, restarts it if it crashes and
saves clips on request."""

from __future__ import annotations

import logging
import os
import shutil
import signal
import subprocess
import time
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path

from PySide6.QtCore import QObject, QProcess, QTimer, Signal

from hindsight import gsr
from hindsight.settings import Settings, config_dir, data_dir, recorder_changed, runtime_dir

log = logging.getLogger(__name__)

MiB = 1024 * 1024


class State(str, Enum):
    STOPPED = "stopped"
    STARTING = "starting"
    RUNNING = "running"
    SAVING = "saving"
    ERROR = "error"


@dataclass
class RestartPolicy:
    """Back off after crashes and give up when the recorder keeps dying."""

    max_crashes: int = 3
    window_seconds: float = 60.0
    crashes: list[float] = field(default_factory=list)

    def on_crash(self, now: float) -> float | None:
        """Seconds to wait before restarting, or None to give up."""
        self.crashes = [t for t in self.crashes if now - t < self.window_seconds]
        self.crashes.append(now)
        if len(self.crashes) >= self.max_crashes:
            return None
        return float(2 ** (len(self.crashes) - 1))  # 1 s, 2 s, ...

    def reset(self) -> None:
        self.crashes.clear()


def required_free_bytes(settings: Settings) -> int:
    """Rough upper bound for one clip: 64 Mbit/s, and never less than 256 MiB."""
    return max(256 * MiB, settings.buffer_seconds * 8 * MiB)


def disk_space_problem(directory: Path, needed: int) -> str | None:
    try:
        free = shutil.disk_usage(directory).free
    except OSError as e:
        return f"Can't check free space in {directory}: {e.strerror or e}"
    if free < needed:
        return (
            f"Not enough disk space to save a clip: {free // MiB} MiB free in {directory}, "
            f"about {needed // MiB} MiB needed. Free up space and try again."
        )
    return None


def newest_clip_since(directory: Path, since: float, suffix: str) -> Path | None:
    """Fallback when the save hook didn't report: newest clip written after `since`."""
    try:
        candidates = [
            p
            for p in directory.iterdir()
            if p.is_file() and p.suffix == f".{suffix}" and p.stat().st_mtime >= since
        ]
    except OSError:
        return None
    return max(candidates, key=lambda p: p.stat().st_mtime, default=None)


def stale_recorders(hook: Path, proc_root: Path = Path("/proc"), own_pid: int | None = None) -> list[int]:
    """PIDs of gpu-screen-recorder processes started with our save hook.

    Only an earlier Hindsight that died without stopping its recorder (killed,
    crashed) leaves these behind; the D-Bus name keeps two Hindsights from
    running at once.
    """
    own_pid = os.getpid() if own_pid is None else own_pid
    found = []
    try:
        entries = list(proc_root.iterdir())
    except OSError:
        return found
    for entry in entries:
        if not entry.name.isdigit() or int(entry.name) == own_pid:
            continue
        try:
            args = (entry / "cmdline").read_bytes().decode(errors="replace").split("\0")
        except OSError:
            continue
        if "-sc" in args[:-1] and args[args.index("-sc") + 1] == str(hook):
            found.append(int(entry.name))
    return found


def stop_stale_recorders(hook: Path, timeout: float = 3.0) -> None:
    for pid in stale_recorders(hook):
        log.warning("Stopping a gpu-screen-recorder left over from an earlier Hindsight (pid %d).", pid)
        try:
            os.kill(pid, signal.SIGINT)
        except OSError:
            continue
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline and Path(f"/proc/{pid}").exists():
            time.sleep(0.05)
        if Path(f"/proc/{pid}").exists():
            try:
                os.kill(pid, signal.SIGKILL)
            except OSError:
                pass


def recorder_info(binary: str | list[str]) -> str:
    """`gpu-screen-recorder --info`: GPU, codecs and capture options."""
    try:
        result = subprocess.run(
            [*([binary] if isinstance(binary, str) else binary), "--info"],
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as e:
        log.warning("Couldn't run gpu-screen-recorder --info: %s", e)
        return ""
    return result.stdout


class Recorder(QObject):
    stateChanged = Signal(str)
    clipSaved = Signal(str)  # path
    saveFailed = Signal(str)  # user-facing message
    fatalError = Signal(str)  # the buffer can't run; user-facing message

    STABLE_AFTER_MS = 60_000

    def __init__(
        self,
        settings: Settings,
        *,
        binary: str | None = None,
        info: Callable[[str], str] = recorder_info,
        hook_dir: Path | None = None,
        portal_token: Path | None = None,
        save_timeout_ms: int = 20_000,
        restart_policy: RestartPolicy | None = None,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self.settings = settings
        self._binary = binary
        self._info = info
        self._hook_dir = hook_dir or runtime_dir()
        self._portal_token = portal_token or config_dir() / "portal-restore-token"
        self._policy = restart_policy or RestartPolicy()
        self._state = State.STOPPED
        self._error = ""
        self._command: list[str] = []
        self._target = ""
        self._binary_path = ""
        self._hook = Path()
        self._portal_fallback = False
        self._process: QProcess | None = None
        self._stopping = False
        self._stdout_buf = b""
        self._stderr_buf = b""
        self._stderr_tail: deque[str] = deque(maxlen=20)
        self._save_started = 0.0
        self._running_since = 0.0
        self._restart_after_save = False

        self._save_timer = QTimer(self, singleShot=True, interval=save_timeout_ms)
        self._save_timer.timeout.connect(self._on_save_timeout)
        self._stable_timer = QTimer(self, singleShot=True, interval=self.STABLE_AFTER_MS)
        self._stable_timer.timeout.connect(self._policy.reset)
        self._restart_timer = QTimer(self, singleShot=True)
        self._restart_timer.timeout.connect(self._launch)

    # ---- public API ----

    @property
    def state(self) -> State:
        return self._state

    @property
    def error(self) -> str:
        return self._error

    @property
    def command(self) -> list[str]:
        return list(self._command)

    def buffered_seconds(self) -> int | None:
        """How much the buffer holds now: the buffer length, or less right after starting."""
        if not self._running_since or self._state not in (State.RUNNING, State.SAVING):
            return None
        filled = int(time.monotonic() - self._running_since)
        return max(1, min(self.settings.buffer_seconds, filled))

    def start(self) -> bool:
        """Prepare and launch the recorder. Returns False (and emits fatalError) on failure.

        Also used for Retry after an error.
        """
        if self._process is not None and self._process.state() != QProcess.ProcessState.NotRunning:
            return True
        self._stopping = False
        self._error = ""
        self._policy.reset()
        if self._binary:
            found = gsr.RecorderCommand([self._binary] if isinstance(self._binary, str) else list(self._binary))
        else:
            found = gsr.find_recorder()
        if found is None:
            return self._fail(
                "Can't start the buffer: gpu-screen-recorder isn't installed. Install "
                "gpu-screen-recorder-cli, or GPU Screen Recorder from Flathub, then press Retry."
            )
        binary = found.prefix
        if found.flatpak:
            log.info("Using GPU Screen Recorder from Flathub.")
        problems = self.settings.validate()
        if problems:
            return self._fail("Invalid settings: " + " ".join(problems))
        try:
            self.settings.save_dir.mkdir(parents=True, exist_ok=True)
        except OSError as e:
            return self._fail(f"Can't create the clips folder {self.settings.save_dir}: {e.strerror or e}")
        info = self._info(binary)
        gpu = gsr.parse_gpu_info(info)
        if gpu.vendor:
            log.info("Recording on the %s GPU (%s).", gpu.vendor.upper(), gpu.card_path or "?")
        try:
            options = gsr.parse_capture_options(info)
            target = gsr.choose_capture_target(self.settings.capture, options)
        except gsr.CaptureError as e:
            return self._fail(str(e))
        try:
            # The Flathub app can't see /run/user/…, but it can see the home folder.
            hook_dir = data_dir() / "run" if found.flatpak and self._hook_dir == runtime_dir() else self._hook_dir
            hook = gsr.write_save_hook(hook_dir)
            self._portal_token.parent.mkdir(parents=True, exist_ok=True)
        except OSError as e:
            return self._fail(f"Can't write Hindsight's runtime files: {e.strerror or e}")
        stop_stale_recorders(hook)

        self._binary_path = binary
        self._hook = hook
        # Only fall back when we picked direct capture ourselves.
        self._portal_fallback = self.settings.capture == "auto" and options.portal
        self._use_target(target)
        self._launch()
        return True

    def _use_target(self, target: str) -> None:
        self._target = target
        self._command = gsr.build_command(
            self.settings, target, self._hook, self._portal_token, self._binary_path
        )
        log.info("Capture target: %s", target)
        if target == "portal":
            log.info("Using the desktop portal. Pick a screen in the dialog if one opens.")

    def apply(self, settings: Settings) -> bool:
        """Use new settings. Restarts the buffer if they change the recording
        (what's in the buffer is lost); waits for a save in progress first.
        Returns True if a restart happened or is pending."""
        old, self.settings = self.settings, settings
        if not recorder_changed(old, settings):
            return False
        if self._state == State.SAVING:
            self._restart_after_save = True
            return True
        if self._state == State.STOPPED and self._process is None and not self._error:
            return False  # not started yet; start() will use the new settings
        log.info("Settings changed; restarting the replay buffer.")
        self.stop()
        self.start()
        return True

    def _maybe_restart_after_save(self) -> None:
        # If the recorder died mid-save, wait until the crash restart is up.
        if self._restart_after_save and self._process is not None:
            self._restart_after_save = False
            log.info("Settings changed; restarting the replay buffer.")
            self.stop()
            self.start()

    def save(self) -> str | None:
        """Ask the recorder to save the buffer. Returns an error message, or None if started."""
        if self._state == State.SAVING:
            return "Already saving a clip."
        if self._state != State.RUNNING or self._process is None:
            if self._state == State.ERROR:
                return self._error
            return "The replay buffer isn't running yet."
        problem = disk_space_problem(self.settings.save_dir, required_free_bytes(self.settings))
        if problem:
            return problem
        pid = gsr.recorder_pid(self._process.processId())
        try:
            os.kill(pid, signal.SIGUSR1)
        except OSError as e:
            return f"Couldn't signal gpu-screen-recorder: {e.strerror or e}"
        self._save_started = time.time()
        self._set_state(State.SAVING)
        self._save_timer.start()
        return None

    def stop(self, timeout_ms: int = 5000) -> None:
        self._stopping = True
        self._restart_after_save = False
        self._restart_timer.stop()
        self._save_timer.stop()
        self._stable_timer.stop()
        proc = self._process
        if proc is not None and proc.state() != QProcess.ProcessState.NotRunning:
            # SIGINT stops gpu-screen-recorder without saving in replay mode.
            try:
                os.kill(gsr.recorder_pid(proc.processId()), signal.SIGINT)
            except OSError:
                pass
            if not proc.waitForFinished(timeout_ms):
                log.warning("gpu-screen-recorder didn't stop in time; killing it.")
                proc.kill()
                proc.waitForFinished(1000)
        self._process = None
        if self._state != State.ERROR:
            self._set_state(State.STOPPED)

    # ---- process handling ----

    def _launch(self) -> None:
        if self._stopping:
            return
        self._stdout_buf = b""
        self._stderr_buf = b""
        self._stderr_tail.clear()
        proc = QProcess(self)
        proc.setProgram(self._command[0])
        proc.setArguments(self._command[1:])
        proc.readyReadStandardOutput.connect(self._on_stdout)
        proc.readyReadStandardError.connect(self._on_stderr)
        proc.started.connect(self._on_started)
        proc.finished.connect(self._on_finished)
        proc.errorOccurred.connect(self._on_process_error)
        self._process = proc
        self._set_state(State.STARTING)
        log.debug("Running: %s", " ".join(self._command))
        proc.start()

    def _on_started(self) -> None:
        self._running_since = time.monotonic()
        self._set_state(State.RUNNING)
        self._stable_timer.start()
        log.info("Replay buffer running (%d s).", self.settings.buffer_seconds)
        if self._restart_after_save:
            QTimer.singleShot(0, self._maybe_restart_after_save)

    def _on_process_error(self, error: QProcess.ProcessError) -> None:
        if error == QProcess.ProcessError.FailedToStart and not self._stopping:
            reason = self._process.errorString() if self._process else str(error)
            self._fail(f"Couldn't start gpu-screen-recorder: {reason}")

    def _on_finished(self, exit_code: int, exit_status: QProcess.ExitStatus) -> None:
        sender = self.sender()
        if sender is not None and sender is not self._process:
            return  # an old process
        self._on_stdout()
        self._on_stderr()
        self._stable_timer.stop()
        self._process = None
        if self._stopping:
            self._set_state(State.STOPPED)
            return
        reason = self._last_error() or (
            f"exit code {exit_code}"
            if exit_status == QProcess.ExitStatus.NormalExit
            else "it crashed"
        )
        if self._state == State.SAVING:
            self._finish_save_failed(f"gpu-screen-recorder stopped while saving ({reason}).")
        if self._target != "portal" and self._portal_fallback and gsr.is_kms_failure(reason):
            self._portal_fallback = False
            log.warning(
                "Direct monitor capture failed (%s). Falling back to the desktop portal. "
                "On NixOS, check programs.gpu-screen-recorder.enable = true; and don't start "
                "Hindsight from a sandbox that blocks setcap programs.",
                reason,
            )
            self._use_target("portal")
            self._restart_timer.start(0)
            return
        delay = self._policy.on_crash(time.monotonic())
        if delay is None:
            self._fail(f"gpu-screen-recorder keeps stopping, so the buffer is off. Last error: {reason}")
            return
        log.warning("gpu-screen-recorder stopped (%s). Restarting in %.0f s.", reason, delay)
        self._set_state(State.STARTING)
        self._restart_timer.start(int(delay * 1000))

    def _on_stdout(self) -> None:
        if self._process is None:
            return
        self._stdout_buf += bytes(self._process.readAllStandardOutput().data())
        *lines, self._stdout_buf = self._stdout_buf.split(b"\n")
        for raw in lines:
            line = raw.decode(errors="replace")
            saved = gsr.parse_saved_line(line)
            if saved is None:
                if line.strip():
                    log.debug("gsr: %s", line)
                continue
            kind, path = saved
            if kind == "replay" and self._state == State.SAVING:
                self._finish_save_ok(path)

    def _on_stderr(self) -> None:
        if self._process is None:
            return
        self._stderr_buf += bytes(self._process.readAllStandardError().data())
        *lines, self._stderr_buf = self._stderr_buf.split(b"\n")
        for raw in lines:
            line = raw.decode(errors="replace").rstrip()
            if not line:
                continue
            self._stderr_tail.append(line)
            if gsr.is_error_line(line):
                log.warning("gsr: %s", line)
            else:
                log.debug("gsr: %s", line)
            if self._state == State.SAVING:
                message = gsr.save_failure_message(line)
                if message:
                    self._finish_save_failed(message)

    def _on_save_timeout(self) -> None:
        if self._state != State.SAVING:
            return
        clip = newest_clip_since(self.settings.save_dir, self._save_started - 1, self.settings.container)
        if clip is not None:
            self._finish_save_ok(str(clip))
        else:
            self._finish_save_failed("Saving the clip timed out. " + (self._last_error() or ""))

    def _finish_save_ok(self, path: str) -> None:
        self._save_timer.stop()
        path = str(gsr.rename_replay(Path(path)))
        self._set_state(State.RUNNING)
        log.info("Clip saved: %s", path)
        self.clipSaved.emit(path)
        self._maybe_restart_after_save()

    def _finish_save_failed(self, message: str) -> None:
        self._save_timer.stop()
        disk = disk_space_problem(self.settings.save_dir, 64 * MiB)
        if disk:
            message = f"{message.rstrip()} {disk}"
        if self._process is not None:
            self._set_state(State.RUNNING)
        log.error("%s", message)
        self.saveFailed.emit(message.strip())
        self._maybe_restart_after_save()

    # ---- helpers ----

    def _last_error(self) -> str:
        """The last `gsr error` line, plus what came before it on the same line."""
        for line in reversed(self._stderr_tail):
            if gsr.is_error_line(line):
                before = line.split("gsr error", 1)[0].strip()
                message = gsr.error_text(line)
                return f"{message} ({before})" if before else message
        return ""

    def _fail(self, message: str) -> bool:
        self._error = message
        self._set_state(State.ERROR)
        log.error("%s", message)
        self.fatalError.emit(message)
        return False

    def _set_state(self, state: State) -> None:
        if state != self._state:
            self._state = state
            self.stateChanged.emit(state.value)
