"""Vector diagrams drawn with reportlab.graphics (print-sharp at any size)."""
import math
from reportlab.graphics.shapes import Drawing, Rect, String, Line, Polygon, Circle, Group, Wedge, PolyLine
from reportlab.lib import colors
from engine import (C, TEXT_W, BLUE, ORANGE, AQUA, YELLOW, MAGENTA, GREEN, VIOLET, RED,
                    BLUE_100, BLUE_200, BLUE_300, BLUE_600, BLUE_700, INK, INK_2, GRID, NAVY,
                    PAPER_TINT, S_GOOD, S_WARN, S_SERIOUS, S_CRIT)

TINT = {  # pale fills paired with strong strokes
    BLUE: "#dcebfc", ORANGE: "#fde6da", AQUA: "#d4f4ec", YELLOW: "#fdf0cf",
    MAGENTA: "#fce6ef", GREEN: "#d6eedb", VIOLET: "#e4defa", RED: "#fbdede", NAVY: "#e3e8f0",
}


def text(d, x, y, s, size=8.5, font="Sans", color=INK, anchor="middle"):
    d.add(String(x, y, s, fontName=font, fontSize=size, fillColor=C(color), textAnchor=anchor))


def box(d, x, y, w, h, label, stroke=BLUE, fill=None, size=8.5, bold_first=True, r=6, color=INK):
    fill = fill or TINT.get(stroke, "#ffffff")
    d.add(Rect(x, y, w, h, rx=r, ry=r, fillColor=C(fill), strokeColor=C(stroke), strokeWidth=1.3))
    lines = label.split("\n")
    lead = size * 1.25
    top = y + h / 2 + (len(lines) - 1) * lead / 2 - size * 0.35
    for i, ln in enumerate(lines):
        font = "Sans-Bold" if (i == 0 and bold_first) else "Sans"
        sz = size if i == 0 else size - 0.8
        text(d, x + w / 2, top - i * lead, ln, size=sz, font=font, color=color)


def arrow(d, x1, y1, x2, y2, color=INK_2, width=1.3, head=6, label=None, label_dy=4, size=7.5, both=False,
          dash=None):
    d.add(Line(x1, y1, x2, y2, strokeColor=C(color), strokeWidth=width, strokeDashArray=dash))

    def tip(xa, ya, xb, yb):
        ang = math.atan2(yb - ya, xb - xa)
        p1 = (xb - head * math.cos(ang - 0.4), yb - head * math.sin(ang - 0.4))
        p2 = (xb - head * math.cos(ang + 0.4), yb - head * math.sin(ang + 0.4))
        d.add(Polygon([xb, yb, p1[0], p1[1], p2[0], p2[1]], fillColor=C(color), strokeColor=C(color),
                      strokeWidth=0.5))
    tip(x1, y1, x2, y2)
    if both:
        tip(x2, y2, x1, y1)
    if label:
        text(d, (x1 + x2) / 2, (y1 + y2) / 2 + label_dy, label, size=size, color=INK_2)


def diamond(d, cx, cy, w, h, label, stroke=ORANGE, size=8):
    d.add(Polygon([cx, cy + h / 2, cx + w / 2, cy, cx, cy - h / 2, cx - w / 2, cy],
                  fillColor=C(TINT[stroke]), strokeColor=C(stroke), strokeWidth=1.3))
    lines = label.split("\n")
    for i, ln in enumerate(lines):
        text(d, cx, cy + (len(lines) - 1) * 5 - i * 10 - 3, ln, size=size, font="Sans-Bold")


def new(h, w=TEXT_W):
    return Drawing(w, h)


def pad(d, bottom):
    """Shift a drawing's contents up to leave room below."""
    g = Group(*d.contents)
    g.translate(0, bottom)
    d.contents = [g]
    d.height += bottom
    return d


# ======================================================================
def computer_model():
    d = new(200)
    W = TEXT_W
    box(d, 10, 80, 105, 52, "INPUT\nkeyboard, mouse,\nmic, network", stroke=AQUA)
    box(d, W / 2 - 75, 105, 150, 62, "CPU (the brain)\nfollows instructions\nbillions per second", stroke=BLUE)
    box(d, W / 2 - 75, 18, 150, 52, "MEMORY (RAM)\nfast, temporary desk space", stroke=VIOLET)
    box(d, W - 115, 80, 105, 52, "OUTPUT\nscreen, speaker,\nprinter, network", stroke=ORANGE)
    box(d, W - 150, 10, 140, 46, "STORAGE (SSD)\nslow, permanent filing cabinet", stroke=GREEN, size=8)
    arrow(d, 115, 112, W / 2 - 77, 130)
    arrow(d, W / 2 + 77, 130, W - 117, 112)
    arrow(d, W / 2, 103, W / 2, 72, both=True, label="", )
    arrow(d, W / 2 + 77, 44, W - 152, 36, both=True)
    text(d, W / 2 + 8, 86, "reads / writes", size=7.2, color=INK_2, anchor="start")
    text(d, W / 2, 186, "Every program, from a calculator to a hacking tool, runs on this loop:",
         size=8.5, color=INK_2)
    text(d, W / 2, 175, "take input  →  process it  →  remember things  →  produce output",
         size=8.5, font="Sans-Bold", color=NAVY)
    return d


def binary_13():
    d = new(120)
    W = TEXT_W
    bits = [0, 0, 0, 0, 1, 1, 0, 1]
    vals = [128, 64, 32, 16, 8, 4, 2, 1]
    cw = 46
    x0 = (W - cw * 8) / 2
    for i, (b, v) in enumerate(zip(bits, vals)):
        x = x0 + i * cw
        on = b == 1
        d.add(Rect(x + 3, 40, cw - 6, 40, rx=5, ry=5, fillColor=C(BLUE if on else "#ffffff"),
                   strokeColor=C(BLUE), strokeWidth=1.3))
        text(d, x + cw / 2, 53, str(b), size=17, font="Mono-Bold", color="#ffffff" if on else INK_2)
        text(d, x + cw / 2, 88, str(v), size=8.5, color=INK_2)
    text(d, x0 - 8, 88, "place value:", size=8, color=INK_2, anchor="end")
    text(d, x0 - 8, 55, "bit:", size=8, color=INK_2, anchor="end")
    text(d, W / 2, 18, "8 + 4 + 1 = 13      →      the byte 00001101 means 13",
         size=10, font="Sans-Bold", color=NAVY)
    text(d, W / 2, 104, "One BYTE = 8 BITS. Each bit is a light switch: on (1) or off (0).", size=8.5,
         color=INK_2)
    return d


