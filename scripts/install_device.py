"""Install a packaged game on an Android device over adb (USB or Wi-Fi). No root: the device only needs Developer
options -> USB debugging, or Wireless debugging (Android 11+).

Usage: python scripts/install_device.py "<out/dist/... package folder>" [--device SERIAL | --wifi IP[:PORT]]
                                        [--pair IP:PORT --code 123456]
- adb is fetched (Google's platform-tools) into out/tools when it is not there.
- --pair: first-time Wi-Fi pairing (Wireless debugging -> "Pair device with pairing code" shows IP:PORT + code).
- --wifi IP: connects; without :PORT the debugging port (it changes every time) is found by mDNS, else by a scan
  of that one device's ports 30000-49999.
- With neither: the only USB/known device, or a list to choose from.
Recent devices: out/devices.json (newest first).
"""
import argparse, concurrent.futures, io, json, shutil, socket, subprocess, sys, urllib.request, zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / "out" / "tools"
ADB = TOOLS / "platform-tools" / "adb.exe"
ADB_URL = "https://dl.google.com/android/repository/platform-tools-latest-windows.zip"
RECENT = ROOT / "out" / "devices.json"
PKG = "local.port.illusionisland"


def ensure_adb():
    if not ADB.exists():
        print(f"downloading adb (Android platform-tools) from {ADB_URL}")
        with urllib.request.urlopen(ADB_URL) as r, zipfile.ZipFile(io.BytesIO(r.read())) as z:
            z.extractall(TOOLS)


BATCH = 100


def adb(*args, serial=None, check=True, capture=True) -> str:
    cmd = [str(ADB), *(["-s", serial] if serial else []), *map(str, args)]
    p = subprocess.run(cmd, capture_output=capture, text=True)
    if check and p.returncode:
        why = f"{p.stdout or ''}\n{p.stderr or ''}".strip()
        if "UPDATE_INCOMPATIBLE" in why:  # another PC's build: Android only updates with the same signing key
            why += ("\nThe game on the device was built on another PC (different signing key). Export your saves in the"
                    " game (Settings > Save Files), uninstall it on the device, then install again.")
        sys.exit(f"adb {' '.join(map(str, args))} failed: {why}")
    return p.stdout or ""


def devices() -> list:
    return [l.split()[0] for l in adb("devices").splitlines()[1:] if l.strip().endswith("device")]


def scan_port(ip: str) -> int | None:
    """The Wireless debugging port (random each time): mDNS first, then a TCP scan of this one device."""
    for line in adb("mdns", "services", check=False).splitlines():
        if ip in line and "_adb-tls-connect" in line:
            return int(line.rsplit(":", 1)[1])

    def is_open(port):
        with socket.socket() as s:
            s.settimeout(0.5)
            return port if s.connect_ex((ip, port)) == 0 else None
    with concurrent.futures.ThreadPoolExecutor(400) as ex:
        return next((p for p in ex.map(is_open, range(30000, 50000)) if p), None)


def pick_device(a) -> str:
    if a.pair:
        print(adb("pair", a.pair, a.code).strip())
    if a.wifi:
        target = a.wifi if ":" in a.wifi else f"{a.wifi}:{scan_port(a.wifi) or sys.exit('no Wireless debugging port found: is it on?')}"
        out = adb("connect", target).strip()
        if "connected" not in out:
            sys.exit(f"could not connect to {target}: {out}")
        return target
    found = devices()
    if a.device:
        if a.device not in found:
            sys.exit(f"{a.device} is not connected. Connected: {', '.join(found) or 'none'}")
        return a.device
    if len(found) == 1:
        return found[0]
    sys.exit("Pick one with --device: " + ", ".join(found) if found else
             "No device. USB: enable USB debugging and plug it in. Wi-Fi: use --wifi <IP> (and --pair the first time).")


def remember(serial: str):
    recent = json.loads(RECENT.read_text()) if RECENT.exists() else []
    RECENT.write_text(json.dumps([serial] + [d for d in recent if d != serial][:9]))


def install(serial: str, pkg_dir: Path):
    apks = list(pkg_dir.glob("*.apks"))
    apk = next(pkg_dir.glob("*.apk"), None)
    if apks:  # SAI package: base + data split, installed together
        tmp = pkg_dir / "_apks"
        try:
            with zipfile.ZipFile(apks[0]) as z:
                z.extractall(tmp)
            adb("install-multiple", "-r", tmp / "base.apk", tmp / "split_gamedata.apk", serial=serial)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)  # a 2 GB unpacked copy; the .apks stays
        return
    if not apk:
        sys.exit(f"no .apk or .apks in {pkg_dir}")
    adb("install", "-r", apk, serial=serial)
    data = pkg_dir / "Android" / "obb" / PKG
    if data.exists():
        dest = f"/sdcard/Android/obb/{PKG}/aa"
        adb("shell", "rm", "-rf", dest, serial=serial)  # no stale bundles from an older build
        dirs = sorted({f.parent for f in (data / "aa").rglob("*") if f.is_file()})
        for d in dirs:
            files = sorted(f for f in d.iterdir() if f.is_file())
            rel = d.relative_to(data / "aa").as_posix()
            target = f"{dest}/{rel}".rstrip("/.")
            adb("shell", "mkdir", "-p", target, serial=serial)
            for i in range(0, len(files), BATCH):  # one big folder push fails on some adbd (MuMu); batches work
                adb("push", *files[i:i + BATCH], target + "/", serial=serial)
                print(f"data {rel}: {min(i + BATCH, len(files))}/{len(files)}", flush=True)


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("package", type=Path, help="a folder made by package.py")
    ap.add_argument("--device")
    ap.add_argument("--wifi")
    ap.add_argument("--pair")
    ap.add_argument("--code")
    a = ap.parse_args()
    if bool(a.pair) != bool(a.code):
        sys.exit("--pair needs --code (both shown under Wireless debugging -> Pair device with pairing code)")
    ensure_adb()
    serial = pick_device(a)
    remember(serial)
    print(f"installing on {serial} ...")
    # Keep the screen on only while sending (a sleeping device drops Wi-Fi mid-push); the old setting comes back.
    old = adb("shell", "settings", "get", "global", "stay_on_while_plugged_in", serial=serial, check=False).strip() or "0"
    adb("shell", "svc", "power", "stayon", "true", serial=serial, check=False)
    adb("shell", "input", "keyevent", "KEYCODE_WAKEUP", serial=serial, check=False)
    try:
        install(serial, a.package)
    finally:
        adb("shell", "settings", "put", "global", "stay_on_while_plugged_in", old, serial=serial, check=False)
    print("installed. Start the game on the device.")


if __name__ == "__main__":
    main()
