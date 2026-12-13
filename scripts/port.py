"""One command: PC game folder -> Android build (today's RG505-verified build, all features).

Usage: python scripts/port.py "<game folder>" --unity "<Editor>/Unity.exe" [--wwise <Unity project with Wwise>]
       [--voice-language "English(en)"] [--resolution WxH] [--profile <name>] [--[no-]diagnostics] [--fresh]

1. setup_tools.py: fetch/check every tool (stops with a list of what is missing).
2. Shaders, once per game (skipped when out/shaders/android/android_shaders exists; --fresh redoes them):
   inventory_shaders -> decompile_shaders -> fix_decompiled -> compile_shaders.
3. build_android.py with the remaining options (it caches its own steps).
4. --package apk|obb|sai: package.py -> out/dist/<game> <version> (<type>)/ with install instructions.
"""
import os, argparse, hashlib, json, subprocess, sys, time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "out"
PY = OUT / "venv" / "Scripts" / "python.exe"


TIMES = []  # (step, minutes): printed at the end; the GUI's progress bar shares come from these


def step(title: str, *cmd):
    print(f"== {title}", flush=True)
    t0 = time.time()
    code = subprocess.run([str(c) for c in cmd], cwd=ROOT).returncode
    TIMES.append((title, (time.time() - t0) / 60))
    print(f"   {title}: {TIMES[-1][1]:.1f} min", flush=True)
    if code:
        sys.exit(f"stopped at: {title}")


def identify(game: Path) -> dict:
    """The known game build in this folder (config/known_games.json), or stop: other builds are untested."""
    data = next(game.glob("*_Data"), None)
    if data is None or not (data / "globalgamemanagers").exists():
        sys.exit(f"Not a Unity game folder: {game} (pick the folder that contains the game's .exe)")
    sha = hashlib.sha1((data / "globalgamemanagers").read_bytes()).hexdigest()
    known = json.loads((ROOT / "config" / "known_games.json").read_text(encoding="utf-8"))["games"]
    for g in known:
        if g["globalgamemanagers_sha1"] == sha:
            return g
    sys.exit("This game build is not supported yet. Supported: " +
             ", ".join(f"{g['name']} {g['version']} ({g['store']})" for g in known))


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("game_dir", type=Path)
    ap.add_argument("--unity", type=Path, required=True)
    ap.add_argument("--wwise", type=Path, default=OUT / "IllusionIsland_Audio", help="default: the project setup_tools.py made")
    ap.add_argument("--package", choices=("apk", "obb", "sai"), help="also package it for installing (out/dist)")
    ap.add_argument("--fresh", action="store_true", help="redo the shader steps and a full build")
    a, build_args = ap.parse_known_args()  # the rest goes to build_android.py as is

    g = identify(a.game_dir)
    print(f"Game: {g['name']} {g['version']} ({g['store']})")
    os.environ["PORT_VERSION"] = g["version"]  # app versionName/versionCode (PortBuildPipeline); steps inherit it
    step("tools", sys.executable, ROOT / "scripts" / "setup_tools.py", "--unity", a.unity, "--wwise", a.wwise)
    shaders = OUT / "shaders"
    if a.fresh or not (shaders / "android" / "android_shaders").exists():
        step("shaders: inventory", PY, ROOT / "scripts" / "inventory_shaders.py", a.game_dir)
        step("shaders: decompile", PY, ROOT / "scripts" / "decompile_shaders.py")
        step("shaders: fix", PY, ROOT / "scripts" / "fix_decompiled.py", "--cgincludes", a.unity.parent / "Data" / "CGIncludes")
        step("shaders: compile for GLES3", PY, ROOT / "scripts" / "compile_shaders.py", "--unity", a.unity)
    step("build", PY, ROOT / "scripts" / "build_android.py", a.game_dir, "--unity", a.unity, "--wwise", a.wwise,
         *(["--full"] if a.fresh else []), *build_args)
    if a.package:
        step("package", PY, ROOT / "scripts" / "package.py", "--unity", a.unity, "--type", a.package,
             "--name", f"{g['name']} {g['version']}")
    print("Step times: " + ", ".join(f"{n} {m:.0f} min" for n, m in TIMES) + f" (total {sum(m for _, m in TIMES):.0f} min)")


if __name__ == "__main__":
    main()