def if_flowchart():
    d = new(225)
    W = TEXT_W
    cx = 215
    box(d, cx - 75, 190, 150, 28, "START: read temperature", stroke=NAVY, size=8)
    arrow(d, cx, 190, cx, 168)
    diamond(d, cx, 140, 170, 54, "temp > 25?")
    arrow(d, cx + 85, 140, cx + 125, 140, label="True")
    box(d, cx + 127, 122, 130, 36, "print(\"Turn on\nthe fan\")", stroke=GREEN, bold_first=False, size=8)
    arrow(d, cx, 113, cx, 88)
    text(d, cx + 6, 98, "False", size=7.5, color=INK_2, anchor="start")
    diamond(d, cx, 62, 170, 50, "temp < 15?")
    arrow(d, cx + 85, 62, cx + 125, 62, label="True")
    box(d, cx + 127, 44, 130, 36, "print(\"Turn on\nthe heater\")", stroke=ORANGE, bold_first=False, size=8)
    arrow(d, cx - 85, 62, cx - 103, 62)
    text(d, cx - 94, 68, "False", size=7.5, color=INK_2)
    box(d, 0, 44, cx - 105, 36, "print(\"Just\nright!\")", stroke=VIOLET, bold_first=False, size=8)
    text(d, (cx - 105) / 2, 30, "else:", size=8, font="Mono-Bold", color=VIOLET)
    text(d, cx + 192, 30, "elif:", size=8, font="Mono-Bold", color=ORANGE)
    text(d, cx + 192, 108, "if:", size=8, font="Mono-Bold", color=GREEN)
    return d

def loop_diagram():
    d = new(150)
    W = TEXT_W
    box(d, 20, 60, 130, 40, "for name in names:", stroke=BLUE, size=8.5)
    diamond(d, 230, 80, 120, 50, "items left?")
    box(d, 330, 95, 150, 40, "do the indented code\nwith the next item", stroke=GREEN, size=8)
    box(d, 330, 15, 150, 36, "continue after the loop", stroke=NAVY, size=8)
    arrow(d, 150, 80, 170, 80)
    arrow(d, 290, 80, 330, 112, label="yes", label_dy=6)
    arrow(d, 290, 80, 330, 33, label="no", label_dy=-12)
    d.add(PolyLine([405, 135, 405, 145, 230, 145, 230, 106], strokeColor=C(INK_2), strokeWidth=1.3))
    arrow(d, 230, 112, 230, 106)
    text(d, 318, 148, "repeat", size=7.5, color=INK_2)
    return d


def data_structures():
    d = new(170)
    W = TEXT_W
    text(d, 20, 152, "LIST  — an ordered row of boxes, found by position (index)", size=9,
         font="Sans-Bold", color=BLUE_600, anchor="start")
    items = ['"nmap"', '"git"', '"python"', '"curl"']
    for i, it in enumerate(items):
        x = 30 + i * 92
        d.add(Rect(x, 105, 88, 34, fillColor=C(TINT[BLUE]), strokeColor=C(BLUE), strokeWidth=1.2))
        text(d, x + 44, 118, it, size=9, font="Mono")
        text(d, x + 44, 94, f"tools[{i}]", size=7.5, font="Mono", color=INK_2)
    text(d, 20, 66, "DICTIONARY  — labelled drawers, found by key", size=9, font="Sans-Bold",
         color=ORANGE, anchor="start")
    pairs = [('"name"', '"Ada"'), ('"age"', '36'), ('"admin"', 'False')]
    for i, (k, v) in enumerate(pairs):
        x = 30 + i * 150
        d.add(Rect(x, 14, 64, 34, fillColor=C(TINT[ORANGE]), strokeColor=C(ORANGE), strokeWidth=1.2))
        d.add(Rect(x + 64, 14, 74, 34, fillColor=colors.white, strokeColor=C(ORANGE), strokeWidth=1.2))
        text(d, x + 32, 27, k, size=8.5, font="Mono-Bold")
        text(d, x + 101, 27, v, size=8.5, font="Mono")
    text(d, 30, 4, "key", size=7, color=INK_2, anchor="start")
    text(d, 94, 4, "value", size=7, color=INK_2, anchor="start")
    return d


def debug_loop():
    d = new(185)
    W = TEXT_W
    cx, cy, r = W / 2, 92, 66
    steps = [("1. Reproduce", "make it fail on purpose", BLUE), ("2. Read", "the error, top to bottom", AQUA),
             ("3. Isolate", "shrink to smallest case", VIOLET), ("4. Hypothesize", "\"I bet it's...\"", ORANGE),
             ("5. Test & fix", "change ONE thing", GREEN)]
    pts = []
    for i, (t, sub, col) in enumerate(steps):
        a = math.pi / 2 - i * 2 * math.pi / len(steps)
        x, y = cx + r * 1.9 * math.cos(a), cy + r * math.sin(a) * 1.05
        pts.append((x, y))
        box(d, x - 62, y - 17, 124, 34, f"{t}\n{sub}", stroke=col, size=8.3)
    for i in range(len(pts)):
        (x1, y1), (x2, y2) = pts[i], pts[(i + 1) % len(pts)]
        dx, dy = x2 - x1, y2 - y1
        L = math.hypot(dx, dy)
        sx, sy = x1 + dx / L * 48, y1 + dy / L * 26
        ex, ey = x2 - dx / L * 48, y2 - dy / L * 26
        arrow(d, sx, sy, ex, ey)
    text(d, cx, cy + 2, "THE DEBUG", size=10, font="Sans-Bold", color=NAVY)
    text(d, cx, cy - 11, "LOOP", size=10, font="Sans-Bold", color=NAVY)
    return d


