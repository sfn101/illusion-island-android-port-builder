"""Transcode BCn textures in retargeted Android bundles to ASTC, in place.

Mali (RG505) and most phone GPUs cannot sample BCn; Unity would decompress those to RGBA32 on the CPU at load.
Each bundle's .resS stream file is rebuilt so the BCn bytes are dropped; every object streaming from it (textures and
meshes) gets its new offset. A state file skips bundles already done, so incremental builds stay fast.

Usage: out/venv/Scripts/python.exe scripts/astc_bundles.py <device aa dir> --block 6 --large-block 8
Needs UnityPy (with texture2ddecoder and astc-encoder-py), which the project venv has.
"""
import argparse, json, os, sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

BC = {10: "DXT1", 12: "DXT5", 26: "BC4", 27: "BC5", 25: "BC7", 28: "DXT1Crunched", 29: "DXT5Crunched"}
ASTC = {4: 48, 5: 49, 6: 50, 8: 51, 10: 52, 12: 53}  # Unity 2021 TextureFormat.ASTC_NxN (alpha included)
ALIGN = 16
# every type that can stream from a .resS; all of them must get new offsets when the file is repacked
STREAMED = {"Texture2D", "Mesh", "Cubemap", "Texture2DArray", "Texture3D", "CubemapArray", "SparseTexture"}
QUALITY = 60  # astcenc "medium"; UnityPy's default is 100 (exhaustive), far too slow for thousands of atlases


def pick_block(w: int, h: int, block: int, large_block: int, large_min: int) -> int:
    return large_block if max(w, h) >= large_min else block


def pack(chunks):
    """Concatenate byte chunks with ALIGN padding; returns (data, offsets)."""
    out, offs = bytearray(), []
    for c in chunks:
        out += b"\0" * (-len(out) % ALIGN)
        offs.append(len(out))
        out += c
    return bytes(out), offs


def encode(img, w, h, mips, b):
    from UnityPy.export import Texture2DConverter as C
    data = bytearray()
    for i in range(mips):
        mw, mh = max(1, w >> i), max(1, h >> i)
        lvl = img if i == 0 else img.resize((mw, mh), C.Image.Resampling.BICUBIC)
        data += C.image_to_texture2d(lvl, ASTC[b], flip=False)[0]
    return bytes(data)


