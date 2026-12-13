# Illusion Island Android Port Builder

A free Windows tool that turns **your own** PC copy of *Disney Illusion Island* into a game you can install and play
on an **Android** handheld or phone.

It was made for, and tested on, the **Anbernic RG505** (a 4 GB Android 12 handheld), and it also works on bigger
and newer devices. The finished game has touch controls, works with game controllers, and can move your saves
between the PC and the device.

> **Unofficial fan tool.** Not made, endorsed or supported by Disney, Dlala Studios or any other company. The tool
> contains **no game files**: it only works with a copy of the game you bought and installed yourself.

---

## Contents

- [A one-person project: testers welcome](#a-one-person-project-testers-welcome)
- [What the tool does](#what-the-tool-does)
- [What you need](#what-you-need)
- [Using the tool (download the ready-made exe)](#using-the-tool-download-the-ready-made-exe)
  - [Page by page](#page-by-page)
- [The options, explained](#the-options-explained)
  - [Screen](#screen)
  - [Voice languages](#voice-languages)
  - [Package: the three types](#package-the-three-types)
  - [Extras](#extras)
- [Putting the game on your device](#putting-the-game-on-your-device)
- [Playing the game on Android](#playing-the-game-on-android)
- [Building again and updating](#building-again-and-updating)
- [If something goes wrong](#if-something-goes-wrong)
- [Building the tool from the source code](#building-the-tool-from-the-source-code)
- [How it works (short version)](#how-it-works-short-version)
- [Rules and legal](#rules-and-legal)
- [Credits](#credits)
- [License](#license)

---

## A one-person project: testers welcome

This tool is the work of **one person**, made in spare time. It has been tested on an RG505 (Android 12) and on the
MuMu Android emulator (Android 12 and Android 15), but there are many more devices out there than one person can
try.

**Bug reports and test results are very welcome.** If you try it, please open an
[issue](../../issues) and tell us:
- your device (name, chip, Android version, RAM) and the options you picked,
- what worked and what did not (a photo or screenshot helps a lot),
- for a build that stopped: the last lines of the log on the Build page.

"It works on my device" reports are useful too: they tell other people which devices are safe to try.

---

## What the tool does

*Disney Illusion Island* for PC is made with the Unity game engine. Android cannot run the PC version directly. The
tool rebuilds it for Android, step by step, on your own PC:

1. It reads your installed PC game (it never changes it).
2. It rebuilds the game's code for Android phones' processors (ARM64).
3. It converts the graphics (shaders and textures) to a format Android graphics chips understand (OpenGL ES 3, ASTC).
4. It shrinks the cutscene videos to your screen size, and keeps the sound working with the Android version of the
   game's sound engine (Wwise).
5. It packs everything into a file you install on your device, with written install steps next to it.

Everything happens on your PC, inside the tool's own folder. Nothing is uploaded anywhere.

**Supported game version:** *Disney Illusion Island* **1.3.1** for PC (the GOG release). The tool checks your copy
and tells you if it is not supported.

**Supported devices:** Android **12 or newer**, a **64-bit (ARM64)** processor and a graphics chip with
**OpenGL ES 3.2**. That covers most Android handhelds and phones from the last few years. 4 GB of RAM is enough.
Tested: Anbernic RG505 (Unisoc T618, Mali-G52), MuMu emulator. Snapdragon (Adreno) devices should work but have not
been tested yet; reports welcome.

---

## What you need

| What | Why | Cost |
|---|---|---|
| A **Windows 10 or 11** PC (64-bit) | The tool runs on Windows. It uses WebView2 for its window, which Windows 11 and up-to-date Windows 10 already have. | — |
| About **40 GB of free disk space** | Tools, Unity, and the work files of the build. | — |
| Your installed **Disney Illusion Island 1.3.1** for PC | The game the tool converts. | You own it |
| **Unity 2021.3.44f1** with **Android Build Support** | The exact Unity version the game was made with. Unity turns the game's code into an Android app. | Free account |
| **Wwise 2021.1.6** (build 7774) for Unity, with **Android** | The game's sound engine. Its Android part must be this exact version, or there is no sound. | Free account |
| An **Android device** (Android 12+, ARM64) | To play on. | — |
| A USB cable *or* the same Wi-Fi network | Only to copy the game to the device. | — |

You do **not** need Python, programming knowledge, or root on your device. The tool downloads the other helper
programs it needs by itself (about 1 GB).

**How long it takes:** setting things up takes about 30–60 minutes (mostly downloads). The first build takes
**about an hour and a half** (about 80 minutes on the test PC). Later builds reuse finished work and are faster.

---

## Using the tool (download the ready-made exe)

This is the easy way, for people who just want to make the game.

1. Go to the [**Releases**](../../releases) page and download **`Port.Builder.exe`** from the latest release
   (GitHub puts a dot in place of the space; you can rename it to `Port Builder.exe`, either name works).
2. Make a new, empty folder for it, on a drive with about 40 GB free (for example `D:\Port Builder`), and put the
   exe there.
3. Double-click **`Port Builder.exe`**.

The tool is **portable**: it does not install itself anywhere. The first time it starts, it unpacks its own files into
a folder called **`Port Builder files`** next to the exe. Everything it downloads or builds goes into that folder
too. To remove the tool, delete the exe and that folder.

If no suitable Python is found on the PC, the tool downloads its own (about 15 MB, checked before use). Windows may
ask whether to allow the exe the first time, because it is not signed by a company: click **More info → Run anyway**.

### Page by page

The tool's window walks you through eight pages, shown as tabs at the top. A page opens once the page before it is
done (it gets a ✓). You can always go back.

#### 1. Welcome
What the tool is for and what it needs. Click **Start**.

#### 2. Tools
Click **Get / check tools**. The tool downloads its helper programs (about 1 GB) into its own folder and checks each
one: .NET, a shader converter, a code decompiler, a video encoder and some Python packages. This happens only once.
Output appears in the log at the bottom of the window.

#### 3. Unity
Unity needs your own free Unity account, so you install it yourself. The page shows the steps:
1. Install **Unity Hub** from [unity.com/download](https://unity.com/download), open it and **sign in** (create a
   free account if you do not have one).
2. In Unity Hub: **Installs → Install Editor → Archive**, and find **2021.3.44f1**. (Or open
   [the 2021.3.44 release page](https://unity.com/releases/editor/whats-new/2021.3.44) and click **Install with Hub**.)
3. In the list of modules, tick **Android Build Support**, together with **OpenJDK** and
   **Android SDK & NDK Tools** under it.
4. Turn on the free licence: **Unity Hub → Preferences → Licenses → Add → Get a free personal license**.
5. Back in the tool, click **Browse…**, pick `Unity.exe` (usually
   `C:\Program Files\Unity\Hub\Editor\2021.3.44f1\Editor\Unity.exe`) and click **Check**.

The check makes sure the version is exactly 2021.3.44f1, that Android support is installed, and that a licence is
active. When Unity checks OK, the tool also creates a small, empty Unity project called **IllusionIsland_Audio**,
which you need on the next page.

#### 4. Wwise
Wwise (the sound engine) is added to that **IllusionIsland_Audio** project with Audiokinetic's own program, the
**Audiokinetic Launcher**:
1. Download the Launcher from [audiokinetic.com/download](https://www.audiokinetic.com/en/download/), install it,
   open it and **sign in** (create a free account if you do not have one).
2. In the Launcher, click **Unity** on the left. Find the project **IllusionIsland_Audio** in the list and click its
   **Integrate** button.
3. Switch the version list from **Latest** to **All**, then pick **2021.1** → **2021.1.6.7774**.
4. Under **Deployment Platforms**, tick **Android**. If the Launcher says the Wwise SDK is missing, install the same
   version when it offers. Leave everything else as it is.
5. Click **Integrate**, confirm, and wait until it finishes. Then click **Check** in the tool.

**If the button says "Integrate using offline files"** instead: the Launcher is not properly signed in. Sign in on
the Audiokinetic website, open your
[account subscriptions page](https://www.audiokinetic.com/en/account/subscriptions) and click
**Open Audiokinetic Launcher**; then try again. (Or click **Download** at the top of the Launcher to get the offline
files for 2021.1.6.7774, then use **Integrate using offline files** and pick the downloaded folder.)

The check makes sure the project says "Wwise SDK 2021.1.6 Build 7774" and that the Android part is there.

#### 5. Game
Click **Browse…** and pick the folder where the PC game is installed: the one with
`Disney Illusion Island.exe` in it. The tool checks the version and shows it in green if it is supported. It only
reads this folder; it never changes it.

#### 6. Options
Choose how the game is built: screen size, voice languages, the type of package, and extras. Every option is
explained in [The options, explained](#the-options-explained) below. If you are not sure, the defaults are fine
(RG505 screen, English, `.apks` for SAI).

#### 7. Build
Shows a summary of your choices. Click **Build**.

- The first build takes about an hour and a half. The progress bar shows which step is running (7 steps) and how
  long it has been going; during the long "build" step it counts the videos and texture files as they are done.
- You can use your PC meanwhile, but leave the tool open.
- If you already have a finished package, the tool asks before building again.
- If a build stops with an error, the last lines of the log say why. Fix that and click **Build** again: finished
  steps are kept, so it continues where it stopped.

When it is done, it says **Done!** and the package is in `Port Builder files\out\dist\`, in a folder named after the
game and the package type, with a **`How to install.txt`** file next to it.

#### 8. Install
Pick the package (if you built more than one). The page shows the install steps for that package type, and
**Show folder** opens it in Explorer. You can copy it to the device yourself, or let the tool install it over a cable
or Wi-Fi; see [Putting the game on your device](#putting-the-game-on-your-device).

---

## The options, explained

### Screen

| Choice | Size | Pick it for |
|---|---|---|
| **RG505** | 960×544 | Small handhelds like the RG505. Smallest package. |
| **HD** | 1280×720 | 720p handhelds and most phones. |
| **Full HD** | 1920×1080 | 1080p screens, big phones and tablets. Biggest package. |

This sets the size of the **cutscene videos**, which are re-encoded to fit your screen (bigger is sharper but takes
more space). The game itself always draws at your device's real screen size. Pick the one closest to your screen;
if unsure, pick the smaller one.

### Voice languages

Tick the voice languages you want: Chinese, English, French, German, Italian, Japanese, Korean, Spanish. The **first
one you tick** is the default when the game starts; you can switch between the ones you picked in the game's own
settings. Each language adds about 70–85 MB. Text languages are not affected (they are all included).

### Package: the three types

Android normally installs one file, an **APK**. This game is big: about **2 GB** with one voice language. Some
Android versions and installers refuse a single APK bigger than 2 GB, so the tool offers three ways to pack it.
**They all contain the same game**; only the way you install it differs.

| Type | What you get | How you install it | Best for |
|---|---|---|---|
| **One APK** | `<name>.apk` (everything in one file) | Copy it to the device and tap it. | The simplest install, when it fits. |
| **APK + data folder** | `<name>.apk` plus a folder `Android/obb/local.port.illusionisland/` | Install the APK, then copy the folder into `Android/obb/` on the device. | Devices where you cannot use SAI, or when you want to update the game without copying all the data again. |
| **.apks for SAI** (default) | `<name>.apks` (one file, holds the game and its data as two parts) | Install with the free [SAI](https://github.com/Aefyr/SAI) app. | Most people: one file, one install, no folder copying. |

**One APK** is only possible when the game fits in 2 GB. The Options page works out the size from your other
choices and **greys out One APK** when it does not fit, showing the estimated size. With one voice language it fits at
RG505 (about 1.95 GB) and HD (about 1.98 GB) screen size; Full HD or a second language makes it too big.

About the **data folder** (APK + data folder): on Android 11 and newer, most file manager apps on the device cannot
open `Android/obb`. Copy the folder from a PC over USB instead (with the device in "File transfer" mode), or use the
tool's **Install** page, which does it for you.

About **SAI** (Split APKs Installer): a free, open-source app that installs "split" apps (an app made of several
parts). Get it from its [GitHub releases](https://github.com/Aefyr/SAI/releases) or from F-Droid. The `.apks` file also
carries the game's name, version and icon, so SAI can show them before installing.

### Extras

- **Testing tools** — Adds logging and developer helpers for finding problems (used with the dev panel on the
  Install page). **Leave it off to play.**
- **Built-in save** — Puts one of your existing saves into the game, so you can continue on the device where you
  left off. Pick a save `.zip` (exported by the Android game) or your PC save folder, and which slot (A, B or C) to
  take. On first start the save goes into an **empty** slot; it **never overwrites** a save already on the device.
  PC saves are in `%USERPROFILE%\AppData\LocalLow\Disney\Disney Illusion Island`. (You can also import saves later
  from inside the game; see below.)

---

## Putting the game on your device

Each package folder has a `How to install.txt` with the exact steps for that type. In short:

- **One APK:** copy the `.apk` to the device and tap it in a file manager. Allow "install unknown apps" for that app
  when Android asks.
- **.apks for SAI:** install SAI, copy the `.apks` to the device, open SAI, tap **Install APKs**, pick the file and
  confirm.
- **APK + data folder:** install the `.apk` as above, then copy the folder `local.port.illusionisland` (inside
  `Android/obb`) to the device's `Android/obb/` folder, so it ends up as `Android/obb/local.port.illusionisland/aa/...`.

### Or let the tool install it (no root needed)

The **Install** page can install any package type for you over **adb** (Android's standard debugging connection).
First, on the device:
1. **Settings → About phone → tap "Build number" 7 times.** This turns on *Developer options*.
2. In **Developer options**, turn on **USB debugging** (for a cable) or **Wireless debugging** (for Wi-Fi,
   Android 11+).

Then in the tool:
- **USB:** plug the device in, allow the PC when the device asks, and click **Install over USB**.
- **Wi-Fi:** type the device's IP address (shown on the Wireless debugging screen) and click **Install over Wi-Fi**.
  The first time, pair it: on the device tap **Pair device with pairing code**, then type the IP:port and the code it
  shows into the tool.

You can turn the debugging options off again afterwards.

---

## Playing the game on Android

- **Controllers:** game controllers work, including the built-in controls of Android handhelds (most handhelds show
  up as an Xbox controller) and Bluetooth gamepads. The buttons are the same as on PC with an Xbox controller.
- **Touch controls:** when no controller is connected, on-screen buttons appear. In the game's **Settings** on the
  title screen, the **On-Screen Controls** page turns them on or off and changes their size and transparency.
- **Saves:** the title screen's **Settings** has a **Save Files** page:
  - **Export Saves** copies your saves to a folder you choose (to back them up, or to move them to another device or
    to the PC). Select slots first to export only those.
  - **Import Saves** brings in a save `.zip` (exported by the game) or PC save files (`Slot_N`, `Progression_N` and,
    if you have it, `MapFog_N`). It shows what it found and asks which slot to put it in; the save in that slot is
    replaced, so export first if you want to keep it.
- **Volume buttons** change the volume as usual, and the screen stays on while you play.

---

## Building again and updating

- **Changing options:** build again with the new options. Steps that do not change are reused, so it is faster than
  the first time.
- **Updating a game that is already installed:** install the new package over the old one. Your saves are kept.
- **The signing key:** every Android app is signed with a key, and Android only lets an app update another app with
  the same key. The tool makes its key once, in `Port Builder files\out\tools\debug.keystore`, and signs every build
  with it. **Keep that file** if you delete the rest of the tool's folder: without it, the next build cannot update
  the game already on your device. (Then you would have to export your saves in the game, uninstall it, and install
  again.) A build made on another PC also has a different key.
- **Disk space:** after building, you can delete the package folders in `Port Builder files\out\dist\` that you no
  longer need. The rest of `Port Builder files\out\` holds reusable work that makes the next build faster.

---

## If something goes wrong

| Problem | What to do |
|---|---|
| A blank window on the very first start | Antivirus is still scanning the new exe. Close the tool and start it again. |
| The tool does not start, or shows an error at start | The reason is written in `Port Builder files\out\launcher.log`. |
| A check (Unity, Wwise, game) stays red | Read the message next to it; it says what is wrong (wrong version, module missing, wrong folder). |
| Wwise says **Integrate using offline files** | See [page 4](#4-wwise): sign in on the website and open the Launcher from your account subscriptions page. |
| A build stops | The last lines of the log on the Build page say why. Fix that and click **Build** again; finished steps are kept. |
| `INSTALL_FAILED_UPDATE_INCOMPATIBLE` when installing | The game on the device was signed with another key (built on another PC, or the key was deleted). Export your saves in the game, uninstall it, then install again. |
| The game has no sound | Wwise was integrated with the wrong version or without Android ticked. Integrate again with 2021.1.6.7774 and Android, then build again. |
| Something looks wrong in the game | Please [open an issue](../../issues) with your device, your options and a screenshot. |

---

## Building the tool from the source code

This part is for people who want to run the tool from the source code, change it, or make the exe themselves. You do
not need it to just use the tool.

### What you need

- Windows 10 or 11 (64-bit).
- **Python 3.10 or newer** from [python.org](https://www.python.org/downloads/) (tick "Add python.exe to PATH" when
  installing).
- **Git** from [git-scm.com](https://git-scm.com/download/win) (or download the code as a ZIP from GitHub).
- Plus everything in [What you need](#what-you-need) (Unity, Wwise, the game) to actually build the game.

### Get the code

```powershell
git clone https://github.com/sfn101/illusion-island-android-port-builder.git
```
```powershell
cd illusion-island-android-port-builder
```

### Run the tool from the code (no exe)

```powershell
python gui/launcher.py
```

This opens the same window as the exe. Running from the code, the tool keeps its downloads and work files in an
`out` folder inside the code folder (instead of `Port Builder files`). The `out` folder is never added to git.

### Make the exe

```powershell
python tools/build_launcher.py
```

This makes a private Python environment in `out\launcher_venv`, installs the two packages it needs (pywebview and
PyInstaller, at fixed versions), packs the tool's files into the exe, and writes **`out\release\Port Builder.exe`**.
That exe is the same as the one on the Releases page.

### Use it from the command line

Every step the window does can also be run as a script:

```powershell
python scripts/setup_tools.py --unity "C:/Program Files/Unity/Hub/Editor/2021.3.44f1/Editor/Unity.exe"
```
```powershell
python scripts/port.py "C:/Games/Disney Illusion Island" --unity "C:/Program Files/Unity/Hub/Editor/2021.3.44f1/Editor/Unity.exe" --resolution rg505 --voice-language "English(en)" --package sai
```
```powershell
python scripts/install_device.py "out/dist/Disney Illusion Island 1.3.1 (sai)" --wifi 192.168.1.20
```

- `setup_tools.py` downloads and checks the helper tools and creates the IllusionIsland_Audio project.
- `port.py` runs the whole build. Useful options: `--resolution rg505|hd|fhd`, `--voice-language` (comma-separated,
  first = default), `--package apk|obb|sai`, `--diagnostics` (the Testing tools option), `--builtin-save <zip or
  folder>` with `--builtin-slot A|B|C`, and `--fresh` to redo everything from scratch.
- `install_device.py` installs a package over adb (`--device`, `--wifi <ip>`, `--pair <ip:port> --code <code>`).

### Run the tests

```powershell
python -m unittest discover tests
```

### What is in this repository

| Folder | What it holds |
|---|---|
| `gui/` | The tool's window: `launcher.py` (starts it), `server.py` (does the work behind the pages), `web/` (the pages, style and art). |
| `scripts/` | The build steps: tools setup, shader conversion, the Android build, packaging, installing. `port.py` runs them in order. |
| `unity_overlay/` | Our own C# code added to the Android game: touch controls, the Save Files and On-Screen Controls pages, screen and input fixes, and the Unity build steps. |
| `tools/` | `port-surgery` (a small .NET program that adjusts the game's code for Android), the exe builder, a patch for the shader converter, and the dev panel. |
| `config/` | Supported game versions and build settings (profiles). |
| `docs/` | Technical notes: setup steps, what we learned about the game, general Unity porting lessons. |
| `tests/` | Automatic tests for the scripts. |

Everything the tool downloads or makes from the game goes into `out/` (or `Port Builder files/` for the exe), which is
never part of the repository.

**About a wiki:** this project does not use a GitHub wiki. This README is the user guide, and the deeper technical
notes are in [`docs/`](docs/), where they stay in step with the code.

---

## How it works (short version)

The PC game is a Unity 2021.3 game whose code is in .NET form (Mono). The tool:

1. **Checks the game** against a list of known versions (`config/known_games.json`).
2. **Converts the shaders** (graphics programs): it reads the PC (DirectX) shaders, turns them back into source code,
   fixes them, and compiles them for OpenGL ES 3 with Unity.
3. **Builds an Android "host" app** in Unity 2021.3.44f1 with the game's own code, compiled to native ARM64 code
   (IL2CPP), plus our additions from `unity_overlay/` and the Wwise Android sound engine.
4. **Swaps in the game's data**: levels, art and sound from your PC copy, retargeted for Android. Textures are
   converted to ASTC (a format Android graphics chips read directly), cutscenes are re-encoded to your screen size,
   and only the voice languages you chose are kept.
5. **Packages** the result as one of the three package types, signed with the tool's own key.

More detail is in [`docs/unity_porting_lessons.md`](docs/unity_porting_lessons.md) and
[`docs/illusion_island_notes.md`](docs/illusion_island_notes.md).

---

## Rules and legal

- This repository holds only our own code, configuration and documentation. It contains **no game files**, and none
  may ever be added.
- You need your own, legally bought copy of the PC game. The tool only reads it.
- **Do not share the game you build**, or anything in the tool's `out` / `Port Builder files` folders: they are made
  from the game's files.
- Unity and Wwise are downloaded by you, from their makers, under their own licences and free accounts. The tool does
  not include or share them.
- *Disney Illusion Island* and all related names belong to their owners. This is an unofficial fan project, not
  connected to Disney or Dlala Studios.

---

## Credits

The tool downloads and uses these free projects (thank you to their authors):
- [USCSandbox](https://github.com/nesrak1/USCSandbox) — reads Unity shaders back into source code.
- [ILSpy](https://github.com/icsharpcode/ILSpy) — .NET decompiler.
- [UnityPy](https://github.com/K0lb3/UnityPy) and its helper packages — read and write Unity game files.
- [astc-encoder](https://github.com/ARM-software/astc-encoder) (via astc-encoder-py) — texture conversion.
- [FFmpeg](https://ffmpeg.org/) ([builds by Gyan](https://www.gyan.dev/ffmpeg/builds/)) — video encoding.
- [.NET](https://dotnet.microsoft.com/) — runs ILSpy, USCSandbox and port-surgery.
- [pywebview](https://pywebview.flowrl.com/) and [PyInstaller](https://pyinstaller.org/) — the tool's window and exe.
- [SAI](https://github.com/Aefyr/SAI) — the recommended installer for `.apks` files.

## License

The tool's own code is licensed under the **GNU General Public License v3.0**; see [`LICENSE`](LICENSE). You may use,
study, change and share it; if you share a changed version, it must stay open source under the same licence. This
licence covers only this tool, not the game, Unity, Wwise or the downloaded helper tools.
