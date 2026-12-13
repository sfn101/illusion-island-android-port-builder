# Setup guide (text steps for the port tool's setup pages)

Each step ends with what the tool checks before **Next** unlocks.
Versions are exact: other versions will not work with this game.

## Why the tool needs these
- **Unity 2021.3.44f1 + Android Build Support** — the game was made with this exact Unity version. Unity turns the
  game's code into a native Android app. Free Unity account needed once (licence).
- **Wwise 2021.1.6 (build 7774) + Android** — the game's sound engine. Its Android library must match the game's
  version exactly or there is no sound. Free Audiokinetic account needed once.
- **adb** (optional) — only to install the finished game on your device over USB or Wi-Fi. No root needed.
- Everything else (our tools, ffmpeg, ...) the tool downloads by itself.

## Step 1 — Unity (about 4 GB download)
1. Install **Unity Hub** from https://unity.com/download, open it and **sign in** (a free Unity account is fine).
2. In Hub: **Installs → Install Editor → Archive**, find **2021.3.44f1** (or open
   https://unity.com/releases/editor/whats-new/2021.3.44 and use **Install with Hub**).
3. In the module list tick **Android Build Support** with **OpenJDK** and **Android SDK & NDK Tools**.
4. Activate the free licence: **Hub → Preferences → Licenses → Add → Get a free personal license**.
5. In the tool, **Browse…** to `Unity.exe` (usually
   `C:\Program Files\Unity\Hub\Editor\2021.3.44f1\Editor\Unity.exe`) and click **Check**.

Tool checks: `Editor\Unity.exe` version is 2021.3.44f1, `Data\PlaybackEngines\AndroidPlayer` exists, a licence
is active. Once Unity checks OK, the tool creates the empty Unity project **IllusionIsland_Audio** for step 2.

## Step 2 — Wwise (the audio engine)
1. Go to https://www.audiokinetic.com/en/download/ and click **Download Audiokinetic Launcher** (Windows).
   Install it, open it and **sign in** (or create a free Audiokinetic account).
2. Left menu: **Unity**. It opens on **Recent Unity Projects**, which lists the project the tool created,
   **IllusionIsland_Audio**. Click its **Integrate** button.
   - If it reads **Integrate using offline files**: make sure you are signed in on audiokinetic.com, open
     https://www.audiokinetic.com/en/account/subscriptions and click **Open Audiokinetic Launcher**, then try again. Or click **Download** at the top of the Launcher to get the offline files for
     2021.1.6.7774, then on the project use **Integrate using offline files** and pick the downloaded folder.
3. Switch the version list from **Latest** to **All**, pick **2021.1**, then **2021.1.6.7774**.
4. Under **Deployment Platforms** tick **Android**. If the Launcher says the Wwise SDK is missing, install the same
   version when it asks. Leave everything else as it is.
5. Click **Integrate**, confirm, and wait for it to finish. No separate "Install a new version" step is needed.
6. Click **Check** in the tool.

Tool checks: the project's `Assets/Wwise/Version.txt` says "Based on Wwise SDK: 2021.1.6 Build 7774", and the
Android plug-in `libAkSoundEngine.so` is present.

## Step 3 — the game
Pick the folder where the PC game is installed (the folder that contains `Disney Illusion Island.exe`).
The tool only reads it. Tool checks: supported store and game version.

## Step 4 (optional) — install on your device
No root. On the device: **Settings → About → tap "Build number" 7 times** to enable Developer options, then
**Developer options → USB debugging** (or **Wireless debugging** on Android 11+, then **Pair device with pairing
code** and type the code into the tool). The tool only installs the finished game.
