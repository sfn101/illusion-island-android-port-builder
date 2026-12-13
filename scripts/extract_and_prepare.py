"""Milestone 1.2 — extract a PC Unity build into a staging Unity project with AssetRipper (headless).

Usage:
  python scripts/extract_and_prepare.py "H:/games/Disney Illusion Island" \
      --assetripper out/tools/AssetRipper/AssetRipper.GUI.Free.exe --out out/staging

Reads the game folder only; everything is written under --out (git-ignored).
Writes <out>/extraction_report.json + .md listing failed files and placeholder (dummy) shaders.
"""
import argparse, json, re, subprocess, sys, time, urllib.parse, urllib.request
from pathlib import Path

# AssetRipper 2.0.0 settings form. Checkboxes: present = true, omitted = false.
SETTINGS = {
    "BundledAssetsExportMode": "GroupByBundleName",   # keeps Addressables groups recognisable for the Android rebuild
    "ScriptContentLevel": "Level2",
    "AudioExportFormat": "Default",
    "ImageExportFormat": "Png",
    "LightmapTextureExportFormat": "Image",
    "SpriteExportMode": "Yaml",
    "ShaderExportMode": "Dummy",                      # compiled DX11 shaders can't run on GLES; Milestone 3 remaps to URP 2D
    "TextExportMode": "Parse",
    "ScriptLanguageVersion": "AutoSafe",
    "ScriptExportMode": "DllExportWithoutRenaming",   # original assemblies as precompiled plugins; IL2CPP converts them
    "DefaultVersion": "0.0.0a0",
    "TargetVersion": "0.0.0a0",
    "IgnoreStreamingAssets": "",                      # StreamingAssets handled by our own scripts (Wwise, video, aa rebuild)
    "PreferOriginalTextureExtension": "",
}


def post(base, path, data):
    req = urllib.request.Request(base + path, data=urllib.parse.urlencode(data).encode(), method="POST")
    with urllib.request.urlopen(req, timeout=None) as r:
        return r.status


def get(base, path):
    with urllib.request.urlopen(base + path, timeout=60) as r:
        return r.read().decode("utf-8", "ignore")


def start_assetripper(exe: Path, port: int, log: Path):
    proc = subprocess.Popen([str(exe), "--headless=true", f"--port={port}", f"--log-path={log}"],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    base = f"http://127.0.0.1:{port}"
    for _ in range(60):
        try:
            get(base, "/")
            return proc, base
        except OSError:
            time.sleep(1)
    proc.kill()
    sys.exit(f"AssetRipper did not start on port {port}; see {log}")


def scan(project: Path) -> dict:
    assets = project / "Assets"
    shaders = list(assets.rglob("*.shader"))
    # AssetRipper dummy shaders carry no real passes; they render pink/flat until remapped.
    dummy = [s for s in shaders if "DummyShader" in s.read_text(errors="ignore")
             or not re.search(r"\b(CGPROGRAM|HLSLPROGRAM|GLSLPROGRAM)\b", s.read_text(errors="ignore"))]
    count = lambda ext: sum(1 for _ in assets.rglob(f"*{ext}"))
    return {
        "project": str(project),
        "counts": {e: count(e) for e in (".unity", ".prefab", ".mat", ".png", ".anim", ".controller", ".asset", ".dll", ".cs")},
        "shader_count": len(shaders),
        "dummy_shaders": sorted(s.relative_to(assets).as_posix() for s in dummy),
        "has_manifest": (project / "Packages" / "manifest.json").exists(),
    }


def log_problems(log: Path) -> list:
    # AssetRipper tags real problems "[Error]" / "[Warning]"; asset names containing "Fail" are not problems.
    return [l.strip() for l in log.read_text(errors="ignore").splitlines() if re.search(r"\[(Error|Warning)\]", l)]


def to_markdown(r):
    L = ["# Extraction report", "", f"- Project: `{r['project']}`", f"- Duration: {r['seconds']} s",
         f"- Packages/manifest.json: {'yes' if r['has_manifest'] else 'MISSING'}", "", "## Counts", ""]
    L += [f"- `{k}`: {v}" for k, v in r["counts"].items()]
    L += ["", f"## AssetRipper errors/warnings ({len(r['problems'])})", ""] + [f"- {p}" for p in r["problems"]]
    L += ["", f"## Placeholder shaders ({len(r['dummy_shaders'])} of {r['shader_count']}) — remap in Milestone 3", ""]
    L += [f"- `{s}`" for s in r["dummy_shaders"]]
    return "\n".join(L) + "\n"


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("game_dir", type=Path)
    ap.add_argument("--assetripper", type=Path, default=Path("out/tools/AssetRipper/AssetRipper.GUI.Free.exe"))
    ap.add_argument("--out", type=Path, default=Path("out/staging"))
    ap.add_argument("--port", type=int, default=18999)
    ap.add_argument("--rescan", action="store_true", help="only rebuild the report from an existing export")
    a = ap.parse_args()

    game, out = a.game_dir.resolve(), a.out.resolve()
    if out == game or game in out.parents:
        sys.exit("--out must not be inside the game folder")
    if not a.assetripper.exists():
        sys.exit(f"AssetRipper not found at {a.assetripper} (see README: Prerequisites)")
    rip = out / "ripped"
    project, log = rip / "ExportedProject", out / "assetripper.log"
    if a.rescan:
        return write_report(out, scan(project) | {"problems": log_problems(log), "seconds": 0})
    if rip.exists() and any(rip.iterdir()):
        sys.exit(f"{rip} is not empty; delete it to re-extract")
    out.mkdir(parents=True, exist_ok=True)

    proc, base = start_assetripper(a.assetripper.resolve(), a.port, log)
    try:
        t0 = time.time()
        post(base, "/Settings/Update", SETTINGS)
        print("Loading game folder (several minutes for ~10 GB)...")
        post(base, "/LoadFolder", {"path": str(game)})
        print("Exporting Unity project...")
        post(base, "/Export/UnityProject", {"path": str(rip)})
        if not (project / "Assets").exists():
            sys.exit(f"Export produced no {project / 'Assets'}; see {log}")
        r = scan(project) | {"seconds": round(time.time() - t0)}
    finally:
        proc.kill()
    write_report(out, r | {"problems": log_problems(log)})


def write_report(out: Path, r: dict):
    (out / "extraction_report.json").write_text(json.dumps(r, indent=2), encoding="utf-8")
    (out / "extraction_report.md").write_text(to_markdown(r), encoding="utf-8")
    print(f"Done in {r['seconds']} s. AssetRipper errors/warnings: {len(r['problems'])}, placeholder shaders: {len(r['dummy_shaders'])}")
    print(f"Report: {out / 'extraction_report.md'}")


if __name__ == "__main__":
    main()
