"""Analyse the decoded Figma canvas: palette, typography, radii, screens, prototype links."""
import collections
import json
import sys

m = json.load(open(sys.argv[1]))
N = m["nodeChanges"]
gid = lambda g: f'{g["sessionID"]}:{g["localID"]}'
nodes = {gid(n["guid"]): n for n in N}
children = collections.defaultdict(list)
for n in N:
    if "parentIndex" in n:
        children[gid(n["parentIndex"]["guid"])].append(n)
for k in children:
    children[k].sort(key=lambda n: n["parentIndex"]["position"])


def hexc(c, opacity=1.0):
    h = "#%02X%02X%02X" % tuple(round(c[k] * 255) for k in "rgb")
    a = c.get("a", 1) * opacity
    return h if a > 0.999 else f"{h}@{a:.2f}"


def paints(n, key):
    out = []
    for p in n.get(key) or []:
        if p.get("visible", True) and p["type"] == "SOLID":
            out.append(hexc(p["color"], p.get("opacity", 1)))
        elif p.get("visible", True):
            out.append(p["type"])
    return out


page = next(n for n in N if n["type"] == "CANVAS" and not n.get("internalOnly"))
screens = children[gid(page["guid"])]
screen_of = {}


def walk(n, sc):
    screen_of[gid(n["guid"])] = sc
    for c in children[gid(n["guid"])]:
        walk(c, sc)


for s in screens:
    walk(s, s["name"])

fills = collections.Counter()
strokes = collections.Counter()
text_styles = collections.Counter()
radii = collections.Counter()
stroke_w = collections.Counter()
fill_where = collections.defaultdict(set)
for n in N:
    sc = screen_of.get(gid(n["guid"]))
    if not sc or not n.get("visible", True):
        continue
    for f in paints(n, "fillPaints"):
        kind = "text" if n["type"] == "TEXT" else ("icon" if n["type"] in ("VECTOR", "BOOLEAN_OPERATION") else "shape")
        fills[(kind, f)] += 1
        fill_where[(kind, f)].add(n["name"][:24])
    for s in paints(n, "strokePaints"):
        if n["type"] not in ("VECTOR",):
            strokes[s] += 1
            stroke_w[n.get("strokeWeight")] += 1
    if n["type"] == "TEXT":
        fn = n["fontName"]
        col = (paints(n, "fillPaints") or ["?"])[0]
        text_styles[(fn["family"], fn["style"], n["fontSize"], col)] += 1
    if n.get("cornerRadius"):
        radii[(n["cornerRadius"], round(n["size"]["y"]))] += 1

print("== SCREENS")
for s in screens:
    print(f'{gid(s["guid"])}\t{s["name"]}\t{s["size"]["x"]:.0f}x{s["size"]["y"]:.0f}\tfill={paints(s, "fillPaints")}')
print("\n== FILL COLORS (kind, color, count, sample names)")
for (kind, c), cnt in sorted(fills.items(), key=lambda x: (x[0][0], -x[1])):
    print(f"{kind:5} {c:12} {cnt:5}  {', '.join(sorted(fill_where[(kind, c)])[:6])}")
print("\n== STROKES")
for c, cnt in strokes.most_common():
    print(c, cnt)
print("stroke weights", stroke_w.most_common())
print("\n== TEXT STYLES (family, style, size, color): count")
for k, cnt in sorted(text_styles.items(), key=lambda x: (-x[0][2], -x[1])):
    print(k, cnt)
print("\n== CORNER RADII (radius, height): count")
for k, cnt in sorted(radii.items()):
    print(k, cnt)

print("\n== PROTOTYPE LINKS (source -> destination)")
links = collections.Counter()
for n in N:
    for it in n.get("prototypeInteractions") or []:
        for a in it.get("actions") or []:
            dest = a.get("transitionNodeID")
            if dest:
                d = nodes.get(gid(dest), {}).get("name", gid(dest))
                links[(screen_of.get(gid(n["guid"])), n["name"], d, a.get("navigationType"))] += 1
for k, cnt in sorted(links.items(), key=lambda x: str(x[0])):
    print(k, cnt)
