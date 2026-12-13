"""Compile decompiled shaders for Android (GLES3 only) with Unity in batchmode.

Usage: out/venv/Scripts/python scripts/compile_shaders.py --unity "C:/Program Files/Unity/Hub/Editor/2021.3.44f1/Editor/Unity.exe"
Inputs : out/shaders/inventory.json, out/shaders/fixed/ (inventory_shaders.py -> decompile_shaders.py -> fix_decompiled.py)
Outputs: out/shaders/android/android_shaders bundle, out/shaders/compile_report.{json,md}
"""
import argparse, io, json, os, re, shutil, subprocess, tarfile, urllib.request
from collections import defaultdict
from pathlib import Path
import UnityPy

ROOT = Path(__file__).resolve().parents[1]
GPU = {9: "gles3", 18: "vulkan", 4: "d3d11"}
URP_VERSION = "12.1.15"  # the URP that ships with Unity 2021.3.44f1
# Stock URP post-processing shaders that don't decompile cleanly; compiled from the URP package source instead.
FROM_PACKAGE = [f"Hidden/Universal Render Pipeline/{n}" for n in (
    # Every stock URP shader comes from package source: decompiles of the post stack (LUT builders) are suspected of
    # turning the whole camera image black.
    "Blit", "BokehDepthOfField", "FinalPost", "GaussianDepthOfField", "LensFlareDataDriven", "Scaling Setup", "UberPost",
    "Bloom", "CameraMotionBlur", "Debug/DebugReplacement", "Edge Adaptive Spatial Upsampling", "FallbackError",
    "LutBuilderHdr", "LutBuilderLdr", "PaniniProjection", "Sampling", "Stop NaN", "SubpixelMorphologicalAntialiasing")] + [
    # Stock URP 2D light/shadow shaders: decompiles rendered the lit world black on device.
    f"Hidden/{n}" for n in ("Light2D-Point", "Light2D-Shape", "Light2D-Shape-Volumetric", "Light2d-Point-Volumetric",
                            "Shadow2DShadowSprite", "Shadow2DUnshadowGeometry", "Shadow2DUnshadowSprite", "ShadowProjected2D")]


TMP_VERSION = "3.0.6"  # bundled with Unity 2021.3.44f1
TMP_URL = f"https://download.packages.unity.com/com.unity.textmeshpro/-/com.unity.textmeshpro-{TMP_VERSION}.tgz"
SHADER_NAME = re.compile(r'^\s*Shader\s+"([^"]+)"', re.M)


LOW_PRECISION = re.compile(r"\b(?:half|fixed)([1-4](?:x[1-4])?)?\b")


def full_precision(src: str) -> str:
    """half/fixed -> float. Mali runs mediump as real fp16: TMP's clip-rect varying (0.25 / pixelSize, world-space
    canvases) overflows it and the text is clipped away. Desktop GPUs and emulators always use fp32."""
    return LOW_PRECISION.sub(lambda m: "float" + (m.group(1) or ""), src)


def tmp_shader_sources() -> dict:
    """TextMeshPro's own shader + cginc sources, from the package's TMP Essential Resources.unitypackage."""
    tgz = ROOT / "out" / "tools" / "packages" / f"com.unity.textmeshpro-{TMP_VERSION}.tgz"
    if not tgz.exists():
        tgz.parent.mkdir(parents=True, exist_ok=True)
        urllib.request.urlretrieve(TMP_URL, tgz)
    with tarfile.open(tgz) as t:
        inner = t.extractfile("package/Package Resources/TMP Essential Resources.unitypackage").read()
    files, paths = {}, {}
    with tarfile.open(fileobj=io.BytesIO(inner)) as up:  # entries: <guid>/pathname and <guid>/asset
        for m in up.getmembers():
            guid, _, kind = m.name.partition("/")
            if kind in ("pathname", "asset"):
                (paths if kind == "pathname" else files)[guid] = up.extractfile(m).read()
    return {paths[g].decode().splitlines()[0].rsplit("/", 1)[-1]: files[g].decode("utf-8-sig")
            for g in paths if g in files and paths[g].decode().strip().endswith((".shader", ".cginc"))}


def keyword_sets(shader_tree) -> set:
    """Every keyword combination the shipped player shader was compiled with."""
    pf = shader_tree["m_ParsedForm"]
    names = pf["m_KeywordNames"]
    combos = set()
    for sub in pf["m_SubShaders"]:
        for p in sub["m_Passes"]:
            for stage in ("progVertex", "progFragment"):
                for per_platform in p[stage]["m_PlayerSubPrograms"]:
                    for sp in per_platform:
                        combos.add(tuple(sorted(names[k] for k in sp["m_KeywordIndices"])))
    return combos or {()}


def collect_variants(inventory: Path) -> dict:
    first = {}
    for r in json.loads(inventory.read_text(encoding="utf-8")):
        first.setdefault(r["name"], r)
    by_file = defaultdict(list)
    for r in first.values():
        by_file[r["file"]].append(r)
    out = {}
    for f, rows in by_file.items():
        objs = {o.path_id: o for o in UnityPy.load(f).objects if o.type.name == "Shader"}
        for r in rows:
            out[r["name"]] = sorted(keyword_sets(objs[r["path_id"]].read_typetree()))
    return out


