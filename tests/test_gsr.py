# SPDX-License-Identifier: GPL-3.0-or-later
import subprocess
from pathlib import Path

import pytest

from hindsight import gsr
from hindsight.settings import Settings

# Real output from gpu-screen-recorder 5.13.8 on the dev laptop (Wayland, no KMS access).
NO_KMS = """gsr error: for_each_active_monitor_output_drm failed, failed to open "", error: No such file or directory
/dev/video0|640x360@30hz|yuyv
/dev/video0|640x480@30hz|yuyv
portal
"""
# Same machine as `--info` reported it with KMS access.
WITH_KMS = """eDP-1|1920x1080
region
/dev/video0|640x360@30hz|yuyv
portal
"""


# Real `--info` from the dev laptop (5.13.8). Note `--list-capture-options`
# without a card path listed no monitors on the same machine.
INFO = """section=system_info
display_server|wayland
supports_app_audio|yes
is_steam_deck|no
gsr_version|5.13.8
section=gpu_info
vendor|amd
card_path|/dev/dri/card1
section=video_codecs
h264
hevc
section=image_formats
jpeg
png
section=capture_options
eDP-1|1920x1080
region
/dev/video0|640x360@30hz|yuyv
portal
"""


def test_parse_info_capture_options():
    opts = gsr.parse_capture_options(INFO)
    assert opts.monitors == ["eDP-1"]
    assert opts.portal
    assert gsr.choose_capture_target("auto", opts) == "screen"


def test_parse_info_ignores_other_sections():
    # "h264" and "jpeg" have no "|", "display_server|wayland" isn't a monitor.
    assert gsr.parse_capture_options(INFO.split("section=capture_options")[0]).monitors == []


def test_parse_gpu_info():
    assert gsr.parse_gpu_info(INFO) == gsr.GpuInfo("amd", "/dev/dri/card1")
    assert gsr.parse_gpu_info("") == gsr.GpuInfo()


def settings(**kw):
    return Settings(save_dir=Path("/clips"), **kw)


def test_parse_without_kms():
    opts = gsr.parse_capture_options(NO_KMS)
    assert opts.monitors == []
    assert opts.portal


def test_parse_with_kms():
    opts = gsr.parse_capture_options(WITH_KMS)
    assert opts.monitors == ["eDP-1"]
    assert opts.portal


def test_auto_prefers_monitor():
    assert gsr.choose_capture_target("auto", gsr.parse_capture_options(WITH_KMS)) == "screen"


def test_auto_falls_back_to_portal():
    assert gsr.choose_capture_target("auto", gsr.parse_capture_options(NO_KMS)) == "portal"


def test_auto_with_nothing_fails():
    with pytest.raises(gsr.CaptureError, match="programs.gpu-screen-recorder"):
        gsr.choose_capture_target("auto", gsr.CaptureOptions())


def test_named_monitor():
    opts = gsr.parse_capture_options(WITH_KMS)
    assert gsr.choose_capture_target("eDP-1", opts) == "eDP-1"
    with pytest.raises(gsr.CaptureError, match="HDMI-A-1"):
        gsr.choose_capture_target("HDMI-A-1", opts)


def test_portal_unavailable():
    with pytest.raises(gsr.CaptureError, match="portal"):
        gsr.choose_capture_target("portal", gsr.CaptureOptions(monitors=["eDP-1"]))


def _value(cmd, flag):
    return cmd[cmd.index(flag) + 1]


def test_default_command():
    cmd = gsr.build_command(settings(), "screen", Path("/run/h/on-save.sh"), Path("/cfg/tok"))
    assert cmd[0] == "gpu-screen-recorder"
    assert _value(cmd, "-w") == "screen"
    assert _value(cmd, "-r") == "30"
    assert _value(cmd, "-c") == "mp4"
    assert _value(cmd, "-k") == "h264"
    assert _value(cmd, "-f") == "60"
    assert _value(cmd, "-replay-storage") == "ram"
    assert _value(cmd, "-keyint") == "1"
    assert _value(cmd, "-a") == "default_output"  # desktop audio on, mic off
    assert _value(cmd, "-ac") == "aac"
    assert _value(cmd, "-sc") == "/run/h/on-save.sh"
    assert _value(cmd, "-o") == "/clips"
    assert "-restore-portal-session" not in cmd


