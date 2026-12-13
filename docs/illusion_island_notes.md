# Disney Illusion Island port: game-specific notes

Facts about this game learned while porting (no game content, only names, versions, counts and behaviour).
General Unity lessons go in `unity_porting_lessons.md`.
**Rule:** whenever we learn something about this game, add it here in the matching section.

## Build facts
- Unity 2021.3.44f1, Mono, URP 2D, Addressables 1.19.19, Wwise 2021.1 (bank v140), GOG release.
- 4,092 Addressables bundles (StandaloneWindows64), 527 carry shaders; a `shadersandmaterials` bundle holds the shared ones.
- The main-menu UI shader (Tomes/UI/Main Menu) lives in player data (sharedassets3), not in bundles.
- 173 shaders decompiled and compiled for GLES3; the cbuffer swizzle fix changed 17 of them.

- Size breakdown (2026-12-10 build): APK 1.16 GB (Wwise audio 956 MB, player data 105 MB, cutscenes 83 MB, libs 36 MB);
  device bundles 3.8 GB = UHD 1.43 GB (1,190 bundles, unused on Android) + FHD 0.55 GB (1,192) + other 1.82 GB (1,710).
- Audio: shared banks 365 MB; 8 voice-language folders of 68-84 MB each (zh, en, fr, de, it, ja, ko, es) = ~590 MB.
- Texture formats (sample of 120 non-UHD bundles): BC7 86, RGB24 21, DXT1 18, RGBA32 11, Alpha8 6, DXT5 4; by pixels BC7
  dominates; 14 textures are 4096 px even outside the UHD set.

- Atlas variant bundles: group name (text before the first `_`) ends with `fhd`/`uhd` (`character-mickey-atlases-uhd`,
  `spriteatlasesuhd`); 1,190 UHD and 1,192 FHD, same groups.
- Graphics options page: `Dlala.Tomes.PauseUI.OptionsGraphicsPausePageUI`, list entries ScreenResolution,
  FullscreenMode, TextureQuality (index 2), VSyncMode, TargetFrameRate. The game itself hides index 2 when opened
  in-game; the port hides it everywhere (OptionsShim).
- Voice language is its own option: `LocalizationManager.LoadLocaleIndexVO` -> `SetupAudioForLocale` ->
  `AkSoundEngine.SetCurrentLanguage(path)`, paths like `English(en)`. The port pins it (VoiceShim, `--voice-language`).
- All .wem are Vorbis; shared banks 150 MB .bnk + 264 MB .wem in English config; deflate would save ~16 MB (not done).
- Player data holds 26 BC textures (~50 Mpx, mostly BC7); ASTC takes the Data folder from 101 MB to 65 MB.

- App icon: the GOG install's `goggame-1638016837.ico` (256 px) is the game's own icon; the build extracts it into the
  host project and sets it as the default icon (Android mipmaps 36-192 px are generated from it).

- RG505 first run (2026-12-10): body text (dialogue bubbles, banners, quests, hints, credits names, subtitle preview)
  missing, titles fine -> TMP fp16 clip overflow (all text uses TextMeshPro/Distance Field; game canvases are
  world-space). Mickey-head menu wipe missing + 1 s freeze -> `ScreenTransitionEffectVisual` (shader
  Tomes/ScreenTransitionCutscene, mask texture "Transition Mask Shape" in sharedassets1, 1 s via unscaledDeltaTime)
  finishing during a load stall was the first theory: DISPROVED on RG505 (TimeShim cap never logged `[PortTime]`;
  wipe still missing). TMP full precision fixed the credits names but not the settings preview / dialogue bubbles,
  so a second text cause remains. Next: dev bridge `texts`, `fx`, `tex <name>` facts on the RG505.
- RG505 over Wi-Fi adb: GammaOS reports model "Pixel 3a", Mali-G52 r27p0, 960x544, 3.5 GB; the wireless-debug port
  changes on every toggle/reboot (pairing persists).

