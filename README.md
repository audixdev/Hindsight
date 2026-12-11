<p align="center">
  <img src="assets/brand/readme-banner.png" alt="Hindsight: save the play you just made" width="100%">
</p>

<p align="center">
  <b>Instant replay clipping for Linux.</b><br>
  Hindsight keeps the last few seconds of your screen in memory. Press <kbd>F8</kbd> and the play you just made is saved as a clip.
</p>

<p align="center">
  <a href="https://github.com/audixdev/Hindsight/releases/latest"><img src="https://img.shields.io/github/v/release/audixdev/Hindsight?style=flat-square&color=FFB020&labelColor=121318&label=release" alt="Latest release"></a>
  <img src="https://img.shields.io/badge/status-early%20development-FFB020?style=flat-square&labelColor=121318" alt="Status: early development">
  <img src="https://img.shields.io/badge/desktop-KDE%20Plasma-FFB020?style=flat-square&labelColor=121318" alt="Desktop: KDE Plasma">
  <img src="https://img.shields.io/badge/NixOS-flake-FFB020?style=flat-square&logo=nixos&logoColor=white&labelColor=121318" alt="NixOS flake">
  <img src="https://img.shields.io/badge/Debian-.deb-FFB020?style=flat-square&logo=debian&logoColor=white&labelColor=121318" alt="Debian package">
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-GPL--3.0--or--later-FFB020?style=flat-square&labelColor=121318" alt="License: GPL-3.0-or-later"></a>
</p>