def git_flow():
    d = new(175)
    W = TEXT_W
    cols = [("Working folder", "your edited files", AQUA), ("Staging area", "\"what goes in the\nnext snapshot\"", YELLOW),
            ("Local repository", "snapshot history\non your computer", BLUE), ("Remote (GitHub)", "shared copy\nin the cloud", VIOLET)]
    bw = 106
    gap = (W - 4 * bw) / 3
    xs = [i * (bw + gap) for i in range(4)]
    for x, (t, sub, col) in zip(xs, cols):
        box(d, x, 70, bw, 56, f"{t}\n{sub}", stroke=col, size=8.5)
    cmds = ["git add", "git commit", "git push"]
    for i, cmd in enumerate(cmds):
        a, b = xs[i] + bw * 0.65, xs[i + 1] + bw * 0.35
        d.add(PolyLine([a, 126, a, 140, b, 140, b, 132], strokeColor=C(GREEN), strokeWidth=1.3))
        arrow(d, b, 134, b, 128, color=GREEN)
        text(d, (a + b) / 2, 144, cmd, size=7.8, font="Mono-Bold", color=GREEN)
    a, b = xs[3] + bw * 0.35, xs[2] + bw * 0.65
    d.add(PolyLine([a, 70, a, 58, b, 58, b, 64], strokeColor=C(ORANGE), strokeWidth=1.3))
    arrow(d, b, 62, b, 68, color=ORANGE)
    text(d, (a + b) / 2, 48, "git pull", size=7.8, font="Mono-Bold", color=ORANGE)
    a, b = xs[3] + bw * 0.75, xs[0] + bw / 2
    d.add(PolyLine([a, 70, a, 32, b, 32, b, 62], strokeColor=C(ORANGE), strokeWidth=1.2, strokeDashArray=[3, 2]))
    arrow(d, b, 62, b, 68, color=ORANGE)
    text(d, W / 2, 20, "git clone / git pull bring other people's work down to your folder", size=7.8, color=ORANGE)
    text(d, W / 2, 162, "Files move left \u2192 right as you save your work into history", size=8.5, color=INK_2)
    return d

def client_server():
    d = new(190)
    W = TEXT_W
    box(d, 10, 60, 120, 80, "CLIENT\nyour browser\n(or a Python\nscript, or curl)", stroke=BLUE)
    box(d, W - 130, 60, 120, 80, "SERVER\na computer that\nwaits for requests\nand answers", stroke=ORANGE)
    box(d, W - 120, 4, 100, 40, "DATABASE\nstores the data", stroke=VIOLET, size=8)
    arrow(d, W - 70, 58, W - 70, 46, both=True)
    arrow(d, 132, 118, W - 132, 118, color=BLUE, width=1.6)
    text(d, W / 2, 126, "1. REQUEST:  GET /index.html  HTTP/1.1", size=8.2, font="Mono-Bold", color=BLUE_600)
    arrow(d, W - 132, 82, 132, 82, color=ORANGE, width=1.6)
    text(d, W / 2, 90, "2. RESPONSE:  200 OK  + the HTML page", size=8.2, font="Mono-Bold", color="#b4480f")
    text(d, W / 2, 160, "THE INTERNET", size=8, font="Sans-Bold", color=INK_2)
    text(d, W / 2, 150, "(wires, Wi-Fi, routers, undersea cables)", size=7.5, color=INK_2)
    text(d, 10, 36, "DNS first turns the name example.com into", size=7.5, color=INK_2, anchor="start")
    text(d, 10, 26, "an IP address like 93.184.215.14", size=7.5, color=INK_2, anchor="start")
    return d


def web_layers():
    d = new(130)
    W = TEXT_W
    layers = [("HTML", "the skeleton: headings, text, buttons, forms", ORANGE),
              ("CSS", "the skin & clothes: colours, fonts, layout", BLUE),
              ("JavaScript", "the muscles: clicks, animation, talking to servers", YELLOW)]
    for i, (n, desc, col) in enumerate(layers):
        y = 88 - i * 40
        d.add(Rect(30 + i * 15, y, W - 60 - i * 30, 34, rx=5, ry=5, fillColor=C(TINT[col]),
                   strokeColor=C(col), strokeWidth=1.3))
        text(d, 44 + i * 15, y + 13, n, size=10, font="Sans-Bold", anchor="start")
        text(d, 150, y + 13, desc, size=8.5, anchor="start")
    return d


def sql_table():
    d = new(130)
    W = TEXT_W
    headers = ["id", "username", "email", "is_admin"]
    rows = [["1", "ada", "ada@example.com", "1"], ["2", "linus", "linus@example.com", "0"],
            ["3", "grace", "grace@example.com", "0"]]
    widths = [50, 110, 170, 80]
    x0 = (W - sum(widths)) / 2
    y = 96
    x = x0
    for h, w in zip(headers, widths):
        d.add(Rect(x, y, w, 22, fillColor=C(NAVY), strokeColor=colors.white, strokeWidth=1))
        text(d, x + w / 2, y + 7, h, size=8.5, font="Sans-Bold", color="#ffffff")
        x += w
    for r, row in enumerate(rows):
        x = x0
        yy = y - 22 * (r + 1)
        for v, w in zip(row, widths):
            d.add(Rect(x, yy, w, 22, fillColor=C(PAPER_TINT if r % 2 else "#ffffff"), strokeColor=C(GRID),
                       strokeWidth=0.8))
            text(d, x + w / 2, yy + 7, v, size=8.3, font="Mono")
            x += w
    text(d, x0 - 6, 107, "columns →", size=7.5, color=INK_2, anchor="end")
    text(d, x0 - 6, 52, "rows →", size=7.5, color=INK_2, anchor="end")
    text(d, W / 2, 6, "Table: users   (a database is a set of tables like this)", size=8, color=INK_2)
    return d


def hats():
    d = new(110)
    W = TEXT_W
    hs = [("WHITE HAT", "has permission\nfinds & reports bugs", S_GOOD, "LEGAL"),
          ("GREY HAT", "no permission,\n\"good intentions\"", S_WARN, "STILL ILLEGAL"),
          ("BLACK HAT", "no permission,\nmalicious intent", S_CRIT, "CRIMINAL")]
    bw = (W - 40) / 3
    for i, (t, sub, col, verdict) in enumerate(hs):
        x = i * (bw + 20)
        d.add(Rect(x, 10, bw, 90, rx=8, ry=8, fillColor=C("#ffffff"), strokeColor=C(col), strokeWidth=2))
        # hat icon
        cx = x + 26
        d.add(Rect(cx - 15, 70, 30, 4, fillColor=C(INK if col != S_GOOD else "#ffffff"),
                   strokeColor=C(INK), strokeWidth=1))
        d.add(Rect(cx - 9, 74, 18, 14, fillColor=C(INK if col != S_GOOD else "#ffffff"), strokeColor=C(INK),
                   strokeWidth=1))
        if col == S_WARN:
            for part in d.contents[-2:]:
                part.fillColor = C("#9a9a9a")
        text(d, x + 50, 78, t, size=10, font="Sans-Bold", anchor="start")
        for j, ln in enumerate(sub.split("\n")):
            text(d, x + 14, 52 - j * 11, ln, size=8.3, anchor="start")
        d.add(Rect(x + 10, 16, bw - 20, 16, rx=4, ry=4, fillColor=C(col), strokeColor=None))
        text(d, x + bw / 2, 20.5, verdict, size=8, font="Sans-Bold", color="#ffffff" if col != S_WARN else INK)
    return d


