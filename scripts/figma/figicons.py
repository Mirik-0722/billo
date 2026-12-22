"""Extract line icons (small frames made only of stroked vectors) from a decoded .fig into an SVG sprite."""
import base64, collections, json, struct, sys
m = json.load(open(sys.argv[1])); out = sys.argv[2]
N = m["nodeChanges"]; blobs = [base64.b64decode(b["bytes"]) for b in m.get("blobs", [])]
gid = lambda g: f'{g["sessionID"]}:{g["localID"]}'
ch = collections.defaultdict(list)
for n in N:
    if "parentIndex" in n: ch[gid(n["parentIndex"]["guid"])].append(n)
def path_d(blob):
    b = blobs[blob]; i = 0; d = []
    while i < len(b):
        c = b[i]; i += 1; k = {0: 0, 1: 2, 2: 2, 3: 4, 4: 6}.get(c)
        if k is None: break
        v = struct.unpack_from("<%df" % k, b, i); i += 4 * k
        d.append("ZMLQC"[c] + " ".join(("%.3f" % x).rstrip("0").rstrip(".") for x in v))
    return "".join(d)
icons = {}
for n in N:
    if n["type"] != "FRAME" or not n.get("visible", True): continue
    s = n.get("size", {}); w, h = s.get("x", 0), s.get("y", 0)
    kids = [c for c in ch[gid(n["guid"])] if c.get("visible", True)]
    if not kids or w > 30 or abs(w - h) > 0.5: continue
    if not all(c["type"] in ("VECTOR", "ELLIPSE", "LINE", "BOOLEAN_OPERATION") and c.get("strokeGeometry") for c in kids): continue
    name = n["name"].strip().lower().replace(" ", "-")
    parts = []
    for c in kids:
        t = c["transform"]
        mtx = "matrix(%g %g %g %g %g %g)" % (t["m00"], t["m10"], t["m01"], t["m11"], t["m02"], t["m12"])
        for g in c["strokeGeometry"]:
            parts.append(f'<path transform="{mtx}" d="{path_d(g["commandsBlob"])}"/>')
    # Normalise to a 24 unit grid so every icon scales the same way.
    k = 24 / w
    body = f'<g transform="scale({k:g})">' + "".join(parts) + "</g>"
    cur = icons.get(name)
    if cur is None or (cur[0] not in (19, 20) and w in (19, 20)):
        icons[name] = (w, body)
with open(out, "w") as f:
    f.write('<svg xmlns="http://www.w3.org/2000/svg">\n')
    for name in sorted(icons):
        f.write(f'<symbol id="{name}" viewBox="0 0 24 24" fill="currentColor">{icons[name][1]}</symbol>\n')
    f.write("</svg>\n")
print(len(icons), sorted((k, v[0]) for k, v in icons.items()))