> [!WARNING]
> **Hindsight is in early development.** It works day to day, but expect rough edges, and expect things to change between releases: settings, file layout, the library database and the UI may all move around. Please [report what breaks](https://github.com/audixdev/Hindsight/issues).

<p align="center">
  <img src="assets/screenshots/library.png" alt="The Hindsight library: clips sorted by game, with thumbnails, length and size" width="100%">
</p>

## Why

You only know a moment was worth saving after it happens. Tools like [Medal](https://medal.tv) solve this on Windows. Hindsight brings the same idea to Linux, built natively for it.

## Features

- **Replay buffer.** The last 30 seconds (up to 5 minutes) are always recorded in the background, GPU-encoded so it doesn't cost you frames.
- **One key to save.** Press <kbd>F8</kbd> and the buffer becomes a clip. You get a sound and a notification, and your game keeps focus.
- **Pause when you want.** Stop recording from the tray for a private moment or to save battery, without quitting.
- **Only while gaming.** Optionally run the buffer only while a game is running. Alt-tabbed parts of a clip show "Game not in focus" instead of your screen.
- **Sorted by game.** Clips land in a folder named after the game you were playing: Steam (native and Proton), Lutris, Heroic, Bottles, Wine and other full-screen games.
- **Clip library.** Browse, play, rename and delete clips. Star your best ones, add a short note, and search by name, game or note. Sort by date, size or length.
- **Frame-accurate trims.** Cut a clip down to the good part without touching the original.
- **Share-ready copies.** One click for a Discord-sized copy (under 10 MB), 720p or 1080p. Drag it straight into Discord or a browser, Flatpak apps included.
- **Fits into your desktop.** Tray icon, desktop notifications, Plasma global shortcuts, and a `hindsight save` command you can bind to anything.

## Install

Grab the latest version from the [releases page](https://github.com/audixdev/Hindsight/releases/latest).

### NixOS (flake)

```nix
# flake.nix
inputs.hindsight.url = "github:audixdev/Hindsight";

# configuration.nix (with `inputs` passed to your modules)
imports = [ inputs.hindsight.nixosModules.default ];
programs.hindsight.enable = true;
```

The module installs Hindsight and turns on `programs.gpu-screen-recorder`, which Hindsight needs to record your monitors directly.

### Debian / Ubuntu

Hindsight records through [GPU Screen Recorder](https://git.dec05eba.com/gpu-screen-recorder/about/). Install it first:

- **Debian 14 (testing), Debian unstable and newer Ubuntu:**

  ```sh
  sudo apt install gpu-screen-recorder-cli
  ```

- **Debian 13 and Ubuntu 26.04** don't package it. Install the Flathub app instead and Hindsight will use it (the first time it records a monitor directly, it may ask for your password once):

  ```sh
  flatpak install flathub com.dec05eba.gpu_screen_recorder
  ```

Then download `hindsight_*.deb` from the [latest release](https://github.com/audixdev/Hindsight/releases/latest) and install it:

```sh
sudo apt install ./hindsight_*.deb
```

## Getting started

1. Start **Hindsight** from your app launcher. The eye icon appears in your system tray, with ⏪ in it while the buffer is running.
2. The first time, Plasma asks you to confirm the <kbd>F8</kbd> shortcut. If Hindsight can't record your monitor directly, it also asks which screen to share; it remembers the choice.
3. Play. When something good happens, press <kbd>F8</kbd>.
4. Click the tray icon to open the library.

Clips are saved to `~/Videos/Hindsight/`, in a folder per game.

From a terminal:

```sh
hindsight          # start the app (or open the library if it's already running)
hindsight save     # save the current buffer as a clip
```

## Using it

<details>
<summary><b>Library and player</b></summary>

The library shows every clip in your clips folder, newest first, with a thumbnail, length, size and resolution. Files you add or delete yourself show up the next time you open it. Each clip shows its game, and you can filter the library to one game.

Star a clip to add it to your favourites (the star on its card, <kbd>F</kbd>, or right-click), and give it a short note (right-click → *Add note…*). The search box (<kbd>Ctrl</kbd>+<kbd>F</kbd>) finds clips by name, game and note; *Favourites* shows only starred clips. Sort by newest, oldest, largest or longest. Stars and notes are kept in Hindsight's library, not in the file, so they stay when you rename a clip in Hindsight but not when you move or rename the file yourself.

Click a clip to play it:

| Key | Action |
| --- | --- |
| <kbd>Space</kbd> | Play / pause |
| <kbd>←</kbd> <kbd>→</kbd> | Skip 5 seconds |
| <kbd>M</kbd> | Mute |
| <kbd>F</kbd> | Add to / remove from favourites |
| <kbd>N</kbd> | Add or edit the note |
| <kbd>T</kbd> | Trim |
| <kbd>Esc</kbd> | Back to the library |

Rename changes the file's name too. Delete moves the clip to the trash. Right-click a clip for the same actions.

</details>

<details>
<summary><b>Trim and share</b></summary>

**Trim** (<kbd>T</kbd>) shows two handles on the timeline. Drag them, or press <kbd>I</kbd> and <kbd>O</kbd> to set the start and end at the playhead. The selection plays on a loop. *Save trimmed clip* saves it as a new clip next to the original, cut on the exact frame.

**Share** makes a copy to send somewhere: *Discord* (under 10 MB, 720p, fits without Nitro), *720p* or *1080p*. While trimming, it shares just the selection. Copies go to `~/Videos/Hindsight/Shared/`. When it's done, drag the file from the dialog into Discord or a browser, use *Copy file* and paste it, or *Show in folder*.

Flatpak apps (like Discord from Flathub) can't read your Videos folder, so Hindsight hands them the file through the desktop's file-transfer portal, the same way Dolphin does. Trimming and sharing re-encode on the CPU with ffmpeg, which takes a few seconds for a 30-second clip.

</details>

<details>
<summary><b>Game folders</b></summary>

When you save, Hindsight works out which game you're playing and puts the clip in a folder named after it, like `~/Videos/Hindsight/Counter-Strike 2/`. It recognises:

- Steam games, native and Proton, from any of your Steam library folders
- games started from Lutris, Heroic, Bottles or Wine
- other games running full screen, named after their window title

Clips from anything else, like a browser, stay in the main folder. On Plasma, Hindsight asks KWin which window has focus; on other desktops it uses the Steam game that's running, if there is one. Turn game folders off in Settings.

</details>

<details>
<summary><b>Pause and "only while gaming"</b></summary>

**Pause buffer** in the tray menu stops recording; untick it to start again. What was in the buffer is gone, and Hindsight records again the next time it starts. A save that's already running finishes first.

**Only while gaming** (Settings → Replay buffer, off by default) starts the buffer when a game gets focus and stops it about 10 seconds after the game closes. It needs KDE Plasma, which tells Hindsight which window has focus. Games are recognised the same way as for game folders, so a windowed game that didn't come from Steam, Lutris, Heroic, Bottles or Wine isn't noticed. With the portal capture, Plasma asks which screen to share the first time only.

While you're alt-tabbed the buffer keeps running and the tray says *Game not in focus*. When you save, those parts of the clip are covered by the last game frame, blurred, with *Game not in focus* on it, plus a second or two on each side. Keep in mind:

- Audio is not removed: desktop sound and your microphone are still in the clip.
- If you hold the window switcher open for more than a second, it can show up in the clip.
- Covering takes about a second longer. Your game video isn't re-encoded: the covered seconds are swapped for a still picture, so it costs the game very little. If it fails, you keep the uncovered clip and Hindsight tells you.

</details>

<details>
<summary><b>Settings</b></summary>

Open Settings from the sliders icon in the library or *Settings…* in the tray menu. Changes apply right away and are saved to `~/.config/hindsight/settings.json`.

- **Replay buffer:** only while gaming, length (15 seconds to 5 minutes), quality, frame rate, and which screen to record. Changing any of the last four restarts the buffer, so what's in it is lost.
- **Audio:** desktop audio and microphone on or off, and which device each records.
- **Clips:** the save folder (the library follows it), and whether clips go into a folder per game.
- **Save clip shortcut:** shows the key and opens your desktop's shortcut settings. The desktop owns the key, so that's where it's changed (System Settings → Keyboard → Shortcuts → Hindsight).
- **Sounds:** a short chime when a clip is saved and a lower one if saving fails, with a volume and a *Test* button. The chime can end up in your next clip if you record desktop audio.

</details>

<details>
<summary><b>Tray and notifications</b></summary>

The tray icon shows the buffer's state: ⏪ in the eye while it's running, an amber badge for a moment after a save, a pause symbol while paused, and a red badge when the buffer has stopped. Left-click opens the library. The menu has Open library, Save clip, Pause buffer, Open clips folder, Settings, Quit and, after an error, Retry.

Every save shows a "Clip saved" notification; click it to open the clip, or use Show in folder. Failed saves, a stopped buffer and shortcut problems are notifications too.

</details>

## Supported systems

| | |
| --- | --- |
| **Desktop** | KDE Plasma 6, Wayland and X11. Other desktops may work but aren't tested. |
| **Distros** | NixOS, Debian 13+ and derivatives (Ubuntu, Linux Mint, Pop!\_OS, …) |
| **GPUs** | AMD, Intel and NVIDIA, including hybrid laptops |

## Troubleshooting

- **F8 doesn't save.** Another app may already own F8, or your desktop has no global shortcuts portal. Hindsight tells you when this happens. Change the key in System Settings → Keyboard → Shortcuts → Hindsight, or bind `hindsight save` to any key. Start with `--no-hotkey` to skip the shortcut entirely.
- **It asks which screen to share every time, or can't record a monitor.** On NixOS, recording a monitor directly needs `programs.gpu-screen-recorder.enable = true;` (the Hindsight module turns it on).
- **Laptop with two GPUs.** Don't start Hindsight with `nvidia-offload` or `prime-run`. GPU Screen Recorder records on the GPU that drives the screen, and forcing the other one breaks capture.
- **Something else.** Run `hindsight -v` in a terminal to see what it and GPU Screen Recorder are doing, and include that in your [issue](https://github.com/audixdev/Hindsight/issues).

## Building from source

```sh
git clone https://github.com/audixdev/Hindsight.git
cd Hindsight
```

**NixOS** (dev shell with PySide6, pytest, ffmpeg and gpu-screen-recorder):

```sh
nix develop
pytest
python -m hindsight
```

**Debian / Ubuntu** (Debian 13 ships PySide6 6.8), plus GPU Screen Recorder as above:

```sh
sudo apt install python3-pyside6.qtquick python3-pyside6.qtwidgets python3-pyside6.qtsvg \
  python3-pyside6.qtdbus python3-pyside6.qtmultimedia python3-jeepney python3-pytest ffmpeg \
  dbus-daemon qml6-module-qtquick-controls qml6-module-qtquick-layouts qml6-module-qtmultimedia
PYTHONPATH=src python3 -m pytest
PYTHONPATH=src python3 -m hindsight
```

**Build the .deb** (needs `dpkg-deb`; on NixOS: `nix shell nixpkgs#dpkg`):

```sh
sh packaging/debian/build-deb.sh    # writes dist/hindsight_<version>-1_all.deb
```

When run from source, Plasma lists the shortcut under `io.github.audixdev.Hindsight`, because the `.desktop` file that names it isn't installed.

### Under the hood

| Part | Tool |
| --- | --- |
| Capture and replay buffer | [gpu-screen-recorder](https://git.dec05eba.com/gpu-screen-recorder/about/) |
| Trimming and export | ffmpeg |
| App and UI | Python + PySide6 (Qt Quick / QML) |
| Clip library | SQLite |
| Playback | Qt Multimedia |
| Global hotkey | XDG GlobalShortcuts portal, plus the `hindsight save` CLI |

## Roadmap

- [x] **Milestone 1: core loop.** Start the replay buffer, press a key, get a clip file (no UI)
- [x] **Milestone 2: global hotkey.** F8 through the GlobalShortcuts portal, plus `hindsight save`
- [x] **Milestone 3: tray and notifications.** System tray with status icons, and a "Clip saved" notification
- [x] **Milestone 4: clip library.** Browse, play, rename and delete clips (QML + SQLite)
- [x] **Milestone 5: trim and share.** Frame-accurate trims, and shareable copies (Discord under 10 MB, 720p, 1080p)
- [x] **Milestone 6: settings.** Buffer length, quality, audio sources, save folder, hotkey, and a save sound
- [x] **Milestone 7: packaging.** NixOS package and module, and a `.deb` for Debian and Ubuntu
- [x] **Milestone 8: games.** Per-game folders and auto-detected game names
- [x] **Milestone 9: pause.** Pause the replay buffer from the tray
- [x] **Milestone 10: only while gaming.** Buffer only while a game runs, and hide the tabbed-out parts of clips
- [x] **Milestone 11: favourites and search.** Star clips, add a short note, search by name, game or note, and sort by date, size or length
- [ ] **Milestone 12: screenshots.** A screenshot hotkey; screenshots land in the same folders and library as clips
- [ ] **Milestone 13: auto-cleanup.** Trash clips older than N days or over a size limit, never favourites

**0.1.0 was the first release**, with milestones 1 to 8. **0.2.0** adds 9 and 10. **0.3.0** will add 11 to 13.

## Contributing

Issues and ideas are welcome, especially from people on distros, desktops or GPUs other than the ones above. Before starting a large change, open an issue so we can talk it through.

## Brand

The logo, icons and colours are in [`assets/brand/`](assets/brand/). Please don't change the logo's colours or use it to suggest an official endorsement.

## License

Hindsight is free software, licensed under the [GNU General Public License v3.0 or later](LICENSE) (GPL-3.0-or-later).
