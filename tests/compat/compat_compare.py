"""Compare two compat_run.py reports (e.g. Blender 4.4 vs 5.3) and their exported files.

    python tests/compat/compat_compare.py <out dir A> <out dir B>

P3Ds are compared by content (every LOD's points, normals, faces, UVs, textures, tags; selection / tag order and the
order of #SharpEdges# pairs ignored), RTMs by frames and matrices, other files byte for byte.
"""
import json
import os
import struct
import sys

import numpy as np


# ---------------------------------------------------------------------------------------------- P3D (MLOD)
def read_p3d(path):
    d = open(path, "rb").read()
    if d[:4] != b"MLOD":
        raise ValueError("not an MLOD P3D")
    _ver, nl = struct.unpack_from("<II", d, 4)
    o = 12
    lods = []

    def asciiz(o):
        e = d.index(b"\0", o)
        return d[o:e].decode("latin1"), e + 1

    for _ in range(nl):
        o += 4
        _maj, _min, np_, nn, nf, flags = struct.unpack_from("<6I", d, o)
        o += 24
        pts = np.frombuffer(d, dtype=np.dtype([("p", "<f4", 3), ("f", "<u4")]), count=np_, offset=o)
        o += 16 * np_
        nrm = np.frombuffer(d, dtype="<f4", count=3 * nn, offset=o).reshape(-1, 3)
        o += 12 * nn
        faces = []
        for _f in range(nf):
            nv = struct.unpack_from("<I", d, o)[0]
            o += 4
            vs = [struct.unpack_from("<iiff", d, o + 16 * k) for k in range(4)]
            o += 64
            ff = struct.unpack_from("<I", d, o)[0]
            o += 4
            tex, o = asciiz(o)
            mat, o = asciiz(o)
            faces.append((nv, tuple(vs[:nv]), ff, tex, mat))
        o += 4                                                       # TAGG
        tags = {}
        while True:
            o += 1
            name, o = asciiz(o)
            size = struct.unpack_from("<I", d, o)[0]
            o += 4
            data = d[o:o + size]
            o += size
            if name == "#EndOfFile#":
                break
            key, n = name, 2
            while key in tags:
                key = "%s[%d]" % (name, n)
                n += 1
            tags[key] = data
        res = struct.unpack_from("<f", d, o)[0]
        o += 4
        lods.append(dict(flags=flags, pts=pts, nrm=nrm, faces=faces, tags=tags, res=res))
    return lods


def compare_p3d(a, b):
    la, lb = read_p3d(a), read_p3d(b)
    out = []
    if len(la) != len(lb):
        out.append("LOD count %d vs %d" % (len(la), len(lb)))
    for i, (x, y) in enumerate(zip(la, lb)):
        issues = []
        if x["res"] != y["res"] or x["flags"] != y["flags"]:
            issues.append("resolution/flags differ")
        if (len(x["pts"]), len(x["nrm"]), len(x["faces"])) != (len(y["pts"]), len(y["nrm"]), len(y["faces"])):
            issues.append("counts %s vs %s" % ((len(x["pts"]), len(x["nrm"]), len(x["faces"])),
                                               (len(y["pts"]), len(y["nrm"]), len(y["faces"]))))
        else:
            if len(x["pts"]) and float(np.abs(x["pts"]["p"] - y["pts"]["p"]).max()) > 0:
                issues.append("points differ by up to %.3g" % float(np.abs(x["pts"]["p"] - y["pts"]["p"]).max()))
            if len(x["pts"]) and not np.array_equal(x["pts"]["f"], y["pts"]["f"]):
                issues.append("point flags differ")
            if len(x["nrm"]) and float(np.abs(x["nrm"] - y["nrm"]).max()) > 0:
                issues.append("normals differ by up to %.3g" % float(np.abs(x["nrm"] - y["nrm"]).max()))
            nf = sum(1 for p, q in zip(x["faces"], y["faces"]) if p != q)
            if nf:
                issues.append("%d faces differ (indices / UV / flags / texture / material)" % nf)
        ka, kb = set(x["tags"]), set(y["tags"])
        if ka != kb:
            issues.append("tags only in A %s, only in B %s" % (sorted(ka - kb)[:6], sorted(kb - ka)[:6]))
        for k in sorted(ka & kb):
            if x["tags"][k] == y["tags"][k]:
                continue
            if k.startswith("#SharpEdges#"):
                ea = {tuple(sorted(e)) for e in np.frombuffer(x["tags"][k], "<u4").reshape(-1, 2).tolist()}
                eb = {tuple(sorted(e)) for e in np.frombuffer(y["tags"][k], "<u4").reshape(-1, 2).tolist()}
                if ea != eb:
                    issues.append("#SharpEdges# differ (%d pairs)" % len(ea ^ eb))
            else:
                issues.append("tag %s differs" % k)
        if issues:
            out.append("LOD %d (res %g): %s" % (i, x["res"], "; ".join(issues[:6])))
    return out


