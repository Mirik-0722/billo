"""Export one node of a decoded .fig canvas (and its children) as a standalone SVG.

    python3 fig2svg.py canvas.json "NODE_ID" out.svg

Supports what the Billo illustrations use: frames/groups (with clipping),
solid fills and strokes (Figma's outlined stroke geometry), vector paths,
ellipses, rectangles with radii, boolean results and simple one-line text.
"""
import base64, collections, html, json, struct, sys

m = json.load(open(sys.argv[1])); node_id = sys.argv[2]; out = sys.argv[3]
N = m["nodeChanges"]; blobs = [base64.b64decode(b["bytes"]) for b in m.get("blobs", [])]
gid = lambda g: f'{g["sessionID"]}:{g["localID"]}'
by = {gid(n["guid"]): n for n in N}
ch = collections.defaultdict(list)
for n in N:
    if "parentIndex" in n:
        ch[gid(n["parentIndex"]["guid"])].append(n)
for k in ch:
    ch[k].sort(key=lambda n: n["parentIndex"]["position"])
WEIGHT = {"Regular": 400, "Medium": 500, "Semi Bold": 600, "SemiBold": 600, "Bold": 700}
clip_seq = [0]
unsupported = collections.Counter()


def num(v):
    return ("%.3f" % v).rstrip("0").rstrip(".")


def color(paints):
    for p in reversed(paints or []):
        if p.get("visible", True) is False:
            continue
        if p["type"] != "SOLID":
            unsupported["paint:" + p["type"]] += 1
            continue
        c = p["color"]
        op = c.get("a", 1) * p.get("opacity", 1)
        hexc = "#%02X%02X%02X" % (round(c["r"] * 255), round(c["g"] * 255), round(c["b"] * 255))
        return hexc, op
    return None, 1


def path_d(blob):
    b = blobs[blob]; i = 0; d = []
    while i < len(b):
        c = b[i]; i += 1; k = {0: 0, 1: 2, 2: 2, 3: 4, 4: 6}.get(c)
        if k is None:
            break
        v = struct.unpack_from("<%df" % k, b, i); i += 4 * k
        d.append("ZMLQC"[c] + " ".join(num(x) for x in v))
    return "".join(d)


def paint_attr(name, paints):
    c, op = color(paints)
    if not c:
        return None
    return f'{name}="{c}"' + (f' {name}-opacity="{num(op)}"' if op < 1 else "")


def mtx(t):
    return "matrix(%s %s %s %s %s %s)" % tuple(num(t[k]) for k in ("m00", "m10", "m01", "m11", "m02", "m12"))


def render(n, top=False):
    if n.get("visible", True) is False:
        return ""
    t = n.get("transform", {})
    w, h = n.get("size", {}).get("x", 0), n.get("size", {}).get("y", 0)
    attrs = [] if top else [f'transform="{mtx(t)}"']
    if n.get("opacity", 1) < 1:
        attrs.append(f'opacity="{num(n["opacity"])}"')
    typ = n["type"]
    parts = []
    if typ == "TEXT":
        c, op = color(n.get("fillPaints"))
        fn = n.get("fontName", {})
        size = n.get("fontSize", 14)
        text = html.escape(n.get("textData", {}).get("characters", ""))
        anchor, x = "start", 0
        if n.get("textAlignHorizontal") == "CENTER":
            anchor, x = "middle", w / 2
        elif n.get("textAlignHorizontal") == "RIGHT":
            anchor, x = "end", w
        return (f'<text {" ".join(attrs)} x="{num(x)}" y="{num(size * 0.95)}" text-anchor="{anchor}" '
                f'font-family="Billo Inter, Inter, Arial, sans-serif" font-size="{num(size)}" '
                f'font-weight="{WEIGHT.get(fn.get("style"), 400)}" fill="{c or "#000"}"'
                + (f' fill-opacity="{num(op)}"' if op < 1 else "") + f'>{text}</text>')
    fill = paint_attr("fill", n.get("fillPaints"))
    stroke = paint_attr("fill", n.get("strokePaints"))
    if typ in ("FRAME", "GROUP", "SECTION", "INSTANCE", "COMPONENT"):
        if fill and typ != "GROUP":
            r = n.get("cornerRadius", 0)
            parts.append(f'<rect width="{num(w)}" height="{num(h)}" rx="{num(r)}" {fill}/>')
        inner = "".join(render(c) for c in ch[gid(n["guid"])])
        if typ == "FRAME" and not n.get("frameMaskDisabled", False) and not top:
            clip_seq[0] += 1
            cid = f"c{clip_seq[0]}"
            r = n.get("cornerRadius", 0)
            parts.append(f'<clipPath id="{cid}"><rect width="{num(w)}" height="{num(h)}" rx="{num(r)}"/></clipPath>'
                         f'<g clip-path="url(#{cid})">{inner}</g>')
        else:
            parts.append(inner)
    else:
        for g in n.get("fillGeometry") or []:
            if fill:
                rule = ' fill-rule="evenodd"' if g.get("windingRule") == "ODD" else ""
                parts.append(f'<path d="{path_d(g["commandsBlob"])}" {fill}{rule}/>')
        for g in n.get("strokeGeometry") or []:
            if stroke:
                parts.append(f'<path d="{path_d(g["commandsBlob"])}" {stroke}/>')
        if not (n.get("fillGeometry") or n.get("strokeGeometry")):
            unsupported["nogeom:" + typ] += 1
        parts += [render(c) for c in ch[gid(n["guid"])]]
    if n.get("effects"):
        unsupported["effects"] += 1
    return f'<g {" ".join(attrs)}>{"".join(parts)}</g>' if attrs else "".join(parts)


root = by[node_id]
w, h = root["size"]["x"], root["size"]["y"]
svg = (f'<svg xmlns="http://www.w3.org/2000/svg" width="{num(w)}" height="{num(h)}" viewBox="0 0 {num(w)} {num(h)}" '
       f'role="img">{render(root, top=True)}</svg>\n')
open(out, "w").write(svg)
print(out, len(svg), "bytes", dict(unsupported) or "")
