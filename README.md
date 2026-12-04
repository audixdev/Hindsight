<p align="center">
  <img src="assets/brand/readme-banner.png" alt="Hindsight: save the play you just made" width="100%">
</p>

<p align="center">
  <b>Instant replay clipping for Linux.</b><br>
  Hindsight keeps the last few seconds of your screen in memory. Press <kbd>F8</kbd> and the play you just made is saved as a clip.
</p>

<p align="center">
  <img src="https://img.shields.io/badge/status-early%20development-FFB020?style=flat-square&labelColor=121318" alt="Status: early development">
  <img src="https://img.shields.io/badge/platform-Linux-FFB020?style=flat-square&labelColor=121318" alt="Platform: Linux">
  <img src="https://img.shields.io/badge/desktop-KDE%20Plasma-FFB020?style=flat-square&labelColor=121318" alt="Desktop: KDE Plasma">
  <img src="https://img.shields.io/badge/NixOS-flake-FFB020?style=flat-square&logo=nixos&logoColor=white&labelColor=121318" alt="NixOS flake">
  <img src="https://img.shields.io/badge/Debian-.deb-FFB020?style=flat-square&logo=debian&logoColor=white&labelColor=121318" alt="Debian package">
  <img src="https://img.shields.io/badge/Python-PySide6-FFB020?style=flat-square&logo=python&logoColor=white&labelColor=121318" alt="Python + PySide6">
</p>

---

