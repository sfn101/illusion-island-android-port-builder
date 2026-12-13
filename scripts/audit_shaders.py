"""Static audit of decompiled shaders: find temporaries read before any write in a vert/frag function.

That is the signature of a dropped instruction (e.g. USCSandbox's missing sample_b/ftou emitters left `tmp0` unset and
the world rendered gray). Usage: python scripts/audit_shaders.py [out/shaders/fixed] -> prints shader, line, temp.
"""
import re, sys
from pathlib import Path

FUNC = re.compile(r"^\s*(?:fout|v2f)\s+(?:frag|vert)\s*\(")
ASSIGN = re.compile(r"^\s*(tmp\d+)(?:\.[xyzw]+)?\s*=\s*(.*);")
TMP = re.compile(r"\btmp\d+\b")


def audit(text: str) -> list:
    hits, inside, written, depth = [], False, set(), 0
    for n, line in enumerate(text.splitlines(), 1):
        if FUNC.match(line):
            inside, written, depth = True, set(), 0
        if not inside:
            continue
        depth += line.count("{") - line.count("}")
        if re.match(r"^\s*float4 tmp\d+ = 0;", line):
            continue  # decompiler's zero-init, not a real value
        m = ASSIGN.match(line)
        reads = TMP.findall(m.group(2) if m else line)
        hits += [(n, t) for t in reads if t not in written]
        if m:
            written.add(m.group(1))
        if depth <= 0 and "}" in line:
            inside = False
    return hits


def unfed_inputs(text: str) -> set:
    """Fragment inputs no vertex program writes (a dropped/mis-packed output: GLSL link error, the pass draws pink)."""
    written = {w for b in re.findall(r"v2f vert\(.*?return o;", text, re.S) for w in re.findall(r"\bo\.(\w+)", b)}
    read = {r for b in re.findall(r"fout frag\(.*?return o;", text, re.S) for r in re.findall(r"\binp\.(\w+)", b)}
    return read - written - {"position"}


def main():
    root = Path(sys.argv[1] if len(sys.argv) > 1 else "out/shaders/fixed")
    bad = 0
    for f in sorted(root.rglob("*.shader")):
        text = f.read_text(encoding="utf-8", errors="ignore")
        if unfed := unfed_inputs(text):
            bad += 1
            print(f"{f.relative_to(root)}: fragment reads outputs no vertex writes: {sorted(unfed)}")
        hits = audit(text)
        if hits:
            bad += 1
            print(f"{f.relative_to(root)}: {len(hits)} reads-before-write, first at line {hits[0][0]} ({hits[0][1]})")
    print(f"{bad} shaders with reads of unset temporaries")


if __name__ == "__main__":
    main()