def allowed_flowchart():
    d = new(300)
    W = TEXT_W
    cx = 150
    qs = [("Do you OWN it, or have\nWRITTEN permission\nfrom the owner?", 262),
          ("Is your target and\ntechnique INSIDE\nthe agreed scope?", 182),
          ("Are you inside the\nagreed TIME WINDOW?", 104)]
    for q, y in qs:
        diamond(d, cx, y, 210, 66, q, stroke=BLUE, size=7.6)
    arrow(d, cx, 229, cx, 216, label="")
    text(d, cx + 8, 220, "YES", size=7.5, font="Sans-Bold", color=S_GOOD, anchor="start")
    arrow(d, cx, 149, cx, 138)
    text(d, cx + 8, 141, "YES", size=7.5, font="Sans-Bold", color=S_GOOD, anchor="start")
    arrow(d, cx, 71, cx, 50)
    text(d, cx + 8, 58, "YES", size=7.5, font="Sans-Bold", color=S_GOOD, anchor="start")
    box(d, cx - 95, 8, 190, 40, "✔ GO — test carefully,\nlog everything, report it", stroke=S_GOOD,
        fill="#dcf5e0", size=8.5)
    sx = cx + 105
    for _, y in qs:
        arrow(d, sx, y, 330, y, color=S_CRIT)
        text(d, (sx + 330) / 2, y + 4, "NO", size=7.5, font="Sans-Bold", color=S_CRIT)
    d.add(Line(330, qs[0][1], 330, qs[2][1], strokeColor=C(S_CRIT), strokeWidth=1.3))
    box(d, 340, 150, W - 345, 76, "✖ STOP\nDon't touch it.\nGet permission in writing,\nor use your own lab.",
        stroke=S_CRIT, fill="#fbdede", size=8.5)
    arrow(d, 330, 183, 338, 183, color=S_CRIT)
    text(d, 340 + (W - 345) / 2, 120, "\"I was only looking\" and \"I was", size=7.6, color=INK_2)
    text(d, 340 + (W - 345) / 2, 109, "going to tell them\" are NOT", size=7.6, color=INK_2)
    text(d, 340 + (W - 345) / 2, 98, "legal defences.", size=7.6, color=INK_2)
    return d


def cia_triad():
    d = new(210)
    W = TEXT_W
    cx = W / 2
    top, left, right = (cx, 182), (cx - 150, 28), (cx + 150, 28)
    d.add(Polygon([*top, *right, *left], fillColor=C("#f2f6fc"), strokeColor=C(NAVY), strokeWidth=1.5))
    text(d, cx, 92, "PROTECT", size=11, font="Sans-Bold", color=NAVY)
    text(d, cx, 78, "THE DATA", size=11, font="Sans-Bold", color=NAVY)
    for (x, y), t, sub, col, anchor in [
        (top, "CONFIDENTIALITY", "only the right people can SEE it", BLUE, "middle"),
        (left, "INTEGRITY", "nobody can secretly CHANGE it", ORANGE, "middle"),
        (right, "AVAILABILITY", "it WORKS when you need it", AQUA, "middle")]:
        d.add(Circle(x, y, 9, fillColor=C(col), strokeColor=colors.white, strokeWidth=2))
    text(d, cx, 196, "CONFIDENTIALITY", size=9.5, font="Sans-Bold", color=BLUE_600)
    text(d, cx + 18, 172, "only the right people can SEE it", size=7.8, color=INK_2, anchor="start")
    text(d, cx - 150, 10, "INTEGRITY", size=9.5, font="Sans-Bold", color="#b4480f")
    text(d, cx - 150, 0, "nobody can secretly CHANGE it", size=7.8, color=INK_2)
    text(d, cx + 150, 10, "AVAILABILITY", size=9.5, font="Sans-Bold", color="#00806a")
    text(d, cx + 150, 0, "it WORKS when you need it", size=7.8, color=INK_2)
    d.add(String(cx - 160, 120, "e.g. encryption,", fontName="Sans", fontSize=7.4, fillColor=C(INK_2), textAnchor="end"))
    d.add(String(cx - 160, 110, "passwords, access rules", fontName="Sans", fontSize=7.4, fillColor=C(INK_2), textAnchor="end"))
    d.add(String(cx + 160, 120, "e.g. backups, redundancy,", fontName="Sans", fontSize=7.4, fillColor=C(INK_2), textAnchor="start"))
    d.add(String(cx + 160, 110, "DDoS protection, hashes", fontName="Sans", fontSize=7.4, fillColor=C(INK_2), textAnchor="start"))
    return pad(d, 14)


def defense_in_depth():
    d = new(220)
    W = TEXT_W
    cx, cy = 140, 108
    rings = [("Policies & training", NAVY, 104), ("Perimeter / firewall", BLUE, 86), ("Network segmentation", AQUA, 68),
             ("Host: patches, antivirus", VIOLET, 50), ("Application: secure code", ORANGE, 32)]
    for name, col, r in rings:
        d.add(Circle(cx, cy, r, fillColor=C(TINT[col]), strokeColor=C(col), strokeWidth=1.4))
    d.add(Circle(cx, cy, 16, fillColor=C(S_CRIT), strokeColor=colors.white, strokeWidth=2))
    text(d, cx, cy - 3, "DATA", size=8, font="Sans-Bold", color="#ffffff")
    for i, (name, col, r) in enumerate(rings):
        y = 190 - i * 30
        dy = max(min(y + 3 - cy, r - 4), -(r - 4))
        sx = cx + math.sqrt(r * r - dy * dy)
        d.add(Line(sx, cy + dy, 262, cy + dy, strokeColor=C(col), strokeWidth=0.9))
        d.add(Line(262, cy + dy, 280, y + 3, strokeColor=C(col), strokeWidth=0.9))
        d.add(Circle(280, y + 3, 2.5, fillColor=C(col), strokeColor=None))
        text(d, 288, y, name, size=9, font="Sans-Bold", anchor="start")
    text(d, 288, 32, "An attacker must beat EVERY layer.", size=8.5, color=INK_2, anchor="start")
    text(d, 288, 20, "You only need one layer to hold.", size=8.5, color=INK_2, anchor="start")
    return d


