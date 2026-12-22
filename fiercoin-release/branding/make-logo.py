#!/usr/bin/env python3
"""Draws the FierCoin logo ("onyx and gold").

    python3 make-logo.py          (needs: pip install fonttools)

Writes two files next to this script:
  logo.svg        the coin: a wide polished gold rim engraved FIERCOIN twice, a slim raised gold
                  ring, a glossy black onyx centre and a big polished gold F.  Use it from 65 px up.
  logo-small.svg  the same look without lettering or fine lines, for 64 px and below
                  (counted in the size it is SEEN at, not in file pixels).

Every letter is a path made from Cinzel (font/, SIL Open Font License), so the logo needs no font.
Only gradients, circles, paths, one clip and <use>: it looks the same in every browser.
All sizes are in the 512 x 512 drawing; the coin is centred at (256, 256).
"""
import math
import os
import re

from fontTools.pens.boundsPen import BoundsPen
from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.pens.transformPen import TransformPen
from fontTools.ttLib import TTFont

HERE = os.path.dirname(os.path.abspath(__file__))
FONT = TTFont(os.path.join(HERE, "font", "Cinzel-wght.ttf"))
UPM = FONT["head"].unitsPerEm
CMAP = FONT.getBestCmap()

C = 256  # coin centre

# ---- logo.svg -------------------------------------------------------------------------
R_COIN = 248        # outer edge of the coin
R_LIP = 243.5       # the bright outer lip ends here
R_FLAT_IN = 207     # the flat, engraved part of the rim ends here
R_BEZEL_IN = 203.5  # the inner bevel ends here
R_RING_OUT, R_RING_IN = 198.5, 192.5    # slim raised gold ring round the onyx
LEGEND = dict(text="FIERCOIN", size=35, wght=700, base=213.4, span=112)  # span: degrees per word
F_MAIN = dict(wght=800, height=226, dx=4, dy=2)     # dx, dy: optical nudge from the centre
DIAMOND = dict(r=225.6, half_rad=9.5, half_tan=7.0)

# ---- logo-small.svg -------------------------------------------------------------------
S_COIN = 252
S_BEZEL_IN = 194    # a 58 px rim stays a solid ring at 16 px
F_SMALL = dict(wght=900, height=256, dx=4, dy=4, bold=22,  # bold: extra outline thickness
               hook=0.3, spur=0.0, drop=6)
# hook, spur and drop keep the gap between the F's two arms open at 16 px, so it can't read as a P:
#   hook: how much of the top arm's hanging tip to keep; spur: how much of the middle arm's
#   upward tip to keep; drop: how far (in drawing units) to lower the middle arm.

GOLD, DEEP = "#f2c14e", "#8a5e10"


# ---- numbers, gradients and shapes ----------------------------------------------------
def n(v):
    s = f"{v:.2f}".rstrip("0").rstrip(".")
    return "0" if s in ("-0", "") else s


def stop(off, color, op=None):
    o = f' stop-opacity="{n(op)}"' if op is not None else ""
    return f'<stop offset="{off:.3f}" stop-color="{color}"{o}/>'.replace('0.000"', '0"').replace('1.000"', '1"')


def lin(gid, stops, angle=58, half=250):
    """A gradient across the coin. angle: where the light goes, from the +x axis towards +y;
    the first stop is at the upper left."""
    a = math.radians(angle)
    ux, uy = math.cos(a) * half, math.sin(a) * half
    return (f'<linearGradient id="{gid}" gradientUnits="userSpaceOnUse" x1="{n(C - ux)}" y1="{n(C - uy)}" '
            f'x2="{n(C + ux)}" y2="{n(C + uy)}">' + "".join(stop(*s) for s in stops) + "</linearGradient>")


def rad(gid, stops, cx=C, cy=C, r=R_COIN):
    return (f'<radialGradient id="{gid}" gradientUnits="userSpaceOnUse" cx="{n(cx)}" cy="{n(cy)}" r="{n(r)}">'
            + "".join(stop(*s) for s in stops) + "</radialGradient>")


