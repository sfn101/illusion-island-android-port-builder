"""Decompile each unique DX11 shader (from inventory_shaders.py output) to ShaderLab/HLSL with USCSandbox.

Usage: python scripts/decompile_shaders.py [--inventory out/shaders/inventory.json]
       [--uscs out/tools/uscs] [--dotnet out/tools/dotnet/dotnet.exe] [--out out/shaders/decompiled]
Writes <out>/<shader name>.shader and out/shaders/decompile_report.{json,md}.
"""
import argparse, json, re, shutil, subprocess
from pathlib import Path

UNITY_BUILTIN = ("Hidden/", "Sprites/", "TextMeshPro/", "UI/", "Universal Render Pipeline/", "Shader Graphs/FallbackError")


def origin(name):
    # Engine/package shaders get recompiled from Unity's own source; only game shaders need decompiling to be shipped.
    return "unity" if name.startswith(UNITY_BUILTIN) else "game"


def grade(text):
    if not text:
        return "failed"
    if not re.search(r"\b(HLSLPROGRAM|CGPROGRAM)\b", text):
        return "no_program"
    # USCSandbox leaves markers when it can't translate an instruction.
    if re.search(r"(?i)unsupported|not implemented|unknown opcode|// ?error", text):
        return "needs_review"
    return "ok"


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--inventory", type=Path, default=Path("out/shaders/inventory.json"))
    ap.add_argument("--uscs", type=Path, default=Path("out/tools/uscs"))
    ap.add_argument("--dotnet", type=Path, default=Path("out/tools/dotnet/dotnet.exe"))
    ap.add_argument("--out", type=Path, default=Path("out/shaders/decompiled"))
    a = ap.parse_args()

    first = {}
    for r in json.loads(a.inventory.read_text(encoding="utf-8")):
        first.setdefault(r["name"], r)
    uscs, out = a.uscs.resolve(), a.out.resolve()
    produced = uscs / "out"
    shutil.rmtree(produced, ignore_errors=True)
    report = []
    for name, r in sorted(first.items()):
        is_bundle = r["file"].endswith(".bundle")
        args = [str(a.dotnet.resolve()), "USCSandbox.dll",
                r["file"] if is_bundle else "null", r["entry"] if is_bundle else r["file"], str(r["path_id"])]
        p = subprocess.run(args, cwd=uscs, capture_output=True, text=True, errors="ignore", timeout=600)
        f = produced / f"{name}.shader"
        text = f.read_text(errors="ignore") if f.exists() else ""
        if text:
            dest = out / f"{name}.shader"
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_text(text, encoding="utf-8")
        report.append({"name": name, "origin": origin(name), "grade": grade(text), "lines": text.count("\n"),
                       "source": f"{Path(r['file']).name}:{r['path_id']}",
                       "log": (p.stdout + p.stderr).strip()[-300:] if not text else ""})
        print(f"{report[-1]['grade']:13} {name}")

    rd = a.out.parent
    (rd / "decompile_report.json").write_text(json.dumps(report, indent=1), encoding="utf-8")
    L = ["# Shader decompile report", "", "| Shader | Origin | Result | Lines |", "|---|---|---|---|"]
    L += [f"| `{r['name']}` | {r['origin']} | {r['grade']} | {r['lines']} |" for r in report]
    (rd / "decompile_report.md").write_text("\n".join(L) + "\n", encoding="utf-8")
    for o in ("game", "unity"):
        rs = [r for r in report if r["origin"] == o]
        print(o, {g: sum(r["grade"] == g for r in rs) for g in ("ok", "needs_review", "no_program", "failed")})


if __name__ == "__main__":
    main()
