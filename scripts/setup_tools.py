"""Fetch and check every tool the port build needs, into the tool's own folder (out/). Safe to re-run: each step is
skipped when its check passes. Versions are pinned to the ones today's RG505-verified build was made with.

Usage: python scripts/setup_tools.py [--unity <Editor>/Unity.exe] [--wwise <Unity project with Wwise>]

Downloaded by itself: .NET SDK, our port-surgery tool (built from tools/port-surgery), ILSpy CLI, USCSandbox shader
decompiler (+ tools/uscsandbox-fixes.patch, built from source), Python venv + packages, ffmpeg.
Checked only (need the user's own free accounts, see docs/setup_guide.md): Unity 2021.3.44f1 + Android, Wwise 2021.1.6.
Ends with a list of what is missing and exits 1 if anything is.
"""
import argparse, io, json, os, re, shutil, subprocess, sys, urllib.request, zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "out"
TOOLS = OUT / "tools"
DOTNET_VERSION = "8.0.428"
ILSPY_VERSION = "8.2.0.7535"
USCS_COMMIT = "044bc319866ca2f7a570942cb55d74458de7e2c0"
FFMPEG_VERSION = "9.1"
UNITY_VERSION = "2021.3.44f1"
WWISE_VERSION = "2021.1.6 Build 7774"
URLS = {
    "dotnet": "https://dot.net/v1/dotnet-install.ps1",
    "uscs": f"https://github.com/nesrak1/USCSandbox/archive/{USCS_COMMIT}.zip",
    "ffmpeg": f"https://github.com/GyanD/codexffmpeg/releases/download/{FFMPEG_VERSION}/ffmpeg-{FFMPEG_VERSION}-essentials_build.zip",
}
DOTNET = TOOLS / "dotnet" / "dotnet.exe"
FFMPEG = TOOLS / "ffmpeg" / "ffmpeg.exe"
VENV_PY = OUT / "venv" / "Scripts" / "python.exe"
WWISE_PROJECT = OUT / "IllusionIsland_Audio"  # empty Unity project the user integrates Wwise into (Audiokinetic Launcher)


def run(*cmd, **kw):
    subprocess.run([str(c) for c in cmd], check=True, **kw)


def fetch(url: str) -> bytes:
    print(f"  downloading {url}")
    with urllib.request.urlopen(url) as r:
        return r.read()


def apply_patch(patch: str, root: Path):
    """Strict unified-diff apply (no git needed): every hunk's context must match exactly, or it stops."""
    for block in re.split(r"^diff --git .*$", patch, flags=re.M)[1:]:
        name = re.search(r"^\+\+\+ (?:b/)?(.+)$", block, re.M).group(1).strip()
        path = root / name
        text = path.read_bytes().decode("utf-8-sig")  # bytes: keep the file's own line endings
        nl = "\r\n" if "\r\n" in text else "\n"
        lines = text.replace("\r\n", "\n").split("\n")
        shift = 0
        for m in re.finditer(r"^@@ -(\d+)(?:,\d+)? \+\d+(?:,\d+)? @@.*\n((?:[ +\-\\].*(?:\n|$))*)", block, re.M):
            body = [l for l in m.group(2).rstrip("\n").split("\n") if not l.startswith("\\")]
            old = [l[1:] for l in body if l[:1] in (" ", "-")]
            new = [l[1:] for l in body if l[:1] in (" ", "+")]
            at = int(m.group(1)) - 1 + shift if old else int(m.group(1)) + shift
            if lines[at:at + len(old)] != old:
                raise SystemExit(f"patch does not apply to {name} at line {at + 1}")
            lines[at:at + len(old)] = new
            shift += len(new) - len(old)
        path.write_bytes(nl.join(lines).encode("utf-8"))


# ---- downloaded steps: (name, check, install) ----
def has_dotnet():
    return DOTNET.exists() and DOTNET_VERSION in subprocess.run([DOTNET, "--list-sdks"], capture_output=True, text=True).stdout