def circle(r, fill, extra=""):
    return f'<circle cx="{C}" cy="{C}" r="{n(r)}" fill="{fill}"{extra}/>'


def line(r, stroke, width, extra=""):
    return circle(r, "none", f' stroke="{stroke}" stroke-width="{n(width)}"{extra}')


def pt(r, deg):
    """The point at radius r, `deg` degrees clockwise from 12 o'clock."""
    a = math.radians(deg)
    return C + r * math.sin(a), C - r * math.cos(a)


# ---- letters as paths -----------------------------------------------------------------
def glyphs(wght):
    return FONT.getGlyphSet(location={"wght": wght})


def bounds(gs, name):
    p = BoundsPen(gs)
    gs[name].draw(p)
    return p.bounds


def letter(gs, name, scale, x, y, deg=0.0, ox=0.0):
    """One glyph as path data: its point (ox, baseline) goes to (x, y), turned `deg` clockwise."""
    a = math.radians(deg)
    c, s = math.cos(a) * scale, math.sin(a) * scale
    pen = SVGPathPen(gs, ntos=n)
    gs[name].draw(TransformPen(pen, (c, s, s, -c, x - ox * c, y - ox * s)))
    return pen.getCommands()


def big_f(wght, height, dx, dy):
    """The F, its outline box `height` tall, centred on the coin (plus a nudge)."""
    gs = glyphs(wght)
    x0, y0, x1, y1 = bounds(gs, "F")
    k = height / (y1 - y0)
    d = letter(gs, "F", k, C + dx - (x0 + x1) / 2 * k, C + dy + (y0 + y1) / 2 * k)
    w = (x1 - x0) * k
    return dict(d=d, bbox=(C + dx - w / 2, C + dy - height / 2, C + dx + w / 2, C + dy + height / 2))


def legend(text, size, wght, base, span, at):
    """The word round the rim, reading clockwise, centred `at` degrees from 12 o'clock."""
    gs, k = glyphs(wght), size / UPM
    names = [CMAP[ord(ch)] for ch in text]
    adv = [gs[g].width * k for g in names]
    track = (math.radians(span) * base - sum(adv)) / (len(text) - 1)
    out, x = [], -math.radians(span) * base / 2
    for g, w in zip(names, adv):
        deg = at + math.degrees((x + w / 2) / base)
        px, py = pt(base, deg)
        out.append(letter(gs, g, k, px, py, deg, ox=w / 2 / k))
        x += w + track
    return "".join(out)


def contours(d):
    """Split a path (absolute M/L/H/V/Q/Z only) into contours of [command, [(x, y), ...]]."""
    out = []
    for part in re.findall(r"M[^MZ]*Z", d):
        cur, x, y = [], 0.0, 0.0
        for cmd, args in re.findall(r"([MLHVQ])([^MLHVQZ]*)", part):
            v = [float(t) for t in re.findall(r"-?\d*\.?\d+", args)]
            if cmd == "H":
                x = v[0]
                cur.append(["L", [(x, y)]])
            elif cmd == "V":
                y = v[0]
                cur.append(["L", [(x, y)]])
            else:
                pts = list(zip(v[0::2], v[1::2]))
                cur.append([cmd, pts])
                x, y = pts[-1]
        out.append(cur)
    return out


def path(cs):
    return "".join("".join(c + " ".join(f"{n(x)} {n(y)}" for x, y in pts) for c, pts in k) + "Z" for k in cs)