def test_portal_command_restores_session():
    cmd = gsr.build_command(settings(), "portal", Path("/h"), Path("/cfg/tok"))
    assert _value(cmd, "-restore-portal-session") == "yes"
    assert _value(cmd, "-portal-session-token-filepath") == "/cfg/tok"


def test_audio_sources():
    assert gsr.audio_args(settings(microphone=True)) == [
        "-a",
        "default_output|default_input",
        "-ac",
        "aac",
    ]
    assert gsr.audio_args(settings(desktop_audio=False)) == []


def test_save_hook_prints_marker(tmp_path):
    hook = gsr.write_save_hook(tmp_path / "rt")
    out = subprocess.run(
        [str(hook), "/clips/Replay 1.mp4", "replay"], capture_output=True, text=True, check=True
    ).stdout
    assert gsr.parse_saved_line(out) == ("replay", "/clips/Replay 1.mp4")


def test_parse_saved_line_ignores_other_output():
    assert gsr.parse_saved_line("gsr info: hello") is None
    assert gsr.parse_saved_line("hindsight-saved\treplay\t") is None


def test_error_glued_to_other_output():
    # Real stderr when the setcap'd gsr-kms-server can't get its capabilities.
    line = (
        "failed to inherit capabilities: Operation not permittedgsr error: "
        "gsr_kms_client_init: kms server died or never started, exit code: 1"
    )
    assert gsr.is_error_line(line)
    assert gsr.error_text(line) == "gsr_kms_client_init: kms server died or never started, exit code: 1"
    assert not gsr.is_error_line("gsr info: pipewire setup finished")


def test_save_failure_messages():
    assert "Nothing is in the buffer" in gsr.save_failure_message(
        "gsr error: failed to save replay: failed to find a video keyframe. perhaps replay was saved too fast"
    )
    assert gsr.save_failure_message("gsr error: Failed to save replay") == (
        "Couldn't save the clip: Failed to save replay"
    )
    assert gsr.save_failure_message("gsr info: saved restore token") is None


def test_hindsight_name(tmp_path):
    replay = tmp_path / "Replay_2026-12-03_20-29-58.mp4"
    assert gsr.hindsight_name(replay) == tmp_path / "Hindsight_2026-12-03_20-29-58.mp4"
    assert gsr.hindsight_name(tmp_path / "Replay_2026-12-03_20-29-58.mkv").suffix == ".mkv"
    for other in ("Ace.mp4", "Replay_long.mp4", "Hindsight_2026-12-03_20-29-58.mp4", "Replay_2026-12-03.mp4"):
        assert gsr.hindsight_name(tmp_path / other) is None


def test_hindsight_name_avoids_existing(tmp_path):
    (tmp_path / "Hindsight_2026-12-03_20-29-58.mp4").write_bytes(b"")
    (tmp_path / "Hindsight_2026-12-03_20-29-58 (2).mp4").write_bytes(b"")
    new = gsr.hindsight_name(tmp_path / "Replay_2026-12-03_20-29-58.mp4")
    assert new.name == "Hindsight_2026-12-03_20-29-58 (3).mp4"


def test_rename_replay(tmp_path):
    replay = tmp_path / "Replay_2026-12-03_20-29-58.mp4"
    replay.write_bytes(b"clip")
    new = gsr.rename_replay(replay)
    assert new.name == "Hindsight_2026-12-03_20-29-58.mp4" and new.read_bytes() == b"clip"
    assert not replay.exists()
    assert gsr.rename_replay(tmp_path / "Ace.mp4") == tmp_path / "Ace.mp4"  # left alone
    gone = tmp_path / "Replay_2026-12-03_20-30-00.mp4"
    assert gsr.rename_replay(gone) == gone  # rename failed: keep the path we have