def risk_matrix():
    d = new(240)
    W = TEXT_W
    cell = 38
    x0, y0 = 120, 32
    for li in range(5):        # likelihood rows (1 bottom .. 5 top)
        for ii in range(5):    # impact columns
            score = (li + 1) * (ii + 1)
            if score >= 15:
                col, tc = S_CRIT, "#ffffff"
            elif score >= 9:
                col, tc = S_SERIOUS, INK
            elif score >= 4:
                col, tc = S_WARN, INK
            else:
                col, tc = S_GOOD, "#ffffff"
            x, y = x0 + ii * cell, y0 + li * cell
            d.add(Rect(x + 1, y + 1, cell - 2, cell - 2, rx=3, ry=3, fillColor=C(col), strokeColor=None))
            text(d, x + cell / 2, y + cell / 2 - 4, str(score), size=10, font="Sans-Bold", color=tc)
    for i in range(5):
        text(d, x0 + i * cell + cell / 2, y0 - 12, str(i + 1), size=8, color=INK_2)
        text(d, x0 - 10, y0 + i * cell + cell / 2 - 3, str(i + 1), size=8, color=INK_2)
    text(d, x0 + 2.5 * cell, y0 - 26, "IMPACT  (how bad if it happens)  →", size=8.5, font="Sans-Bold",
         color=INK_2)
    g = Group(String(0, 0, "LIKELIHOOD  →", fontName="Sans-Bold", fontSize=8.5, fillColor=C(INK_2),
                     textAnchor="middle"))
    g.translate(x0 - 26, y0 + 2.5 * cell)
    g.rotate(90)
    d.add(g)
    lx = x0 + 5 * cell + 30
    for i, (lab, col, rng) in enumerate([("Critical", S_CRIT, "15–25: fix now"), ("High", S_SERIOUS, "9–14: fix soon"),
                                         ("Medium", S_WARN, "4–8: plan a fix"), ("Low", S_GOOD, "1–3: accept / monitor")]):
        y = 190 - i * 26
        d.add(Rect(lx, y, 14, 14, rx=2, ry=2, fillColor=C(col), strokeColor=None))
        text(d, lx + 22, y + 3, lab, size=9, font="Sans-Bold", anchor="start")
        text(d, lx + 80, y + 3, rng, size=8.3, color=INK_2, anchor="start")
    text(d, lx, 70, "RISK = LIKELIHOOD × IMPACT", size=9.5, font="Sans-Bold", color=NAVY, anchor="start")
    return d


def tcpip_layers():
    d = new(250)
    W = TEXT_W
    osi = ["7 Application", "6 Presentation", "5 Session", "4 Transport", "3 Network", "2 Data Link", "1 Physical"]
    h = 28
    for i, n in enumerate(osi):
        y = 210 - i * h
        d.add(Rect(10, y, 120, h - 3, rx=3, ry=3, fillColor=C(PAPER_TINT), strokeColor=C(GRID)))
        text(d, 70, y + 9, n, size=8.3)
    tcp = [("Application", 3, ORANGE, "HTTP, HTTPS, DNS, SSH, FTP, SMTP", "the message itself"),
           ("Transport", 1, BLUE, "TCP (reliable), UDP (fast)", "ports: which program?"),
           ("Internet", 1, AQUA, "IP, ICMP (ping)", "IP addresses: which computer?"),
           ("Link", 2, VIOLET, "Ethernet, Wi-Fi, MAC addresses", "the local hop on cable/radio")]
    y = 210 + h
    for name, n, col, protos, role in tcp:
        top = y
        y -= n * h
        d.add(Rect(150, y, 120, n * h - 3, rx=4, ry=4, fillColor=C(TINT[col]), strokeColor=C(col), strokeWidth=1.3))
        text(d, 210, y + n * h / 2 - 5, name, size=9.5, font="Sans-Bold")
        text(d, 285, y + n * h / 2, protos, size=8.3, font="Sans-Bold", anchor="start")
        text(d, 285, y + n * h / 2 - 11, role, size=7.8, color=INK_2, anchor="start")
    text(d, 70, 242, "OSI model (theory)", size=8.5, font="Sans-Bold", color=INK_2)
    text(d, 210, 242, "TCP/IP (real life)", size=8.5, font="Sans-Bold", color=INK_2)
    text(d, 285, 242, "Examples & job", size=8.5, font="Sans-Bold", color=INK_2, anchor="start")
    return d


def handshake():
    d = new(190)
    W = TEXT_W
    lx, rx = 110, W - 110
    for x, name, col in [(lx, "CLIENT", BLUE), (rx, "SERVER :443", ORANGE)]:
        box(d, x - 55, 158, 110, 26, name, stroke=col, size=9)
        d.add(Line(x, 158, x, 12, strokeColor=C(GRID), strokeWidth=1.4, strokeDashArray=[4, 3]))
    msgs = [("1. SYN", "\"Can we talk?\"", True, 130), ("2. SYN-ACK", "\"Yes — can you hear me?\"", False, 92),
            ("3. ACK", "\"Loud and clear.\"", True, 54)]
    for lab, say, right, y in msgs:
        if right:
            arrow(d, lx, y, rx, y - 14, color=BLUE, width=1.5)
        else:
            arrow(d, rx, y, lx, y - 14, color=ORANGE, width=1.5)
        text(d, W / 2, y - 3, lab, size=9, font="Mono-Bold", color=NAVY)
        text(d, W / 2, y - 25, say, size=7.8, color=INK_2)
    text(d, W / 2, 6, "Connection open → data can flow. (A port scanner learns a port is OPEN when it gets a SYN-ACK.)",
         size=7.6, color=INK_2)
    return d