def transcode(path: str, block: int, large_block: int, large_min: int) -> tuple:
    import UnityPy, astc_encoder
    from UnityPy.export import Texture2DConverter as C
    from UnityPy.streams import EndianBinaryReader
    ctx = {}
    def context(bs, hdr=False):
        if bs not in ctx:
            cfg = astc_encoder.ASTCConfig(astc_encoder.ASTCProfile.LDR, *bs, block_z=1, quality=QUALITY,
                                          flags=astc_encoder.ASTCConfigFlags.USE_DECODE_UNORM8)
            ctx[bs] = astc_encoder.ASTCContext(cfg)
        return ctx[bs]
    C.get_astc_context = context

    env = UnityPy.load(Path(path).read_bytes())  # from bytes: a mapped file could not be replaced on Windows
    bundle = path.endswith(".bundle")  # else a player data file (.assets) with its own <name>.resS beside it
    files = env.file.files if bundle else {}
    own_ress = Path(path).name + ".resS"
    streams = {}  # resS name -> [(offset, obj, tree)]
    texs = []
    for o in env.objects:
        if o.type.name not in STREAMED:
            continue
        tt = o.read_typetree()
        sd = tt.get("m_StreamData")
        if sd and sd["size"]:
            name = sd["path"].rsplit("/", 1)[-1]
            if name in files or (not bundle and name == own_ress):
                streams.setdefault(name, []).append((sd["offset"], o, tt))
            elif o.type.name == "Texture2D" and tt["m_TextureFormat"] in BC:
                return path, 0, f"stream file {name} is not this file's own"
        elif o.type.name == "Texture2D" and tt["m_TextureFormat"] in BC:
            texs.append((o, tt))  # inline image data
    todo = sum(1 for s in streams.values() for _, o, tt in s if o.type.name == "Texture2D" and tt["m_TextureFormat"] in BC)
    if not todo and not texs:
        return path, 0, None

    def convert(tt, raw):
        w, h, mips = tt["m_Width"], tt["m_Height"], max(1, tt.get("m_MipCount", 1))
        img = C.parse_image_data(raw, w, h, tt["m_TextureFormat"], (2021, 3, 44, 1), 13, None, flip=False)
        b = pick_block(w, h, block, large_block, large_min)
        tt["m_TextureFormat"] = ASTC[b]
        data = encode(img, w, h, mips, b)
        tt["m_CompleteImageSize"] = len(data)
        return data

    n = 0
    for o, tt in texs:
        tt["image data"] = convert(tt, bytes(tt["image data"]))
        o.save_typetree(tt)
        n += 1
    for name, entries in streams.items():
        old = files[name].bytes if bundle else (Path(path).parent / name).read_bytes()
        chunks = []
        for off, o, tt in sorted(entries, key=lambda e: e[0]):
            raw = old[off:off + tt["m_StreamData"]["size"]]
            if o.type.name == "Texture2D" and tt["m_TextureFormat"] in BC:
                raw = convert(tt, raw)
                n += 1
            chunks.append(raw)
        data, offs = pack(chunks)
        for (off, o, tt), new_off, c in zip(sorted(entries, key=lambda e: e[0]), offs, chunks):
            tt["m_StreamData"]["offset"], tt["m_StreamData"]["size"] = new_off, len(c)
            o.save_typetree(tt)
        if bundle:
            new = EndianBinaryReader(data)
            new.flags = files[name].flags  # the bundle node flags travel with the file object
            files[name] = new
        else:
            (Path(path).parent / name).write_bytes(data)
    tmp = path + ".astc.tmp"
    Path(tmp).write_bytes(env.file.save(packer="lz4") if bundle else env.file.save())
    os.replace(tmp, path)
    return path, n, None


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("aa", type=Path)
    ap.add_argument("--block", type=int, default=6)
    ap.add_argument("--large-block", type=int, default=8)
    ap.add_argument("--large-min", type=int, default=2048, help="textures this many px or more use --large-block")
    ap.add_argument("--jobs", type=int, default=max(1, (os.cpu_count() or 2) - 2), help="leave cores for the emulator")
    ap.add_argument("--limit", type=int, help="test run: only this many bundles")
    a = ap.parse_args()
    state_file = a.aa.parent / "astc_state.json"
    params = f"{a.block}/{a.large_block}/{a.large_min}/{QUALITY}"
    state = json.loads(state_file.read_text()) if state_file.exists() else {}
    if state.get("_params") != params:
        state = {"_params": params}  # shortcut: a param change forces a full re-run only if bundles are re-retargeted
    def stamp(p):
        st = p.stat()
        return f"{st.st_size}:{st.st_mtime_ns}"
    files = sorted(a.aa.rglob("*.bundle")) or sorted(a.aa.glob("*.assets"))  # an aa tree, or the player Data dir
    todo = [p for p in files if state.get(p.relative_to(a.aa).as_posix()) != stamp(p)]
    if a.limit:
        todo = todo[:a.limit]
    print(f"astc: {len(todo)} bundles to check")
    done = errs = 0
    with ProcessPoolExecutor(a.jobs) as pool:
        futs = [pool.submit(transcode, str(p), a.block, a.large_block, a.large_min) for p in todo]
        for i, f in enumerate(futs, 1):
            try:
                path, n, err = f.result()
            except Exception as e:  # keep going; the bundle stays BCn and works, just slower on device
                print(f"astc: FAIL {todo[i - 1].name}: {e!r}", file=sys.stderr)
                errs += 1
                continue
            if err:
                print(f"astc: skip {Path(path).name}: {err}", file=sys.stderr)
                errs += 1
                continue
            done += n
            p = Path(path)
            state[p.relative_to(a.aa).as_posix()] = stamp(p)
            if i % 25 == 0:  # often enough for the GUI progress bar
                print(f"astc: {i}/{len(todo)} bundles, {done} textures")
            if i % 200 == 0:
                state_file.write_text(json.dumps(state))
    state_file.write_text(json.dumps(state))
    print(f"astc: {done} textures transcoded, {errs} bundles left as BCn")


if __name__ == "__main__":
    main()
