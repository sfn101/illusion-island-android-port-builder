"""List every Shader object in a Unity game: file, bundle entry, path id, name, GPU platforms.

Usage: out/venv/Scripts/python scripts/inventory_shaders.py "H:/games/Disney Illusion Island" [--out out/shaders]
Needs UnityPy (requirements.txt). Read-only on the game folder.
"""
import argparse, json, sys
from collections import Counter
from pathlib import Path
import UnityPy

GPU = {0: "opengl", 4: "d3d11", 9: "gles3", 11: "metal", 14: "switch", 15: "glcore", 18: "vulkan"}


def candidates(data: Path):
    yield from sorted(data.glob("*.assets"))
    yield from sorted(data.glob("level*"))
    yield from sorted((data / "StreamingAssets" / "aa").rglob("*.bundle"))


def scan(path: Path):
    env = UnityPy.load(str(path))
    for obj in env.objects:
        if obj.type.name != "Shader":
            continue
        t = obj.read_typetree()
        yield {
            "file": str(path),
            "entry": obj.assets_file.name,  # inner serialized file name (bundle CAB-...) or the .assets name
            "path_id": obj.path_id,
            "name": t["m_ParsedForm"]["m_Name"],
            "platforms": [GPU.get(p, p) for p in t.get("platforms", [])],
        }


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("game_dir", type=Path)
    ap.add_argument("--out", type=Path, default=Path("out/shaders"))
    a = ap.parse_args()
    data = next(a.game_dir.glob("*_Data"))
    rows = []
    for i, f in enumerate(candidates(data)):
        try:
            rows += list(scan(f))
        except Exception as e:  # one unreadable file must not stop the inventory
            print(f"WARN {f.name}: {e}", file=sys.stderr)
        if i % 500 == 0:
            print(f"{i} files, {len(rows)} shaders", file=sys.stderr)
    a.out.mkdir(parents=True, exist_ok=True)
    (a.out / "inventory.json").write_text(json.dumps(rows, indent=1), encoding="utf-8")
    # Engine built-ins: not decompiled; the host build always-includes them so its own GLES3 copy replaces this file.
    extra = data / "Resources" / "unity_builtin_extra"
    builtin = sorted({r["name"] for r in scan(extra)}) if extra.exists() else []
    (a.out / "builtin_extra.json").write_text(json.dumps(builtin, indent=1), encoding="utf-8")
    print(f"{len(builtin)} engine built-in shaders in unity_builtin_extra")
    names = Counter(r["name"] for r in rows)
    print(f"{len(rows)} shader objects, {len(names)} unique names, platforms: {Counter(tuple(r['platforms']) for r in rows)}")


if __name__ == "__main__":
    main()
