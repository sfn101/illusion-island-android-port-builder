# Compatibility matrix

Measured on 2026-12-09 from the PM's GOG install with `scripts/audit_pc_build.py` (full report: `out/audit/audit.md`, not tracked).
Status: **measured** = read from the files; **decision** = proposed, needs PM OK; **open** = still unknown.

## Engine & packages

| Item | Value | Status | Android consequence |
|---|---|---|---|
| Unity | 2021.3.44f1 (`UnityPlayer.dll` 94d194ca434d) | measured | Install exactly this Editor + Android Build Support (IL2CPP, SDK/NDK, OpenJDK) |
| Scripting backend | Mono (364 managed assemblies) | measured | Original DLLs usable as precompiled plugins; IL2CPP converts them |
| Store build | GOG (buildId 59128524590290955) | measured | Still ships Steamworks.NET; Steam path probably unused at runtime (to confirm in M2) |
| Render pipeline | URP (+ 2D Animation, IK, SpriteShape) | measured | Shaders must be re-imported from URP package; extracted ones are placeholders |
| Addressables | 1.19.19, built for **StandaloneWindows64** | measured | 4092 bundles (3.86 GB) must be **rebuilt for Android**; can't be copied |
| Input | Unity Input System | measured | Gamepad works on Android; RG505 buttons map as an Android gamepad |
| Other | Burst, Cinemachine, DOTween, Timeline, Localization, TextMeshPro, BehaviorDesigner, Newtonsoft.Json | measured | All have Android/IL2CPP support; link.xml needed for Newtonsoft + BehaviorDesigner reflection |
| Scenes | 12 (`level0`–`level11`) | measured | — |

## Native plugins (`*_Data/Plugins/x86_64`)

| File | Status | Plan |
|---|---|---|
| `steam_api64.dll` (Steamworks SDK 1.53a) | measured | Drop. Keep Steamworks.NET managed DLL or replace with `SteamworksShim` (M2) so no `DllNotFoundException` |
| `com.rlabrecque.steamworks.net.dll` 20.1.0 (managed) | measured | Same as above |
| `AkSoundEngine.dll` | measured | Replace with Android ARM64 `libAkSoundEngine.so` from the matching Wwise SDK |
| `AkSynthOne.dll` | measured | Needs the Android ARM64 SynthOne plugin from the same SDK |
| `lib_burst_generated.dll` | measured | Drop; Burst recompiles for ARM64 |
| `libcurl.dll` | **not present** | Nothing to do |
| GOG Galaxy (`Galaxy64.dll`) | **not present** | Nothing to do |
| Haptics | managed only (`Dlala.Tomes.Haptics.Standalone.dll`) | measured | Guard in `PlatformInputShim` (M2/M3) |

## Wwise audio

| Item | Value | Status |
|---|---|---|
| SoundBank version | 140 (all 256 banks) → Wwise **2021.1.x** | measured |
| Exact SDK build (e.g. 2021.1.14.8108) | **open** | needed before linking the Android `.so`; must be read from the Wwise integration in the extracted project or the DLL's runtime log |
| Banks / streamed `.wem` | 256 `.bnk`, 165 `.wem`, 925 MB | measured |
| Platform folders | `Windows` only | measured — Android expects `GeneratedSoundBanks/Android/` |
| Languages | zh, en, fr, de, it, ja, ko, es | measured — ship English only on `rg505_4gb_low` (decision) |

Windows and Android banks are usually byte-compatible when the codecs are Vorbis/PCM (no XMA/ATRAC). Plan: copy `Windows/` → `Android/` and test on device first, re-generate banks only if that fails (needs the Wwise project, which we don't have). **decision**

## Size budget (APK limit ~4 GB; RG505 storage)

| Content | Size | Plan |
|---|---|---|
| Cutscene video (14 × H.264 1080p) | 4.72 GB | Re-encode to 544p H.264 for `rg505_4gb_low` (ffmpeg) → est. < 600 MB (decision) |
| Addressables UHD variant | 1.45 GB | Drop on low/mid profiles |
| Addressables FHD variant | 0.56 GB | Keep |
| Other bundles | ~1.85 GB | Keep (rebuilt as ASTC, likely smaller than BCn source) |
| Wwise | 0.93 GB | Drop non-English voice banks |
| **StreamingAssets total today** | **9.54 GB** | Above the APK limit → use Play Asset Delivery-style split or install-time asset packs if still > 4 GB after the cuts |

## Shaders & extraction

First full run, 2026-12-09, with AssetRipper 2.0.0 (report: `out/staging/extraction_report.md`):

| Item | Result | Status |
|---|---|---|
| Assets exported | 11,291 (12 scenes, 146 prefabs, 102 materials, 631 anims, 10,176 `.asset`) | measured |
| Project version | `ProjectVersion.txt` = 2021.3.44f1 | measured |
| Scripts | 275 original assemblies exported as DLLs (no decompiled `.cs`) | measured — decision: keep DLLs as precompiled plugins; patch by replacing whole assemblies (e.g. Steamworks.NET) instead of editing game source |
| Shaders | 66 of 66 are placeholders (URP, 2D lights, post-processing, game `Tomes/*`) | measured — expected; M3 remaps |
| Errors | 1: `LocalizationSettings` layout mismatch | measured — M3: re-create Localization settings from the Localization package |
| Warnings | 2: `LiberationSans SDF Atlas` texture not exported | measured — regenerate the TMP default font atlas |
| `Packages/manifest.json` | built-in modules only; URP, Addressables, Input System etc. come in as DLLs | measured — M2 decision: keep the DLLs (fast, matches the game) or swap them for registry packages (needed for working URP shaders/editor tooling) |

## Shaders — data-swap route (2026-12-09)

`scripts/inventory_shaders.py` + `scripts/decompile_shaders.py` (USCSandbox, GPL-3, built locally into `out/tools/uscs`).

| Item | Result | Status |
|---|---|---|
| Shader objects in game data | 1,852 (Addressables duplicates them per bundle), **173 unique** | measured |
| GPU platforms present | **d3d11 only** (no GLES/Vulkan/GLCore) | measured — no Linux build exists, so Android blobs must be produced by us |
| Game shaders (`Tomes/*`, VFX etc.) | 135 — **135 decompiled** to ShaderLab/HLSL with all keyword variants as `#if` branches | measured; compiles-for-Android **not yet verified** (needs Editor) |
| Unity/package shaders | 38 — 37 decompiled; `Hidden/Universal Render Pipeline/Edge Adaptive Spatial Upsampling` (FSR) produced no program | measured — take all 38 from URP 12 / TMP package source instead |
| GLES3 compile (`fix_decompiled.py` → `compile_shaders.py`, 2,027 original keyword sets) | **166/173 OK — all 135 game shaders**; the 7 failures are all stock URP post-processing (Blit, FinalPost, UberPost, Bokeh/Gaussian DoF, LensFlareDataDriven, Scaling Setup) | measured (compile only; not yet rendered on a device) |
| Remaining 7 | take from URP package source (12.1.x matching 2021.3.44f1) and compile GLES3-only | decision |
| Plan | inject the GLES3 blobs into every Shader object (all 1,852 copies) with AssetsTools.NET | decision |

Decompiled output stays in `out/shaders/decompiled/` (game-derived, never tracked).

## Known issues / open questions
- Exact Wwise SDK build: open.
- Whether the GOG build ever calls `SteamAPI.Init` (if it does, the shim must return false cleanly): M2.
- Addressables rebuild needs group settings; AssetRipper does not restore `AddressableAssetSettings`: M3/M4 must regenerate groups from `catalog.json` names.
