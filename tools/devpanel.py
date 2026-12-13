"""Dev panel for testing the Android port on MuMu / the RG505 over adb (for the PM; stdlib + tkinter only).

Live Unity log with filter, launch/stop/screenshot, and the game's own debug functions (cheats, warp points) through
the PortShim.DevCommands bridge. Usage: python tools/devpanel.py [--adb PATH] [--device 127.0.0.1:16448]
"""
import argparse, collections, json, queue, shutil, subprocess, threading, time
import tkinter as tk
from pathlib import Path
from tkinter import ttk, messagebox

PKG = "local.port.illusionisland"
ACTIVITY = f"{PKG}/local.port.PortActivity"  # unity_overlay/Android
CMD_FILE = f"/storage/emulated/0/Android/data/{PKG}/files/port_cmd.txt"
UNITY_ADB = Path("C:/Program Files/Unity/Hub/Editor/2021.3.44f1/Editor/Data/PlaybackEngines/AndroidPlayer/SDK/platform-tools/adb.exe")
SHOTS = Path(__file__).resolve().parents[1] / "out" / "screens"
NOFLAGS = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def parse_item(line: str):
    """'... [PortCmd] item <id>|<type>|<label>|<method>|<enum>' -> (id, type, label, method, enum) or None."""
    if "[PortCmd] item " not in line:
        return None
    parts = line.split("[PortCmd] item ", 1)[1].rstrip().split("|")
    return tuple(parts) if len(parts) == 5 else None


WARPS = Path(__file__).resolve().parents[1] / "out" / "devpanel_warps.json"
RECENT = WARPS.with_name("devpanel_devices.json")  # recently connected devices, newest first


def parse_pos(line: str):
    """'... [PortCmd] pos <x> <y> <scene name>' -> (x, y, scene) or None."""
    if "[PortCmd] pos " not in line:
        return None
    x, y, *scene = line.split("[PortCmd] pos ", 1)[1].strip().split(" ") + ["", ""]
    try:
        return float(x), float(y), " ".join(scene).strip()
    except ValueError:  # "pos error: ..." reply
        return None


# Reviewed debug functions that are meant to be called by hand. Everything else (the game's internal machinery, or
# owners not reviewed yet) goes under the folded "Dangerous" group.
SAFE = {
    "CheatManager": None, "WarpPoint": None, "RaceRecordKeeper": None,  # None = every method
    "FullscreenItemNotification": {"Show", "Hide"}, "MapVisuals": {"ToggleFog"},
    "PlayerSessionManager": {"CycleCharacters"}, "GameHUD": {"EnableTopHUD"},
    "CameraBatonManager": {"EnableLookAhead", "DisableLookAhead", "EnableTransposerDeadZone", "DisableTransposerDeadZone"},
}