## Visual bugs and causes (PM-confirmed fixed 2026-12-10)
- White square trail, pink Air Stream/updraft (unread varyings / stale bundles), key bobbing and bundle-on-stick
  stretch (cbuffer swizzle order: Collectable `_BounceSpeed/_RotationSpeed`, Default Lit
  `_ActorVelocityDisplacement/_SpringboardBounce`), softness (native 960×540).
- Title logo invisible: cause found 2026-12-10. The decompiler baked `ColorMask 0` into Tomes/UI/Main Menu (the
  original uses `[_ColorMask]`, material value 15). Same bug hit Light2D-Point/Shape (`Blend Zero Zero`),
  TextMeshPro, Save Warning Icon and 10 more (19 shaders). 40 game shaders use property-linked state.
- (old) Open: title logo invisible. Ruled out: shader, material, atlas (BC7 4096²), canvas, sorting, layer, camera.
  Logo, Logo Banner and Logo Shadow are the only menu images with both `_MaskTop` and `_MaskBottom` off.
- "Particle SDF ... _MainTex" errors on scene load come from our RenderDiagnostics, harmless.

## Debug functions (via the dev panel bridge)
- The developers' debug menu is compiled out (`DEBUG_MENU` conditional); functions are reached by reflection on
  `IDebugControlOwner`. No debug windows exist to recreate.
- CheatManager unlocks each set one progress flag (`_isFastTravelUnlocked`, `_smugglerDoorsUnlocked`,
  `_astronoPassCollected`, `_secretSealCameraUnlocked`); UnlockTome adds to collected+available tomes.
- Verified with `dump` before/after (2026-12-10): the other unlocks set their flag **and a dirty flag**, so they are
  **written to the save** while saving is on. Only fast travel/warps switch saving off.
- RevealEntireMap draws white into `_mapRevealTexture` (a RenderTexture): no field changes, GPU only.
- Camera dead zone is off (width 0) by default in gameplay; EnableTransposerDeadZone sets width 0.08.
  Look-ahead default time 0.5.
- Popups: `_state` None → Active (Show) → None (Hide). OnShown alone sets Active on a hidden canvas.
- PlayerSessionManager state functions are overwritten by its own update within a frame (back to MonitorGameplay).
- GraphicsSettings LoadOrCreate* only re-apply PlayerPrefs keys `VSync Mode`, `Target Frame Rate` (default 60),
  `Texture Quality Mode`. **Port risk:** with no saved key, texture quality picks UHD when the screen height
  is ≥1400 px, but we ship FHD only → a 1440p phone would request missing bundles. Fixed 2026-12-10: port-surgery redirects
  `ProjectSettings.set_AtlasQuality` to `PortShim.QualityShim` (UHD→FHD); covers first launch and the
  "Full Resolution" menu option (4 call sites in GameSettings.dll). AtlasQuality enum: None=0, UHD=1, FHD=2.
- `UnlockFastTravel` and WarpPoint warps set `ProgressionManager.UsePersistentProgress=false`: **no saving** until
  returning to the title screen.
- WarpPoint also sets story phase, abilities and tomes to match the target point.
- MapVisuals.ToggleFog toggles the global keyword `_FOGOFWAR_OFF`: fog of war on the pause map off/on, progress kept.
- TimeTrial TryUnlockRaces unlocks **every** race; TryUnlockRewards grants medals rewards only if earned.
- PlayerSessionManager.CycleCharacters swaps the character (HUD name does not update).
- Fullscreen popups stay until the accept key or `Hide`.
- Boss loader verified live: unloads every scene except "Game Loader" (its own Cheats scene too), then nothing
  loads; camera barrier, lighting (null mesh) and world update throw every frame. The "Boss Asset Loader" scene is
  in neither the build settings nor the Addressables catalog, so it can't be restored. Boss warps that do work:
  `AS SK - Boss`, `BT HD - Peahen Boss`, `EN DT - Gizmopolis Boss`, `GW - Boss`.
