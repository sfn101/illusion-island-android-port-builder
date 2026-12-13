"""Make USCSandbox output compile for GLES3: mechanical fixes only.

1. Re-declare variables USCSandbox left commented out (its UnityPerMaterial CBUFFER block).
2. Drop declarations Unity already provides (read from the Editor's UnityShaderVariables.cginc) and
   guard the rest with #ifndef so a uniform declared by both vertex and pixel stages is defined once.
3. Zero-initialise decompiler temporaries (`float4 tmp0;`): GLES rejects possibly-uninitialised reads.

Usage: python scripts/fix_decompiled.py --cgincludes "<Editor>/Data/CGIncludes" [--src out/shaders/decompiled] [--dst out/shaders/fixed]
"""
import argparse, re, shutil
from pathlib import Path

DECL = re.compile(r"^(\s*)(?:// )?((?:uniform\s+)?(?:float|half|fixed|int|uint|bool)[1-4]?(?:x[1-4])?)\s+(\w+)(\[\d+\])?;(.*)$")
TMP = re.compile(r"^(\s*)((?:float|half|int|uint|bool)[1-4]?(?:x[1-4])?)\s+(tmp\d+);\s*$")


def unity_builtins(cgincludes: Path) -> set:
    names = set()
    for f in ("UnityShaderVariables.cginc", "UnityInstancing.cginc"):
        p = cgincludes / f
        if p.exists():
            names |= set(re.findall(r"^\s*(?:uniform\s+)?(?:CBUFFER_START\(\w+\)\s*)?(?:float|half|fixed|int)\w*\s+(\w+)\s*(?:\[|;)", p.read_text(errors="ignore"), re.M))
    return names


def fix_text(text: str, builtins: set) -> str:
    out, in_prog, depth = [], False, 0
    for line in text.splitlines():
        s = line.strip()
        if s in ("CGPROGRAM", "HLSLPROGRAM"):
            in_prog, depth = True, 0
        elif s in ("ENDCG", "ENDHLSL"):
            in_prog = False
        elif in_prog and depth == 0 and (m := DECL.match(line)):
            ind, name = m.group(1), m.group(3)
            if name in builtins:
                line = f"{ind}// removed builtin: {s.lstrip('/ ')}"
            else:
                # Vertex and pixel stages are separate #if chains with different conditions, so the same
                # uniform can be active twice in one variant; a guard keeps whichever comes first.
                g = f"USCS_DECL_{name}"
                line = f"{ind}#ifndef {g}\n{ind}#define {g}\n{ind}{m.group(2)} {name}{m.group(4) or ''};{m.group(5)}\n{ind}#endif"
        elif in_prog and depth > 0 and (m := TMP.match(line)):
            line = f"{m.group(1)}{m.group(2)} {m.group(3)} = 0;"
        if in_prog:
            depth += line.count("{") - line.count("}") if "//" not in line else line.split("//")[0].count("{") - line.split("//")[0].count("}")
        out.append(line)
    return drop_empty_subshaders(drop_unread_outputs(fix_packed("\n".join(out) + "\n")))


def drop_unread_outputs(text: str) -> str:
    """fxc strips pixel inputs the pixel shader never reads, so the GLSL fragment stage lacks varyings the vertex stage
    still writes; strict GLES drivers (MuMu) refuse to link that ("FRAGMENT does not consume all varyings") and the
    pass draws pink. Per program block, drop v2f fields no fragment reads, and their writes."""
    def fix_block(m):
        block = m.group(0)
        read = set(re.findall(r"\binp\.(\w+)", block))
        if "fout frag" not in block:
            return block
        def fix_struct(s):
            fields = s.group(0)
            for name in re.findall(r"^\s*\w+\s+(\w+)\s*:\s*(?:TEXCOORD|COLOR)\w*;", fields, re.M):
                if name not in read:
                    unread.add(name)
                    fields = re.sub(rf"^[ \t]*\w+\s+{name}\s*:\s*(?:TEXCOORD|COLOR)\w*;[ \t]*\n", "", fields, flags=re.M)
            return fields
        unread = set()
        block = re.sub(r"struct v2f\s*\{.*?\};", fix_struct, block, flags=re.S)
        for name in unread:
            block = re.sub(rf"\bo\.{name}(?:\.\w+)?\s*=[^;]*;[ \t]*", "", block)
        return block
    return re.sub(r"(?:CG|HLSL)PROGRAM.*?END(?:CG|HLSL)", fix_block, text, flags=re.S)


def drop_empty_subshaders(text: str) -> str:
    """USCSandbox leaves a SubShader whose programs it did not export (e.g. the SM4.5 one) as passes without code.
    Unity treats a code-less pass as fixed-function (flat white) and picks it first on GLES: the player trail drew as a
    white square. Drop such SubShaders when another one in the shader has code."""
    head, *subs = text.split("\n    SubShader {")
    keep = [s for i, s in enumerate(subs) if "PROGRAM" in s or i == len(subs) - 1]
    return "\n    SubShader {".join([head, *keep]) if any("PROGRAM" in s for s in keep) else text


FIELD = re.compile(r"\b(?:float|half)([234]?)\s+(\w+)\s*:\s*(?:TEXCOORD|COLOR)\w*")


def fix_packed(text: str) -> str:
    """DX packs two outputs into one register (TEXCOORD1.xyz + TEXCOORD5.w); USCSandbox then writes the whole register
    to the second (`o.texcoord5 = tmp0;`) and never writes the first, which the fragment reads -> GLSL link error, pink.
    Split the write back between the pair (the partner is the field declared just before it in v2f)."""
    def fix_vert(m):
        body = m.group(0)
        fields = FIELD.findall(text[:m.start()].rsplit("struct v2f", 1)[-1])
        width = {n: int(w or 1) for w, n in fields}
        order = [n for _, n in fields]
        for x, reg in re.findall(r"\bo\.(\w+)\s*=\s*(tmp\d+)\s*;", body):
            i = order.index(x) if x in order else 0
            y = order[i - 1] if i > 0 else None
            if y and width[x] < 4 and width[y] + width[x] == 4 and not re.search(rf"\bo\.{y}\b", body):
                body = body.replace(f"o.{x} = {reg};", f"o.{y} = {reg}.{'xyzw'[:width[y]]}; o.{x} = {reg}.{'xyzw'[width[y]:]};")
        return body
    return re.sub(r"v2f vert\(appdata v\)\s*\{.*?\breturn o;", fix_vert, text, flags=re.S)


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--cgincludes", type=Path, required=True)
    ap.add_argument("--src", type=Path, default=Path("out/shaders/decompiled"))
    ap.add_argument("--dst", type=Path, default=Path("out/shaders/fixed"))
    a = ap.parse_args()
    builtins = unity_builtins(a.cgincludes)
    if not builtins:
        raise SystemExit(f"No built-in variables found under {a.cgincludes}")
    shutil.rmtree(a.dst, ignore_errors=True)
    n = 0
    for f in a.src.rglob("*.shader"):
        d = a.dst / f.relative_to(a.src)
        d.parent.mkdir(parents=True, exist_ok=True)
        d.write_text(fix_text(f.read_text(encoding="utf-8", errors="ignore"), builtins), encoding="utf-8")
        n += 1
    print(f"fixed {n} shaders -> {a.dst} ({len(builtins)} Unity built-ins known)")


if __name__ == "__main__":
    main()