def open_f(f, hook, spur, drop):
    """The F with the gap between its arms opened up, for tiny icons (see F_SMALL)."""
    x0, y0, x1, y1 = f["bbox"]
    w, h = x1 - x0, y1 - y0
    out, seen = [], []
    for k in contours(f["d"]):
        xs = [x for _, pts in k for x, _ in pts]
        ys = [y for _, pts in k for _, y in pts]
        a, b, c, d = min(xs), min(ys), max(xs), max(ys)
        fy = lambda y: y
        if a > x0 + 0.45 * w and c > x1 - 0.12 * w and d - y0 < 0.5 * h and b - y0 > 0.05 * h:
            if b - y0 < 0.15 * h:                       # the top arm's hanging tip
                seen.append("hook")
                fy = lambda y, b=b: b + (y - b) * hook
            else:                                       # the middle arm's upward tip
                seen.append("spur")
                fy = lambda y, d=d: d + (y - d) * spur + drop
        elif a > x0 + 0.45 * w and b - y0 > 0.4 * h and d - y0 < 0.8 * h:
            seen.append("middle")                       # the middle arm and its lower tip
            fy = lambda y: y + drop
        out.append([[cmd, [(x, fy(y)) for x, y in pts]] for cmd, pts in k])
    assert sorted(seen) == ["hook", "middle", "middle", "spur"], seen
    return path(out)