# Short descriptions, from the game's code and runs on the emulator (2026-12-10). "No save" = the game stops saving
# progress until you return to the title screen.
DESC = {
    "CheatManager.RevealEntireMap": "Paints the map reveal texture white (GPU only)",
    "CheatManager.UnlockFastTravel": "Fast travel unlocked (_isFastTravelUnlocked). No save",
    "CheatManager.UnlockSmugglersDoors": "Smuggler doors unlocked; SAVED to the save file",
    "CheatManager.UnlockAstronoDoors": "Astro Pass collected; SAVED",
    "CheatManager.UnlockSecretSealCamera": "Seal camera unlocked; SAVED",
    "CheatManager.UnlockPlayerTeleporters": "All teleporter sets unlocked; SAVED",
    "CheatManager.UnlockTome": "Adds tome to collected+available; SAVED",
    "WarpPoint.WarpPlayersToPosition": "Go there + set story/abilities to match. No save",
    "FullscreenItemNotification.Show": "Item popup (graphics check); close with Hide",
    "FullscreenItemNotification.Hide": "Close the item popup",
    "PlayerSessionManager.CycleCharacters": "Switch Mickey/Minnie/Donald/Goofy",
    "GameHUD.EnableTopHUD": "Turns the top HUD object on",
    "MapVisuals.ToggleFog": "Map fog of war off/on (display only; map progress kept)",
    "RaceRecordKeeper.TryUnlockRaces": "Unlocks EVERY time-trial race (+ notice); SAVED",
    "RaceRecordKeeper.TryUnlockRewards": "Grants bronze/silver/gold rewards if medals earned",
    "CameraBatonManager.EnableLookAhead": "Camera look-ahead time/smoothing from config",
    "CameraBatonManager.DisableLookAhead": "Camera look-ahead time = 0",
    "CameraBatonManager.EnableTransposerDeadZone": "Camera dead zone on",
    "CameraBatonManager.DisableTransposerDeadZone": "Camera dead zone off",
    "EnvokeBossLoader.LoadScene": "BREAKS: unloads the level, its scene isn't shipped",
    # Dangerous group: the game's own internal steps, run 2026-12-10
    "WorldStreamingManager.EndCurrentChunkLoad": "BREAKS streaming: drops the chunk being loaded",
    "WorldStreamingManager.ProcessWorldForStreaming": "One streaming pass (may start a chunk load)",
    "WorldStreamingManager.UpdateCullingFrustum": "Recompute what the camera sees",
    "WorldStreamingManager.CacheSectionConditions": "Re-read which areas are unlocked",
    "WorldStreamingManager.ScrapeObjectsForAvoidedAwakes": "Init step of a chunk load",
    "WorldStreamingManager.CheckAndHandleChunkSceneLoad": "Chunk-load step; error when idle",
    "WorldStreamingManager.ProcessSceneDestroyStep": "Chunk-unload step; error when idle",
    "WorldStreamingManager.UnloadChunk": "Unload the current chunk; error when idle",
    "WorldStreamingManager.SetupChunkSceneProcessing": "Chunk-load step; error when idle",
    "CameraBatonManager.SetBatonState": "Force the camera state",
    "CameraBatonManager.SetStateTesting": "Camera to test state (stops following)",
    "CameraBatonManager.ClearState": "Reset camera targets/regions to resting",
    "CameraBatonManager.CheckForCameraConstraintRegions": "Re-check camera limits here",
    "CameraBatonManager.GatherOverlapsForBatonPosition": "Re-check camera regions here",
    "CameraBatonManager.UpdateZoomAffectors": "Re-apply zoom regions",
    "CameraBatonManager.AddDebugMenuEntries": "Empty in the shipped game",
    "PlayerSessionManager.WaitForDeath": "Session to 'waiting for death' state",
    "PlayerSessionManager.HandleLastMinuteRevival": "Session back to normal play",
    "PlayerSessionManager.UpdateMonitorGameplay": "One check of player state",
    "PlayerSessionManager.UpdateMonitorCutscene": "One check for cutscene end",
    "PlayerSessionManager.UpdateWaitForWorldToSettle": "Fade-in check after loading",
    "GraphicsSettings.InitialiseResolution": "Re-pick resolution (may reset it)",
    "GraphicsSettings.ConfigureForCurrentDisplay": "Rebuild the resolution list",
    "GraphicsSettings.LoadOrCreateVSyncSetting": "Re-apply PlayerPrefs 'VSync Mode'",
    "GraphicsSettings.LoadOrCreateTargetFrameRateSetting": "Re-apply PlayerPrefs 'Target Frame Rate' (60)",
    "GraphicsSettings.LoadOrCreateTextureQualitySetting": "Re-apply 'Texture Quality Mode' (UHD if screen >=1400p)",
}


def is_safe(typ: str, method: str) -> bool:
    return typ in SAFE and (SAFE[typ] is None or method in SAFE[typ])


def load_warps():
    return json.loads(WARPS.read_text(encoding="utf-8")) if WARPS.exists() else []