- **Breaks the session:** EnvokeBossLoader.LoadScene (unloads the level; "Boss Asset Loader" scene is not shipped),
  WorldStreamingManager.EndCurrentChunkLoad and the chunk-step functions (null errors every frame).
  Recovery: restart, get to gameplay, warp to a saved point.

## Device / test notes
- Package `local.port.illusionisland`; bundles at `files/aa/StandaloneWindows64` on device.
- MuMu at 127.0.0.1:16448; GammaOS controls appear as an Xbox controller.
- Auto-advance flag `port_autoplay` is read only at launch; it can land in Credits instead of Play.

## Later (PM-approved ideas, not started)
- Dev panel: a device picker listing recently connected devices (MuMu, RG505 over Wi-Fi, ...) to choose from,
  instead of the `--device` argument. PM asked 2026-12-10; do it after the current RG505 test round.
- Dev panel "Bosses" group: the 4 boss warps (`AS SK - Boss`, `BT HD - Peahen Boss`, `EN DT - Gizmopolis Boss`, `GW - Boss`).
- Our own debug features in PortShim (tested by dump before/after): reset a boss as unbeaten
  (`_completedBossBattles`), refill health, unlock all abilities.

### RG505 missing text: narrowed (2026-12-10)
- Text shows in menus/credits until a level starts; after that body text (Bananas-Medium) is gone everywhere, even
  back in menus, until the app restarts. Title/button fonts (BoldCondensed, ExtraBold) stay. MuMu: fine.
- Not the font atlases: Bananas-Medium atlases (resources.assets 2048², sharedassets3 "Language" 1024×512) are Alpha8,
  static (not readable), byte-for-byte untouched by the ASTC pass. LiberationSans has an empty readable dynamic atlas.
- CAUSE (confirmed on RG505 2026-12-11): level world-space TextMeshPro (signposts) shares "Bananas-Medium SDF HINTED
  200 20 Material" and sets its unity_GUIZTestMode 0 -> 4; Mali drops depth-tested UI text. `zt 0` live restored it.
  Readings on MuMu and RG505 were otherwise identical. Fix: OverlayDepthShim clears screen depth before overlay UI.
- Mickey-head wipe: FIXED by the same OverlayDepthShim (RG505, 2026-12-11): its overlay depth-tests the screen too.
  Not the ASTC mask texture, not a stall (TimeShim removed).

### Voice languages and volume keys (2026-12-11)
- 8 voice folders: Chinese(zh), English(en), French(fr), German(de), Italian(it), Japanese(ja), SKorean(ko), Spanish(es).
  Voice menu = OptionsLanguagePausePageUI row 0 (Type Language, LanguageText[]); its position is the game's VO index,
  saved via IGeneralSettingsProvider.SetVOLocale and shown via VOLocaleIndex (only callers). Index -> locale via
  OptionIndexLocalizationData.GetLocaleForIndexVO, locale -> Wwise folder via AudioLocalizationData.
- Multi-voice VERIFIED on MuMu (PM, 2026-12-11): menu lists only English/French, French plays (cutscenes too:
  the 14 cutscene videos have no audio track; speech/music come from Wwise).
- `--voice-language "English(en),French(fr)"` adds 28 files to the APK (APK 0.62 -> 0.69 GB).
- Volume keys did nothing in game on RG505 (stock Unity activity eats them): PortActivity fix, MuMu verified.

### Saves and menu atlases (2026-12-11)
- Save files: Slot_k (summary shown in the slot menu), Progression_k (the real save), MapFog_k (explored map, ~8 MB,
  optional), plus shared Profile and Settings; k = 0..2 (GameSaveManager.PROGRESSION_SLOT_COUNT = 3). Plain files via
  StandaloneLoadSave, same names/format on PC (LocalLow/Disney/Disney Illusion Island) and Android (persistentDataPath).