def dns_lookup():
    d = new(170)
    W = TEXT_W
    box(d, 5, 64, 95, 44, "Your computer\n\"where is\nexample.com?\"", stroke=BLUE, size=8)
    box(d, 150, 64, 100, 44, "DNS Resolver\n(your ISP or\n1.1.1.1 / 8.8.8.8)", stroke=AQUA, size=8)
    servers = [("Root server", "\"ask .com\"", 124), ("TLD server (.com)", "\"ask example's NS\"", 70),
               ("Authoritative NS", "\"93.184.215.14\"", 16)]
    for n, a, y in servers:
        box(d, W - 140, y, 135, 40, f"{n}\n{a}", stroke=VIOLET, size=8)
        arrow(d, 252, 86, W - 142, y + 20, color=INK_2, both=True)
    arrow(d, 102, 92, 148, 92, color=BLUE)
    arrow(d, 148, 78, 102, 78, color=GREEN)
    text(d, 125, 64, "answer", size=7, color=GREEN)
    text(d, 125, 98, "ask", size=7, color=BLUE)
    text(d, 200, 150, "Answers are cached, so the next lookup is instant.", size=8, color=INK_2)
    return d


def linux_tree():
    d = new(185)
    W = TEXT_W
    box(d, W / 2 - 25, 150, 50, 26, "/", stroke=NAVY, size=12)
    kids = [("/home", "your files"), ("/etc", "settings"), ("/var", "logs (/var/log)"), ("/bin", "programs"),
            ("/tmp", "scratch space"), ("/root", "admin's home")]
    bw = 82
    gap = (W - len(kids) * bw) / (len(kids) - 1)
    for i, (n, sub) in enumerate(kids):
        x = i * (bw + gap)
        box(d, x, 82, bw, 38, f"{n}\n{sub}", stroke=BLUE, size=8.5)
        d.add(Line(W / 2, 150, x + bw / 2, 120, strokeColor=C(INK_2), strokeWidth=1))
    box(d, 0, 18, bw, 36, "/home/ada\n~  (shortcut)", stroke=AQUA, size=8)
    d.add(Line(bw / 2, 82, bw / 2, 54, strokeColor=C(INK_2), strokeWidth=1))
    box(d, bw + gap, 18, bw, 36, "/etc/passwd\nuser list", stroke=AQUA, size=8)
    d.add(Line(1.5 * bw + gap, 82, 1.5 * bw + gap, 54, strokeColor=C(INK_2), strokeWidth=1))
    text(d, W - 5, 32, "Everything in Linux is a file, hanging off the root  /", size=8, color=INK_2, anchor="end")
    return d


def permissions():
    d = new(150)
    W = TEXT_W
    x0 = 60
    groups = [("OWNER", "rwx", "7", BLUE), ("GROUP", "r-x", "5", AQUA), ("OTHERS", "r--", "4", ORANGE)]
    text(d, x0 - 10, 98, "-", size=16, font="Mono-Bold", anchor="end")
    for i, (g, bits, num, col) in enumerate(groups):
        x = x0 + i * 120
        for j, ch in enumerate(bits):
            d.add(Rect(x + j * 34, 88, 32, 30, rx=3, ry=3, fillColor=C(TINT[col]), strokeColor=C(col), strokeWidth=1.2))
            text(d, x + j * 34 + 16, 97, ch, size=14, font="Mono-Bold")
            text(d, x + j * 34 + 16, 76, ["4", "2", "1"][j], size=7.5, color=INK_2)
        text(d, x + 51, 126, g, size=8.5, font="Sans-Bold", color=col if col != AQUA else "#00806a")
        text(d, x + 51, 52, f"= {num}", size=12, font="Sans-Bold", color=NAVY)
    text(d, x0 + 380, 103, "chmod 754 file", size=10, font="Mono-Bold", color=NAVY, anchor="start")
    text(d, W / 2, 26, "r = read (4)     w = write (2)     x = execute (1)      add them up per group",
         size=8.5, color=INK_2)
    text(d, W / 2, 12, "rwx = 4+2+1 = 7,   r-x = 4+0+1 = 5,   r-- = 4+0+0 = 4", size=8.5, font="Mono", color=INK_2)
    return d


def pentest_cycle():
    d = new(260)
    W = TEXT_W
    cx, cy = W / 2, 128
    phases = [("0. Plan & get", "permission", NAVY), ("1. Recon", "gather info", BLUE), ("2. Scanning", "find doors", AQUA),
              ("3. Enumeration", "list details", VIOLET), ("4. Exploitation", "prove the risk", ORANGE),
              ("5. Post-exploit", "measure impact", MAGENTA), ("6. Report", "help them fix", GREEN)]
    n = len(phases)
    pts = []
    for i, (t, sub, col) in enumerate(phases):
        a = math.pi / 2 - i * 2 * math.pi / n
        x, y = cx + 175 * math.cos(a), cy + 98 * math.sin(a)
        pts.append((x, y))
        box(d, x - 56, y - 17, 112, 34, f"{t}\n{sub}", stroke=col, size=8.4)
    for i in range(n):
        (x1, y1), (x2, y2) = pts[i], pts[(i + 1) % n]
        dx, dy = x2 - x1, y2 - y1
        L = math.hypot(dx, dy)
        kx = min(56 / abs(dx / L) if dx else 1e9, 17 / abs(dy / L) if dy else 1e9) + 4
        arrow(d, x1 + dx / L * kx, y1 + dy / L * kx, x2 - dx / L * kx, y2 - dy / L * kx)
    text(d, cx, cy + 6, "THE ETHICAL", size=10.5, font="Sans-Bold", color=NAVY)
    text(d, cx, cy - 8, "HACKING LIFECYCLE", size=10.5, font="Sans-Bold", color=NAVY)
    text(d, cx, cy - 24, "(stay inside scope at every step)", size=7.8, color=INK_2)
    return d


def three_step(d, y, h, labels, strokes, size=7.6):
    W = TEXT_W
    bw, gap = (W - 60) / 3, 30
    for i, (lab, col) in enumerate(zip(labels, strokes)):
        x = i * (bw + gap)
        box(d, x, y, bw, h, lab, stroke=col, size=size)
        if i < 2:
            arrow(d, x + bw + 2, y + h / 2, x + bw + gap - 2, y + h / 2)


def sqli_flow():
    d = new(215)
    W = TEXT_W
    three_step(d, 138, 60, ["Login form\nusername:\n' OR '1'='1' --",
                            "Bad code glues the\ninput into the\nSQL text",
                            "Database runs:\nWHERE name=''\nOR '1'='1' --\n\u2192 always TRUE: logged in!"],
               [RED, ORANGE, S_CRIT])
    text(d, W / 2, 122, "VULNERABLE", size=9, font="Sans-Bold", color=S_CRIT)
    d.add(Line(0, 112, W, 112, strokeColor=C(GRID), strokeWidth=1, strokeDashArray=[4, 3]))
    three_step(d, 38, 60, ["Login form\nusername:\n' OR '1'='1' --",
                           "Parameterized query\nsends SQL and data\nSEPARATELY",
                           "Database looks for a\nuser literally named\n' OR '1'='1' --\n\u2192 none found"],
               [INK_2, GREEN, S_GOOD])
    text(d, W / 2, 20, "FIXED: input is treated as data, never as code", size=9, font="Sans-Bold", color="#067a18")
    return d

