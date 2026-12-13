"""Data-swap Android build: the game's own data + the stock Unity Android player + the game's code IL2CPP-compiled.

  host     : IL2CPP-compile the game's managed assemblies inside a minimal Unity Android project -> out/host/host.apk
  assemble : retarget the game's data to Android/GLES3 (tools/port-surgery), drop it into the host APK, align + sign
             -> out/build/port.apk, plus out/build/device/aa (Addressables bundles, pushed to device storage)

Usage: python scripts/build_android.py "H:/games/Disney Illusion Island" --unity "<Editor>/Unity.exe" --wwise <project>
       [--archs ARM64] [--step host|assemble|all]
--wwise: a Unity project with the Wwise 2021.1.6.7774 integration (Android) added by the Audiokinetic Launcher.
The game folder is only read. Needs: out/shaders/android/android_shaders (compile_shaders.py), out/tools/port-surgery.
"""
import argparse, base64, hashlib, json, os, re, shutil, subprocess, sys, tempfile, zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PKG = "local.port.illusionisland"
FFMPEG = ROOT / "out" / "tools" / "ffmpeg" / "ffmpeg.exe"  # pinned copy from setup_tools.py; else PATH
DATA_ROOT = "{PortShim.PortData.Root}"  # bundles' folder, resolved on the device at load (PortShim/PortData.cs)
RUNTIME_PATH = "{UnityEngine.AddressableAssets.Addressables.RuntimePath}"
# Assemblies the Android player provides itself; everything else in Managed/ is game or package code.
ENGINE_NAMES = {"UnityEngine.dll", "mscorlib.dll", "netstandard.dll", "System.dll"}
# Player data taken from the game. The host keeps its own engine files: unity default resources, unity_builtin_extra
# (GLES3 built-ins), boot.config, ScriptingAssemblies.json, RuntimeInitializeOnLoads.json and Managed/ (IL2CPP metadata).
GAME_DATA_GLOBS = ("globalgamemanagers*", "level*", "sharedassets*", "resources.assets*")
# The game's Wwise C# was compiled for Windows (#if UNITY_ANDROID paths stripped); the host compiles the same-version
# integration source for Android under the same assembly names instead. Plugins/ is skipped: its native libs are
# enabled by editor scripts we don't run, so assemble() packs the Android ones directly.
WWISE_RUNTIME = ("API/Runtime", "MonoBehaviour/Runtime", "Timeline/Runtime")
WWISE_ANDROID = "API/Runtime/Plugins/Android/{abi}"
WWISE_LIBS = ("Release/libAkSoundEngine.so", "DSP/libAkSynthOne.so")  # SynthOne: the only plugin the game ships
# StreamingAssets videos, re-encoded to the profile's target height (resolution rule, CLAUDE.md) and packed into the
# APK (VideoPlayer reads them from jar:). Encodes are cached per settings under out/build/video/.
VIDEO_DIRS = ("Logos", "UnificationCutscenes", "Cutscenes")
VIDEO_ARGS = {  # max compression that still plays: slow preset, CRF from the profile
    "hevc": ["-c:v", "libx265", "-preset", "slow", "-tag:v", "hvc1", "-x265-params", "log-level=error"],
    "h264": ["-c:v", "libx264", "-preset", "slow", "-profile:v", "high"],
}


RESOLUTIONS = {"fhd": "1920x1080", "hd": "1280x720", "rg505": "960x544"}  # presets (PM): cutscene encode height


def load_profile(name, resolution, voice=None):
    d = json.loads((ROOT / "config" / "build_profiles.json").read_text(encoding="utf-8"))
    prof = d["profiles"][name or d["default_profile"]]
    if resolution:
        prof["target_resolution"] = [int(v) for v in RESOLUTIONS.get(resolution.lower(), resolution).lower().split("x")]
    if voice:
        prof["voice_language"] = voice
    prof["voice_languages"] = voice_list(prof["voice_language"])
    return prof


def voice_list(v) -> list:
    """Profile/CLI voice languages: 'English(en)', 'English(en),French(fr)' or a list. First = default."""
    return [s.strip() for s in (v.split(",") if isinstance(v, str) else v) if s.strip()]


def video_cmd(src: Path, dst: Path, prof: dict) -> list:
    h = prof["target_resolution"][1]
    return [str(FFMPEG) if FFMPEG.exists() else "ffmpeg", "-v", "error", "-y", "-i", str(src),
            "-vf", f"scale=-2:'min(ih,{h})'", "-pix_fmt", "yuv420p",  # never upscale; -2 keeps width even
            *VIDEO_ARGS[prof["video_codec"]], "-crf", str(prof["video_crf"]),
            "-c:a", "aac", "-b:a", f"{prof['video_audio_kbps']}k", "-movflags", "+faststart", str(dst)]