# ---- the two drawings -----------------------------------------------------------------
def master():
    f = big_f(**F_MAIN)
    fx0, fy0, _, fy1 = f["bbox"]
    fh = fy1 - fy0
    words = "".join(legend(at=at, **LEGEND) for at in (0, 180))
    dia = "".join("M%s %sL%s %sL%s %sL%s %sZ" % tuple(n(v) for p in (
        (C + sx * (DIAMOND["r"] - DIAMOND["half_rad"]), C), (C + sx * DIAMOND["r"], C - DIAMOND["half_tan"]),
        (C + sx * (DIAMOND["r"] + DIAMOND["half_rad"]), C), (C + sx * DIAMOND["r"], C + DIAMOND["half_tan"])) for v in p)
        for sx in (-1, 1))
    cream = "#fff3d0"

    def shade(rs, r_out):
        """Radius-by-radius shading (white or black, with its strength) as gradient stops."""
        return [(r / r_out, "#fff" if a >= 0 else "#000", abs(a)) for r, a in rs]

    ring_mid = (R_RING_OUT + R_RING_IN) / 2
    defs = [
        # the rim
        lin("lip", [(0, "#fffff0"), (.07, "#fffce0"), (.14, "#fff5c9"), (.21, "#ffedaf"), (.28, "#fede8b"), (.36, "#f9cf67"),
                    (.45, "#f1be47"), (.55, "#e4b02e"), (.62, "#d5a11f"), (.7, "#b48319"), (.78, "#936612"), (.86, "#7a510b"),
                    (.93, "#6d4909"), (1, "#5c3c05")]),
        lin("flat", FLAT),
        rad("flatr", shade(FLAT_R, R_LIP), r=R_LIP),
        lin("bev", [(.08, "#674507"), (.2, "#77500b"), (.32, "#855a0e"), (.42, "#9e6f13"), (.52, "#bc8a1b"), (.62, "#daa521"),
                    (.72, "#e4b135"), (.82, "#f0bc46"), (.88, "#f5ca63"), (.93, "#f9de92")]),
        rad("glint", [(0, "#ffe9b0", .5), (.3, "#ffe9b0", .46), (.62, "#ffe9b0", .2), (1, "#ffe9b0", 0)],
            cx=pt(244.7, 135)[0], cy=pt(244.7, 135)[1], r=92),
        # the dark groove between the rim and the raised ring, with two soft reflections
        rad("grv", [(R_RING_OUT / R_BEZEL_IN, "#392c13"), (.99, "#433317"), (1, "#5a400f")], r=R_BEZEL_IN),
        rad("grva", [(0, "#ffe9c4", .27), (.45, "#ffe9c4", .16), (1, "#ffe9c4", 0)], cx=pt(201, 318)[0], cy=pt(201, 318)[1], r=150),
        rad("grvb", [(0, "#ffe9c4", .21), (.5, "#ffe9c4", .13), (1, "#ffe9c4", 0)], cx=pt(201, 61)[0], cy=pt(201, 61)[1], r=112),
        # the raised ring and its two fine edge lines (light above, dark below; then the other way round inside)
        lin("ring", [(.11, "#ffefb6"), (.25, "#ffe9a7"), (.33, "#fcdc8a"), (.42, "#f7cd67"), (.5, "#f0c253"), (.58, "#e8b944"),
                     (.67, "#ddad35"), (.76, "#ca9b32"), (.89, "#b1832d")]),
        rad("ringr", shade([(R_RING_IN, -.4), (193.4, -.31), (194.3, -.2), (195.2, -.06), (196, 0), (196.8, -.05), (197.6, -.18),
                            (R_RING_OUT, -.27)], R_RING_OUT), r=R_RING_OUT),
        lin("edgeo", [(0, "#f6e8bd"), (.2, "#eadbab"), (.4, "#c3a870", .9), (.5, "#4a3409", .9), (1, "#2c1800", .95)], angle=90, half=199),
        lin("edgei", [(0, "#140b00", .8), (.5, "#2b1c04", .75), (.62, "#8f7a4c", .7), (.8, "#d8c390", .85), (1, "#efdfb0", .95)], angle=90, half=193),
        # the onyx: near-black, warmer near the ring, with one soft arc of light across the top
        rad("onyx", [(0, "#0c0c0d"), (.2, "#0d0d0d"), (.45, "#0a0a0a"), (.8, "#060606"), (1, "#060606")], cx=226, cy=190, r=290),
        rad("glow", [(.86, GOLD, 0), (.91, GOLD, .012), (.945, GOLD, .035), (.975, GOLD, .055), (1, GOLD, .07)], r=R_RING_IN),
        rad("gloss", [(r / 382, "#fff", a) for r, a in GLOSS], cx=225, cy=430, r=382),
        # the big F
        f'<linearGradient id="fg" gradientUnits="userSpaceOnUse" x1="{n(fx0)}" y1="{n(fy0)}" '
        f'x2="{n(fx0 + fh * F_TILT)}" y2="{n(fy1)}">' + "".join(stop(*s) for s in F_STOPS) + "</linearGradient>",
        lin("ink", [(0, "#4a3000"), (.35, "#432b00"), (.7, "#301d00"), (1, "#2a1800")]),
        f'<clipPath id="disc">{circle(R_RING_IN, "#000")}</clipPath>',
        f'<path id="F" d="{f["d"]}"/>',
        f'<path id="W" d="{words}{dia}"/>',
    ]
    body = [
        circle(R_COIN, "url(#lip)"),
        line(R_COIN + .05, "#7a5312", 1.3, ' stroke-opacity=".72"'),        # a thin dark edge, so the coin stands on white too
        line(244.6, "url(#glint)", 1.7),
        circle(R_LIP, "url(#flat)"), circle(R_LIP, "url(#flatr)"),
        '<use href="#W" x=".6" y=".7" fill="#ffecb4" fill-opacity=".85"/>',   # the light edge of the engraving
        '<use href="#W" fill="url(#ink)"/>',
        circle(R_FLAT_IN, "url(#bev)"),
        circle(R_BEZEL_IN, "url(#grv)"), circle(R_BEZEL_IN, "url(#grva)"), circle(R_BEZEL_IN, "url(#grvb)"),
        line(198.8, "url(#edgeo)", 1.2),
        circle(R_RING_OUT, "url(#ring)"), circle(R_RING_OUT, "url(#ringr)"),
        circle(R_RING_IN, "url(#onyx)"), circle(R_RING_IN, "url(#glow)"),
        f'<g clip-path="url(#disc)">{circle_at(225, 430, 382, "url(#gloss)")}</g>',
        line(192.3, "url(#edgei)", .9),
        '<use href="#F" x="2" y="2" fill="#6e4b0a"/>', '<use href="#F" x="1.2" y="1.2" fill="#80590f"/>',  # its thickness
        f'<use href="#F" x="-.7" y="-.7" fill="{cream}"/>',                                                    # its light edge
        '<use href="#F" fill="url(#fg)"/>',
    ]
    return svg(defs, body)


def circle_at(cx, cy, r, fill):
    return f'<circle cx="{n(cx)}" cy="{n(cy)}" r="{n(r)}" fill="{fill}"/>'