def check_bundle(bundle: Path) -> dict:
    res = {}
    for o in UnityPy.load(str(bundle)).objects:
        if o.type.name == "Shader":
            t = o.read_typetree()
            passes = sum(len(ss["m_Passes"]) for ss in t["m_ParsedForm"]["m_SubShaders"])
            # a shader whose variants were all stripped still "builds" but has no passes and draws pink on device
            res[t["m_ParsedForm"]["m_Name"]] = [GPU.get(p, p) for p in t["platforms"]] if passes else []
    return res


def log_errors(log: str) -> dict:
    errs = defaultdict(list)
    for m in re.finditer(r"Shader error in '([^']+)': (.+)", log):
        errs[m.group(1)].append(m.group(2).strip()[:200])
    for m in re.finditer(r"\[ShaderCompileStage\] (?:PARSE|MISSING shader) '([^']+)'(.*)", log):
        errs[m.group(1)].append(m.group(2).strip()[:200] or "missing")
    return errs


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--unity", type=Path, required=True)
    ap.add_argument("--shaders", type=Path, default=Path("out/shaders"))
    ap.add_argument("--project", type=Path, default=Path("out/shaderproj"))
    a = ap.parse_args()
    sh, proj = a.shaders.resolve(), a.project.resolve()

    variants = collect_variants(sh / "inventory.json")
    if not (proj / "Packages" / "manifest.json").exists():  # a default empty project; the stage script sets it up
        print(f"creating the Unity project {proj}")
        subprocess.run([str(a.unity), "-batchmode", "-quit", "-nographics", "-createProject", str(proj),
                        "-logFile", str(sh / "create_project.log")], check=True)
    assets = proj / "Assets"
    shutil.rmtree(assets / "Shaders", ignore_errors=True)
    shutil.rmtree(assets / "Materials", ignore_errors=True)
    shutil.copytree(sh / "fixed", assets / "Shaders")
    for name in FROM_PACKAGE:  # the package copy has the same name; two would make Shader.Find ambiguous
        (assets / "Shaders" / f"{name}.shader").unlink(missing_ok=True)
    # TextMeshPro: original sources instead of the decompiles (text rendered invisible on device).
    tmp_dir = assets / "Shaders" / "TMP"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    for fname, src in tmp_shader_sources().items():
        name = SHADER_NAME.search(src)
        if name and name.group(1) not in variants:
            continue  # only shaders the game uses; cgincs always
        if name:
            (assets / "Shaders" / f"{name.group(1)}.shader").unlink(missing_ok=True)
        (tmp_dir / fname).write_text(full_precision(src), encoding="utf-8")
    print("TMP from source:", sorted(f for f in os.listdir(tmp_dir) if f.endswith(".shader")))
    manifest = proj / "Packages" / "manifest.json"
    m = json.loads(manifest.read_text(encoding="utf-8"))
    m["dependencies"]["com.unity.render-pipelines.universal"] = URP_VERSION
    manifest.write_text(json.dumps(m, indent=2), encoding="utf-8")
    (assets / "Editor").mkdir(parents=True, exist_ok=True)
    shutil.copy(ROOT / "unity_overlay/Editor/ShaderCompileStage.cs", assets / "Editor")
    (assets / "variants.txt").write_text(
        "\n".join(f"{n}\t{' '.join(k)}" for n, ks in sorted(variants.items()) for k in ks), encoding="utf-8")
    print(f"{len(variants)} shaders, {sum(map(len, variants.values()))} keyword sets")

    out_bundle_dir = sh / "android"
    log = sh / "unity_compile.log"
    env = os.environ | {"SHADER_BUNDLE_OUT": str(out_bundle_dir)}
    rc = subprocess.run([str(a.unity), "-batchmode", "-quit", "-nographics", "-projectPath", str(proj),
                         "-buildTarget", "Android", "-executeMethod", "ShaderCompileStage.Run", "-logFile", str(log)],
                        env=env).returncode
    text = log.read_text(errors="ignore") if log.exists() else ""
    errs = log_errors(text)
    bundle = out_bundle_dir / "android_shaders"
    built = check_bundle(bundle) if bundle.exists() else {}
    report = [{"name": n, "keyword_sets": len(variants[n]), "platforms": built.get(n, []),
               "errors": errs.get(n, [])} for n in sorted(variants)]
    (sh / "compile_report.json").write_text(json.dumps(report, indent=1), encoding="utf-8")
    ok = [r for r in report if r["platforms"] and not r["errors"]]
    L = [f"# Android shader compile — exit {rc}", "", f"OK: {len(ok)} / {len(report)}", "",
         "| Shader | Sets | Platforms | Errors |", "|---|---|---|---|"]
    L += [f"| `{r['name']}` | {r['keyword_sets']} | {' '.join(r['platforms'])} | {'; '.join(r['errors'])[:300]} |" for r in report]
    (sh / "compile_report.md").write_text("\n".join(L) + "\n", encoding="utf-8")
    print(f"Unity exit {rc}; OK {len(ok)}/{len(report)}; report {sh / 'compile_report.md'}")


if __name__ == "__main__":
    main()