def encode_videos(src_root: Path, prof: dict) -> Path:
    """Re-encode every video under VIDEO_DIRS once per (codec, height, crf); returns the cache root."""
    key = f"{prof['video_codec']}_{prof['target_resolution'][1]}p_crf{prof['video_crf']}"
    cache = ROOT / "out" / "build" / "video" / key
    todo = [(d, src) for d in VIDEO_DIRS for src in sorted(p for p in (src_root / d).rglob("*") if p.is_file())]
    for i, (d, src) in enumerate(todo, 1):
        dst = cache / d / src.relative_to(src_root / d)
        if dst.exists():
            continue
        dst.parent.mkdir(parents=True, exist_ok=True)
        tmp = dst.with_name(dst.stem + ".part" + dst.suffix)  # a killed encode never looks finished
        subprocess.run(video_cmd(src, tmp, prof), check=True)
        tmp.replace(dst)
        print(f"video {i}/{len(todo)} {key}: {d}/{src.name} {src.stat().st_size >> 20} MB -> {dst.stat().st_size >> 20} MB")
    return cache
BANKS_SRC, BANKS_APK = "StreamingAssets/Audio/GeneratedSoundBanks/Windows", "assets/Audio/GeneratedSoundBanks/Android"


# Game DLLs calling desktop-only engine APIs; port-surgery `redirect` points those calls at unity_overlay/PortShim.
REDIRECT_DLLS = ("Dlala.Tomes.Application.GameSettings.dll", "Dlala.Tomes.PauseUI.dll", "Dlala.Tomes.Localization.dll",
                 "Dlala.Tomes.UI.dll", "Dlala.Tomes.InitialPlayerEngagement.dll")


# Packages whose game DLLs were compiled for Windows with their Android code stripped (Input System: no Android
# gamepad/keyboard/mouse layouts or backend). The host compiles the same version from the registry for Android instead.
# The game's copy also carries a few of the developer's own classes inside the package assembly; those are decompiled
# from the user's DLL at build time into the embedded package (out/ only, never the repo).
# name: (version, game DLLs it replaces, folder of the package's runtime asmdef, game types to carry over)
SOURCE_PACKAGES = {
    "com.unity.inputsystem": ("1.7.0", ("Unity.InputSystem.dll", "Unity.InputSystem.ForUI.dll"), "InputSystem",
                              ("Dlala.Tomes.Input.InputSystemHelpers",)),
}
# Packages built into the 2021.3 Editor, used instead of the game's player-only DLL (the editor-side compile of the
# Input System UI module overrides editor-only UGUI methods the player DLL lacks).
EDITOR_PACKAGES = {"com.unity.ugui": ("1.0.0", ("UnityEngine.UI.dll",))}
FROM_SOURCE = {dll for spec in (*SOURCE_PACKAGES.values(), *EDITOR_PACKAGES.values()) for dll in spec[1]}
REGISTRY = "https://download.packages.unity.com/{name}/-/{name}-{version}.tgz"


def embed_package(proj: Path, managed: Path, name: str, version: str, dlls, asm_dir: str, game_types):
    """Unpack the registry package into Packages/<name> and add the game's own types from its DLL."""
    import tarfile, urllib.request
    tgz = ROOT / "out" / "tools" / "packages" / f"{name}-{version}.tgz"
    if not tgz.exists():
        tgz.parent.mkdir(parents=True, exist_ok=True)
        urllib.request.urlretrieve(REGISTRY.format(name=name, version=version), tgz)
    dst = proj / "Packages" / name
    shutil.rmtree(dst, ignore_errors=True)
    with tarfile.open(tgz) as t:
        t.extractall(dst.parent / f".{name}", filter="data")
    (dst.parent / f".{name}" / "package").rename(dst)
    (dst.parent / f".{name}").rmdir()
    shutil.rmtree(dst / "Tests", ignore_errors=True)  # embedded packages compile their tests; registry ones don't
    ilspy = ROOT / "out" / "tools" / "ilspy" / "ilspycmd.exe"
    env = os.environ | {"DOTNET_ROOT": str(ROOT / "out" / "tools" / "dotnet")}
    for t in game_types:
        p = subprocess.run([str(ilspy), "-lv", "CSharp9_0", "-t", t, "-r", str(managed), str(managed / dlls[0])],
                           capture_output=True, text=True, env=env)
        if p.returncode != 0 or "class " not in p.stdout:
            sys.exit(f"decompiling {t} failed: {p.stderr[-500:]}")
        out = dst / asm_dir / "PortGameTypes" / f"{t}.cs"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(p.stdout[:p.stdout.rindex("}") + 1] + "\n", encoding="utf-8")  # drop ilspycmd's update notice