def get_dotnet():
    script = TOOLS / "dotnet-install.ps1"
    script.write_bytes(fetch(URLS["dotnet"]))
    run("powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", script,
        "-Version", DOTNET_VERSION, "-InstallDir", TOOLS / "dotnet", "-NoPath")


def has_surgery():
    dll = TOOLS / "port-surgery" / "PortSurgery.dll"
    src = max(p.stat().st_mtime for p in (ROOT / "tools" / "port-surgery").rglob("*") if p.suffix in (".cs", ".csproj"))
    return dll.exists() and dll.stat().st_mtime >= src


def get_surgery():
    run(DOTNET, "build", ROOT / "tools" / "port-surgery" / "PortSurgery.csproj", "-c", "Release", "-v", "q", "-nologo", "-clp:ErrorsOnly", "-o", TOOLS / "port-surgery")


def has_ilspy():
    exe = TOOLS / "ilspy" / "ilspycmd.exe"
    return exe.exists() and ILSPY_VERSION in subprocess.run(
        [exe, "--version"], capture_output=True, text=True, env=os.environ | {"DOTNET_ROOT": str(DOTNET.parent)}).stdout


def get_ilspy():
    run(DOTNET, "tool", "install", "ilspycmd", "--version", ILSPY_VERSION, "--tool-path", TOOLS / "ilspy")


def has_uscs():
    return all(p.exists() for p in (TOOLS / "uscs" / "USCSandbox.dll", TOOLS / "uscs" / "classdata.tpk",
                                    TOOLS / "USCSandbox" / "Files" / "classdata.tpk"))


def get_uscs():
    src = TOOLS / "USCSandbox"
    shutil.rmtree(src, ignore_errors=True)
    with zipfile.ZipFile(io.BytesIO(fetch(URLS["uscs"]))) as z:
        z.extractall(TOOLS)
    (TOOLS / f"USCSandbox-{USCS_COMMIT}").rename(src)
    apply_patch((ROOT / "tools" / "uscsandbox-fixes.patch").read_text(encoding="utf-8"), src)
    run(DOTNET, "build", src / "USCSandbox" / "USCSandbox.csproj", "-c", "Release", "-v", "q", "-nologo", "-clp:ErrorsOnly", "-o", TOOLS / "uscs")
    shutil.copy2(src / "Files" / "classdata.tpk", TOOLS / "uscs")  # it loads "classdata.tpk" from its working dir


def has_venv():
    if not VENV_PY.exists():
        return False
    frozen = subprocess.run([VENV_PY, "-m", "pip", "freeze"], capture_output=True, text=True).stdout.lower()
    return all(r.strip().lower() in frozen for r in (ROOT / "requirements.txt").read_text().splitlines() if "==" in r)


def get_venv():
    run(sys.executable, "-m", "venv", OUT / "venv")
    run(VENV_PY, "-m", "pip", "install", "-r", ROOT / "requirements.txt")


def has_ffmpeg():
    return FFMPEG.exists() and f"version {FFMPEG_VERSION}-" in subprocess.run([FFMPEG, "-version"], capture_output=True, text=True).stdout


def get_ffmpeg():
    with zipfile.ZipFile(io.BytesIO(fetch(URLS["ffmpeg"]))) as z:
        for n in z.namelist():
            if n.endswith(("/bin/ffmpeg.exe", "/LICENSE")):
                (TOOLS / "ffmpeg").mkdir(parents=True, exist_ok=True)
                (TOOLS / "ffmpeg" / Path(n).name).write_bytes(z.read(n))


STEPS = [(".NET SDK " + DOTNET_VERSION, has_dotnet, get_dotnet),  # first: the next three need it
         ("port-surgery (our tool)", has_surgery, get_surgery),
         ("ILSpy CLI " + ILSPY_VERSION, has_ilspy, get_ilspy),
         ("USCSandbox shader decompiler", has_uscs, get_uscs),
         ("Python packages", has_venv, get_venv),
         ("ffmpeg " + FFMPEG_VERSION, has_ffmpeg, get_ffmpeg)]