> [!WARNING]
> Hindsight is in early development and isn't usable yet. This README describes what it's being built to do. Follow the [roadmap](#roadmap) to see where it stands.

## What it is

You only know a moment was worth saving after it happens. Tools like [Medal](https://medal.tv) solve this on Windows. Hindsight brings the same idea to Linux, built natively for it.

- **Replay buffer.** Hindsight records the last 30 seconds (configurable) in the background, with GPU encoding so it doesn't cost you frames.
- **One key to save.** Press <kbd>F8</kbd> (rebindable) and the buffer is written to a clip. You get a toast and a tray icon change, and the game keeps its focus.
- **Clip library.** Browse, play and rename your clips, sorted by game and date.
- **Quick trim.** Cut a clip down to the good part and export a share-sized copy.
- **Plays nice with Linux.** Works on Wayland through the desktop portal, ties into KDE Plasma's tray and global shortcuts, and has a `hindsight save` command you can bind to anything.

## How it works

| Part | Tool |
| --- | --- |
| Capture and replay buffer | [gpu-screen-recorder](https://git.dec05eba.com/gpu-screen-recorder/about/) |
| Trimming and export | ffmpeg |
| App and UI | Python + PySide6 (Qt Quick / QML) |
| Clip library | SQLite |
| Playback | Qt Multimedia (libmpv as fallback) |
| Global hotkey | XDG GlobalShortcuts portal, plus the `hindsight save` CLI |

## Supported systems

- **Desktop:** KDE Plasma (Wayland and X11). Other desktops may work but aren't tested yet.
- **Distros:** Debian-based distros (Debian, Ubuntu, Linux Mint, Pop!\_OS, …) and NixOS.
- **GPU:** anything gpu-screen-recorder supports (NVIDIA, AMD, Intel).

## Install

### NixOS (flake)

```nix
# flake.nix
inputs.hindsight.url = "github:audixdev/Hindsight";

# configuration.nix (with `inputs` passed to your modules)
imports = [ inputs.hindsight.nixosModules.default ];
programs.hindsight.enable = true;
```

The module installs Hindsight and turns on `programs.gpu-screen-recorder`, which Hindsight needs to record your monitors directly. Hindsight then shows up in your app launcher.

### Debian / Ubuntu

Hindsight needs GPU Screen Recorder:

- **Debian 14 (testing), Debian unstable and newer Ubuntu:** `sudo apt install gpu-screen-recorder-cli`
- **Debian 13 and Ubuntu 26.04:** these don't package it. Install the GPU Screen Recorder app from Flathub instead, and Hindsight uses it:

  ```sh
  flatpak install flathub com.dec05eba.gpu_screen_recorder
  ```

  The first time it records a monitor directly, it may ask for your password once.

Then install Hindsight's `.deb`:

```sh
sudo apt install ./hindsight_*.deb
```

The `.deb` is attached to each [release](https://github.com/audixdev/Hindsight/releases). Until the first one is out, build it yourself (see below).

## Usage

1. Start Hindsight. It appears in your system tray, and the eye icon shows ⏪ while the buffer is running.
2. Play.
3. Press <kbd>F8</kbd> when something good happens. The clip lands in `~/Videos/Hindsight/`.

From the terminal:

```sh
hindsight            # start the app (tray + replay buffer)
hindsight save       # save the current buffer as a clip
```

To use a different key, change it in Settings or bind `hindsight save` in System Settings → Shortcuts.

## Building from source

```sh
git clone https://github.com/audixdev/Hindsight.git
cd Hindsight

# NixOS: dev shell with PySide6, pytest, ffmpeg and gpu-screen-recorder
nix develop
pytest
python -m hindsight

# Debian / Ubuntu (Debian 13 ships PySide6 6.8)
sudo apt install python3-pyside6.qtquick python3-pyside6.qtwidgets python3-pyside6.qtsvg \
  python3-pyside6.qtdbus python3-pyside6.qtmultimedia python3-jeepney python3-pytest ffmpeg \
  qml6-module-qtquick-controls qml6-module-qtquick-layouts qml6-module-qtmultimedia
# plus gpu-screen-recorder, see above
PYTHONPATH=src python3 -m pytest
PYTHONPATH=src python3 -m hindsight

# Build the .deb (needs dpkg-deb; on NixOS: nix shell nixpkgs#dpkg)
sh packaging/debian/build-deb.sh          # writes dist/hindsight_<version>-1_all.deb
```

### What works so far

`hindsight` starts the replay buffer (30 seconds, desktop audio, no microphone), puts the eye icon in your system tray and logs what it's doing to the terminal. In another terminal, `hindsight save` saves the buffer to `~/Videos/Hindsight/` as `Hindsight_<date>_<time>.mp4` and prints the clip's path. Add `-v` to see gpu-screen-recorder's own output.

The tray icon shows the buffer's state: ⏪ in the eye while it's running, an amber badge for a moment after a save, and a red badge when the buffer has stopped. Its menu has Open library, Save clip, Open clips folder, Quit and, after an error, Retry. Left-click opens the library.

The library shows every clip in `~/Videos/Hindsight/`, newest first, with a thumbnail, its length, size and resolution. Clips you add to or delete from the folder yourself show up the next time you open it. Click a clip to play it (<kbd>Space</kbd> plays and pauses, <kbd>←</kbd>/<kbd>→</kbd> skip 5 seconds, <kbd>M</kbd> mutes, <kbd>Esc</kbd> goes back). Rename changes the file's name too; Delete moves the clip to the trash. Right-click a clip for the same actions. Running `hindsight` again while it's already running opens the library.

**Trim** (<kbd>T</kbd>) shows two handles on the timeline: drag them, or press <kbd>I</kbd> and <kbd>O</kbd> to set the start and end at the playhead. The selection plays on a loop. *Save trimmed clip* saves it as a new clip next to the original, cut on the exact frame; the original isn't touched.

**Share** makes a copy to send somewhere: *Discord* (under 10 MB, 720p, so it fits without Nitro), *720p* or *1080p*. If you're trimming, it shares just the selection. Copies go to `~/Videos/Hindsight/Shared/`. When it's done, drag the file from the dialog into Discord or a browser, use *Copy file* and paste it, or *Show in folder*. Apps installed as Flatpaks (like Discord from Flathub) can't read your Videos folder, so Hindsight hands them the file through the desktop's file-transfer portal, the same way Dolphin does. Trimming and sharing re-encode with ffmpeg (x264) on the CPU, which takes a few seconds for a 30-second clip.

Every save shows a "Clip saved" notification; click it to open the clip, or use Show in folder. Failed saves, a stopped buffer and hotkey problems are notifications too.

**Game folders.** When you save, Hindsight works out which game you're playing and puts the clip in a folder named after it, like `~/Videos/Hindsight/Counter-Strike 2/`. It recognises Steam games (native and Proton, from any of your Steam library folders), games started from Lutris, Heroic, Bottles or Wine, and other games running full screen, which are named after their window title. Clips from anything else, like a browser, stay in the main folder. The library shows each clip's game and can show one game at a time. On Plasma, Hindsight asks KWin which window has focus; on other desktops it uses the Steam game that's running, if there's one. Turn the folders off in Settings.

**Settings** (the sliders icon in the library, or *Settings…* in the tray menu) change things as you go, and Hindsight remembers them in `~/.config/hindsight/settings.json`:

- *Replay buffer*: length (15 seconds to 5 minutes), quality, frame rate, and which screen to record. Changing these restarts the buffer, so what's in it is lost.
- *Audio*: desktop audio and microphone on or off, and which device each one records.
- *Clips*: the folder clips are saved to (the library follows it), and whether clips go into a folder per game.
- *Save clip shortcut*: shows the key and opens your desktop's shortcut settings to change it. The desktop owns the key, so that's where it's changed.
- *Sounds*: a short chime plays once a clip is saved, and a lower one if saving fails. Turn it off or set its volume, and use *Test* to hear it. The sound can end up in your next clip if it records desktop audio.

<kbd>F8</kbd> also saves a clip. Hindsight asks your desktop for the key through the global shortcuts portal; the first time, Plasma asks you to confirm it. The desktop then owns the binding: change it in System Settings → Keyboard → Shortcuts → Hindsight. When run from source, Plasma lists it as `io.github.audixdev.Hindsight`, because the `.desktop` file that gives it its name isn't installed yet. If F8 is already taken, or your desktop has no global shortcuts portal, Hindsight says so and `hindsight save` still works. Start with `--no-hotkey` to skip the shortcut entirely.

Without monitor capture (see below), Hindsight records through the desktop portal: the first time, KDE asks which screen to share, and Hindsight remembers the choice.

On NixOS, recording a whole monitor also needs `programs.gpu-screen-recorder.enable = true;` in your system config.

On laptops with two GPUs, don't start Hindsight with `nvidia-offload` or `prime-run`. gpu-screen-recorder records on the GPU that drives the screen, and forcing the other GPU breaks capture.

## Roadmap

- [x] **Milestone 1: core loop.** Start the replay buffer, press a key, get a clip file (no UI)
- [x] **Milestone 2: global hotkey.** F8 through the GlobalShortcuts portal, plus `hindsight save`
- [x] **Milestone 3: tray and notifications.** System tray with status icons, and a "Clip saved" notification
- [x] **Milestone 4: clip library.** Browse, play, rename and delete clips (QML + SQLite)
- [x] **Milestone 5: trim and share.** Frame-accurate trims, and shareable copies (Discord under 10 MB, 720p, 1080p)
- [x] **Milestone 6: settings.** Buffer length, quality, audio sources, save folder, hotkey, and a save sound
- [x] **Milestone 7: packaging.** NixOS package and module, and a `.deb` for Debian and Ubuntu
- [x] **Milestone 8: games.** Per-game folders and auto-detected game names

## Contributing

Issues and ideas are welcome, especially from people on distros or GPUs other than the ones above. Before starting a large change, open an issue so we can talk it through.

## Brand

The logo, icons and colours are in [`assets/brand/`](assets/brand/). Please don't change the logo's colours or use it to suggest an official endorsement.

## License

Hindsight is free software, licensed under the [GNU General Public License v3.0 or later](LICENSE) (GPL-3.0-or-later).