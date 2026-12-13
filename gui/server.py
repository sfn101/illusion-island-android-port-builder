"""The port tool's window: a local page (gui/web) in an Edge app window, driving our scripts.
Stdlib only. Usage: python gui/server.py [--port 8765] [--no-window]

API (JSON): GET /api/state, POST /api/settings {..}, POST /api/pick {kind: folder|file, title}, POST /api/devpanel,
POST /api/run {action: setup|build|install, ...}, GET /api/job?from=N -> {running, code, lines, next, age (s)}.
One job at a time; its output is kept in memory for the page to poll.
"""
import argparse, json, shutil, subprocess, sys, threading, time, webbrowser
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import port  # noqa: E402  (game check)
from build_android import BANKS_SRC, RESOLUTIONS, voice_languages  # noqa: E402
from package import APK_LIMIT  # noqa: E402
# Package size = base + cutscene videos (by resolution) + voice banks (measured per language from the game folder).
# shortcut: measured on the GOG 1.3.1 RG505 + FHD builds of 2026-12-12; re-measure if the pipeline changes what it ships.
SIZE = {"base": 1_930_127_619, "video": {"rg505": 86_603_780, "hd": 119_339_120, "fhd": 215_562_809}, "limit": APK_LIMIT}

OUT = ROOT / "out"
SETTINGS = OUT / "gui_settings.json"
UNITY_DEFAULT = Path("C:/Program Files/Unity/Hub/Editor/2021.3.44f1/Editor/Unity.exe")
NOWINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


class Job:
    def __init__(self):
        self.lines, self.code, self.running, self.lock, self.started = [], None, False, threading.Lock(), 0

    def start(self, cmd: list) -> bool:
        with self.lock:
            if self.running:
                return False
            self.lines, self.code, self.running, self.started = [f"> {' '.join(map(str, cmd))}"], None, True, time.time()
        threading.Thread(target=self._run, args=(cmd,), daemon=True).start()
        return True

    def _run(self, cmd):
        try:
            p = subprocess.Popen([str(c) for c in cmd], cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                 text=True, encoding="utf-8", errors="replace", creationflags=NOWINDOW,
                                 env={**__import__("os").environ, "PYTHONUNBUFFERED": "1"})
            for line in p.stdout:
                self.lines.append(line.rstrip())
            self.code = p.wait()
        except OSError as e:
            self.lines.append(f"could not start: {e}")
            self.code = -1
        self.running = False


JOB = Job()


def load_settings() -> dict:
    s = json.loads(SETTINGS.read_text(encoding="utf-8")) if SETTINGS.exists() else {}
    s.setdefault("unity", str(UNITY_DEFAULT) if UNITY_DEFAULT.exists() else "")
    s.setdefault("wwise", str(OUT / "IllusionIsland_Audio"))
    s.setdefault("game", "")
    return s


def save_settings(s: dict):
    OUT.mkdir(exist_ok=True)
    SETTINGS.write_text(json.dumps(s, indent=1), encoding="utf-8")


def game_info(path: str) -> dict:
    if not path:
        return {"ok": False, "message": "Pick the game folder."}
    try:
        g = port.identify(Path(path))
    except SystemExit as e:
        return {"ok": False, "message": str(e)}
    banks = next(Path(path).glob("*_Data")) / BANKS_SRC
    return {"ok": True, "name": g["name"], "version": g["version"], "store": g["store"],
            "languages": [l for l in voice_languages(banks) if "(" in l] if banks.exists() else [],  # "English(en)"...; not DecodedBanks
            "lang_bytes": {d.name: sum(f.stat().st_size for f in d.rglob("*") if f.is_file() and f.suffix != ".txt")
                           for d in banks.iterdir() if d.is_dir()} if banks.exists() else {}}


def state() -> dict:
    s = load_settings()
    report = OUT / "setup_report.json"
    dist = OUT / "dist"
    return {"settings": s, "setup": json.loads(report.read_text(encoding="utf-8")) if report.exists() else {},
            "game": game_info(s["game"]), "resolutions": RESOLUTIONS, "size": SIZE,
            "packages": sorted(str(p) for p in dist.iterdir() if p.is_dir()) if dist.exists() else []}


PICK_PS = r"""
Add-Type -AssemblyName System.Windows.Forms
$owner = New-Object Windows.Forms.Form -Property @{TopMost = $true}
if ($env:PICK_KIND -eq 'folder') {
  $d = New-Object Windows.Forms.FolderBrowserDialog -Property @{Description = $env:PICK_TITLE; ShowNewFolderButton = $false}
  if ($d.ShowDialog($owner) -eq 'OK') { $d.SelectedPath }
} else {
  $d = New-Object Windows.Forms.OpenFileDialog -Property @{Title = $env:PICK_TITLE; Filter = 'Save .zip or Unity.exe|*.zip;*.exe|All|*.*'}
  if ($d.ShowDialog($owner) -eq 'OK') { $d.FileName }
}
"""


def pick(kind: str, title: str) -> str:
    """A native Windows file/folder dialog on this PC (the page itself cannot see local paths).
    Through Windows PowerShell, so the tool's own Python needs no tkinter; the title goes in by env, never the script."""
    r = subprocess.run(["powershell", "-NoProfile", "-STA", "-Command", PICK_PS], capture_output=True, text=True,
                       env={**__import__("os").environ, "PICK_KIND": kind, "PICK_TITLE": title}, creationflags=NOWINDOW)
    return r.stdout.strip()


