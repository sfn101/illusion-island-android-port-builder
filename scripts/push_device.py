"""Install the APK and push the Addressables bundles, sending only what changed since the last successful push.

Usage: python scripts/push_device.py --adb <adb.exe> [--device 127.0.0.1:16448] [--build out/build] [--all]

The last pushed state is kept per device in <build>/device_manifest_<android_id>.json (path -> sha1); the id, not
the adb serial, because a Wi-Fi debugging port changes on every reconnect. A file is pushed when its content hash
differs, removed from the device when it no longer exists locally, and the APK is installed when its hash changed.
--all ignores the manifest (the periodic big push). The device's real file list is checked every run: missing files
are re-sent and files the build no longer has (old leftovers) are removed.
"""
import argparse, hashlib, json, os, re, subprocess, sys
from pathlib import Path

PKG = "local.port.illusionisland"
DEVICE_AA = f"/storage/emulated/0/Android/data/{PKG}/files/aa"
BATCH = 100  # MuMu's adbd fails on one huge directory push; batches of files push fine at the same speed


def sha1(path: Path, cache: dict) -> str:
    """Content hash, reusing the cached one while size+mtime match (hashing 4 GB on every push is slow)."""
    st = path.stat()
    key = f"{st.st_size}:{st.st_mtime_ns}"
    if cache.get(str(path), [None])[0] == key:
        return cache[str(path)][1]
    h = hashlib.sha1()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    cache[str(path)] = [key, h.hexdigest()]
    return h.hexdigest()


def manifest_path(build: Path, device_id: str) -> Path:
    """One manifest per device: a shared one made the next device look up to date (or forced a full push)."""
    return build / f"device_manifest_{re.sub(r'[^A-Za-z0-9]+', '_', device_id)}.json"


def device_state(pushed: dict, on_device: list) -> dict:
    """What the device really holds: manifest hashes for files present, '?' for files the manifest never knew
    (leftovers: removed if no longer built, re-sent if still built). Manifest files missing on the device drop out."""
    return {p: pushed.get(p, "?") for p in on_device}


def quote(s: str) -> str:
    return "'" + s.replace("'", "'\\''") + "'"


def plan(local: dict, pushed: dict):
    """Files to push (new or changed) and to delete (gone locally), both as relative paths."""
    send = sorted(p for p, h in local.items() if pushed.get(p) != h)
    drop = sorted(p for p in pushed if p not in local)
    return send, drop


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--adb", required=True)
    ap.add_argument("--device", default="127.0.0.1:16448")
    ap.add_argument("--build", type=Path, default=Path(__file__).resolve().parents[1] / "out" / "build")
    ap.add_argument("--all", action="store_true", help="push everything and reinstall, ignoring the manifest")
    a = ap.parse_args()
    adb = lambda *args, **kw: subprocess.run([a.adb, "-s", a.device, *args], capture_output=True, text=True, **kw)
    os.environ["MSYS_NO_PATHCONV"] = "1"

    if adb("get-state").stdout.strip() != "device":
        sys.exit(f"device {a.device} not connected")
    device_id = adb("shell", "settings get secure android_id").stdout.strip() or a.device
    manifest_file, hash_cache_file = manifest_path(a.build, device_id), a.build / "hash_cache.json"
    pushed = {} if a.all or not manifest_file.exists() else json.loads(manifest_file.read_text())
    cache = json.loads(hash_cache_file.read_text()) if hash_cache_file.exists() else {}
    aa = a.build / "device" / "aa"
    local = {f.relative_to(aa).as_posix(): sha1(f, cache) for f in sorted(aa.rglob("*")) if f.is_file()}
    apk = a.build / "port.apk"
    apk_hash = sha1(apk, cache)
    hash_cache_file.write_text(json.dumps(cache))

    listing = adb("shell", f"find {DEVICE_AA} -type f 2>/dev/null").stdout
    on_device = [l.strip()[len(DEVICE_AA) + 1:] for l in listing.splitlines() if l.strip().startswith(DEVICE_AA + "/")]

    if pushed.get("port.apk") != apk_hash:
        adb("shell", "am", "force-stop", PKG)
        r = adb("install", "-r", str(apk), timeout=1800)
        if "Success" not in r.stdout:
            sys.exit(f"install failed: {r.stdout}{r.stderr}")
        print("apk installed")
    else:
        print("apk unchanged, not reinstalled")
    pushed["port.apk"] = apk_hash
    manifest_file.write_text(json.dumps(pushed))

    send, drop = plan(local, device_state(pushed, on_device))
    size = sum((aa / p).stat().st_size for p in send)
    print(f"bundles: {len(send)} to push ({size / 2**20:.0f} MB), {len(drop)} to remove, {len(local) - len(send)} unchanged")
    for p in drop:
        adb("shell", "rm -f " + quote(f"{DEVICE_AA}/{p}"))  # names can hold ' (dash'sclues-...)
        pushed.pop(p, None)
    by_dir = {}
    for p in send:
        by_dir.setdefault(str(Path(p).parent.as_posix()), []).append(p)
    for d, files in by_dir.items():
        adb("shell", "mkdir", "-p", f"{DEVICE_AA}/{d}")
        for i in range(0, len(files), BATCH):
            chunk = files[i:i + BATCH]
            r = adb("push", *[str(aa / p) for p in chunk], f"{DEVICE_AA}/{d}/", timeout=3600)
            if r.returncode != 0:
                manifest_file.write_text(json.dumps(pushed))  # keep what did land, so a rerun resumes
                sys.exit(f"push failed (exit {r.returncode}): {(r.stderr + r.stdout).strip()[-500:]}")
            pushed.update({p: local[p] for p in chunk})
            manifest_file.write_text(json.dumps(pushed))
    adb("shell", "chmod", "-R", "a+rX", DEVICE_AA)  # pushed dirs are shell-only; the app must be able to enter them
    print("done")


if __name__ == "__main__":
    main()