# ---------------------------------------------------------------------------------------------- RTM
def read_rtm(path):
    d = open(path, "rb").read()
    o = d.find(b"RTM_0101")
    if o < 0:
        raise ValueError("no RTM_0101 block")
    o += 8
    motion = struct.unpack_from("<3f", d, o)
    nframes, nbones = struct.unpack_from("<2i", d, o + 12)
    o += 20
    bones = [d[o + 32 * i:o + 32 * (i + 1)].split(b"\0")[0].decode("latin1").lower() for i in range(nbones)]
    o += 32 * nbones
    frames = []
    for _ in range(nframes):
        phase = struct.unpack_from("<f", d, o)[0]
        o += 4
        mats = {}
        for _b in range(nbones):
            name = d[o:o + 32].split(b"\0")[0].decode("latin1").lower()
            mats[name] = np.frombuffer(d, "<f4", 12, o + 32)
            o += 32 + 48
        frames.append((phase, mats))
    return motion, bones, frames, d[:d.find(b"RTM_0101")]


def compare_rtm(a, b):
    ma, ba, fa, ea = read_rtm(a)
    mb, bb, fb, eb = read_rtm(b)
    out = []
    if ma != mb:
        out.append("motion %s vs %s" % (ma, mb))
    if sorted(ba) != sorted(bb):
        out.append("bone lists differ")
    if len(fa) != len(fb):
        out.append("frames %d vs %d" % (len(fa), len(fb)))
    if ea != eb:
        out.append("MDAT event block differs")
    worst = max((float(np.abs(x[1][k] - y[1][k]).max()) for x, y in zip(fa, fb) for k in set(x[1]) & set(y[1])), default=0)
    phase = max((abs(x[0] - y[0]) for x, y in zip(fa, fb)), default=0)
    if worst > 0 or phase > 0:
        out.append("matrices differ by up to %.2g, phases by %.2g" % (worst, phase))
    return out


# ---------------------------------------------------------------------------------------------- reports
def diff_paths(a, b, path="", out=None, limit=12):
    out = [] if out is None else out
    if len(out) >= limit:
        return out
    if isinstance(a, dict) and isinstance(b, dict):
        for k in sorted(set(a) | set(b)):
            if k not in a or k not in b:
                out.append("%s/%s only in %s" % (path, k, "A" if k in a else "B"))
            elif a[k] != b[k]:
                diff_paths(a[k], b[k], "%s/%s" % (path, k), out, limit)
    elif a != b:
        out.append("%s: %s -> %s" % (path, str(a)[:70], str(b)[:70]))
    return out


def main(da, db):
    ra = json.load(open(os.path.join(da, "report.json")))
    rb = json.load(open(os.path.join(db, "report.json")))
    print("A: Blender %s  (%s)\nB: Blender %s  (%s)\n" % (ra["blender"], da, rb["blender"], db))
    same = 0
    for name in sorted(set(ra["tests"]) | set(rb["tests"])):
        ta, tb = ra["tests"].get(name), rb["tests"].get(name)
        if ta is None or tb is None:
            print("%-50s only in %s" % (name, "A" if ta else "B"))
            continue
        lines = []
        if ta["status"] != tb["status"]:
            lines.append("status: A %s | B %s %s" % (ta["status"], tb["status"], tb.get("where", "")))
        for k in sorted((set(ta) | set(tb)) - {"status", "fp", "where"}):
            if ta.get(k) != tb.get(k) and not k.startswith("file"):
                lines.append("%s: A %s | B %s" % (k, str(ta.get(k))[:80], str(tb.get(k))[:80]))
        if ta.get("fp") != tb.get("fp"):
            lines += ["fp " + p for p in diff_paths(ta.get("fp"), tb.get("fp"))]
        if lines:
            print("%-50s DIFFERS" % name)
            for l in lines:
                print("    " + l)
        else:
            same += 1
    print("\n%d tests identical" % same)
    print("\nexported files:")
    for f in sorted(os.listdir(os.path.join(da, "files"))):
        pa, pb = os.path.join(da, "files", f), os.path.join(db, "files", f)
        if not os.path.isfile(pb):
            print("  %-34s missing in B" % f)
            continue
        if open(pa, "rb").read() == open(pb, "rb").read():
            print("  %-34s byte-identical" % f)
            continue
        try:
            if f.endswith(".p3d"):
                res = compare_p3d(pa, pb)
            elif f.endswith(".rtm"):
                res = compare_rtm(pa, pb)
            else:
                res = ["bytes differ"]
        except Exception as e:
            res = ["could not compare: %r" % e]
        print("  %-34s %s" % (f, "same content (byte order only)" if not res else "DIFFERS: " + " | ".join(res[:4])))


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