def command(action: str, body: dict, s: dict) -> list:
    py = [sys.executable, "-u"]
    if action == "setup":
        return py + [ROOT / "scripts" / "setup_tools.py", "--unity", s["unity"], "--wwise", s["wwise"]]
    if action == "build":
        cmd = py + [ROOT / "scripts" / "port.py", s["game"], "--unity", s["unity"], "--wwise", s["wwise"],
                    "--voice-language", ",".join(body["languages"]), "--resolution", body["resolution"],
                    "--diagnostics" if body.get("debug") else "--no-diagnostics", "--package", body["package"]]
        if body.get("save"):
            cmd += ["--builtin-save", body["save"]] + (["--builtin-slot", body["slot"]] if body.get("slot") else [])
        return cmd
    if action == "install":
        cmd = py + [ROOT / "scripts" / "install_device.py", body["package_dir"]]
        for k in ("wifi", "pair", "code", "device"):
            if body.get(k):
                cmd += [f"--{k}", body[k]]
        return cmd
    raise ValueError(action)


LINK_HOSTS = {"unity.com", "www.audiokinetic.com", "github.com", "f-droid.org", "www.python.org"}


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *a, **kw):
        super().__init__(*a, directory=str(ROOT / "gui" / "web"), **kw)

    def end_headers(self):
        self.send_header("Cache-Control", "no-store")  # a tool update must show its new pages, not cached ones
        super().end_headers()

    def log_message(self, *a):
        pass

    def reply(self, obj, code=200):
        data = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        u = urlparse(self.path)
        if u.path == "/api/state":
            return self.reply(state())
        if u.path == "/api/job":
            n = int(parse_qs(u.query).get("from", ["0"])[0])
            return self.reply({"running": JOB.running, "code": JOB.code, "lines": JOB.lines[n:], "next": len(JOB.lines),
                               "age": time.time() - JOB.started})
        return super().do_GET()

    def do_POST(self):
        if self.headers.get("Origin", "").split("://")[-1] != self.headers.get("Host"):
            return self.reply({"error": "forbidden"}, 403)  # only our own page may drive the PC
        body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
        path, s = urlparse(self.path).path, load_settings()
        if path == "/api/settings":
            s.update({k: v for k, v in body.items() if k in ("unity", "wwise", "game")})
            save_settings(s)
            return self.reply(state())
        if path == "/api/pick":
            return self.reply({"path": pick(body.get("kind", "folder"), body.get("title", "Choose"))})
        if path == "/api/howto":  # a package's install steps (package.py wrote them)
            d = Path(body["dir"]).resolve()
            ok = d.is_relative_to((OUT / "dist").resolve()) and (d / "How to install.txt").exists()
            return self.reply({"text": (d / "How to install.txt").read_text(encoding="utf-8") if ok else ""})
        if path == "/api/open":  # show a package folder in Explorer
            d = Path(body["dir"]).resolve()
            if d.is_relative_to((OUT / "dist").resolve()) and d.is_dir():
                subprocess.Popen(["explorer", str(d)])
            return self.reply({})
        if path == "/api/url":  # a help link, in the default browser; only our known sites
            u = urlparse(body.get("url", ""))
            if u.scheme == "https" and u.hostname in LINK_HOSTS:
                webbrowser.open(u.geturl())
            return self.reply({})
        if path == "/api/devpanel":  # tools/devpanel.py in its own window (tkinter), for debugging a build on a device
            if subprocess.run([sys.executable, "-c", "import tkinter"], capture_output=True, creationflags=NOWINDOW).returncode:
                return self.reply({"error": "The dev panel needs Python with tkinter, and the Python this tool uses has none. "
                                            "Install Python 3.10+ from python.org (it includes tkinter), then restart the tool."})
            adb = OUT / "tools" / "platform-tools" / "adb.exe"  # the one install_device.py downloads
            subprocess.Popen([sys.executable, ROOT / "tools" / "devpanel.py", *(["--adb", adb] if adb.exists() else [])],
                             cwd=ROOT, creationflags=NOWINDOW)
            return self.reply({})
        if path == "/api/run":
            ok = JOB.start(command(body["action"], body, s))
            return self.reply({"started": ok}, 200 if ok else 409)
        self.reply({"error": "unknown"}, 404)


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--no-window", action="store_true")
    a = ap.parse_args()
    server = ThreadingHTTPServer(("127.0.0.1", a.port), Handler)  # this PC only
    url = f"http://127.0.0.1:{a.port}/"
    if not a.no_window:
        edge = shutil.which("msedge") or next((str(p) for p in (
            Path("C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe"),
            Path("C:/Program Files/Microsoft/Edge/Application/msedge.exe")) if p.exists()), None)
        if edge:
            subprocess.Popen([edge, f"--app={url}", "--window-size=1180,780"])
        else:
            webbrowser.open(url)
    print(f"Port tool running at {url} (close this window to quit)")
    server.serve_forever()


if __name__ == "__main__":
    main()