def xss_flow():
    d = new(120)
    W = TEXT_W
    three_step(d, 38, 58, ["Attacker posts a\ncomment containing\n<script>...</script>",
                           "Site stores it and\nshows it to everyone\nWITHOUT escaping",
                           "Victim's browser\nRUNS the script\n(steals session)"],
               [RED, ORANGE, S_CRIT], size=8)
    text(d, W / 2, 16, "Fix: escape output (html.escape / template auto-escaping) + Content-Security-Policy",
         size=8.3, font="Sans-Bold", color="#067a18")
    return d

def crypto_compare():
    d = new(200)
    W = TEXT_W
    half = W / 2
    text(d, half / 2, 186, "SYMMETRIC  (one shared key)", size=9.5, font="Sans-Bold", color=BLUE_600)
    box(d, 5, 120, 70, 40, "Alice\n\"hi\"", stroke=BLUE, size=8.5)
    box(d, half - 85, 120, 70, 40, "Bob\n\"hi\"", stroke=BLUE, size=8.5)
    arrow(d, 77, 140, half - 87, 140, color=INK_2)
    text(d, half / 2 - 5, 146, "x8$Qz!", size=8.5, font="Mono-Bold", color=S_CRIT)
    text(d, half / 2 - 5, 104, "Same key locks and unlocks.", size=8, color=INK_2)
    text(d, half / 2 - 5, 92, "Fast. e.g. AES. Problem: how do", size=8, color=INK_2)
    text(d, half / 2 - 5, 80, "you share the key secretly?", size=8, color=INK_2)
    key(d, 40, 168, YELLOW)
    key(d, half - 50, 168, YELLOW)
    text(d, half + half / 2, 186, "ASYMMETRIC  (key pair)", size=9.5, font="Sans-Bold", color="#b4480f")
    box(d, half + 5, 120, 70, 40, "Alice\n\"hi\"", stroke=ORANGE, size=8.5)
    box(d, W - 85, 120, 70, 40, "Bob\n\"hi\"", stroke=ORANGE, size=8.5)
    arrow(d, half + 77, 140, W - 87, 140, color=INK_2)
    text(d, half + half / 2, 146, "Lm#09@", size=8.5, font="Mono-Bold", color=S_CRIT)
    key(d, half + 40, 168, GREEN)
    key(d, W - 50, 168, RED)
    text(d, half + 40, 158 + 2, "", size=7)
    text(d, half + half / 2, 104, "Encrypt with Bob's PUBLIC key (green);", size=8, color=INK_2)
    text(d, half + half / 2, 92, "only Bob's PRIVATE key (red) opens it.", size=8, color=INK_2)
    text(d, half + half / 2, 80, "e.g. RSA, elliptic curves. Slower.", size=8, color=INK_2)
    d.add(Line(half, 60, half, 190, strokeColor=C(GRID), strokeWidth=1))
    text(d, W / 2, 30, "HTTPS uses BOTH: asymmetric to agree on a key, then symmetric for speed.", size=8.5,
         font="Sans-Bold", color=NAVY)
    return d


def key(d, x, y, col):
    d.add(Circle(x, y, 6, fillColor=C(col), strokeColor=C(INK), strokeWidth=0.8))
    d.add(Rect(x + 5, y - 1.5, 16, 3, fillColor=C(col), strokeColor=C(INK), strokeWidth=0.8))
    d.add(Rect(x + 16, y - 6, 3, 5, fillColor=C(col), strokeColor=C(INK), strokeWidth=0.6))


def hashing_diagram():
    d = new(120)
    W = TEXT_W
    box(d, 5, 62, 115, 36, "\"password123\"", stroke=BLUE, bold_first=False, size=8.5)
    box(d, 5, 12, 115, 36, "\"password124\"", stroke=BLUE, bold_first=False, size=8.5)
    box(d, 175, 30, 110, 50, "HASH FUNCTION\none-way blender", stroke=VIOLET, size=8.5)
    box(d, 340, 62, W - 345, 36, "ef92b778bafe771e8924...", stroke=INK_2, bold_first=False, size=8)
    box(d, 340, 12, W - 345, 36, "33631376724e5d5480fa...", stroke=INK_2, bold_first=False, size=8)
    for y in (80, 30):
        arrow(d, 122, y, 173, 55 + (y - 55) * 0.3)
        arrow(d, 287, 55 + (y - 55) * 0.3, 338, y)
    text(d, W / 2, 106, "Tiny change in → totally different fingerprint out. You can't run it backwards.",
         size=8.3, color=INK_2)
    return d


def phishing_anatomy():
    d = new(225)
    W = TEXT_W
    ex, ew = 10, 300
    d.add(Rect(ex, 10, ew, 205, rx=6, ry=6, fillColor=colors.white, strokeColor=C(INK_2), strokeWidth=1.2))
    d.add(Rect(ex, 190, ew, 25, rx=6, ry=6, fillColor=C(PAPER_TINT), strokeColor=C(INK_2), strokeWidth=1.2))
    lines = [(198, "From: PayPaI Security <alert@paypa1-support.co>", "Sans", 7.6),
             (172, "Subject: URGENT!! Account suspended in 24 hours", "Sans-Bold", 8),
             (150, "Dear Valued Customer,", "Sans", 8),
             (134, "We detected unusual activity. Verify your", "Sans", 8),
             (122, "identity immediately or lose access forever.", "Sans", 8),
             (64, "Thank you, The Security Team", "Sans", 8),
             (40, "Attachment: invoice_details.zip", "Sans", 7.8)]
    for y, s, f, sz in lines:
        text(d, ex + 10, y, s, size=sz, font=f, anchor="start")
    d.add(Rect(ex + 60, 86, 170, 22, rx=4, ry=4, fillColor=C(BLUE), strokeColor=None))
    text(d, ex + 145, 93, "VERIFY ACCOUNT NOW", size=8, font="Sans-Bold", color="#ffffff")
    flags = [(201, "1  Look-alike sender: capital I for l, '1' for 'l'"),
             (175, "2  Urgency + threats: rushes you past thinking"),
             (150, "3  Generic greeting: they don't know your name"),
             (97, "4  Button hides the real link: hover first!"),
             (43, "5  Unexpected attachment: zip/exe/macro docs")]
    for y, s in flags:
        d.add(Circle(ex + ew + 14, y + 3, 7, fillColor=C(S_CRIT), strokeColor=None))
        text(d, ex + ew + 14, y, s[0], size=8, font="Sans-Bold", color="#ffffff")
        text(d, ex + ew + 26, y, s[3:], size=7.9, anchor="start")
        d.add(Line(ex + ew - 4, y + 3, ex + ew + 6, y + 3, strokeColor=C(S_CRIT), strokeWidth=1))
    return d


