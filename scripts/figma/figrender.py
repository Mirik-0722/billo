"""Render each top-level Figma frame of a decoded .fig canvas into a standalone HTML file."""
import base64
import collections
import html
import json
import os
import struct
import sys

m = json.load(open(sys.argv[1]))
out_dir = sys.argv[2]
os.makedirs(out_dir, exist_ok=True)
N = m["nodeChanges"]
blobs = [base64.b64decode(b["bytes"]) for b in m.get("blobs", [])]
gid = lambda g: f'{g["sessionID"]}:{g["localID"]}'
children = collections.defaultdict(list)
for n in N:
    if "parentIndex" in n:
        children[gid(n["parentIndex"]["guid"])].append(n)
for k in children:
    children[k].sort(key=lambda n: n["parentIndex"]["position"])

WEIGHT = {"Regular": 400, "Medium": 500, "Semi Bold": 600, "SemiBold": 600, "Bold": 700}


def rgba(c, op=1.0):
    return "rgba(%d,%d,%d,%.3f)" % (round(c["r"] * 255), round(c["g"] * 255), round(c["b"] * 255), c.get("a", 1) * op)


def solid(paints):
    for p in reversed(paints or []):
        if p.get("visible", True) and p["type"] == "SOLID":
            return rgba(p["color"], p.get("opacity", 1))
    return None


def path_d(blob):
    b = blobs[blob]
    i, d = 0, []
    while i < len(b):
        cmd = b[i]
        i += 1
        n = {0: 0, 1: 2, 2: 2, 3: 4, 4: 6}.get(cmd)
        if n is None:
            break
        vals = struct.unpack_from("<%df" % n, b, i)
        i += 4 * n
        d.append("ZMLQC"[cmd] + " ".join("%.2f" % v for v in vals))
    return " ".join(d)


def render(n, top=False):
    if not n.get("visible", True):
        return ""
    t = n.get("transform", {})
    w, h = n.get("size", {}).get("x", 0), n.get("size", {}).get("y", 0)
    style = [f"width:{w}px", f"height:{h}px"]
    if not top:
        style.append("position:absolute;left:0;top:0;transform-origin:0 0;transform:matrix(%s,%s,%s,%s,%s,%s)"
                     % (t["m00"], t["m10"], t["m01"], t["m11"], t["m02"], t["m12"]))
    else:
        style.append("position:relative")
    if n.get("opacity", 1) < 1:
        style.append(f"opacity:{n['opacity']}")
    typ = n["type"]
    inner = ""
    if typ == "TEXT":
        fn = n.get("fontName", {})
        col = solid(n.get("fillPaints")) or "#000"
        lh = n.get("lineHeight", {})
        lh_css = f"{lh['value']}%" if lh.get("units") == "PERCENT" else (f"{lh['value']}px" if lh.get("units") == "PIXELS" else "normal")
        if lh.get("units") == "PERCENT" and lh.get("value") == 100:
            lh_css = "normal"
        align = {"CENTER": "center", "RIGHT": "right", "JUSTIFIED": "justify"}.get(n.get("textAlignHorizontal"), "left")
        style += [f"font-family:Inter,-apple-system,'Helvetica Neue',Arial,sans-serif", f"font-size:{n.get('fontSize', 14)}px",
                  f"font-weight:{WEIGHT.get(fn.get('style'), 400)}", f"color:{col}", f"line-height:{lh_css}",
                  f"text-align:{align}", "white-space:pre-wrap", "overflow:visible"]
        inner = html.escape(n.get("textData", {}).get("characters", ""))
        return f'<div style="{";".join(style)}">{inner}</div>'
    if typ in ("VECTOR", "BOOLEAN_OPERATION", "STAR", "LINE", "REGULAR_POLYGON") or (typ == "ELLIPSE"):
        paths = []
        fc = solid(n.get("fillPaints"))
        sc = solid(n.get("strokePaints"))
        for g in n.get("fillGeometry") or []:
            if fc:
                rule = "evenodd" if g.get("windingRule") == "ODD" else "nonzero"
                paths.append(f'<path d="{path_d(g["commandsBlob"])}" fill="{fc}" fill-rule="{rule}"/>')
        for g in n.get("strokeGeometry") or []:
            if sc:
                paths.append(f'<path d="{path_d(g["commandsBlob"])}" fill="{sc}"/>')
        style.append("overflow:visible")
        return (f'<svg style="{";".join(style)}" width="{max(w, 0.01)}" height="{max(h, 0.01)}" '
                f'viewBox="0 0 {max(w, 0.01)} {max(h, 0.01)}" overflow="visible">{"".join(paths)}</svg>'
                + "".join(render(c) for c in children[gid(n["guid"])]))
    bg = solid(n.get("fillPaints"))
    if bg:
        style.append(f"background:{bg}")
    sc = solid(n.get("strokePaints"))
    if sc and n.get("strokeWeight"):
        sw = n["strokeWeight"]
        style.append(f"box-shadow:inset 0 0 0 {sw}px {sc}" if n.get("strokeAlign") == "INSIDE" else f"outline:{sw}px solid {sc};outline-offset:{-sw if n.get('strokeAlign') == 'CENTER' else 0}px")
        if n.get("strokeAlign") == "CENTER":
            style[-1] = f"box-shadow:inset 0 0 0 {sw}px {sc}"
    r = [n.get(k, 0) for k in ("rectangleTopLeftCornerRadius", "rectangleTopRightCornerRadius",
                                "rectangleBottomRightCornerRadius", "rectangleBottomLeftCornerRadius")]
    if typ == "ELLIPSE":
        style.append("border-radius:50%")
    elif any(r):
        style.append("border-radius:%spx %spx %spx %spx" % tuple(r))
    elif n.get("cornerRadius"):
        style.append(f"border-radius:{n['cornerRadius']}px")
    if typ == "FRAME" and not n.get("frameMaskDisabled", False):
        style.append("overflow:hidden")
    inner = "".join(render(c) for c in children[gid(n["guid"])])
    return f'<div data-name="{html.escape(n["name"])}" style="{";".join(style)}">{inner}</div>'


page = next(n for n in N if n["type"] == "CANVAS" and not n.get("internalOnly"))
index = []
for s in children[gid(page["guid"])]:
    fname = s["name"].replace("/", "-").replace("•", "-").replace("×", "x").replace(" ", "_")
    fname = "".join(ch for ch in fname if ch.isalnum() or ch in "-_.")
    body = render(s, top=True)
    open(os.path.join(out_dir, fname + ".html"), "w").write(
        f'<!DOCTYPE html><html><head><meta charset="utf-8"><style>body{{margin:0}}</style></head><body>{body}</body></html>')
    index.append((gid(s["guid"]), s["name"], fname, int(s["size"]["x"]), int(s["size"]["y"])))
json.dump(index, open(os.path.join(out_dir, "index.json"), "w"), ensure_ascii=False)
print(len(index), "screens")