def dropped_variant(bundle: str, variants) -> bool:
    """Atlas variant bundles are named <group>[-]<variant>_assets_...; e.g. character-mickey-atlases-uhd_..."""
    return any(bundle.split("_")[0].endswith(v) for v in variants)


def voice_languages(banks: Path) -> list:
    return sorted(d.name for d in banks.iterdir() if d.is_dir())


def keep_bank(rel: Path, voices: list) -> bool:
    """Shared banks plus the chosen voice-language folders; the .txt bank listings are build reports nothing reads."""
    return rel.suffix != ".txt" and (len(rel.parts) == 1 or rel.parts[0] in voices)


def is_wwise(name: str) -> bool:
    return name.lower().startswith("ak.wwise.")


def is_engine(name: str) -> bool:
    # UnityEngine.UI.dll is the uGUI package, not an engine module (the host builds it from source, see EDITOR_PACKAGES).
    return (name in ENGINE_NAMES or name.startswith(("System.", "Mono."))
            or (name.startswith("UnityEngine.") and name.endswith("Module.dll")))


def game_assemblies(managed: Path) -> list:
    return sorted(p for p in managed.glob("*.dll") if not is_engine(p.name))


def link_xml(names) -> str:
    tmpl = (ROOT / "unity_overlay" / "link.xml").read_text(encoding="utf-8")
    rows = "\n".join(f'  <assembly fullname="{n}" preserve="all"/>' for n in names)
    return tmpl.replace("  <!--GAME_ASSEMBLIES-->", rows)


