"""Build Port Builder.exe (gui/launcher.py as one file) for a release of the tool.

Usage: python tools/build_launcher.py      -> out/release/Port Builder.exe
The exe carries the tool's files (TOOL_FILES, as app.zip) and unpacks them next to itself when run.
Uses its own venv (out/launcher_venv) with pinned pywebview + PyInstaller; the exe holds no game content.
"""
import subprocess, sys, zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
VENV = ROOT / "out" / "launcher_venv"
PINS = ["pywebview==6.2.1", "pyinstaller==6.22.3"]
TOOL_FILES = ["scripts", "gui", "unity_overlay", "config", "tools/port-surgery", "tools/uscsandbox-fixes.patch", "tools/devpanel.py",
              "requirements.txt"]


def pack(zpath: Path):
    with zipfile.ZipFile(zpath, "w", zipfile.ZIP_DEFLATED) as z:
        for name in TOOL_FILES:
            p = ROOT / name
            for f in ([p] if p.is_file() else sorted(p.rglob("*"))):
                if f.is_file() and not {"__pycache__", "bin", "obj"} & set(f.relative_to(ROOT).parts):
                    z.write(f, f.relative_to(ROOT).as_posix())


def main():
    py = VENV / "Scripts" / "python.exe"
    if not py.exists():
        subprocess.run([sys.executable, "-m", "venv", VENV], check=True)
    subprocess.run([py, "-m", "pip", "install", "-q", *PINS], check=True)
    out, work = ROOT / "out" / "release", ROOT / "out" / "launcher_build"
    work.mkdir(parents=True, exist_ok=True)
    pack(work / "app.zip")
    subprocess.run([py, "-m", "PyInstaller", "--noconfirm", "--onefile", "--windowed", "--name", "Port Builder",
                    "--add-data", f"{work / 'app.zip'};.",
                    "--distpath", out, "--workpath", ROOT / "out" / "launcher_build", "--specpath", ROOT / "out" / "launcher_build",
                    ROOT / "gui" / "launcher.py"], check=True)
    print("built:", out / "Port Builder.exe")


if __name__ == "__main__":
    main()