# The light across the flat gold (upper left to lower right): bright, gold, a second highlight, deep gold.
FLAT = [(.045, "#fce69d"), (.09, "#f9db7e"), (.14, "#f3cd63"), (.19, "#edbd47"), (.24, "#e5b032"), (.33, "#d09c26"), (.4, "#e3b441"),
        (.46, "#f3c95c"), (.5, "#fad77f"), (.53, "#ffe398"), (.57, "#f8d376"), (.62, "#efbe4b"), (.68, "#dba735"), (.75, "#c58f1e"),
        (.83, "#ae7a18"), (.91, "#9c6b14"), (.97, "#936514")]
# ... and across its width, from the inner bevel out to the lip: + lighter, - darker.
FLAT_R = [(R_FLAT_IN, -.167), (209, -.108), (211, -.064), (213, -.013), (219.5, -.021), (223, .024), (226, .064), (229, 0), (233, -.023),
          (238, -.009), (240.5, -.085), (R_LIP, -.175)]
# The arc of light on the onyx: (distance from its centre far below, strength).
GLOSS = [(340 - 92, 0), (340 - 75, .029), (340 - 60, .053), (340 - 47, .071), (340 - 35, .106), (340 - 22, .165), (340 - 10, .214),
         (340, .264), (340 + 8, .218), (340 + 16, .164), (340 + 26, .092), (340 + 39, 0)]
# The F: which way its light leans, and its colours from top to bottom.
F_TILT = 0.45
F_STOPS = [(0, "#fff3cc"), (.06, "#fff0bf"), (.15, "#fce39b"), (.28, "#f6ca68"), (.36, "#f1be4b"), (.48, "#e3b032"), (.56, "#daa521"),
           (.66, "#c08b17"), (.75, "#ae780d"), (.85, "#c8921e"), (.93, "#dba632"), (1, "#eec056")]


def small():
    o = dict(F_SMALL)
    bold, tune = o.pop("bold"), [o.pop(k) for k in ("hook", "spur", "drop")]
    f = big_f(**o)
    fb = f["bbox"]
    defs = [
        lin("sb", [(0, "#ffe7a0"), (0.28, "#f6cc5c"), (0.55, GOLD), (0.8, "#d9a520"), (1, "#b8841a")]),
        lin("sbev", [(0, DEEP), (0.5, "#c8921e"), (1, "#ffe9a8")]),
        rad("so", [(0, "#18181a"), (0.6, "#0b0b0c"), (1, "#020202")], cx=236, cy=206, r=260),
        f'<linearGradient id="sf" gradientUnits="userSpaceOnUse" x1="{n(fb[0])}" y1="{n(fb[1])}" '
        f'x2="{n(fb[0] + (fb[3] - fb[1]) * 0.45)}" y2="{n(fb[3])}">'
        + "".join(stop(*s) for s in [(0, "#fff8d8"), (0.25, "#ffe08a"), (0.55, "#f5c64e"), (1, "#e0aa30")])
        + "</linearGradient>",
        f'<path id="sF" d="{open_f(f, *tune)}"/>',
    ]
    body = [
        circle(S_COIN, "url(#sb)"),
        line(S_COIN - 3, DEEP, 6, ' stroke-opacity=".6"'),          # an edge, so it stands on white too
        circle(S_BEZEL_IN + 6, "url(#sbev)"),
        circle(S_BEZEL_IN, "url(#so)"),
        f'<use href="#sF" fill="url(#sf)" stroke="url(#sf)" stroke-width="{bold}" stroke-linejoin="round"/>',
    ]
    return svg(defs, body)


def svg(defs, body):
    return ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 512 512" width="512" height="512">'
            "<title>FierCoin</title><defs>" + "".join(defs) + "</defs>" + "".join(body) + "</svg>\n")


if __name__ == "__main__":
    for name, build in (("logo.svg", master), ("logo-small.svg", small)):
        out = build()
        with open(os.path.join(HERE, name), "w") as fh:
            fh.write(out)
        print(name, len(out.encode()), "bytes")
