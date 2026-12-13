# Unity PC → Android porting: general lessons

Lessons from porting a Unity 2021.3 (Mono, URP 2D, Addressables) PC build to Android IL2CPP/GLES3 by data swap.
They apply to other Unity games. Game-specific facts go in `illusion_island_notes.md`.
**Rule:** whenever we learn something reusable, add it here in the matching section (one or two lines, with the why).

## Approach
- Data swap works: build a host IL2CPP project in the exact Editor version, then swap the game's serialized data and
  shaders into the player. The Editor version must match the game exactly.
- Addressables bundles built for StandaloneWindows64 hold BCn textures and DX shaders. They must be rebuilt or
  patched for Android; copying them as-is gives pink or missing draws.
- PC bundles hold BCn textures (BC7/DXT). Mali and most phone GPUs have no BCn support, so Unity decompresses them to
  RGBA32 on the CPU at load: slow loads and 4-8x texture memory. An emulator on a desktop GPU usually supports BCn and
  hides this. Transcode BCn to ASTC before real-device tests (UnityPy's deps texture2ddecoder + astc-encoder-py do both).
- Bundles carry **embedded copies** of shaders. Swapping shaders only in the player data is not enough: every
  shader-bearing bundle needs the swap too (here, 527 of 4,092 bundles).
- Some shaders live only in player data (sharedassets*), not in bundles (e.g. a main-menu UI shader).

## Shaders (decompile DX → recompile GLES)
- Unity 2021 stores GLES programs in `m_PlayerSubPrograms`, not `m_SubPrograms`. Scanners that read only
  `m_SubPrograms` wrongly report passes as code-less.
- `compressedBlob` is lz4; decode it to read the GLSL actually shipped.
- USCSandbox decompiler bug classes we hit (all produce wrong visuals, not compile errors):
  - Packed outputs (several values in one interpolator) are mis-split.
  - Vertex outputs that the fragment shader never reads break the GLES program link → pink.
  - Code-less first SubShaders get picked over the real one.
  - Multi-parameter cbuffer reads were emitted in **declaration order instead of swizzle order**, silently swapping
    values (e.g. bounce vs rotation speed). Symptoms: things move too much, stretch, wrong speed. Patched in
    `tools/uscsandbox-fixes.patch`.
  - Render state linked to a material property (`ColorMask [_ColorMask]`, `Blend [_SrcBlend] [_DstBlend]`,
    `Cull [_Cull]`, stencil `[_Stencil...]`) was emitted as its stored placeholder value. The placeholder is often
    0, so UI drew nothing (`ColorMask 0`) and 2D lights blended `Zero Zero`. Check `m_State.*.name` in the original
    vs the compiled shader: a name that became `<noninit>` means the link was lost. Patched in the same file.
- After a shader fix, check the GLSL in the **built bundle** (varyings and swizzles), not just the source.

## Build speed
- Rebuild only the shader-bearing bundles whose output is older than the compiled shaders; cache the
  "which bundles have shaders" scan by size+mtime.
- Skip the host IL2CPP build when its inputs (overlay, builder, surgery tool, game assemblies' name/size/mtime)
  are unchanged. Do a periodic full build (`--full`) at milestones.
- Push to device by hash manifest: only changed files, APK only when its hash changed.
- MuMu adb: a whole-directory `adb push` of thousands of files can fail ("failed to read copy response");
  batches of ~100 files work at the same speed.
- Long-lived `adb logcat` children of a tool outlive the tool unless killed on exit; they pile up and slow installs.

## Runtime debugging on device
- A file-polling bridge (game reads `persistentDataPath/port_cmd.txt`, answers in the log with a tag) gives a
  dev console without network or UI. Files written via `adb shell` belong to the shell user: `chmod 666`, and write
  via tmp + `mv` so the game never reads half a command.
- Reflection over `IDebugControlOwner`-style interfaces finds the developers' debug functions even when their
  debug menu is compiled out (`[Conditional]` calls and empty bodies).
- Read the decompiled code of a debug function before calling it, and judge by **what state it changes**, not by
  what appears on screen. Many "silent" functions only flip a progress flag.
- Calling a game's internal step functions out of order (streaming, chunk loads, scene unloads) can leave it
  throwing every frame. Recovery: restart the game and warp to a saved point.
- Debug warp/unlock functions may switch off saving for the session.
- A reflection `dump` of live fields before/after a call shows what it really changes; watch "dirty" flags — they
  mean the change will be written to the save.
- Dump by instance id when a type name is ambiguous (the game's `GraphicsSettings` vs `UnityEngine.Rendering.GraphicsSettings`).
- port-surgery `redirect` can also reroute **instance** calls (e.g. a property setter) to a static shim taking
  `self` first; the shim assembly sees game types because precompiled plugin DLLs are auto-referenced.
- Debug loaders that load a scene by name usually point at dev-only scenes not in the build; check build settings
  and the Addressables catalog before trusting them.
- Games often pick asset quality from screen size at first launch (PlayerPrefs). If the port drops a quality tier,
  force or clamp that setting, or bigger-screen devices will request assets that aren't shipped.
- Decompile with `ilspycmd.exe -o <dir> -r <Managed> <dll>`; the `.dll` launcher of ilspycmd may fail with a
  System.Runtime error.
- An ANR (input dispatch timeout) can happen when the emulator window loses focus; `/data/anr` needs root.

## Unity serialization noise
- Platform-settings warnings for consoles (e.g. Wwise PS5/Switch settings types missing) on load are harmless
  on Android.

## Size and texture optimization
- BCn -> ASTC with UnityPy: decode with `Texture2DConverter.parse_image_data(..., flip=False)` and encode with
  `image_to_texture2d(..., flip=False)` (no double flip). UnityPy's ASTC context uses quality 100 (exhaustive) and is
  far too slow; replace `Texture2DConverter.get_astc_context` with one using quality ~60 (astcenc "medium").
  Result here: about 38-41 dB PSNR against the BC7 source, and bundles 35-60% smaller.
- Unity 2021 ASTC TextureFormat values: ASTC_4x4=48, 5x5=49, 6x6=50, 8x8=51, 10x10=52, 12x12=53 (alpha included).
- To drop the old texture bytes, rebuild the `.resS` stream file. **Meshes stream from the same .resS** (here 1,164
  mesh refs against 208 texture refs in a sample), so every object with `m_StreamData` must get its new offset, not
  only textures. Keep 16-byte alignment.
- UnityPy on Windows: load from bytes (`UnityPy.load(path.read_bytes())`) when replacing the file in place: a loaded
  path stays memory-mapped and `os.replace` fails. A raw file swapped into `BundleFile.files` needs the old entry's
  `.flags` copied over.
- UnityPy's `SerializedFile.save()` is not byte-identical for every player file (container padding differs), but the
  object data round-trips exactly. Check objects, not file bytes.
- Wwise audio from PC builds is usually Vorbis already (`fmt ` tag 0xFFFF): lossless recompression gains only
  ~10% on .bnk and nothing on .wem. Voice-language folders are the real saving (ship one; redirect the game's
  `AkSoundEngine.SetCurrentLanguage` to the shipped language).
- Hiding a menu option: look for the game's own hide path first (here `UIList.DisableOptionAtIndex` -> `HideItem`,
  used in-game). Redirect the list's `Activate` to a static shim that calls the original and then hides the item when
  the list sits under the page type you target.
- Unity-built APKs have shortened resource names (`res/FN.png`), so swapping the launcher icon in the APK is
  impractical; set it in the host build (`PlayerSettings.SetIconsForTargetGroup(BuildTargetGroup.Unknown, ...)`).

## Real-device-only bugs (emulator hides them)
- Emulators (MuMu: reports "Adreno 640", really the PC GPU) run every shader at fp32 and are fast. Real Mali runs
  `half`/`fixed` (mediump) as true fp16 and has a slow CPU. Test on the real GPU before calling a render fix done.
- TextMeshPro 3.0.x SDF shaders pack the clip-rect data into `half4 mask` (`0.25 / pixelSize`). On world-space
  canvases pixelSize is tiny, the value overflows fp16 on Mali and the text is clipped away (titles may survive;
  body text, bubbles, credits vanish). Fix: compile TMP sources with half/fixed -> float (`compile_shaders.py
  full_precision`).
- (Did not hold for this game's wipe: the cap never fired. Check with a logging shim before trusting it.)
- Time-driven UI effects (`unscaledDeltaTime`, ~1 s long) can finish in one frame when a scene load stalls the main
  thread for ~1 s on a slow device: the effect is never seen and the screen looks frozen. Cap the step for that code
  only (scoped redirect `"<dll>|Type::method"` in port-surgery).
- No shader errors in logcat does not mean a shader works: precision bugs compile and link fine.


## Text that vanishes only on Mali after a level (TMP shared-material ZTest)
- TMP's 3D `TextMeshPro` (and camera-space `TextMeshProUGUI.SetShaderDepth`) writes `unity_GUIZTestMode = 4`
  (LessEqual) into the font asset's **shared** material. Every Canvas text using that material then depth-tests.
- On tile GPUs (Mali) the depth buffer is undefined/discarded when screen-space UI draws, so that text is dropped.
  Desktop GPUs (and emulators running on them) keep depth, so the bug never shows there. Unity calls a
  depth-tested screen-space UI shader a project bug.
- Same cause hit a screen-transition wipe (overlay drawn as a wrong-size square / missing). One screen-depth clear
  fixed both: on Mali, try it first for any overlay effect that is missing or wrong-shaped.
- Symptom: all text of one font disappears everywhere once a scene with world-space text loads; stays gone until restart.
- Check: read `unity_GUIZTestMode` on TMP materials before/after (0 vs 4); setting it to 0 live brings text back.
- Why only the screen matters: a 2D/URP renderer that draws into an intermediate texture blits only color to the
  screen, so overlay UI never sees scene depth on any platform; it tests against the screen's own, never-written depth.
- Fix used: clear the screen depth after the pipeline (RenderPipelineManager.endContextRendering), before overlay UI.
  Keeps every material's own ZTest (don't strip the TMP write: world text and effects may rely on depth).

## Incremental device push: one manifest per device, checked against the real file list
- A single "what's on the device" manifest is wrong as soon as there are two devices: the next device looks up to
  date (stale files run silently) or mismatches and forces a full push every time.
- Key the manifest by `settings get secure android_id`, not the adb serial: Wi-Fi debugging ports change on reconnect.
- Compare against `find` on the device each run, not a file count: leftovers the manifest never knew (e.g. bundles
  dropped by a size pass) keep counts unequal forever. Remove files the build no longer has, re-send missing ones.
- Quote remote paths for `adb shell rm`: Addressables names can contain `'`.

## Android volume buttons dead in game
- Unity's stock activity lets the player view consume every key event, volume keys included, so a controller-first
  device (RG505) cannot change volume in game. Fix: a small `UnityPlayerActivity` subclass
  (`unity_overlay/Android/PortActivity.java`, launched by our `AndroidManifest.xml`) that sends VOLUME_UP/DOWN/MUTE
  to `AudioManager.adjustStreamVolume(STREAM_MUSIC, …, FLAG_SHOW_UI)` and passes all other keys to Unity; plus
  `setVolumeControlStream(STREAM_MUSIC)`. Launch component changes to `<pkg>/local.port.PortActivity`.
- Check without the device: `adb shell input keyevent KEYCODE_VOLUME_DOWN` with the game focused, then
  `dumpsys audio` → STREAM_MUSIC "Current" for the speaker must drop.

## Shipping a subset of voice languages
- Filter the menu's value list in a copy of the page's item data (the page re-sends its full data on every
  activate/font refresh), and map positions both ways at the two calls that save/show the index; map each option to
  its Wwise folder with the game's own lookup assets at runtime, not a hard-coded table.

## A runtime copy of game UI must live in the same scene as the original
- `Object.Instantiate(go, parent)` can land the copy in another scene than the original (here the always-loaded one).
  The copy then outlives the menu scene, and through its references keeps that menu's Sprite objects alive across a
  level. The game frees the late-binding atlas textures anyway; back in the menu the surviving sprites are not re-bound
  (Unity re-requests atlases only for newly loaded sprites) -> white rectangles, or garbled pieces of reused textures.
- Symptom: menu art fine on first launch, broken after level -> menu, only after our UI patch ran; a different set
  each time. Proof: `sprite <name>` during the level showed menu sprites alive with texture NULL only when patched.
- Fix: after Instantiate, `SceneManager.MoveGameObjectToScene(copy, original.gameObject.scene)` (root object).
- Debug method that found it: a switch file choosing which part of the patch runs (off / copy / row), plus a
  "which sprites are alive and bound" dev command, checked inside the level, not only by eye in the menu.
- Watchdog (diagnostic builds): RenderDiagnostics runs one atlas check after each burst of atlas requests/loads (no
  per-frame cost, one `[PortDiag] atlas check` line with its cost in ms) and warns `[PortWarn]` for: STALE SPRITE (alive,
  no texture, its atlas loaded: `SpriteAtlas.CanBindTo`), LOST TEXTURE (had a texture at the last check, still alive,
  now none) and lists atlas tags requested but never loaded. Sprites only, never shaders/materials.
  Check logcat for `PortWarn` after every test session.

## Never change Input System pairing from inside InputUser.onChange (virtual pads)
- Symptom: after an extra virtual Gamepad was added (touch overlay), the game lost all input right after the
  player-count screen; physical pad and touch both dead, game still running. Happened with the overlay hidden too.
- Cause: the overlay re-paired its pad to `InputUser.all[0]` on every DevicePaired/DeviceUnpaired. Games that clear
  slots and re-assign devices (`PlayerInput.SwitchCurrentControlScheme`, drop-in join) fire those events mid-change;
  pairing from inside them corrupts the player's device state.
- Rule: a virtual device behaves like a real one; let the game's own join/assign flow pair it. If it must share a
  player with another pad, pair once on a user action (first press), outside the game's assignment screens.
- "Off" for a virtual device = `InputSystem.DisableDevice` (no input, no lost-device event) plus the component
  disabled, not just a hidden canvas. Don't RemoveDevice: that fires onDeviceLost and the game's "controller
  disconnected" flow.

## Don't copy single game UI rows into other pages; copy whole pages and move them to the menu's scene
- Symptom (2026-12-11, again): white/garbled title-menu art after level -> menu, triggered just by opening Settings.
- Bisect with runtime switch file (files/port_test.txt, no rebuild): all new pieces off = clean; only the Controls
  page rows on = glitch. Those rows were copies of the game's UIOptionsVerticalListToggleItem taken from another
  Settings page, parented inside the Controls page (scene logged correct: 'Frontend UI'). Exact holder not found.
- What works (PM-verified twice): copy a whole page of the same menu (Options page), move the copy into the menu's
  scene, drive its own plain list rows with our texts. Our Settings entries (On-Screen Controls, Save Files) use only that.
- A diagnostic must not hold Unity objects between checks (a kept SpriteAtlas survives UnloadUnusedAssets); it
  was suspected first, ruled out by the test, but the rule stands.
- Git Bash rewrites /sdcard/... in adb arguments to C:/Program Files/Git/sdcard/...: export MSYS_NO_PATHCONV=1, or
  quote the whole remote command (`adb shell "rm /sdcard/..."`). A failed rm there is silent with -f.

## Cloned list rows: non-serialized "hidden" flags reset to default
- Symptom: our 8th Settings entry was selectable (info text showed) but invisible.
- Cause: the game hides spare rows with SetActive(false) + a private non-serialized `_isHidden = true`. Instantiate
  copies the inactive state but not `_isHidden` (back to false), so code trusting `IsHidden` never re-activated the clone.
- Rule: after Instantiate, don't trust non-serialized state flags; set the real state (SetActive) directly.

## Keep the screen on with Screen.sleepTimeout, not the Android window flag
- FLAG_KEEP_SCREEN_ON added in the activity's onCreate was gone at runtime (dumpsys window: no KEEP_SCREEN_ON):
  the Unity player manages that flag itself from Screen.sleepTimeout (default SystemSetting = cleared).
- Use `Screen.sleepTimeout = SleepTimeout.NeverSleep` at startup (RuntimeInitializeOnLoadMethod); check with
  `adb shell dumpsys window windows` -> the game window's fl= must list KEEP_SCREEN_ON.

## Let the device decide where Addressables bundles live
- Addressables evaluates `{Namespace.Class.Property}` tokens in catalog InternalIds by reflection at load
  (AddressablesRuntimeProperties.EvaluateProperty, cached). Rewrite the catalog's `{...Addressables.RuntimePath}`
  prefix to `{PortShim.PortData.Root}` and pick the folder at runtime (obb folder / pushed folder / inside the APK):
  one APK for every packaging. The property's class must be public static and kept from stripping (link.xml).
- SAI (Split APKs Installer) installs .apks split sets only; it does not place OBB files (its own notes: partial XAPK,
  no OBB). Big game data for SAI must travel as an assets-only split APK.

## Prove the pipeline from an empty folder before calling it automatic
- A copy of the repo (no out/) + `scripts/port.py` exposed setup that had only ever been done by hand:
  USCSandbox loads `classdata.tpk` from its working dir (copied there by hand once) -> every shader "failed";
  the shader-compile Unity project (out/shaderproj) had been made by hand with -createProject.
- Both now done by the scripts (setup_tools.py, compile_shaders.py). Re-run the empty-folder test after any tool change.

## Split APK data and OBB-folder data on Android
- Bundles in a split APK's assets/ (SAI .apks: base + split_gamedata) load through the normal
  `jar:file://.../base.apk!/assets/aa` path: Android's asset manager merges the splits' assets. Verified on MuMu.
- `adb push <big folder>` fails on some adbd builds (MuMu: "failed to read copy response: EOF") and leaves an empty
  folder; push files in batches of ~100 instead. Any "is the data here?" check must look for files, not just the folder.

## Tool window: no see-through (shaped) window with WebView2 on Windows (tested 2026-12-12)
- pywebview 6.2.1 `transparent=True` only clears WebView2's own background; the form behind stays opaque.
- WinForms TransparencyKey, DwmEnableBlurBehindWindow and SetWindowRgn/Form.Region all failed to show the desktop
  through the WebView2 area. PM chose a normal window with the cloud art inside instead; do not retry without a new idea
  (e.g. a WebView2 composition controller in a WS_EX_NOREDIRECTIONBITMAP window).
- Python from NuGet (`python` package, ~15 MB) is a full install without tkinter: native file dialogs go through
  PowerShell's WinForms dialogs instead.

## Shipping a Python tool as one portable exe (2026-12-12)
- PyInstaller `--onefile --windowed` + pywebview works, but a windowed exe has no stderr: redirect stdout/stderr and
  `logging` to a file next to the tool, or a failed start leaves only a blank window and no clue.
- Make it portable by bundling the tool's own files (as one zip via `--add-data`) and unpacking them beside the exe,
  re-unpacking only when the zip's hash changes; never touch the downloads/build folder.
- The first run of a freshly built, unsigned exe can show a blank window (antivirus scanning the new file while
  WebView2 starts); the next start is normal. Code signing is the real fix.

## Wwise Launcher: "Integrate using offline files" (2026-12-12)
- The Unity integration is downloaded at integration time (a Wwise install with only Authoring + SDK has no local
  copy). When the Launcher isn't signed in, it can't download it and only offers "Integrate using offline files" (a
  folder picker). Fix that worked: on audiokinetic.com sign in and start the Launcher from the website (which signs it
  in), integrate again. Claiming the free "Strata Sample" (a sound library) at the same time is likely unrelated.

## Wwise Unity integration offline files match a Launcher integration (2026-12-12)
- Launcher → Unity integration offline files (`WwiseUnityIntegration2021.1.6.2308/`: `Unity.<Platform>.tar.xz`,
  `Unity.Extensions.tar.xz`, `bundle.json`). Unpacking Windows + Android + Extensions (+ Mac) into `Assets/` gives
  `Assets/Wwise/...` byte-identical to a Launcher-integrated project for everything our build copies (231 runtime
  files, arm64 `Release/libAkSoundEngine.so`). Its `NewVersion.txt` = the Launcher's `Version.txt`.
- Not in it: `DSP/libAkSynthOne.so` (and MasteringSuite). The Launcher copies it from the installed Wwise SDK:
  `<Wwise>/SDK/Android_<abi>/Profile/bin/libAkSynthOne.so` (Profile, not Release; sha1-verified).
- The Wwise (Authoring/SDK) offline installer has no Unity integration at all: SDK ships only `libAkSoundEngine.a`.

## GUI progress: a poll loop must survive a failed request (2026-12-13)
- The Build page froze at "step 6 of 7" while the build went on and finished: one /api/job request failed, the
  promise rejected, and the setTimeout chain that polls the job ended for good. Wrap the poll in try/catch with a
  timeout (AbortSignal.timeout) and retry; never let one bad request end polling.
- Time-based progress inside a long step looks stuck. Have the long steps print `i/n` file counts (videos per file,
  ASTC every 25 bundles) and drive the bar from them; keep time only for parts with no count (Unity host build,
  bundle rebuild).

## Package metadata (2026-12-13)
- Set the app's versionName/versionCode from the game's version (PlayerSettings.bundleVersion / bundleVersionCode,
  e.g. 1.3.1 -> 10301), not Unity's default 1.0 / 1: Android shows it, and a newer game version installs over an older.
- A .apks for SAI can carry `meta.sai_v1.json` (package, label, version_code, version_name, min/target sdk,
  split_apk) and `icon.png` beside base.apk, so SAI shows the game's name, version and icon before installing.
  Read the values from `aapt2 dump badging` of base.apk; note badging mixes `key='v'` and `key:'v'`.
