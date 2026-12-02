"""Data charts, drawn by hand so every label, gap and colour is controlled."""
import math
from reportlab.graphics.shapes import Drawing, Rect, String, Line, Circle
from engine import (C, TEXT_W, BLUE, ORANGE, AQUA, VIOLET, INK, INK_2, GRID, NAVY,
                    S_GOOD, S_WARN, S_SERIOUS, S_CRIT)
from diagrams import text

# ---------------------------------------------------------------- password cracking
CHARSET = 95                 # printable ASCII characters
FAST_RATE = 1e11             # guesses/sec: fast unsalted hash (e.g. MD5) on a multi-GPU rig
SLOW_RATE = 1e4              # guesses/sec: deliberately slow hash (bcrypt, high cost)
LENGTHS = [6, 8, 10, 12, 14]


def human_time(sec):
    units = [("seconds", 1), ("minutes", 60), ("hours", 3600), ("days", 86400), ("years", 31_557_600)]
    if sec < 1:
        return "< 1 second"
    name, size = units[0]
    for n, s in units:
        if sec >= s:
            name, size = n, s
    v = sec / size
    if name == "years":
        if v >= 1e12:
            return f"{v / 1e12:,.0f} trillion years"
        if v >= 1e9:
            return f"{v / 1e9:,.0f} billion years"
        if v >= 1e6:
            return f"{v / 1e6:,.0f} million years"
        return f"{v:,.1f} years" if v < 10 else f"{v:,.0f} years"
    return f"{v:,.1f} {name}" if v < 10 else f"{v:,.0f} {name}"


def crack_times():
    rows = []
    for n in LENGTHS:
        space = CHARSET ** n
        rows.append((n, space / 2 / FAST_RATE, space / 2 / SLOW_RATE))
    return rows


def password_chart():
    d = Drawing(TEXT_W, 275)
    W = TEXT_W
    x0, y0, pw, ph = 70, 40, W - 90, 190
    lo, hi = 0, 23            # log10 seconds axis
    def ypos(sec):
        return y0 + (math.log10(max(sec, 1)) - lo) / (hi - lo) * ph
    # recessive grid with human-friendly reference lines
    refs = [(1, "1 second"), (3600, "1 hour"), (86400 * 365.25, "1 year"), (86400 * 365.25 * 1e3, "1,000 years"),
            (86400 * 365.25 * 1e6, "1 million yrs"), (86400 * 365.25 * 1e9, "1 billion yrs"),
            (86400 * 365.25 * 1e12, "1 trillion yrs"), (86400 * 365.25 * 1e15, "1 quadrillion yrs")]
    for sec, lab in refs:
        y = ypos(sec)
        if y > y0 + ph + 1:
            continue
        d.add(Line(x0, y, x0 + pw, y, strokeColor=C(GRID), strokeWidth=0.5))
        text(d, x0 - 5, y - 3, lab, size=6.8, color=INK_2, anchor="end")
    d.add(Line(x0, y0, x0 + pw, y0, strokeColor=C(INK_2), strokeWidth=0.8))
    groups = crack_times()
    gw = pw / len(groups)
    bw = 26
    for i, (n, fast, slow) in enumerate(groups):
        gx = x0 + i * gw + gw / 2
        for j, (sec, col) in enumerate([(fast, BLUE), (slow, ORANGE)]):
            bx = gx - bw - 1 + j * (bw + 2)          # 2pt surface gap between bars
            top = ypos(sec)
            h = max(top - y0, 1.5)
            d.add(Rect(bx, y0, bw, h, rx=3, ry=3, fillColor=C(col), strokeColor=None))
            d.add(Rect(bx, y0, bw, min(h, 4), fillColor=C(col), strokeColor=None))  # square at baseline
        text(d, gx, y0 - 13, f"{n} characters", size=8, font="Sans-Bold")
    # direct labels on the extremes only (selective, not every bar)
    n0, f0, s0 = groups[1]
    text(d, x0 + 1 * gw + gw / 2 - bw / 2, ypos(f0) + 4, human_time(f0), size=6.6, color=INK)
    text(d, x0 + 1 * gw + gw / 2 + bw / 2 + 2, ypos(s0) + 4, human_time(s0), size=6.6, color=INK)
    n3, f3, s3 = groups[2]
    text(d, x0 + 2 * gw + gw / 2 - bw / 2, ypos(f3) + 4, human_time(f3), size=6.6, color=INK)
    # legend (two series -> legend always present)
    lx = x0 + 6
    for k, (lab, col) in enumerate([("Fast hash (MD5-style), 100 billion guesses/sec", BLUE),
                                    ("Slow hash (bcrypt-style), 10,000 guesses/sec", ORANGE)]):
        y = 262 - k * 13
        d.add(Rect(lx, y - 1, 10, 9, rx=2, ry=2, fillColor=C(col), strokeColor=None))
        text(d, lx + 15, y, lab, size=7.8, anchor="start")
    text(d, x0 + pw / 2, 6, "Average time to brute-force a RANDOM password (95 possible characters), log scale",
         size=7.6, color=INK_2)
    return d


def password_table_rows():
    rows = [["Length", "Possible passwords", "Fast hash (avg)", "Slow hash (avg)"]]
    for n, fast, slow in crack_times():
        rows.append([f"{n}", "{} \u00d7 10<super>{}</super>".format(*f"{CHARSET ** n:.2e}".split("e+")), human_time(fast), human_time(slow)])
    return rows


