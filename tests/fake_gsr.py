# SPDX-License-Identifier: GPL-3.0-or-later
"""A stand-in for gpu-screen-recorder, so the recorder logic can be tested
without a GPU or a display.

FAKE_GSR_MODE picks the behaviour:
  ok         save writes a file and runs the -sc hook (default)
  no-hook    save writes a file but doesn't run the hook
  fail-save  save prints gpu-screen-recorder's failure message
  crash      exits with an error right after starting
  kms-fail   like gsr-kms-server without capabilities: fails unless -w portal
FAKE_GSR_CAPTURE is the capture_options section of --info (default "portal").
FAKE_GSR_ARGS_FILE, if set, receives the arguments as one per line.
"""

import os
import signal
import subprocess
import sys
import time
from pathlib import Path

# Show up in /proc like the real thing (comm is cut at 15 characters).
try:
    import ctypes

    ctypes.CDLL(None).prctl(15, b"gpu-screen-reco", 0, 0, 0)  # PR_SET_NAME
except (OSError, AttributeError):
    pass

args = sys.argv[1:]
mode = os.environ.get("FAKE_GSR_MODE", "ok")

if "--info" in args:
    print("section=system_info\ndisplay_server|wayland")
    print("section=gpu_info\nvendor|amd\ncard_path|/dev/dri/card1")
    print("section=video_codecs\nh264")
    print("section=capture_options")
    print(os.environ.get("FAKE_GSR_CAPTURE", "portal").replace("\\n", "\n"))
    sys.exit(0)

if os.environ.get("FAKE_GSR_ARGS_FILE"):
    Path(os.environ["FAKE_GSR_ARGS_FILE"]).write_text("\n".join(args))


def opt(name):
    return args[args.index(name) + 1] if name in args else None


out_dir = Path(opt("-o"))
hook = opt("-sc")
container = opt("-c") or "mp4"

if mode == "kms-fail" and opt("-w") != "portal":
    print(
        "failed to inherit capabilities: Operation not permittedgsr error: "
        "gsr_kms_client_init: kms server died or never started, exit code: 1",
        file=sys.stderr,
        flush=True,
    )
    sys.exit(1)

if mode == "crash":
    # Glued to preceding output with no newline, like gsr-kms-server does.
    print("helper said nopegsr error: something broke", file=sys.stderr, flush=True)
    sys.exit(1)

counter = 0


def on_save(_sig, _frame):
    global counter
    counter += 1
    if mode == "fail-save":
        print("gsr error: Failed to save replay", file=sys.stderr, flush=True)
        return
    # Named like gpu-screen-recorder does: Replay_%Y-%m-%d_%H-%M-%S
    path = out_dir / f"Replay_2026-12-03_20-29-{counter:02d}.{container}"
    path.write_bytes(b"\x00" * 16)
    if mode == "ok" and hook:
        subprocess.run([hook, str(path), "replay"], check=False)


def on_stop(_sig, _frame):
    sys.exit(0)


signal.signal(signal.SIGUSR1, on_save)
signal.signal(signal.SIGINT, on_stop)
signal.signal(signal.SIGTERM, on_stop)
while True:
    time.sleep(0.05)