def save_warps(warps):
    WARPS.parent.mkdir(parents=True, exist_ok=True)
    WARPS.write_text(json.dumps(warps, indent=1), encoding="utf-8")


class Panel:
    def __init__(self, root, adb, device):
        self.root, self.adb, self.device = root, adb, tk.StringVar(value=device)
        self.lines, self.items, self.listing = queue.Queue(), [], False
        self.filter, self.errors_only, self.paused = tk.StringVar(), tk.BooleanVar(), tk.BooleanVar()
        root.title("Illusion Island port - dev panel")
        root.geometry("1200x750")

        top = ttk.Frame(root, padding=4); top.pack(fill="x")
        ttk.Label(top, text="Device").pack(side="left")
        self.picker = ttk.Combobox(top, textvariable=self.device, width=20,
                                   values=json.loads(RECENT.read_text(encoding="utf-8")) if RECENT.exists() else [])
        self.picker.pack(side="left", padx=4)
        self.picker.bind("<<ComboboxSelected>>", lambda e: self.connect())
        for text, fn in (("Connect", self.connect), ("Launch", self.launch), ("Stop", self.stop),
                         ("Restart", self.restart), ("Screenshot", self.screenshot)):
            ttk.Button(top, text=text, command=fn).pack(side="left", padx=2)
        self.live = tk.BooleanVar()
        ttk.Checkbutton(top, text="Live FPS / memory", variable=self.live, command=self.poll_fps).pack(side="left", padx=8)
        self.fps_label = ttk.Label(top, text="", font=("Consolas", 10, "bold")); self.fps_label.pack(side="left")
        self.status = ttk.Label(top, text=""); self.status.pack(side="left", padx=10)

        body = ttk.PanedWindow(root, orient="horizontal"); body.pack(fill="both", expand=True)

        # Log
        logf = ttk.Frame(body, padding=4); body.add(logf, weight=3)
        bar = ttk.Frame(logf); bar.pack(fill="x")
        ttk.Label(bar, text="Filter").pack(side="left")
        ttk.Entry(bar, textvariable=self.filter, width=30).pack(side="left", padx=4)
        ttk.Checkbutton(bar, text="Errors/warnings only", variable=self.errors_only).pack(side="left")
        ttk.Checkbutton(bar, text="Pause", variable=self.paused).pack(side="left", padx=6)
        self.wrap = tk.BooleanVar()
        ttk.Checkbutton(bar, text="Wrap", variable=self.wrap,
                        command=lambda: self.log.config(wrap="word" if self.wrap.get() else "none")).pack(side="left")
        ttk.Button(bar, text="Clear", command=lambda: (self.kept.clear(), self.log.delete("1.0", "end"))).pack(side="left")
        self.log = tk.Text(logf, wrap="none", font=("Consolas", 9), bg="#111", fg="#ddd")
        self.log.tag_config("E", foreground="#f66"); self.log.tag_config("W", foreground="#fc6")
        self.log.tag_config("C", foreground="#6cf")
        self.kept = collections.deque(maxlen=20000)  # every line, so filters also apply to what is already shown
        for v in (self.filter, self.errors_only):
            v.trace_add("write", lambda *_: self.root.after_idle(self.refilter))
        menu = tk.Menu(self.log, tearoff=0)
        menu.add_command(label="Copy", command=lambda: self.log.event_generate("<<Copy>>"))
        menu.add_command(label="Copy all shown", command=lambda: self.copy(self.log.get("1.0", "end-1c")))
        menu.add_command(label="Select all", command=lambda: self.log.tag_add("sel", "1.0", "end"))
        self.log.bind("<Button-3>", lambda e: menu.tk_popup(e.x_root, e.y_root))
        sb = ttk.Scrollbar(logf, command=self.log.yview); self.log.config(yscrollcommand=sb.set)
        hb = ttk.Scrollbar(logf, orient="horizontal", command=self.log.xview); self.log.config(xscrollcommand=hb.set)
        sb.pack(side="right", fill="y"); hb.pack(side="bottom", fill="x"); self.log.pack(fill="both", expand=True)

        # Debug tools
        tools = ttk.Frame(body, padding=4); body.add(tools, weight=2)
        row = ttk.Frame(tools); row.pack(fill="x")
        ttk.Button(row, text="Refresh debug functions", command=lambda: self.send("list")).pack(side="left")
        ttk.Button(row, text="Run selected", command=self.call_selected).pack(side="left", padx=4)
        ttk.Label(tools, text="Functions in loaded scenes (warp points appear once their area is loaded). Double-click to run.",
                  wraplength=420).pack(fill="x", pady=2)
        self.tree = ttk.Treeview(tools, columns=("arg", "oid", "method", "desc"), displaycolumns=("arg", "desc"),
                                 show="tree headings", height=18)
        self.tree.heading("#0", text="Owner / function"); self.tree.heading("arg", text="Argument")
        self.tree.heading("desc", text="What it does")
        self.tree.column("arg", width=100); self.tree.column("desc", width=280); self.tree.pack(fill="both", expand=True)
        self.tree.bind("<Double-1>", lambda e: self.call_selected())

        mine = ttk.LabelFrame(tools, text="My warps (saved on this PC; teleport changes no progression)", padding=4)
        mine.pack(fill="x", pady=4)
        self.warps = load_warps()
        self.warp_list = tk.Listbox(mine, height=6); self.warp_list.pack(side="left", fill="x", expand=True)
        self.warp_list.bind("<Double-1>", lambda e: self.go_warp())
        wb = ttk.Frame(mine); wb.pack(side="left", padx=4)
        self.warp_name = tk.StringVar()
        ttk.Entry(wb, textvariable=self.warp_name, width=18).pack(fill="x")
        ttk.Button(wb, text="Save current spot", command=self.save_spot).pack(fill="x")
        ttk.Button(wb, text="Go", command=self.go_warp).pack(fill="x")
        ttk.Button(wb, text="Delete", command=self.delete_warp).pack(fill="x")
        self.show_warps()

        misc = ttk.LabelFrame(tools, text="Game", padding=4); misc.pack(fill="x", pady=4)
        self.scale = tk.StringVar(value="1")
        ttk.Label(misc, text="Time scale").pack(side="left")
        ttk.Combobox(misc, textvariable=self.scale, values=("0", "0.1", "0.25", "0.5", "1", "2", "4"), width=5).pack(side="left", padx=2)
        ttk.Button(misc, text="Set", command=lambda: self.send(f"timescale {self.scale.get()}")).pack(side="left")
        ttk.Button(misc, text="FPS / memory", command=lambda: self.send("fps")).pack(side="left", padx=4)
        ttk.Button(misc, text="Loaded scenes", command=lambda: self.send("scene")).pack(side="left")
        raw = ttk.Frame(tools); raw.pack(fill="x")
        self.raw = tk.StringVar()
        ttk.Entry(raw, textvariable=self.raw).pack(side="left", fill="x", expand=True)
        ttk.Button(raw, text="Send command", command=lambda: self.send(self.raw.get())).pack(side="left", padx=2)

        self.outbox, self.sent_status = queue.Queue(), ""
        threading.Thread(target=self.sender, daemon=True).start()
        threading.Thread(target=self.read_log, daemon=True).start()
        root.after(100, self.pump)

    # adb helpers
    def run(self, *args, timeout=30):
        return subprocess.run([self.adb, "-s", self.device.get(), *args], capture_output=True, text=True,
                              timeout=timeout, creationflags=NOFLAGS)

    def connect(self):
        r = subprocess.run([self.adb, "connect", self.device.get()], capture_output=True, text=True, creationflags=NOFLAGS)
        self.status.config(text=r.stdout.strip() or r.stderr.strip())
        if "connected" in r.stdout and "cannot" not in r.stdout:
            recent = [self.device.get()] + [d for d in self.picker["values"] if d != self.device.get()]
            self.picker["values"] = recent[:10]
            RECENT.parent.mkdir(parents=True, exist_ok=True)
            RECENT.write_text(json.dumps(recent[:10]), encoding="utf-8")
        if getattr(self, "logcat", None):
            self.logcat.kill()  # log reader restarts on the newly chosen device

    def launch(self):
        self.run("shell", "am", "start", "-n", ACTIVITY); self.status.config(text="launched")

    def stop(self):
        self.run("shell", "am", "force-stop", PKG); self.status.config(text="stopped")

    def restart(self):
        self.stop(); self.launch()

    def screenshot(self):
        SHOTS.mkdir(parents=True, exist_ok=True)
        dst = SHOTS / time.strftime("shot_%Y%m%d_%H%M%S.png")
        with open(dst, "wb") as f:
            subprocess.run([self.adb, "-s", self.device.get(), "exec-out", "screencap", "-p"], stdout=f, creationflags=NOFLAGS)
        self.status.config(text=f"saved {dst.name}")
        subprocess.Popen(["explorer", "/select,", str(dst)])

    def send(self, cmd):
        cmd = cmd.strip()
        if not cmd or "'" in cmd:
            return
        if cmd == "list":
            self.items.clear(); self.tree.delete(*self.tree.get_children()); self.listing = True
        self.outbox.put(cmd)
        self.status.config(text=f"queued: {cmd}")

    def sender(self):
        """One command at a time: wait (up to 2 s) until the game has taken the previous one, then write the next
        via a temp file + rename, so the game never reads a half-written or not-yet-readable file."""
        while True:
            cmd = self.outbox.get()
            # adb's shell user owns the file it writes; chmod makes it readable/deletable by the game.
            r = self.run("shell", f"for i in $(seq 20); do [ -e {CMD_FILE} ] || break; sleep 0.1; done; "
                                  f"echo '{cmd}' > {CMD_FILE}.tmp && chmod 666 {CMD_FILE}.tmp && mv -f {CMD_FILE}.tmp {CMD_FILE}")
            self.sent_status = f"sent: {cmd}" if r.returncode == 0 else f"send failed: {r.stderr.strip()}"

    def call_selected(self):
        sel = self.tree.selection()
        item = self.tree.item(sel[0], "values") if sel else None
        if not item or len(item) < 3:
            return
        self.send(f"call {item[1]} {item[2]} {item[0]}".strip())

    # log
    def read_log(self):
        while True:
            try:
                self.logcat = p = subprocess.Popen([self.adb, "-s", self.device.get(), "logcat", "-v", "time", "-s", "Unity:V"],
                                     stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace",
                                     creationflags=NOFLAGS)
                for line in p.stdout:
                    self.lines.put(line)
            except OSError as e:
                self.lines.put(f"[devpanel] adb error: {e}\n")
            time.sleep(3)  # device gone: retry

    def pump(self):
        if self.sent_status:
            self.status.config(text=self.sent_status); self.sent_status = ""
        f, errs = self.filter.get().lower(), self.errors_only.get()
        for _ in range(500):
            try:
                line = self.lines.get_nowait()
            except queue.Empty:
                break
            if (it := parse_item(line)):
                self.add_item(it)
                continue
            if parse_pos(line):
                self.got_pos(line)
            if "[PortCmd] fps=" in line:
                self.fps_label.config(text=line.split("[PortCmd] ", 1)[1].strip())
                if self.live.get():
                    continue  # the counter shows it; keep the log quiet
            if self.paused.get():
                continue
            self.kept.append(line)
            if self.shown(line, f, errs):
                self.log.insert("end", line, self.tag(line))
                self.log.see("end")
        root_lines = int(self.log.index("end").split(".")[0])
        if root_lines > 20000:
            self.log.delete("1.0", f"{root_lines - 20000}.0")
        self.root.after(100, self.pump)

    @staticmethod
    def shown(line, f, errs):
        return (not f or f in line.lower()) and (not errs or line[19:20] in ("E", "W"))

    @staticmethod
    def tag(line):
        level = line[19:20]
        return "C" if "[PortCmd]" in line else level if level in ("E", "W") else ""

    def refilter(self):
        f, errs = self.filter.get().lower(), self.errors_only.get()
        self.log.delete("1.0", "end")
        for line in self.kept:
            if self.shown(line, f, errs):
                self.log.insert("end", line, self.tag(line))
        self.log.see("end")

    def copy(self, text):
        self.root.clipboard_clear(); self.root.clipboard_append(text)

    def poll_fps(self):
        if not self.live.get():
            self.fps_label.config(text="")
            return
        if self.outbox.empty():  # never crowd out a command the user sent
            self.outbox.put("fps")
        self.root.after(2000, self.poll_fps)

    # custom warps
    def show_warps(self):
        self.warp_list.delete(0, "end")
        for w in self.warps:
            self.warp_list.insert("end", f"{w['name']}  ({w['x']:.1f}, {w['y']:.1f})  {w['scene']}")

    def save_spot(self):
        self.pending_name = self.warp_name.get().strip() or time.strftime("spot %H:%M:%S")
        self.send("pos")

    def got_pos(self, line):
        name, self.pending_name = getattr(self, "pending_name", None), None
        if not name:  # a pos reply nobody asked to save (typed command, other tools)
            return
        x, y, scene = parse_pos(line)
        self.warps.append({"name": name, "x": x, "y": y, "scene": scene})
        save_warps(self.warps); self.show_warps(); self.warp_name.set("")

    def go_warp(self):
        sel = self.warp_list.curselection()
        if sel:
            w = self.warps[sel[0]]
            self.send(f"tp {w['x']} {w['y']}")

    def delete_warp(self):
        sel = self.warp_list.curselection()
        if sel and messagebox.askyesno("Delete warp", f"Delete '{self.warps[sel[0]]['name']}'?"):
            del self.warps[sel[0]]; save_warps(self.warps); self.show_warps()

    def add_item(self, it):
        oid, typ, label, method, enum = it
        group = "safe" if is_safe(typ, method) else "danger"
        if not self.tree.exists("safe"):
            self.tree.insert("", "end", iid="safe", text="Debug tools", open=True)
            self.tree.insert("", "end", iid="danger", text="Dangerous features (game internals: can freeze or break the session)",
                             open=False)
        parent = f"{group}:{typ}:{label}:{oid}"
        if not self.tree.exists(parent):
            self.tree.insert(group, "end", iid=parent, text=f"{typ} - {label}", open=group == "safe" and typ != "WarpPoint")
        self.tree.insert(parent, "end", text=method, values=(enum, oid, method, DESC.get(f"{typ}.{method}", "")))


MUMU = "127.0.0.1:16448"


def pick_device(adb: str) -> str:
    """MuMu if it is connected, else the only connected device, else MuMu (the field in the panel can change it)."""
    try:
        out = subprocess.run([adb, "devices"], capture_output=True, text=True, timeout=15, creationflags=NOFLAGS).stdout
    except (OSError, subprocess.TimeoutExpired):
        return MUMU
    devs = [l.split()[0] for l in out.splitlines()[1:] if l.strip().endswith("device")]
    return MUMU if MUMU in devs or len(devs) != 1 else devs[0]


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--adb", default=str(UNITY_ADB) if UNITY_ADB.exists() else shutil.which("adb") or "adb")
    ap.add_argument("--device", help="adb serial; default: MuMu if connected, else the only connected device")
    a = ap.parse_args()
    a.device = a.device or pick_device(a.adb)
    root = tk.Tk()
    app = Panel(root, a.adb, a.device)
    root.mainloop()
    if getattr(app, "logcat", None):  # else adb logcat outlives the closed panel and piles up
        app.logcat.kill()


if __name__ == "__main__":
    main()