# ---------------------------------------------------------------- CVSS scale
def cvss_scale():
    d = Drawing(TEXT_W, 120)
    W = TEXT_W
    x0, pw = 20, W - 40
    y, h = 40, 38
    bands = [(0.0, 0.1, "None", "#bdbdbd", "0.0", INK), (0.1, 4.0, "Low", S_GOOD, "0.1\u20133.9", "#ffffff"),
             (4.0, 7.0, "Medium", S_WARN, "4.0\u20136.9", INK), (7.0, 9.0, "High", S_SERIOUS, "7.0\u20138.9", INK),
             (9.0, 10.0, "Critical", S_CRIT, "9.0\u201310.0", "#ffffff")]
    def xp(v):
        return x0 + v / 10 * pw
    for a, b, name, col, rng, tc in bands:
        x1, x2 = xp(a), xp(b)
        d.add(Rect(x1 + 1, y, max(x2 - x1 - 2, 2), h, rx=3, ry=3, fillColor=C(col), strokeColor=None))
        if name == "None":
            text(d, x1, y - 22, "None = 0.0", size=7.5, font="Sans-Bold", anchor="start")
            continue
        mid = (x1 + x2) / 2
        text(d, mid, y + 22, name, size=9 if name != "Critical" else 8, font="Sans-Bold", color=tc)
        text(d, mid, y + 9, rng, size=7.6 if name != "Critical" else 6.8, color=tc)
    for v in range(0, 11):
        d.add(Line(xp(v), y - 4, xp(v), y, strokeColor=C(INK_2), strokeWidth=0.6))
        if v not in (0,):
            text(d, xp(v), y - 13, str(v), size=6.8, color=INK_2)
    for v, lab, up in [(5.4, "e.g. reflected XSS needing a click", 14),
                       (9.8, "e.g. unauthenticated remote code execution", 30)]:
        d.add(Line(xp(v), y + h, xp(v), y + h + up, strokeColor=C(INK), strokeWidth=0.8))
        d.add(Circle(xp(v), y + h + up, 2, fillColor=C(INK), strokeColor=None))
        anchor = "end" if v > 9 else "middle"
        text(d, xp(v) + (3 if anchor == "end" else 0), y + h + up + 5, lab, size=7.2, color=INK_2, anchor=anchor)
    return d


# ---------------------------------------------------------------- 12-week Gantt
PLAN = [
    ("Ethics, law & your lab setup", 1, 1, VIOLET),
    ("Python basics", 1, 3, BLUE),
    ("Python data, files & Git", 3, 4, BLUE),
    ("Linux command line", 3, 5, AQUA),
    ("Networking fundamentals", 5, 6, AQUA),
    ("Web, HTTP & SQL", 6, 7, BLUE),
    ("Security fundamentals & crypto", 7, 8, AQUA),
    ("Recon & scanning (in your lab)", 8, 9, ORANGE),
    ("Web vulnerabilities (OWASP)", 9, 11, ORANGE),
    ("Passwords & hashing labs", 10, 11, ORANGE),
    ("First CTF + write a report", 12, 12, VIOLET),
]
TRACKS = [("Coding", BLUE), ("Foundations", AQUA), ("Hacking skills", ORANGE), ("Ethics & practice", VIOLET)]


def gantt():
    rows = len(PLAN)
    rh = 19
    d = Drawing(TEXT_W, rows * rh + 70)
    W = TEXT_W
    lx, x0 = 0, 175
    pw = W - x0 - 5
    top = rows * rh + 40
    cw = pw / 12
    for w in range(12):
        x = x0 + w * cw
        if w % 2 == 0:
            d.add(Rect(x, top - rows * rh, cw, rows * rh, fillColor=C("#f6f7f9"), strokeColor=None))
        text(d, x + cw / 2, top + 5, f"W{w + 1}", size=7.5, font="Sans-Bold", color=INK_2)
    for i, (name, a, b, col) in enumerate(PLAN):
        y = top - (i + 1) * rh
        text(d, x0 - 8, y + 6, name, size=7.9, anchor="end")
        d.add(Rect(x0 + (a - 1) * cw + 1, y + 3, (b - a + 1) * cw - 2, rh - 6, rx=4, ry=4, fillColor=C(col),
                   strokeColor=None))
    lx = x0
    for k, (lab, col) in enumerate(TRACKS):
        x = lx + k * (pw / 4)
        d.add(Rect(x, 8, 10, 9, rx=2, ry=2, fillColor=C(col), strokeColor=None))
        text(d, x + 14, 9, lab, size=7.8, anchor="start")
    return d


# ---------------------------------------------------------------- time budget (single series)
def weekly_hours():
    items = [("Hands-on practice (labs, CTFs, coding)", 4.0), ("Reading / video lessons", 2.5),
             ("Taking notes & reviewing", 1.5), ("Building a project", 1.5), ("Community & write-ups", 0.5)]
    d = Drawing(TEXT_W, len(items) * 22 + 30)
    W = TEXT_W
    x0 = 210
    pw = W - x0 - 60
    mx = 4.0
    for i, (lab, h) in enumerate(items):
        y = len(items) * 22 + 6 - (i + 1) * 22
        text(d, x0 - 8, y + 5, lab, size=8, anchor="end")
        w = h / mx * pw
        d.add(Rect(x0, y, w, 14, rx=3, ry=3, fillColor=C(BLUE), strokeColor=None))
        d.add(Rect(x0, y, 4, 14, fillColor=C(BLUE), strokeColor=None))
        text(d, x0 + w + 6, y + 4, f"{h:g} h", size=8, font="Sans-Bold", anchor="start")
    return d