- IGameSave.LoadSaveSlotsFromDisk() re-reads the slot list (no restart needed after an import).
- Title Settings = MainMenuSettingsUI (InitialPlayerEngagement.dll) reusing the PauseUI options pages; no save loaded there.
- ResourceManager.AtlasRequested answers only atlases already in its table (late binding). Leaving the menu releases
  the main-menu resource list and runs Resources.UnloadUnusedAssets (GameManager.LoadWorld); scenes "Game (Persistent)"
  and "Game (Reloadable)" stay loaded through levels, "Frontend UI" and "Credits" do not.

### Gamepad bindings and cheats (read 2026-12-12)
- Bindings live in an InputActionAsset in sharedassets1.assets (paths readable as plain strings). Gamepad uses:
  D-pad / left stick = Move, Navigate, Pan Map; A (south) = Jump, Submit, Continue, Map Marker, Cutscene Advance;
  B (east) = Interact, Dig, Cancel/Back; X (west) = abilities (Hug, Ground Pound, Glide, Swing, Rope, Swim Ram/Summon),
  Map Filter, Toggle Subtitles, Create Ironman Slot; Y (north) = Camera, Cutscene Skip, Delete Slot, Restore Defaults,
  Toggle Map Zoom, Show Active Quest, Open Quest Panel; Start = pause/map; LB/RB = pause-menu tabs;
  L3/R3 = Reset Map Pan; right stick = Pan Map. LT/RT and Select/View are bound to nothing.
- Cheats: CheatManager (UnlockTome, RevealEntireMap, UnlockFastTravel, UnlockPlayerTeleporters, ...) and a "Cheats"
  scene ship, but the only way to reach them was the debug menu, whose methods are [Conditional("DEBUG_MENU")] and
  compiled out of the release. No cheat codes or input sequences exist; not reachable by players (only our dev `call`).
- Player join flow: PlayerCountUI -> PlayerManager.SetPlayerCount -> CharacterSelectUI.Activate: ClearSlots (all
  PlayerInputs deactivated), then StandalonePlayerEngagement drop-in: any device pressing the drop-in action that
  is not in use gets the next free slot (`PlayerSlot.AssignUser` -> TrySetControlSchemeFromDevice). Front-end menus
  use InputService.AssignKeyboardAndAllActiveGamepadsToPrimary. IControllerSupportService has no PC implementation.

## Package sizes (GOG 1.3.1, English voices, 2026-12-12)
- APK ~0.67 GB + Addressables data ~1.43 GB (2902 bundles) = ~2.1 GB at FHD; whether one APK (2 GB) fits depends on the
  options (see "Package size by option" below), else APK + data folder or a SAI .apks (base + data split). Each tool install has its own debug signing key, so a build
  from another PC cannot update an installed one (uninstall first; export saves in the game before).

- First build from an empty tool folder (tools already downloaded): ~76 min to a packaged .apks on the dev PC (2026-12-12).

## FHD build on Android 15 (PM, 2026-12-12)
- A from-scratch FHD build made with the Port Builder exe runs OK on a second MuMu instance (Android 15, 6 GB RAM,
  different screen size). PM test passed: gameplay, save export + import, on-screen controls (size and
  transparency changes, play) all OK; no bugs or visible glitches.

## Package size by option (measured 2026-12-12, GOG 1.3.1)
- Size = base 1.93 GB (code, data, shared audio 365 MB, bundles 1.43 GB) + cutscenes (RG505 87 MB, HD 119 MB,
  FHD ~216 MB) + each voice language (68-85 MB; English 80 MB). Bundles don't change with resolution (the GUI keeps the
  rg505 profile's FHD bundle variant / 2048 textures; only the cutscene height follows the resolution).
- One APK limit is 2 GiB: RG505 or HD + one language fits (1.95 / 1.98 GB); FHD or any 2nd language does not.
  The Options page grays One APK out from these numbers (gui/server.py SIZE).