# ---- user-installed (checked only) ----
def unity_problem(unity: Path | None) -> str | None:
    if not unity or not unity.exists():
        return f"Unity {UNITY_VERSION} not found (give --unity <Editor>/Unity.exe). See docs/setup_guide.md step 1."
    v = subprocess.run(["powershell", "-NoProfile", "-Command", f"(Get-Item '{unity}').VersionInfo.ProductVersion"],
                       capture_output=True, text=True).stdout
    if not v.startswith(UNITY_VERSION):
        return f"Unity is {v.strip() or 'unknown'}, need exactly {UNITY_VERSION}."
    if not (unity.parent / "Data" / "PlaybackEngines" / "AndroidPlayer").exists():
        return "Unity has no Android Build Support module. See docs/setup_guide.md step 1."
    return None


def make_wwise_project(unity: Path):
    """The empty Unity project for the Launcher's 'Integrate Wwise into Project' (needs Unity and its licence)."""
    print(f"  creating the empty Unity project for Wwise: {WWISE_PROJECT}")
    run(unity, "-batchmode", "-quit", "-nographics", "-createProject", WWISE_PROJECT, "-logFile", OUT / "wwise_project_create.log")


def wwise_problem(wwise: Path) -> str | None:
    version = wwise / "Assets" / "Wwise" / "Version.txt"
    if not (wwise / "ProjectSettings").exists():
        return f"No Unity project at {wwise}. See docs/setup_guide.md step 2."
    if not version.exists():
        return (f"Wwise is not integrated yet: in the Audiokinetic Launcher, Unity -> Recent Unity Projects -> {wwise} -> "
                "Integrate (version list: All -> 2021.1.6.7774, tick Android). See docs/setup_guide.md step 2.")
    if WWISE_VERSION not in version.read_text(errors="ignore"):
        return f"Wwise in that project is not {WWISE_VERSION}."
    if not (wwise / "Assets" / "Wwise" / "API" / "Runtime" / "Plugins" / "Android" / "arm64-v8a").exists():
        return "Wwise project has no Android plug-in: integrate again with Android ticked. See docs/setup_guide.md step 2."
    return None


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--unity", type=Path)
    ap.add_argument("--wwise", type=Path, default=WWISE_PROJECT)
    a = ap.parse_args()
    TOOLS.mkdir(parents=True, exist_ok=True)
    report = {}
    for name, check, install in STEPS:
        ok = check()
        if not ok:
            print(f"{name}: installing")
            try:
                install()
                ok = check()
            except (subprocess.CalledProcessError, OSError, SystemExit) as e:
                print(f"  failed: {e}")
        print(f"{name}: {'OK' if ok else 'FAILED'}")
        report[name] = "OK" if ok else "FAILED"
    unity_issue = unity_problem(a.unity)
    if not unity_issue and a.wwise == WWISE_PROJECT and not (WWISE_PROJECT / "ProjectSettings").exists():
        try:
            make_wwise_project(a.unity)
        except subprocess.CalledProcessError:
            unity_issue = ("Unity could not create a project: is its licence activated? See docs/setup_guide.md "
                           f"step 1.2 (log: {OUT / 'wwise_project_create.log'}).")
    for name, problem in (("Unity " + UNITY_VERSION, unity_issue), ("Wwise " + WWISE_VERSION, wwise_problem(a.wwise))):
        print(f"{name}: {problem or 'OK'}")
        report[name] = problem or "OK"
    (OUT / "setup_report.json").write_text(json.dumps(report, indent=1), encoding="utf-8")
    missing = [k for k, v in report.items() if v != "OK"]
    print("Ready to build." if not missing else "Missing: " + ", ".join(missing))
    sys.exit(1 if missing else 0)


if __name__ == "__main__":
    main()