# Real `--list-audio-devices` output from the dev laptop.
AUDIO_DEVICES = """default_output|Default output
default_input|Default input
alsa_output.pci-0000_06_00.6.HiFi__Headphones__sink.monitor|Monitor of Ryzen HD Audio Controller Headphones
alsa_input.pci-0000_06_00.6.HiFi__Mic2__source|Ryzen HD Audio Controller Stereo Microphone
alsa_input.pci-0000_06_00.6.HiFi__Mic1__source|Ryzen HD Audio Controller Digital Microphone
"""


def test_parse_audio_devices():
    outputs, inputs = gsr.parse_audio_devices(AUDIO_DEVICES)
    assert [d.name for d in outputs] == [
        "default_output",
        "alsa_output.pci-0000_06_00.6.HiFi__Headphones__sink.monitor",
    ]
    assert [d.name for d in inputs][0] == "default_input" and len(inputs) == 3
    assert inputs[1].label == "Ryzen HD Audio Controller Stereo Microphone"


def test_audio_args_with_devices():
    s = settings(microphone=True, desktop_audio_device="alsa_output.x.monitor", microphone_device="alsa_input.y")
    assert gsr.audio_args(s)[:2] == ["-a", "device:alsa_output.x.monitor|device:alsa_input.y"]
    assert gsr.audio_source("default_input") == "default_input"
    assert gsr.audio_source("app:firefox") == "app:firefox"


def test_find_recorder_native_first():
    found = gsr.find_recorder(which=lambda n: f"/usr/bin/{n}", run=None)
    assert found == gsr.RecorderCommand(["/usr/bin/gpu-screen-recorder"], flatpak=False)


def test_find_recorder_flathub():
    class Done:
        returncode = 0

    which = lambda n: "/usr/bin/flatpak" if n == "flatpak" else None  # noqa: E731
    found = gsr.find_recorder(which=which, run=lambda *a, **k: Done())
    assert found.flatpak
    assert found.prefix == [
        "/usr/bin/flatpak", "run", "--command=gpu-screen-recorder", "com.dec05eba.gpu_screen_recorder",
    ]  # fmt: skip


def test_find_recorder_none():
    class Missing:
        returncode = 1

    which = lambda n: "/usr/bin/flatpak" if n == "flatpak" else None  # noqa: E731
    assert gsr.find_recorder(which=which, run=lambda *a, **k: Missing()) is None
    assert gsr.find_recorder(which=lambda n: None) is None


def test_build_command_with_prefix():
    cmd = gsr.build_command(settings(), "screen", Path("/h"), Path("/t"), binary=["flatpak", "run", "x"])
    assert cmd[:4] == ["flatpak", "run", "x", "-w"]


def make_proc(tmp_path, tree):
    """tree: {pid: (ppid, comm)} as a fake /proc."""
    proc = tmp_path / "proc"
    for pid, (ppid, comm) in tree.items():
        (proc / str(pid)).mkdir(parents=True)
        (proc / str(pid) / "comm").write_text(comm + "\n")
        (proc / str(pid) / "stat").write_text(f"{pid} ({comm}) S {ppid} 1 1 0 -1\n")
    return proc


def test_recorder_pid_native(tmp_path):
    proc = make_proc(tmp_path, {100: (1, "gpu-screen-reco")})
    assert gsr.recorder_pid(100, proc) == 100


def test_recorder_pid_inside_flatpak(tmp_path):
    # flatpak run -> bwrap -> bwrap (init) -> gpu-screen-recorder; plus an unrelated process
    proc = make_proc(tmp_path, {
        100: (1, "flatpak"), 101: (100, "bwrap"), 102: (101, "bwrap"),
        103: (102, "gpu-screen-reco"), 200: (1, "gpu-screen-reco"),
    })  # fmt: skip
    assert gsr.recorder_pid(100, proc) == 103


def test_recorder_pid_falls_back(tmp_path):
    proc = make_proc(tmp_path, {100: (1, "sh (wrapper)"), 101: (100, "sleep")})
    assert gsr.recorder_pid(100, proc) == 100