def patch_catalog(text: str, device_root: str) -> str:
    """Point bundle locations at device storage; the shipped catalog uses Windows '\\' separators."""
    d = json.loads(text)
    d["m_InternalIds"] = [device_root + i[len(RUNTIME_PATH):].replace("\\", "/") if i.startswith(RUNTIME_PATH) else i
                          for i in d["m_InternalIds"]]
    # Retargeted bundles no longer match their stored CRCs. Crc 0 = skip the check; pad with spaces so the
    # byte offsets other entries use into m_ExtraDataString stay valid.
    crc = re.compile(re.escape('"m_Crc":'.encode("utf-16-le")) + rb"((?:[0-9]\x00)+)")  # UTF-16LE digits
    extra = base64.b64decode(d["m_ExtraDataString"])
    extra = crc.sub(lambda m: '"m_Crc":0'.encode("utf-16-le") + b" \x00" * (len(m.group(1)) // 2 - 1), extra)
    d["m_ExtraDataString"] = base64.b64encode(extra).decode()
    return json.dumps(d, separators=(",", ":"))


# Dev-only PortShim files (dev panel bridge, render facts, auto-play); kept in unless the profile/CLI turns them off.
DIAGNOSTICS = ("DevCommands.cs", "RenderDiagnostics.cs", "AutoPlay.cs")


def prepare_host(game: Path, proj: Path, wwise: Path, voices: list, diagnostics: bool = True):
    data = next(game.glob("*_Data"))
    plugins = proj / "Assets" / "Plugins" / "Game"
    shutil.rmtree(plugins, ignore_errors=True)
    plugins.mkdir(parents=True)
    dlls = game_assemblies(data / "Managed")
    for d in dlls:
        if not is_wwise(d.name) and d.name not in FROM_SOURCE:
            shutil.copy2(d, plugins / d.name)
    for name in REDIRECT_DLLS:
        run_surgery_raw("redirect", data / "Managed" / name, plugins / name)
    shutil.rmtree(proj / "Assets" / "PortShim", ignore_errors=True)
    shutil.copytree(ROOT / "unity_overlay" / "PortShim", proj / "Assets" / "PortShim",
                    ignore=None if diagnostics else shutil.ignore_patterns(*DIAGNOSTICS, *(f + ".meta" for f in DIAGNOSTICS)))
    (proj / "Assets" / "PortShim" / "VoiceLanguage.cs").write_text(  # read by VoiceShim; the APK ships only this one
        "namespace PortShim { static class VoiceLanguage { public static readonly string[] Shipped = { "
        + ", ".join(json.dumps(v) for v in voices) + " }; } }\n",
        encoding="utf-8")
    ww = proj / "Assets" / "Wwise"
    shutil.rmtree(ww, ignore_errors=True)
    for sub in WWISE_RUNTIME:
        shutil.copytree(wwise / "Assets" / "Wwise" / sub, ww / sub, ignore=shutil.ignore_patterns("Plugins", "Plugins.meta"))
    (proj / "Assets" / "link.xml").write_text(link_xml(d.stem for d in dlls), encoding="utf-8")
    inv = ROOT / "out" / "shaders" / "builtin_extra.json"  # written by inventory_shaders.py
    if inv.exists():
        # The Android player also looks up built-ins a Windows build never ships (video decode via external textures).
        names = json.loads(inv.read_text(encoding="utf-8")) + ["Hidden/VideoDecodeAndroid"]
        (proj / "Assets" / "always_included_shaders.txt").write_text("\n".join(names), encoding="utf-8")
    save_icon(game, proj / "Assets" / "PortIcon.png")
    (proj / "Assets" / "Editor").mkdir(parents=True, exist_ok=True)
    shutil.copy(ROOT / "unity_overlay" / "Editor" / "PortBuildPipeline.cs", proj / "Assets" / "Editor")
    android = proj / "Assets" / "Plugins" / "Android"  # our activity (volume keys) and the manifest that launches it
    android.mkdir(parents=True, exist_ok=True)
    for f in (ROOT / "unity_overlay" / "Android").iterdir():
        shutil.copy(f, android / f.name)
    # Engine modules only: packages (URP, Input System, ...) come in as the game's own DLLs above.
    modules = json.loads((ROOT / "config" / "package_manifest.template.json").read_text())["dependencies"]
    # Without ProjectVersion.txt Unity treats the folder as a new project and overwrites the manifest with its
    # default template (which drags in its own Newtonsoft.Json and clashes with the game's).
    (proj / "ProjectSettings").mkdir(parents=True, exist_ok=True)
    (proj / "ProjectSettings" / "ProjectVersion.txt").write_text("m_EditorVersion: 2021.3.44f1\n", encoding="utf-8")
    # Match the game's activeInputHandler (1 = Input System only) before Unity starts: it derives ENABLE_INPUT_SYSTEM
    # from this at load, and without it the Input System package compiles to an empty shell.
    ps = proj / "ProjectSettings" / "ProjectSettings.asset"
    if ps.exists():
        ps.write_text(re.sub(r"activeInputHandler: \d", "activeInputHandler: 1", ps.read_text(encoding="utf-8")),
                      encoding="utf-8")
    else:  # Unity fills every other field with defaults
        ps.write_text("%YAML 1.1\n%TAG !u! tag:unity3d.com,2011:\n--- !u!129 &1\nPlayerSettings:\n"
                      "  activeInputHandler: 1\n", encoding="utf-8")
    (proj / "Packages" / "packages-lock.json").unlink(missing_ok=True)
    (proj / "Packages").mkdir(exist_ok=True)
    (proj / "Packages" / "manifest.json").write_text(
        json.dumps({"dependencies": {m: "1.0.0" for m in modules} | {n: v for n, (v, _) in EDITOR_PACKAGES.items()}},
                   indent=2), encoding="utf-8")
    for name, spec in SOURCE_PACKAGES.items():  # embedded: Packages/<name> needs no manifest entry
        embed_package(proj, data / "Managed", name, *spec)
    return len(dlls)


def app_info(game: Path) -> tuple:
    """The game's own company and product name (Unity's <Game>_Data/app.info): the Android app uses the same."""
    company, product = next(game.glob("*_Data")).joinpath("app.info").read_text(encoding="utf-8").splitlines()[:2]
    return company.strip(), product.strip()


def game_icon(game: Path):
    # shortcut: GOG installs ship the game icon as goggame-*.ico; other stores need it read from the .exe resources
    return next(iter(sorted(game.glob("goggame-*.ico"))), None)


def save_icon(game: Path, dst: Path):
    ico = game_icon(game)
    dst.unlink(missing_ok=True)
    if not ico:
        print("icon: no goggame-*.ico in the game folder, keeping Unity's default icon")
        return
    from PIL import Image  # out/venv
    im = Image.open(ico)
    im.size = max(im.info["sizes"])  # largest frame of the .ico
    im.load()
    im.save(dst)
    print(f"icon: {ico.name} {im.size[0]}px")


def host_inputs_key(game: Path, archs: str) -> str:
    """Fingerprint of everything the host build reads: our overlay and tools, and the game's assemblies."""
    h = hashlib.sha1(archs.encode())
    tool = ROOT / "out" / "tools" / "port-surgery" / "PortSurgery.dll"
    ours = [*sorted((ROOT / "unity_overlay").rglob("*")), Path(__file__), tool]
    for f in (f for f in ours if f.is_file()):
        h.update(str(f.relative_to(ROOT)).encode()); h.update(f.read_bytes())
    h.update(next(game.glob("*_Data")).joinpath("app.info").read_bytes())
    if ico := game_icon(game):
        h.update(ico.read_bytes())
    for f in sorted(next(game.glob("*_Data")).joinpath("Managed").iterdir()):  # read-only install: size+mtime suffice
        st = f.stat(); h.update(f"{f.name}{st.st_size}{st.st_mtime_ns}".encode())
    return h.hexdigest()


def build_host(game: Path, unity: Path, archs: str, out: Path, wwise: Path, voices: list, force: bool = False,
               diagnostics: bool = True) -> Path:
    key, stamp = host_inputs_key(game, archs + ",".join(voices) + ("+diag" if diagnostics else "") + os.environ.get("PORT_VERSION", "")), out / "host_inputs.sha1"
    if not force and (out / "host.apk").exists() and stamp.exists() and stamp.read_text() == key:
        print("host: inputs unchanged, reusing host.apk (--full to force)")
        return out / "host.apk"
    stamp.unlink(missing_ok=True)
    n = prepare_host(game, out / "project", wwise, voices, diagnostics)
    print(f"host project: {n} game assemblies")
    log = out / "unity_host.log"
    company, product = app_info(game)
    env = os.environ | {"PORT_APK_OUT": str(out / "host.apk"), "PORT_ARCHS": archs,
                        "PORT_COMPANY": company, "PORT_PRODUCT": product}
    rc = subprocess.run([str(unity), "-batchmode", "-quit", "-nographics", "-projectPath", str(out / "project"),
                         "-buildTarget", "Android", "-executeMethod", "PortBuildPipeline.BuildHost",
                         "-logFile", str(log)], env=env).returncode
    if rc != 0:
        sys.exit(f"host build failed (exit {rc}); see {log}")
    stamp.write_text(key)
    return out / "host.apk"


def run_surgery_raw(*args):
    dotnet = ROOT / "out" / "tools" / "dotnet" / "dotnet.exe"
    tool = ROOT / "out" / "tools" / "port-surgery" / "PortSurgery.dll"
    p = subprocess.run([str(dotnet), str(tool), *map(str, args)], capture_output=True, text=True)
    if p.returncode != 0:
        sys.exit(f"port-surgery {args[0]} failed: {p.stdout}{p.stderr}")
    print(p.stdout.strip())


def surgery(*args, allow_fail=False):
    dotnet = ROOT / "out" / "tools" / "dotnet" / "dotnet.exe"
    tool = ROOT / "out" / "tools" / "port-surgery" / "PortSurgery.dll"
    shaders = ROOT / "out" / "shaders" / "android" / "android_shaders"
    tpk = ROOT / "out" / "tools" / "USCSandbox" / "Files" / "classdata.tpk"
    env = os.environ | {"PORT_BUILTIN_EXTRA_IDS": "16003=Hidden/VideoDecodeAndroid"}  # id in the 2021.3 player's unity_builtin_extra
    p = subprocess.run([str(dotnet), str(tool), *map(str, args), str(shaders), str(tpk)], capture_output=True, text=True, env=env)
    fails = [l.split(" ", 1)[1].split(":", 1)[0] for l in p.stdout.splitlines() if l.startswith("FAIL")]
    if (p.returncode != 0 or fails) and not allow_fail:
        sys.exit("port-surgery failed:\n" + "\n".join(fails[:20]) + p.stderr[-2000:])
    return p.stdout, fails


def shader_bundles(src_aa: Path) -> list[str]:
    """Bundle paths (relative to aa/) that contain Shader objects. Scanned once, cached by size+mtime."""
    import UnityPy  # out/venv
    cache_file = ROOT / "out" / "build" / "shader_bundles.json"
    cache = json.loads(cache_file.read_text()) if cache_file.exists() else {}
    result, fresh = [], {}
    for f in sorted(src_aa.rglob("*.bundle")):
        rel, st = f.relative_to(src_aa).as_posix(), f.stat()
        key = f"{st.st_size}:{st.st_mtime_ns}"
        if rel in cache and cache[rel][0] == key:
            has = cache[rel][1]
        else:
            try:
                has = any(o.type.name == "Shader" for o in UnityPy.load(str(f)).objects)
            except Exception:
                has = True  # unreadable here: treat as shader-bearing, so it is never left stale
        fresh[rel] = [key, has]
        if has:
            result.append(rel)
    cache_file.parent.mkdir(parents=True, exist_ok=True)
    cache_file.write_text(json.dumps(fresh))
    return result


def retarget_platform_only(src: Path, dst: Path):
    """Fallback for bundles AssetsTools can't parse: stamp Android with UnityPy. Only safe without shaders."""
    import UnityPy  # out/venv
    env = UnityPy.load(str(src))
    if any(o.type.name == "Shader" for o in env.objects):
        sys.exit(f"{src.name}: has shaders and port-surgery can't parse it; needs a manual look")
    for sf in env.file.files.values():
        if hasattr(sf, "target_platform"):
            sf._m_target_platform = 13  # Android (UnityPy writes this field, not target_platform)
    dst.write_bytes(env.file.save(packer="lz4"))


def sdk_tool(editor: Path, pattern: str) -> Path:
    hits = sorted((editor / "Data" / "PlaybackEngines" / "AndroidPlayer").rglob(pattern))
    if not hits:
        sys.exit(f"{pattern} not found under the Editor's AndroidPlayer (install Android Build Support)")
    return hits[-1]


def astc(target: Path, prof: dict):
    """BCn -> ASTC in place (bundles tree or player Data dir); phone GPUs cannot sample BCn."""
    if prof.get("texture_compression") != "ASTC":
        return
    block = lambda k: prof[k].split("_")[-1].split("x")[0]  # "ASTC_6x6" -> "6"
    subprocess.run([str(ROOT / "out" / "venv" / "Scripts" / "python.exe"), str(ROOT / "scripts" / "astc_bundles.py"),
                    str(target), "--block", block("astc_block_default"),
                    "--large-block", block("astc_block_large_atlases")], check=True)


SAVE_FILES = ("Slot", "Progression", "MapFog")  # the game's per-slot files: <name>_<k>; MapFog optional


def builtin_save(src: Path, letter: str | None = None) -> dict:
    """One complete save slot from a .zip exported by the port (Save Files page) or a save folder (e.g. the PC's
    LocalLow/Disney/Disney Illusion Island): {"Slot": bytes, "Progression": bytes[, "MapFog": bytes]}.
    letter picks the slot (A-C); default: the first slot with a save."""
    if src.suffix.lower() == ".zip":
        with zipfile.ZipFile(src) as z:
            files = {Path(n).name: z.read(n) for n in z.namelist() if not n.endswith("/")}
    else:
        files = {p.name: p.read_bytes() for p in src.iterdir() if p.is_file() and p.stat().st_size < 64 << 20}
    slots = [ord(letter.upper()) - ord("A")] if letter else range(10)
    for k in slots:
        slot, prog = files.get(f"Slot_{k}"), files.get(f"Progression_{k}")
        if slot and prog and b'"hasData":true' in slot and prog.strip().startswith(b"{") and prog.strip().endswith(b"}"):
            return {n: files[f"{n}_{k}"] for n in SAVE_FILES if f"{n}_{k}" in files}
    sys.exit(f"no complete save{' in slot ' + letter.upper() if letter else ''} in {src} (needs Slot_N + Progression_N)")


def assemble(game: Path, unity: Path, host_apk: Path, out: Path, rebuild_bundles: bool, wwise: Path,
             prof: dict, save: dict | None = None) -> Path:
    data = next(game.glob("*_Data"))
    videos = encode_videos(data / "StreamingAssets", prof)
    stage = out / "Data"
    shutil.rmtree(stage, ignore_errors=True)
    stage.mkdir(parents=True)
    for f in sorted({p for g in GAME_DATA_GLOBS for p in data.glob(g) if p.is_file()}):
        if f.suffix == ".resS":
            shutil.copy2(f, stage / f.name)  # raw texture/mesh payload, no serialized header
        else:
            surgery("file", f, stage / f.name)  # shortcut: no UnityPy fallback for player files, none needed so far
    print(f"player data retargeted: {len(list(stage.iterdir()))} files")
    astc(stage, prof)  # shortcut: the stage is rebuilt every run, so this re-encodes (~35 s); cache it if that hurts

    src_aa = data / "StreamingAssets" / "aa"
    dev_aa = out / "device" / "aa"
    drop = prof.get("drop_bundle_variants", [])
    src_bundles = [p for p in src_aa.rglob("*.bundle") if not dropped_variant(p.name, drop)]
    n_src = len(src_bundles)
    if rebuild_bundles:
        shutil.rmtree(dev_aa, ignore_errors=True)
    for b in (b for b in dev_aa.rglob("*.bundle") if dropped_variant(b.name, drop)):
        b.unlink()  # push_device.py then removes it from the device too
    else:  # only bundles that embed shaders depend on the compiled shaders; the rest stay as built
        shaders_mtime = (ROOT / "out" / "shaders" / "android" / "android_shaders").stat().st_mtime
        stale = [b for b in shader_bundles(src_aa) if (d := dev_aa / b).exists() and d.stat().st_mtime < shaders_mtime]
        for b in stale:
            (dev_aa / b).unlink()
        print(f"bundles: {len(stale)} shader bundles stale")
    if sum(1 for _ in dev_aa.rglob("*.bundle")) != n_src:
        for sub in (d for d in src_aa.iterdir() if d.is_dir() and any(d.rglob("*.bundle"))):
            missing = [f for f in src_bundles if f.is_relative_to(sub) and not (dev_aa / sub.name / f.relative_to(sub)).exists()]
            if missing:
                with tempfile.TemporaryDirectory(dir=out) as tmp:  # tree mode runs in parallel; feed it just the missing ones
                    for f in missing:
                        link = Path(tmp) / f.relative_to(sub)
                        link.parent.mkdir(parents=True, exist_ok=True)
                        try:
                            os.link(f, link)
                        except OSError:
                            shutil.copy2(f, link)
                    print(f"bundles: rebuilding {len(missing)}: " + surgery("tree", tmp, dev_aa / sub.name, allow_fail=True)[0].splitlines()[-1])
            for src in (f for f in src_bundles if f.is_relative_to(sub)):
                dst = dev_aa / sub.name / src.relative_to(sub)
                if not dst.exists():
                    retarget_platform_only(src, dst)
                    print(f"fallback (UnityPy, platform only): {src.name}")
    astc(dev_aa, prof)  # cached per bundle (astc_state.json)
    apk_aa = {"catalog.json": patch_catalog((src_aa / "catalog.json").read_text(encoding="utf-8"), DATA_ROOT),
              "settings.json": (src_aa / "settings.json").read_text(encoding="utf-8")}

    unsigned = out / "port-unsigned.apk"
    replaced = {f"assets/bin/Data/{p.name}" for p in stage.iterdir()}
    with zipfile.ZipFile(host_apk) as zin, zipfile.ZipFile(unsigned, "w") as zout:
        for e in zin.infolist():
            if e.filename.startswith("META-INF/") or e.filename in replaced or e.filename.startswith("assets/aa/"):
                continue
            zout.writestr(e, zin.read(e.filename))
        for p in sorted(stage.iterdir()):  # stored: the player memory-maps and seeks into these
            zout.write(p, f"assets/bin/Data/{p.name}", compress_type=zipfile.ZIP_STORED)
        for name, text in apk_aa.items():
            zout.writestr(f"assets/aa/{name}", text, compress_type=zipfile.ZIP_STORED)
        for abi in sorted({n.split("/")[1] for n in zin.namelist() if n.startswith("lib/")}):
            for rel in WWISE_LIBS:
                so = wwise / "Assets" / "Wwise" / WWISE_ANDROID.format(abi=abi) / rel
                if not so.exists():
                    sys.exit(f"no Wwise Android lib for {abi}: {so}")
                zout.write(so, f"lib/{abi}/{so.name}", compress_type=zipfile.ZIP_STORED)
        for f in sorted(p for p in videos.rglob("*") if p.is_file() and ".part" not in p.name):
            zout.write(f, f"assets/{f.relative_to(videos).as_posix()}", compress_type=zipfile.ZIP_STORED)
        for name, blob in (save or {}).items():  # PortActivity puts it into the first empty slot on first launch
            zout.writestr(f"assets/PortSave/{name}", blob)
        banks = data / BANKS_SRC
        for f in sorted(p for p in banks.rglob("*") if keep_bank(p.relative_to(banks), prof["voice_languages"])):  # stored: Wwise streams/seeks .wem from the APK
            zout.write(f, f"{BANKS_APK}/{f.relative_to(banks).as_posix()}", compress_type=zipfile.ZIP_STORED)

    final = out / "port.apk"
    sign_apk(unity.parent, unsigned, final)
    return final


def sign_apk(editor: Path, unsigned: Path, final: Path):
    """zipalign + sign with our key (made once; every build and package uses it, so updates keep the saves).
    Removes `unsigned`."""
    aligned = unsigned.with_name(unsigned.stem + "-aligned.apk")
    subprocess.run([str(sdk_tool(editor, "zipalign.exe")), "-p", "-f", "4", str(unsigned), str(aligned)], check=True)
    ks = ROOT / "out" / "tools" / "debug.keystore"
    jdk = editor / "Data" / "PlaybackEngines" / "AndroidPlayer" / "OpenJDK" / "bin"
    if not ks.exists():  # local debug key, same convention as Android Studio's debug.keystore
        subprocess.run([str(jdk / "keytool.exe"), "-genkeypair", "-keystore", str(ks), "-storepass", "android",
                        "-keypass", "android", "-alias", "androiddebugkey", "-keyalg", "RSA", "-validity", "10000",
                        "-dname", "CN=Android Debug,O=Android,C=US"], check=True, capture_output=True)
    apksigner = sdk_tool(editor, "apksigner.jar")
    subprocess.run([str(jdk / "java.exe"), "-jar", str(apksigner), "sign", "--ks", str(ks), "--ks-pass", "pass:android",
                    "--out", str(final), str(aligned)], check=True)
    for p in (unsigned, aligned):
        p.unlink()


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("game_dir", type=Path)
    ap.add_argument("--unity", type=Path, required=True)
    ap.add_argument("--wwise", type=Path, required=True, help="Unity project with the Wwise 2021.1.6.7774 integration")
    ap.add_argument("--archs", default="ARM64", help="ARM64 only: Wwise ships no x86_64 Android lib")
    ap.add_argument("--step", choices=("host", "assemble", "all"), default="all")
    ap.add_argument("--rebuild-bundles", action="store_true", help="re-retarget all Addressables bundles")
    ap.add_argument("--full", action="store_true",
                    help="periodic check: rebuild the host and every bundle from scratch, ignoring all caches")
    ap.add_argument("--profile", help="config/build_profiles.json profile (default: its default_profile)")
    ap.add_argument("--resolution", help="fhd, hd, rg505 or WxH; overrides the profile")
    ap.add_argument("--diagnostics", action=argparse.BooleanOptionalAction, default=None,
                    help="build in the dev diagnostics (dev panel bridge, render facts, auto-play); default: profile")
    ap.add_argument("--builtin-save", type=Path, help="a save .zip exported by the port, or a save folder (PC: LocalLow/Disney/Disney Illusion Island)")
    ap.add_argument("--builtin-slot", help="slot letter A-C in --builtin-save (default: first slot with a save)")
    ap.add_argument("--voice-language", help="voice languages to ship, comma-separated, first = default, e.g. 'English(en),French(fr)' (default: profile)")
    a = ap.parse_args()
    game = a.game_dir.resolve()
    prof = load_profile(a.profile, a.resolution, a.voice_language)
    langs = voice_languages(next(game.glob("*_Data")) / BANKS_SRC)
    missing = [v for v in prof["voice_languages"] if v not in langs]
    if missing or not prof["voice_languages"]:
        sys.exit(f"voice language(s) {missing or prof['voice_language']!r} not in the game; choose from: {', '.join(langs)}")
    save = builtin_save(a.builtin_save, a.builtin_slot) if a.builtin_save else None  # checked before the long steps
    host_out, build_out = ROOT / "out" / "host", ROOT / "out" / "build"
    host_apk = host_out / "host.apk"
    if a.step in ("host", "all"):
        host_apk = build_host(game, a.unity, a.archs, host_out, a.wwise, prof["voice_languages"], force=a.full,
                              diagnostics=prof.get("diagnostics", True) if a.diagnostics is None else a.diagnostics)
    if a.step in ("assemble", "all"):
        apk = assemble(game, a.unity, host_apk, build_out, a.rebuild_bundles or a.full, a.wwise, prof, save)
        print(f"APK: {apk}")
        if sys.stdout.isatty():  # developer at a terminal; the GUI's users install from the Install page instead
            print("Install + push only what changed:  python scripts/push_device.py --adb <adb.exe>  (--all for a full push)")


if __name__ == "__main__":
    main()