def lab_network():
    d = new(250)
    W = TEXT_W
    d.add(Rect(5, 8, W - 10, 232, rx=10, ry=10, fillColor=C("#fafbfd"), strokeColor=C(NAVY), strokeWidth=1.5))
    text(d, 18, 224, "YOUR COMPUTER (the host)", size=9, font="Sans-Bold", color=NAVY, anchor="start")
    text(d, 18, 212, "running VirtualBox / VMware / UTM", size=7.8, color=INK_2, anchor="start")
    d.add(Rect(30, 26, W - 60, 172, rx=8, ry=8, fillColor=C("#f4f0fd"), strokeColor=C(VIOLET), strokeWidth=1.2,
               strokeDashArray=[5, 3]))
    text(d, 42, 184, "ISOLATED virtual network (Host-only / Internal) — no route to the internet or your home Wi-Fi",
         size=7.8, font="Sans-Bold", color=VIOLET, anchor="start")
    box(d, 50, 100, 120, 56, "ATTACKER VM\nKali Linux\n10.10.10.5", stroke=BLUE, size=8.5)
    box(d, W / 2 - 60, 40, 120, 56, "TARGET VM\nMetasploitable 2\n10.10.10.20", stroke=RED, size=8.5)
    box(d, W - 170, 100, 120, 56, "TARGET VM\nOWASP Juice Shop\n10.10.10.30", stroke=ORANGE, size=8.5)
    d.add(Circle(W / 2, 128, 10, fillColor=C(VIOLET), strokeColor=None))
    text(d, W / 2, 125, "SW", size=6.5, font="Sans-Bold", color="#ffffff")
    for x, y in [(170, 128), (W - 170, 128), (W / 2, 96)]:
        d.add(Line(W / 2, 128, x, y, strokeColor=C(VIOLET), strokeWidth=1.3))
    text(d, W / 2, 144, "virtual switch", size=7.2, color=INK_2)
    return d


def disclosure_timeline():
    d = new(130)
    W = TEXT_W
    y = 64
    d.add(Line(20, y, W - 20, y, strokeColor=C(NAVY), strokeWidth=2))
    events = [("Day 0", "You find a bug", "stop testing; write\nit up privately", BLUE),
              ("Day 1", "Report privately", "security.txt, bug\nbounty page, CERT", AQUA),
              ("Day 1–7", "Vendor confirms", "they reproduce it;\nyou answer questions", VIOLET),
              ("~Day 90", "Fix released", "common default\ndeadline (negotiable)", ORANGE),
              ("After fix", "Public write-up", "only with agreement;\ncredit given", GREEN)]
    step = (W - 60) / (len(events) - 1)
    for i, (day, t, sub, col) in enumerate(events):
        x = 30 + i * step
        d.add(Circle(x, y, 7, fillColor=C(col), strokeColor=colors.white, strokeWidth=2))
        text(d, x, y + 16, day, size=8.5, font="Sans-Bold", color=NAVY)
        text(d, x, y + 28, t, size=8.4, font="Sans-Bold")
        for j, ln in enumerate(sub.split("\n")):
            text(d, x, y - 20 - j * 10, ln, size=7.6, color=INK_2)
    return d


def career_path():
    d = new(225)
    W = TEXT_W
    stages = [("FOUNDATIONS", ["Python basics", "Linux CLI", "Networking", "How the web works"], AQUA),
              ("SECURITY CORE", ["CIA, risk, crypto", "OWASP Top 10", "Ethics & law", "Home lab"], BLUE),
              ("HANDS-ON", ["CTFs & labs", "Web app testing", "Write reports", "First cert"], ORANGE),
              ("SPECIALIZE", ["Pentesting / red team", "SOC / blue team", "AppSec / DevSecOps", "Cloud / forensics"], VIOLET)]
    bw = (W - 3 * 18) / 4
    for i, (name, items, col) in enumerate(stages):
        x = i * (bw + 18)
        h = 120 + i * 22
        d.add(Rect(x, 10, bw, h, rx=6, ry=6, fillColor=C(TINT[col]), strokeColor=C(col), strokeWidth=1.3))
        text(d, x + bw / 2, h - 8, name, size=8.6, font="Sans-Bold")
        text(d, x + bw / 2, h - 20, f"stage {i + 1}", size=7.4, color=INK_2)
        for j, it in enumerate(items):
            text(d, x + 10, h - 42 - j * 17, "• " + it, size=8, anchor="start")
        if i < 3:
            arrow(d, x + bw + 2, 50, x + bw + 16, 50)
    text(d, W / 2, 214, "Each stage builds on the one before — don't skip the foundations.", size=8.5,
         color=INK_2)
    return d


def report_structure():
    d = new(205)
    W = TEXT_W
    parts = [("1. Executive summary", "1 page, no jargon, for the boss: overall risk, top issues", NAVY),
             ("2. Scope & methodology", "what you tested, when, how, and what was off-limits", BLUE),
             ("3. Findings (one per issue)", "title • severity • evidence • steps to reproduce • impact", ORANGE),
             ("4. Recommendations", "specific fixes, ordered by priority", GREEN),
             ("5. Appendix", "raw tool output, screenshots, hashes of evidence", VIOLET)]
    for i, (t, sub, col) in enumerate(parts):
        y = 168 - i * 38
        d.add(Rect(10, y, W - 20, 32, rx=5, ry=5, fillColor=C(TINT[col]), strokeColor=C(col), strokeWidth=1.2))
        d.add(Rect(10, y, 8, 32, fillColor=C(col), strokeColor=None))
        text(d, 28, y + 12, t, size=9.2, font="Sans-Bold", anchor="start")
        text(d, 210, y + 12, sub, size=8.2, color=INK_2, anchor="start")
    return d
