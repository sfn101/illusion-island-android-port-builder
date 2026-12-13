"""Port Builder.exe: opens the tool's window. Built by tools/build_launcher.py (PyInstaller, one file).

Portable: the exe carries the tool's files (scripts, gui, unity_overlay, config...) and unpacks them into
"Port Builder files" next to itself; everything the tool downloads or builds also goes there. No Python needed on the
PC: it uses a Python already on the PC when it is 3.10+ with venv/pip; else, on first run, it fetches a pinned Python
from NuGet (Microsoft's package server) into out/tools/python, like the other helper tools. The window is a normal Windows window showing gui/web (WebView2, built into Windows 10/11).
"""
import hashlib, io, shutil, socket, subprocess, sys, threading, time, urllib.request, zipfile
from pathlib import Path

FROZEN = getattr(sys, "frozen", False)
HERE = Path(sys.executable if FROZEN else __file__).resolve().parent
ROOT = HERE / "Port Builder files" if FROZEN else HERE.parent  # unfrozen: run from the repo (python gui/launcher.py)
if FROZEN:  # a windowed exe has no console: keep its errors (and pywebview's, so before importing it) in a log file
    (ROOT / "out").mkdir(parents=True, exist_ok=True)
    sys.stdout = sys.stderr = open(ROOT / "out" / "launcher.log", "w", encoding="utf-8", buffering=1)

import webview
PY_VERSION = "3.14.3"
PY_URL = f"https://api.nuget.org/v3-flatcontainer/python/{PY_VERSION}/python.{PY_VERSION}.nupkg"
PY_SHA256 = "ef63a18b486268cbfd1fa59e7b6094c42521b25f0184af8b267e1718dd0cb3a5"
PY_DIR = ROOT / "out" / "tools" / "python"
PORT = 8765
TITLE = "Android Port Builder for Disney Illusion Island"
NOWINDOW = 0x08000000

WAIT_PAGE = """<html><body style="margin:0;height:100vh;display:flex;align-items:center;justify-content:center;
font:20px 'Segoe UI',sans-serif;color:#fff6df;background:radial-gradient(ellipse at 50% 30%,#1f8a8a,#0d4f57 75%)">
<div id="m">Starting...</div></body></html>"""


def say(win, text: str):
    win.evaluate_js(f"document.getElementById('m').textContent = {text!r}")


# A Python the tool can use: 3.10+ with venv and pip (setup_tools.py makes its package venv with it).
PY_PROBE = "import sys, venv, ensurepip; assert sys.version_info >= (3, 10); print(sys.executable)"


def system_python() -> Path | None:
    """A usable Python already on this PC (the py launcher or python on PATH), else None.
    The Microsoft Store's python.exe stub prints nothing for -c, so it fails the probe and is skipped."""
    for cmd in (["py", "-3"], ["python"]):
        if not shutil.which(cmd[0]):
            continue
        try:
            r = subprocess.run(cmd + ["-c", PY_PROBE], capture_output=True, text=True, timeout=20, creationflags=NOWINDOW)
        except (OSError, subprocess.TimeoutExpired):
            continue
        exe = Path(r.stdout.strip()) if r.returncode == 0 else None
        if exe and exe.is_file():
            return exe
    return None


def ensure_python(win) -> Path:
    exe = PY_DIR / "python.exe"
    if exe.exists():
        return exe
    found = system_python()
    if found:
        return found
    say(win, f"First start: getting Python {PY_VERSION} for the tool (15 MB)...")
    data = urllib.request.urlopen(PY_URL, timeout=120).read()
    if hashlib.sha256(data).hexdigest() != PY_SHA256:
        raise RuntimeError("the Python download did not match its pinned hash; try again later")
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        for n in z.namelist():
            if n.startswith("tools/") and not n.endswith("/"):
                dest = PY_DIR / n[len("tools/"):]
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(z.read(n))
    return exe


def unpack_tool():
    """Put this exe's tool files into ROOT; again only when the exe changed. Never touches ROOT/out (downloads, builds)."""
    z = Path(sys._MEIPASS) / "app.zip"
    stamp = hashlib.sha1(z.read_bytes()).hexdigest()
    mark = ROOT / "out" / "tool_version.txt"
    if mark.exists() and mark.read_text() == stamp:
        return
    for d in ("scripts", "gui", "unity_overlay", "config", "tools"):  # replace, so files dropped from a release go too
        shutil.rmtree(ROOT / d, ignore_errors=True)
    with zipfile.ZipFile(z) as f:
        f.extractall(ROOT)
    mark.parent.mkdir(parents=True, exist_ok=True)
    mark.write_text(stamp)


def port_open() -> bool:
    with socket.socket() as s:
        return s.connect_ex(("127.0.0.1", PORT)) == 0


def start(win, state: dict):
    # Wait for WebView2 to finish starting (it shows WAIT_PAGE): pointing it at a URL while it is still starting
    # (slow on a first run, while antivirus scans the new exe) kills it silently and leaves a blank window.
    if not win.events.loaded.wait(60):
        print("WebView2 did not start within 60 s", flush=True)
    try:
        if FROZEN:
            unpack_tool()
        if not port_open():  # else: already running (another window); reuse it
            py = ensure_python(win)
            state["server"] = subprocess.Popen([str(py), "-u", str(ROOT / "gui" / "server.py"), "--no-window",
                                                "--port", str(PORT)], cwd=ROOT, creationflags=NOWINDOW)
            for _ in range(100):
                if port_open():
                    break
                time.sleep(0.2)
            else:
                raise RuntimeError("the tool's server did not start")
        win.load_url(f"http://127.0.0.1:{PORT}/")
    except Exception as e:
        say(win, f"Could not start: {e}")


def main():
    state = {}
    # Default inside size 929x760 at 100% scaling (the PM's pick, 2026-12-12); the page scales the tool to fit.
    # Resizable; smaller screens get a smaller window with the same shape.
    CLIENT = (929, 760)
    win = webview.create_window(TITLE, html=WAIT_PAGE, width=CLIENT[0] + 16, height=CLIENT[1] + 39,
                                min_size=(700, 560), resizable=True, background_color="#0d4f57")

    def set_size():  # exact inside size (outer borders differ per Windows version), in this screen's pixels
        from System import Action
        from System.Drawing import Size
        from System.Windows.Forms import Screen
        f = win.native
        def apply():
            k = f.DeviceDpi / 96
            work = Screen.FromControl(f).WorkingArea
            fit = min(1, (work.Height - 60) / (CLIENT[1] * k), (work.Width - 40) / (CLIENT[0] * k))
            f.ClientSize = Size(int(CLIENT[0] * k * fit), int(CLIENT[1] * k * fit))
            f.Left = work.Left + (work.Width - f.Width) // 2
            f.Top = work.Top + (work.Height - f.Height) // 2
        f.Invoke(Action(apply))

    win.events.shown += set_size

    def closing():
        try:
            busy = b'"running": true' in urllib.request.urlopen(f"http://127.0.0.1:{PORT}/api/job?from=999999999", timeout=2).read()
        except OSError:
            busy = False
        return not busy or win.create_confirmation_dialog("A job is running", "Closing the window stops it. Close anyway?")

    win.events.closing += closing
    webview.start(start, (win, state))
    srv = state.get("server")
    if srv:  # the window is closed: stop the server and everything it started (a build: Unity, ffmpeg...)
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(srv.pid)], capture_output=True, creationflags=NOWINDOW)


if __name__ == "__main__":
    main()
