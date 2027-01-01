"""Diagrams and charts for the Raspberry Pi project book."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "src"))

from reportlab.graphics.shapes import Rect, Line, Circle, Polygon, PolyLine, String
from reportlab.lib import colors
from engine import (C, TEXT_W, BLUE, ORANGE, AQUA, YELLOW, MAGENTA, GREEN, VIOLET, RED, BLUE_600, INK, INK_2,
                    GRID, NAVY, PAPER_TINT, S_GOOD, S_WARN, S_CRIT)
from diagrams import text, box, arrow, new, key, TINT

W = TEXT_W
PCB = "#1f7a4a"


def _lock(d, x, y, col=NAVY):
    d.add(Rect(x, y, 16, 12, rx=2, ry=2, fillColor=C(col), strokeColor=None))
    d.add(PolyLine([x + 3.5, y + 12, x + 3.5, y + 18, x + 12.5, y + 18, x + 12.5, y + 12],
                   strokeColor=C(col), strokeWidth=2.2))


# ---------------------------------------------------------------- 1. the board
def pi_board():
    d = new(235)
    bx, by, bw, bh = 120, 30, 250, 165
    d.add(Rect(bx, by, bw, bh, rx=10, ry=10, fillColor=C(PCB), strokeColor=C("#145234"), strokeWidth=1.5))
    for hx, hy in [(bx + 10, by + 10), (bx + bw - 10, by + 10), (bx + 10, by + bh - 10), (bx + bw - 10, by + bh - 10)]:
        d.add(Circle(hx, hy, 4, fillColor=C("#d8c27a"), strokeColor=None))
    # GPIO header along the top edge
    for i in range(20):
        for r in range(2):
            d.add(Rect(bx + 22 + i * 9.6, by + bh - 22 + r * 8, 6, 6, fillColor=C("#e2b33c"), strokeColor=None))
    # CPU + RAM
    d.add(Rect(bx + 60, by + 60, 56, 56, rx=3, ry=3, fillColor=C("#c9ced6"), strokeColor=C("#8a929e")))
    text(d, bx + 88, by + 85, "CPU", size=9, font="Sans-Bold")
    d.add(Rect(bx + 135, by + 70, 40, 36, rx=2, ry=2, fillColor=C("#2b2f36"), strokeColor=None))
    text(d, bx + 155, by + 85, "RAM", size=8, font="Sans-Bold", color="#ffffff")
    # USB + Ethernet on the right edge
    for j, (lab, col) in enumerate([("USB", BLUE), ("USB", BLUE), ("LAN", "#b0b7c1")]):
        d.add(Rect(bx + bw - 30, by + 18 + j * 44, 42, 34, rx=2, ry=2, fillColor=C(col), strokeColor=C("#555")))
        text(d, bx + bw - 9, by + 32 + j * 44, lab, size=7, font="Sans-Bold", color="#ffffff")
    # power + HDMI on the bottom edge
    d.add(Rect(bx + 22, by - 6, 22, 12, rx=3, ry=3, fillColor=C("#9aa1ab"), strokeColor=C("#555")))
    for k in range(2):
        d.add(Rect(bx + 62 + k * 30, by - 6, 20, 11, rx=2, ry=2, fillColor=C("#9aa1ab"), strokeColor=C("#555")))
    # microSD slot (left edge)
    d.add(Rect(bx - 8, by + 75, 14, 24, rx=2, ry=2, fillColor=C("#9aa1ab"), strokeColor=C("#555")))
    # labels with leader lines
    def lab(x1, y1, x2, y2, s1, s2, anchor):
        d.add(Line(x1, y1, x2, y2, strokeColor=C(INK_2), strokeWidth=0.7))
        d.add(Circle(x1, y1, 1.8, fillColor=C(INK), strokeColor=None))
        text(d, x2 + (3 if anchor == "start" else -3), y2 + 2, s1, size=8, font="Sans-Bold", anchor=anchor)
        text(d, x2 + (3 if anchor == "start" else -3), y2 - 8, s2, size=7.2, color=INK_2, anchor=anchor)
    d.add(Line(bx + 110, by + bh - 6, bx + 110, by + bh + 12, strokeColor=C(INK_2), strokeWidth=0.7))
    text(d, bx + 110, by + bh + 27, "40-pin GPIO header", size=8, font="Sans-Bold")
    text(d, bx + 110, by + bh + 17, "wire up LEDs, buttons, sensors", size=7.2, color=INK_2)
    text(d, bx + 88, by + 72, "the brain", size=6.8, color=INK_2)
    text(d, bx + 155, by + 60, "memory", size=6.8, color="#d6f0e0")
    lab(bx - 1, by + 87, 95, 118, "microSD card", "the Pi's hard drive", "end")
    lab(bx + 33, by - 2, 95, 56, "USB-C power", "use a proper 5V supply", "end")
    lab(bx + 82, by - 2, 95, 20, "2 \u00d7 micro-HDMI", "screen (optional)", "end")
    lab(bx + bw + 12, by + 123, 395, 140, "Ethernet (LAN)", "the steadiest connection", "start")
    lab(bx + bw + 12, by + 57, 395, 70, "USB ports", "keyboard, Wi-Fi adapter", "start")
    text(d, bx + bw / 2 + 40, 6, "Simplified, not to scale. Wi-Fi + Bluetooth are built in.", size=7.5,
         color=INK_2)
    return d


# ---------------------------------------------------------------- 2. price chart (single series, emphasis)
PRICES = [("1 GB", 45.0), ("2 GB", 77.5), ("4 GB", 110.0), ("8 GB", 180.0), ("16 GB", 385.0)]


def price_chart():
    d = new(200)
    x0, y0, pw, ph = 45, 30, W - 60, 140
    mx = 400
    for v in range(0, 401, 100):
        y = y0 + v / mx * ph
        d.add(Line(x0, y, x0 + pw, y, strokeColor=C(GRID), strokeWidth=0.5))
        text(d, x0 - 6, y - 3, f"${v}", size=7.2, color=INK_2, anchor="end")
    gw = pw / len(PRICES)
    bw = 44
    for i, (lab, v) in enumerate(PRICES):
        cx = x0 + i * gw + gw / 2
        h = v / mx * ph
        col = BLUE if lab in ("2 GB", "4 GB") else "#b9c2ce"
        d.add(Rect(cx - bw / 2, y0, bw, h, rx=3, ry=3, fillColor=C(col), strokeColor=None))
        d.add(Rect(cx - bw / 2, y0, bw, min(h, 4), fillColor=C(col), strokeColor=None))
        amt = f"${v:,.2f}" if v % 1 else f"${v:,.0f}"
        if lab == "8 GB":
            amt = "~$180"
        text(d, cx, y0 + h + 5, amt, size=8, font="Sans-Bold")
        text(d, cx, y0 - 13, lab, size=8.2, font="Sans-Bold")
    text(d, x0 + 1.5 * gw + gw / 2, y0 + 110 / mx * ph + 22, "plenty for every project in this book",
         size=7.8, color=BLUE_600, font="Sans-Bold")
    d.add(Line(x0 + 1 * gw + gw / 2 - bw / 2, y0 + 110 / mx * ph + 17, x0 + 2 * gw + gw / 2 + bw / 2,
               y0 + 110 / mx * ph + 17, strokeColor=C(BLUE_600), strokeWidth=0.8))
    return d


# ---------------------------------------------------------------- 3. starter kit cost
KIT = [("Raspberry Pi 5 (2 GB)", 77.5, True), ("Official 27 W USB-C power supply", 12, True),
       ("microSD card, 64 GB (A2 speed class)", 12, True), ("Case with fan", 10, True),
       ("Ethernet cable", 5, True), ("LED, resistors, jumper wires (for Project 6)", 6, True),
       ("USB Wi-Fi adapter with monitor mode (optional)", 35, False)]


def kit_chart():
    rh = 21
    d = new(len(KIT) * rh + 34)
    x0 = 230
    pw = W - x0 - 60
    mx = 80
    top = len(KIT) * rh + 20
    for i, (lab, v, need) in enumerate(KIT):
        y = top - (i + 1) * rh
        text(d, x0 - 8, y + 5, lab, size=7.9, anchor="end", color=INK if need else INK_2)
        w = v / mx * pw
        col = BLUE if need else "#b9c2ce"
        d.add(Rect(x0, y, w, 14, rx=3, ry=3, fillColor=C(col), strokeColor=None))
        d.add(Rect(x0, y, 4, 14, fillColor=C(col), strokeColor=None))
        amt = f"${v:,.2f}" if v % 1 else f"${v:,.0f}"
        text(d, x0 + w + 6, y + 4, amt, size=8, font="Sans-Bold", anchor="start")
    total = sum(v for _, v, need in KIT if need)
    text(d, x0, 4, f"Must-haves total: about ${total:,.0f}  (grey = optional)", size=8.2, font="Sans-Bold",
         anchor="start", color=NAVY)
    return d


# ---------------------------------------------------------------- 4. setup flow
def setup_flow():
    d = new(190)
    bw, bh, gap = (W - 40) / 3, 62, 20
    steps = [("1  Get Imager", "free app from\nraspberrypi.com", BLUE),
             ("2  Pick device + OS", "Pi 5 \u2192 Raspberry Pi OS\nLite (64-bit)", BLUE),
             ("3  Customise", "name, user, password,\nWi-Fi, turn on SSH", VIOLET),
             ("4  Write the card", "microSD in laptop,\nclick Write, wait", VIOLET),
             ("5  Boot the Pi", "card in, plug power,\nwait ~2 minutes", AQUA),
             ("6  Log in remotely", "ssh you@pi-lab.local\nfrom your laptop", GREEN)]
    for i, (t, sub, col) in enumerate(steps):
        row, c = divmod(i, 3)
        x = c * (bw + gap)
        y = 112 - row * 95
        box(d, x, y, bw, bh, t + "\n" + sub, stroke=col, size=8.6)
        if c < 2:
            arrow(d, x + bw + 2, y + bh / 2, x + bw + gap - 2, y + bh / 2)
    # wrap arrow from step 3 down to step 4
    x3 = 2 * (bw + gap) + bw / 2
    d.add(PolyLine([x3, 112, x3, 96, bw / 2, 96], strokeColor=C(INK_2), strokeWidth=1.3))
    arrow(d, bw / 2, 96, bw / 2, 76)
    return d


# ---------------------------------------------------------------- 5. home lab map
def home_lab():
    d = new(255)
    for cx, cy, r in [(60, 222, 16), (80, 230, 18), (102, 222, 15), (82, 213, 14)]:
        d.add(Circle(cx, cy, r, fillColor=C("#eef1f5"), strokeColor=None))
    text(d, 81, 218, "Internet", size=8.5, font="Sans-Bold", color=INK_2)
    d.add(Rect(130, 10, W - 135, 240, rx=10, ry=10, fillColor=C("#f7fbf8"), strokeColor=C(GREEN),
               strokeWidth=1.6, strokeDashArray=[6, 3]))
    text(d, 145, 234, "YOUR home network  (e.g. 192.168.1.0/24)  \u2014 the only place you test",
         size=8.4, font="Sans-Bold", color="#067a18", anchor="start")
    box(d, 150, 160, 110, 48, "Router\n192.168.1.1", stroke=INK_2, size=8.5)
    arrow(d, 112, 218, 148, 192, both=True)
    box(d, 150, 28, 120, 60, "Your laptop\nyou: admin + attacker\n192.168.1.20", stroke=BLUE, size=8.3)
    box(d, 300, 140, 135, 70, "pi-lab (the Pi)\ntools + practice targets\n192.168.1.50\nwired by Ethernet",
        stroke=MAGENTA, size=8.3)
    box(d, 300, 28, 60, 44, "Phone", stroke=GRID, fill="#ffffff", size=8, color=INK_2)
    box(d, 375, 28, 60, 44, "Smart TV", stroke=GRID, fill="#ffffff", size=8, color=INK_2)
    arrow(d, 205, 158, 205, 90, both=True)
    arrow(d, 262, 184, 298, 178, both=True, color=MAGENTA)
    arrow(d, 240, 158, 325, 74, both=True, color=GRID)
    arrow(d, 255, 158, 395, 74, both=True, color=GRID)
    text(d, 367, 128, "you reach it over SSH,", size=7.2, color=INK_2)
    text(d, 367, 119, "through the router", size=7.2, color=INK_2)
    box(d, 5, 30, 110, 66, "Neighbour's Wi-Fi\nschool / work /\ncafe networks", stroke=S_CRIT, size=8)
    text(d, 60, 18, "\u2717  OFF LIMITS", size=8.5, font="Sans-Bold", color=S_CRIT)
    return d


# ---------------------------------------------------------------- 6. SSH keys
def ssh_keys():
    d = new(150)
    bw = 140
    box(d, 10, 30, bw, 96, "", stroke=BLUE, size=9)
    text(d, 10 + bw / 2, 110, "YOUR LAPTOP", size=9, font="Sans-Bold")
    key(d, 30, 70, YELLOW)
    text(d, 62, 74, "private key", size=8.5, font="Sans-Bold", anchor="start")
    text(d, 62, 63, "never leaves", size=7.5, color=INK_2, anchor="start")
    text(d, 62, 53, "your laptop", size=7.5, color=INK_2, anchor="start")
    box(d, W - 10 - bw, 30, bw, 96, "", stroke=MAGENTA, size=9)
    text(d, W - 10 - bw / 2, 110, "THE PI", size=9, font="Sans-Bold")
    _lock(d, W - bw + 8, 62)
    text(d, W - bw + 32, 74, "public key", size=8.5, font="Sans-Bold", anchor="start")
    text(d, W - bw + 32, 63, "in authorized_keys", size=7.5, color=INK_2, anchor="start")
    text(d, W - bw + 32, 53, "safe to share", size=7.5, color=INK_2, anchor="start")
    x1, x2 = 10 + bw + 4, W - 14 - bw
    arrow(d, x2, 96, x1, 96, color=MAGENTA)
    text(d, (x1 + x2) / 2, 101, "1  Pi: \"prove it's you: solve this puzzle\"", size=7.4, color=INK_2)
    arrow(d, x1, 62, x2, 62, color=BLUE)
    text(d, (x1 + x2) / 2, 50, "2  laptop: the answer (the key is never sent)", size=7.4, color=INK_2)
    text(d, W / 2, 10, "A stolen password works anywhere. A key only works from the laptop that holds it.",
         size=8, color=INK_2)
    return d


# ---------------------------------------------------------------- 7. hardening layers
def hardening_layers():
    d = new(245)
    layers = [("Watching", "logs, fail2ban reports, honeypot", AQUA),
              ("Lockout", "fail2ban bans IPs that keep guessing", YELLOW),
              ("Firewall", "ufw: only your home network may connect", ORANGE),
              ("Strong login", "SSH keys only, no passwords", VIOLET),
              ("Updates", "apt full-upgrade, weekly", BLUE)]
    n = len(layers)
    for i, (name, sub, col) in enumerate(layers):
        inset = i * 24
        x, y, w, h = inset, 10 + i * 21, W - 2 * inset, 230 - i * 42
        d.add(Rect(x, y, w, h, rx=10, ry=10, fillColor=C(TINT[col]), strokeColor=C(col), strokeWidth=1.3))
        text(d, x + 10, y + h - 14, name, size=8.6, font="Sans-Bold", anchor="start")
        text(d, x + 10 + 75, y + h - 14, sub, size=7.6, color=INK_2, anchor="start")
    box(d, W / 2 - 60, 104, 120, 34, "your Pi", stroke=MAGENTA, size=10)
    return d


# ---------------------------------------------------------------- 8. Pi-hole flow
def pihole_flow():
    d = new(185)
    box(d, 5, 70, 100, 56, "Phone, TV,\nlaptop, tablet", stroke=BLUE, size=8.5)
    box(d, 165, 62, 120, 72, "Pi-hole\non your Pi\nchecks the\nblocklist", stroke=MAGENTA, size=8.5)
    box(d, W - 125, 118, 120, 52, "Real DNS server\ne.g. 9.9.9.9", stroke=GREEN, size=8.5)
    box(d, W - 125, 20, 120, 52, "0.0.0.0\n\"nowhere\": ad never\nloads", stroke=S_CRIT, size=8.3)
    arrow(d, 107, 98, 163, 98, label="where is ...?", size=7.4)
    arrow(d, 287, 118, W - 127, 144, color=GREEN)
    arrow(d, 287, 78, W - 127, 46, color=S_CRIT)
    text(d, 170, 146, "wikipedia.org  \u2713 allowed", size=7.5, color="#067a18", anchor="start")
    text(d, 170, 46, "ads.tracker.example  \u2717 blocked", size=7.5, color=S_CRIT, anchor="start")
    text(d, W / 2, 6, "Every question is written in Pi-hole's Query Log, so you can SEE what your devices phone home to.",
         size=7.8, color=INK_2)
    return d


# ---------------------------------------------------------------- 9. ports on the Pi
def pi_ports():
    d = new(230)
    box(d, 5, 80, 110, 70, "Your laptop\nbrowser + terminal", stroke=BLUE, size=8.5)
    d.add(Rect(170, 10, W - 175, 210, rx=10, ry=10, fillColor=C(TINT[MAGENTA]), strokeColor=C(MAGENTA),
               strokeWidth=1.4))
    text(d, 185, 204, "pi-lab.local  \u2014  one Pi, four doors (ports)", size=9, font="Sans-Bold", anchor="start")
    ports = [("22", "SSH", "how you log in (Ch. 3)", VIOLET),
             ("80", "Pi-hole admin", "http://pi-lab.local/admin (Project 2)", GREEN),
             ("3000", "Juice Shop in Docker", "the practice target (Project 4)", ORANGE),
             ("2222", "Honeypot", "the fake door that logs knocks (Project 5)", RED)]
    for i, (p, name, sub, col) in enumerate(ports):
        y = 160 - i * 46
        d.add(Rect(180, y, 52, 34, rx=4, ry=4, fillColor=C(col), strokeColor=None))
        text(d, 206, y + 13, p, size=10, font="Mono-Bold", color="#ffffff")
        box(d, 245, y, W - 265, 34, name + "\n" + sub, stroke=col, fill="#ffffff", size=8.3)
        arrow(d, 117, 115, 178, y + 17, color=GRID, width=1)
    return d


# ---------------------------------------------------------------- 10. honeypot flow
def honeypot_flow():
    d = new(120)
    bw, gap = (W - 45) / 4, 15
    steps = [("Someone knocks", "ssh -p 2222 pi-lab", BLUE),
             ("Fake hello", "\"SSH-2.0-OpenSSH_9.2p1\"", VIOLET),
             ("Write it down", "time, IP, their software\n\u2192 honeypot.log", ORANGE),
             ("Alarm light", "LED on GPIO17 blinks\n(Project 6)", RED)]
    for i, (t, sub, col) in enumerate(steps):
        x = i * (bw + gap)
        box(d, x, 40, bw, 62, t + "\n" + sub, stroke=col, size=8.3)
        if i < 3:
            arrow(d, x + bw + 1, 71, x + bw + gap - 1, 71)
    text(d, W / 2, 16, "Nobody can log in: there is no real login behind the door. It only listens and records.",
         size=8, color=INK_2)
    return d


# ---------------------------------------------------------------- 11. GPIO wiring
def gpio_wiring():
    d = new(240)
    hx, hy, p = 20, 175, 19.5
    d.add(Rect(hx - 8, hy - 8, 20 * p + 6, 2 * p + 8, rx=4, ry=4, fillColor=C("#2b2f36"), strokeColor=None))
    special = {9: ("GND", INK), 11: ("GPIO17", ORANGE), 1: ("3V3", S_CRIT), 2: ("5V", S_CRIT)}
    for n in range(1, 41):
        col_i = (n - 1) // 2
        x = hx + col_i * p
        y = hy if n % 2 else hy + p
        fill = "#e2b33c"
        if n in (9, 11):
            fill = special[n][1]
        d.add(Circle(x + 4, y + 4, 5.2, fillColor=C(fill), strokeColor=C("#111"), strokeWidth=0.5))
        if n in (1, 2, 9, 11):
            text(d, x + 4, y + 1.5, str(n), size=5.6, font="Sans-Bold", color="#ffffff" if n in (9, 11) else INK)
    text(d, hx + 4, hy + 2 * p + 8, "pin 1 has a square solder pad (look underneath)", size=7.2, color=INK_2,
         anchor="start")
    text(d, hx + 20 * p - 10, hy + 2 * p + 8, "odd pins = row nearest the middle of the board", size=7.2,
         color=INK_2, anchor="end")
    x9 = hx + 4 * p + 4
    x11 = hx + 5 * p + 4
    bbx, bby, bbw, bbh = 150, 20, 270, 95
    d.add(Rect(bbx, bby, bbw, bbh, rx=5, ry=5, fillColor=C("#f1efe8"), strokeColor=C("#c9c3b3")))
    for r in range(5):
        for c in range(26):
            d.add(Rect(bbx + 12 + c * 9.8, bby + 14 + r * 14, 3, 3, fillColor=C("#a9a393"), strokeColor=None))
    # GPIO17 wire (orange) -> resistor
    d.add(PolyLine([x11, hy + 4, x11, 140, bbx + 40, 140, bbx + 40, 85], strokeColor=C(ORANGE), strokeWidth=2.6))
    text(d, x11 + 8, 146, "pin 11 = GPIO17: the switch you control", size=7.6, font="Sans-Bold", color="#b4501c",
         anchor="start")
    rx1, rx2, ry = bbx + 40, bbx + 120, 85
    zz = [rx1, ry, rx1 + 12, ry]
    for k in range(6):
        zz += [rx1 + 16 + k * 8, ry + (5 if k % 2 == 0 else -5)]
    zz += [rx2 - 12, ry, rx2, ry]
    d.add(PolyLine(zz, strokeColor=C(INK), strokeWidth=1.6))
    text(d, (rx1 + rx2) / 2, ry + 12, "330 \u03a9 resistor", size=7.8, font="Sans-Bold")
    lx, ly = bbx + 165, 85
    d.add(Line(rx2, ry, lx - 10, ly, strokeColor=C(INK), strokeWidth=1.6))
    d.add(Polygon([lx - 10, ly + 9, lx - 10, ly - 9, lx + 6, ly], fillColor=C(RED), strokeColor=C("#8a1c1c")))
    d.add(Line(lx + 6, ly - 9, lx + 6, ly + 9, strokeColor=C("#8a1c1c"), strokeWidth=2))
    for k in range(2):
        arrow(d, lx + 2 + k * 7, ly + 11, lx + 10 + k * 7, ly + 21, color=RED, width=1, head=4)
    text(d, lx - 12, ly - 21, "long leg (+)", size=7.2, color=INK_2, anchor="end")
    text(d, lx + 10, ly - 21, "short leg (\u2212)", size=7.2, color=INK_2, anchor="start")
    # LED -> ground (black)
    gx = bbx + 250
    d.add(PolyLine([lx + 6, ly, gx, ly, gx, 45, x9, 45, x9, hy + 4], strokeColor=C(INK), strokeWidth=2.6))
    text(d, x9 - 6, 105, "pin 9 = GND", size=7.6, font="Sans-Bold", anchor="end")
    text(d, x9 - 6, 95, "the way home", size=7.2, color=INK_2, anchor="end")
    text(d, x9 - 6, 86, "for the current", size=7.2, color=INK_2, anchor="end")
    text(d, bbx + bbw / 2 - 20, 6,
         "Power the Pi OFF while you wire. The resistor stops the LED (and the pin) burning out.",
         size=7.6, color=INK_2)
    return d


# ---------------------------------------------------------------- 12. Wi-Fi modes
def wifi_modes():
    d = new(170)
    half = (W - 20) / 2
    for k, (title, sub, col) in enumerate([("MANAGED mode (normal)", "your card only keeps messages\naddressed to it", BLUE),
                                           ("MONITOR mode", "your card hears EVERY radio message\nnearby, like a scanner", ORANGE)]):
        x0 = k * (half + 20)
        d.add(Rect(x0, 10, half, 150, rx=8, ry=8, fillColor=C(TINT[col]), strokeColor=C(col), strokeWidth=1.3))
        text(d, x0 + half / 2, 142, title, size=9, font="Sans-Bold")
        lines = sub.split("\n")
        for i, ln in enumerate(lines):
            text(d, x0 + half / 2, 128 - i * 10, ln, size=7.6, color=INK_2)
        # antenna in centre
        cx, cy = x0 + half / 2, 62
        d.add(Rect(cx - 14, cy - 12, 28, 20, rx=3, ry=3, fillColor=C(MAGENTA), strokeColor=None))
        text(d, cx, cy - 5, "Pi", size=8, font="Sans-Bold", color="#ffffff")
        msgs = [(x0 + 25, 98), (x0 + half - 25, 98), (x0 + 25, 28), (x0 + half - 25, 28)]
        for j, (mx, my) in enumerate(msgs):
            heard = (k == 1) or j == 0
            col2 = col if heard else GRID
            d.add(Rect(mx - 14, my - 8, 28, 16, rx=2, ry=2, fillColor=C("#ffffff"), strokeColor=C(col2),
                       strokeWidth=1.2))
            d.add(PolyLine([mx - 14, my + 8, mx, my, mx + 14, my + 8], strokeColor=C(col2), strokeWidth=1))
            if heard:
                arrow(d, mx + (12 if mx < cx else -12), my + (-9 if my > cy else 9), cx + (-16 if mx < cx else 16),
                      cy + (6 if my > cy else -10), color=col, width=1)
        if k == 0:
            text(d, x0 + 25, 80, "for you", size=6.8, color=BLUE_600)
    return d


# ---------------------------------------------------------------- 13. 4-week plan
PLAN = [("Buy parts, set up, lock it down (Ch. 1\u20133)", 1, 1, BLUE),
        ("Project 1: who's on my network?", 1, 2, AQUA),
        ("Project 2: Pi-hole", 2, 2, AQUA),
        ("Project 3: watch the wire", 2, 3, AQUA),
        ("Project 4: Juice Shop target", 3, 4, ORANGE),
        ("Project 5: honeypot", 3, 3, ORANGE),
        ("Project 6: alarm light (GPIO)", 4, 4, VIOLET),
        ("Project 7: check your own Wi-Fi", 4, 4, VIOLET)]


def plan_gantt():
    rh = 20
    rows = len(PLAN)
    d = new(rows * rh + 40)
    x0 = 210
    pw = W - x0 - 5
    cw = pw / 4
    top = rows * rh + 18
    for w in range(4):
        x = x0 + w * cw
        if w % 2 == 0:
            d.add(Rect(x, top - rows * rh, cw, rows * rh, fillColor=C("#f6f7f9"), strokeColor=None))
        text(d, x + cw / 2, top + 6, f"Week {w + 1}", size=8, font="Sans-Bold", color=INK_2)
    for i, (name, a, b, col) in enumerate(PLAN):
        y = top - (i + 1) * rh
        text(d, x0 - 8, y + 6, name, size=7.9, anchor="end")
        d.add(Rect(x0 + (a - 1) * cw + 2, y + 3, (b - a + 1) * cw - 4, rh - 6, rx=4, ry=4, fillColor=C(col),
                   strokeColor=None))
    return d


# ---------------------------------------------------------------- 14. overview map
def overview():
    d = new(150)
    items = [("Set up +\nlock down", "Ch. 1\u20133", BLUE), ("Who's on\nmy network?", "Project 1", AQUA),
             ("Pi-hole", "Project 2", AQUA), ("Watch the\nwire", "Project 3", AQUA),
             ("Juice Shop\ntarget", "Project 4", ORANGE), ("Honeypot", "Project 5", ORANGE),
             ("Alarm\nlight", "Project 6", VIOLET), ("Check your\nWi-Fi", "Project 7", VIOLET)]
    bw, gap = (W - 3 * 12) / 4, 12
    for i, (t, sub, col) in enumerate(items):
        r, c = divmod(i, 4)
        x = c * (bw + gap)
        y = 82 - r * 72
        box(d, x, y, bw, 56, sub + "\n" + t.replace("\n", " "), stroke=col, size=8.2)
    return d
