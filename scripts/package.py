"""Package a finished build (out/build: port.apk + device/aa) for people to install. One of:
  apk  single APK with the game data inside (offered only when it fits)
  obb  APK + data folder for Android/obb/<package>/
  sai  one .apks file for SAI (Split APKs Installer): the APK + a split APK holding the game data
Each writes "<name>" files under out/dist plus "How to install.txt".

Usage: python scripts/package.py --unity <Editor>/Unity.exe --type apk|obb|sai --name "Disney Illusion Island 1.3.1"
The game finds its data in any of these places by itself (PortShim/PortData.cs), so the APK code is the same for all.
"""
import argparse, json, re, shutil, time, subprocess, sys, tempfile, zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from build_android import PKG, ROOT, sdk_tool, sign_apk

APK_LIMIT = 2 * 1024 ** 3 - 1  # shortcut: 2 GiB, where some installers/devices start failing; raise after device tests
SAI_URL = "https://github.com/Aefyr/SAI/releases (also on F-Droid: com.aefyr.sai.fdroid)"
HOWTO = {
    "apk": """Install: copy "{name}.apk" to the device and open it (allow installing from this source when asked).
Or from a PC: adb install "{name}.apk"
""",
    "obb": """Install, two parts:
1. Copy "{name}.apk" to the device and open it to install (allow installing from this source when asked).
2. Copy the folder "{pkg}" (inside "Android/obb") to the device's Android/obb/ folder, so it ends up as
   Android/obb/{pkg}/aa/... On Android 11+ most file managers cannot open Android/obb: copy it from a PC over USB
   (the device in "File transfer" mode), or use a file manager that can (e.g. MiXplorer).
Or from a PC: adb install "{name}.apk" then adb push "Android/obb/{pkg}" /sdcard/Android/obb/
""",
    "sai": """Install with SAI (Split APKs Installer), a free open-source installer for split APKs:
1. Get SAI from {sai} and install it.
2. Copy "{name}.apks" to the device, open SAI, tap "Install APKs", pick the file, and confirm.
SAI installs the game and its data (one split APK) together.
Or from a PC: unzip the .apks and run adb install-multiple base.apk split_gamedata.apk
""",
}


def bundles(build: Path) -> list:
    return sorted(p for p in (build / "device" / "aa").rglob("*") if p.is_file())


def add_bundles(zout: zipfile.ZipFile, build: Path):
    aa = build / "device" / "aa"
    for f in bundles(build):  # stored: Unity reads bundles in place from the archive
        zout.write(f, f"assets/aa/{f.relative_to(aa).as_posix()}", compress_type=zipfile.ZIP_STORED)


def single_apk(editor: Path, build: Path, dist: Path, name: str):
    size = (build / "port.apk").stat().st_size + sum(f.stat().st_size for f in bundles(build))
    if size > APK_LIMIT:
        sys.exit(f"too big for one APK ({size / 1024 ** 3:.2f} GB > 2 GB): choose obb or sai")
    unsigned = dist / "single-unsigned.apk"
    with zipfile.ZipFile(build / "port.apk") as zin, zipfile.ZipFile(unsigned, "w", allowZip64=True) as zout:
        for e in zin.infolist():
            if not e.filename.startswith("META-INF/"):
                zout.writestr(e, zin.read(e.filename))
        add_bundles(zout, build)
    sign_apk(editor, unsigned, dist / f"{name}.apk")


def obb(build: Path, dist: Path, name: str):
    shutil.copy2(build / "port.apk", dist / f"{name}.apk")
    shutil.copytree(build / "device" / "aa", dist / "Android" / "obb" / PKG / "aa", dirs_exist_ok=True)


def badging(editor: Path, apk: Path) -> dict:
    """The APK's own name, version and biggest icon, as aapt2 reads them from its manifest."""
    out = subprocess.run([str(sdk_tool(editor, "aapt2.exe")), "dump", "badging", str(apk)],
                         capture_output=True, text=True, check=True).stdout
    one = lambda k: re.search(k + r"[=:]'([^']*)'", out).group(1)  # name='x' or sdkVersion:'x'
    icons = re.findall(r"application-icon-(\d+):'([^']+)'", out)
    return {"package": one("name"), "version_code": int(one("versionCode")), "version_name": one("versionName"),
            "label": one("application-label"), "min_sdk": int(one("sdkVersion")), "target_sdk": int(one("targetSdkVersion")),
            "icon": max(icons, key=lambda i: int(i[0]))[1] if icons else None}


def sai(editor: Path, build: Path, dist: Path, name: str):
    """.apks = zip of base.apk + split_gamedata.apk (assets only, same package/versionCode/key as the base)."""
    meta = badging(editor, build / "port.apk")
    with tempfile.TemporaryDirectory(dir=dist) as tmp:
        tmp = Path(tmp)
        (tmp / "AndroidManifest.xml").write_text(
            '<manifest xmlns:android="http://schemas.android.com/apk/res/android" '
            f'package="{PKG}" split="gamedata" android:versionCode="{meta["version_code"]}">'
            '<application android:hasCode="false"/></manifest>', encoding="utf-8")
        android_jar = max((editor / "Data" / "PlaybackEngines" / "AndroidPlayer").rglob("platforms/android-*/android.jar"))
        subprocess.run([str(sdk_tool(editor, "aapt2.exe")), "link", "-o", str(tmp / "split-unsigned.apk"),
                        "--manifest", str(tmp / "AndroidManifest.xml"), "-I", str(android_jar)], check=True)
        with zipfile.ZipFile(tmp / "split-unsigned.apk", "a", allowZip64=True) as z:
            add_bundles(z, build)
        sign_apk(editor, tmp / "split-unsigned.apk", tmp / "split_gamedata.apk")
        with zipfile.ZipFile(dist / f"{name}.apks", "w", allowZip64=True) as z:  # stored: already-compressed APKs
            z.write(build / "port.apk", "base.apk", compress_type=zipfile.ZIP_STORED)
            z.write(tmp / "split_gamedata.apk", "split_gamedata.apk", compress_type=zipfile.ZIP_STORED)
            # SAI's own .apks metadata: the name, version and icon it shows before installing.
            icon = meta.pop("icon")
            z.writestr("meta.sai_v1.json", json.dumps({**meta, "split_apk": True, "export_timestamp": int(time.time() * 1000)}))
            if icon:
                with zipfile.ZipFile(build / "port.apk") as base:
                    z.writestr("icon.png", base.read(icon))


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--unity", type=Path, required=True)
    ap.add_argument("--type", choices=("apk", "obb", "sai"), required=True)
    ap.add_argument("--name", required=True, help='file name, e.g. "Disney Illusion Island 1.3.1"')
    ap.add_argument("--build", type=Path, default=ROOT / "out" / "build")
    ap.add_argument("--out", type=Path, default=ROOT / "out" / "dist")
    a = ap.parse_args()
    dist = a.out / f"{a.name} ({a.type})"
    shutil.rmtree(dist, ignore_errors=True)
    dist.mkdir(parents=True)
    editor = a.unity.parent
    {"apk": lambda: single_apk(editor, a.build, dist, a.name), "obb": lambda: obb(a.build, dist, a.name),
     "sai": lambda: sai(editor, a.build, dist, a.name)}[a.type]()
    (dist / "How to install.txt").write_text(HOWTO[a.type].format(name=a.name, pkg=PKG, sai=SAI_URL), encoding="utf-8")
    print(f"packaged: {dist}")


if __name__ == "__main__":
    main()
