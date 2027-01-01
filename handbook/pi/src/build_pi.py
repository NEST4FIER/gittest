"""Build the Raspberry Pi project book:  python3 handbook/pi/src/build_pi.py"""
import os
import random
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", "..", "src"))

from reportlab.lib import colors
from reportlab.platypus import BaseDocTemplate, PageTemplate, Frame, PageBreak, NextPageTemplate

from engine import (C, PAGE_W, PAGE_H, MARGIN, TEXT_W, NAVY, ORANGE, BLUE, BLUE_200, BLUE_300, INK_2, GRID, AQUA,
                    Heading)
from build import glue_headings, toc_page
from pi_content import story

TITLE = "Hacking on a Raspberry Pi"
OUT = os.path.join(HERE, "..", "Hacking-on-a-Raspberry-Pi.pdf")


class Doc(BaseDocTemplate):
    def __init__(self, path):
        super().__init__(path, pagesize=(PAGE_W, PAGE_H), leftMargin=MARGIN, rightMargin=MARGIN,
                         topMargin=MARGIN, bottomMargin=MARGIN, title=TITLE,
                         author="Generated with Claude Code",
                         subject="Hands-on ethical hacking projects on a Raspberry Pi")
        frame = Frame(MARGIN, MARGIN, TEXT_W, PAGE_H - 2 * MARGIN, id="body", leftPadding=0, rightPadding=0,
                      topPadding=0, bottomPadding=0)
        self.addPageTemplates([PageTemplate("cover", frames=[frame], onPage=draw_cover),
                               PageTemplate("body", frames=[frame], onPageEnd=draw_chrome)])
        self.current_chapter = ""

    def beforeDocument(self):
        self.current_chapter = ""

    def afterFlowable(self, f):
        if isinstance(f, Heading):
            key = f"h{id(f)}"
            self.canv.bookmarkPage(key)
            self.canv.addOutlineEntry(f.toc_text, key, level=f.toc_level, closed=f.toc_level == 0)
            if f.toc_level == 0:
                self.current_chapter = f.toc_text
            self.notify("TOCEntry", (f.toc_level, f.toc_text, self.page, key))


def draw_chrome(canv, doc):
    if doc.page <= 1:
        return
    canv.saveState()
    canv.setStrokeColor(C(GRID))
    canv.setLineWidth(0.6)
    canv.line(MARGIN, PAGE_H - MARGIN + 18, PAGE_W - MARGIN, PAGE_H - MARGIN + 18)
    canv.setFont("Sans", 7.8)
    canv.setFillColor(C(INK_2))
    canv.drawString(MARGIN, PAGE_H - MARGIN + 24, TITLE)
    canv.drawRightString(PAGE_W - MARGIN, PAGE_H - MARGIN + 24, doc.current_chapter)
    canv.line(MARGIN, MARGIN - 18, PAGE_W - MARGIN, MARGIN - 18)
    canv.setFont("Sans-Bold", 8.5)
    canv.setFillColor(C(NAVY))
    canv.drawCentredString(PAGE_W / 2, MARGIN - 32, str(doc.page))
    canv.setFont("Sans", 7)
    canv.setFillColor(C(INK_2))
    canv.drawString(MARGIN, MARGIN - 32, "Your Pi. Your network. Your devices.")
    canv.restoreState()


def draw_cover(canv, doc):
    W, H = PAGE_W, PAGE_H
    canv.saveState()
    canv.setFillColor(C(NAVY))
    canv.rect(0, 0, W, H, fill=1, stroke=0)
    rnd = random.Random(11)
    canv.setFont("Mono", 8)
    for col in range(0, int(W), 15):
        for row in range(0, int(H), 13):
            if rnd.random() < 0.3:
                canv.setFillColor(C(rnd.choice(["#16305a", "#1a3866", "#14294b"])))
                canv.drawString(col, row, rnd.choice("01"))
    canv.setFillColor(C("#c51a4a"))          # raspberry accent
    canv.rect(0, H - 2.1 * 72, W, 10, fill=1, stroke=0)
    canv.setFillColor(C(BLUE))
    canv.rect(0, 2.2 * 72, W, 6, fill=1, stroke=0)
    x = 0.85 * 72
    canv.setFillColor(C(BLUE_300))
    canv.setFont("Sans-Bold", 13)
    canv.drawString(x, H - 2.75 * 72, "A HANDS-ON PROJECT BOOK FOR BEGINNERS")
    canv.setFillColor(colors.white)
    canv.setFont("Sans-Bold", 46)
    canv.drawString(x, H - 3.65 * 72, "Hacking on a")
    canv.setFillColor(C("#f0577f"))
    canv.drawString(x, H - 4.4 * 72, "Raspberry Pi")
    canv.setFillColor(C(BLUE_200))
    canv.setFont("Sans", 14)
    canv.drawString(x, H - 5.0 * 72, "Build a home security lab the size of a credit card.")
    feats = ["Setup and lock-down, step by step", "7 projects: scan, block, sniff, attack, trap, alert",
             "Tested Python scripts you can type in", "Diagrams, charts and a 4-week plan"]
    canv.setFont("Sans", 11)
    for i, f in enumerate(feats):
        y = H - 5.8 * 72 - i * 22
        canv.setFillColor(C(AQUA))
        canv.circle(x + 5, y + 4, 4, fill=1, stroke=0)
        canv.setFillColor(colors.white)
        canv.drawString(x + 18, y, f)
    # a little Pi board
    bx, by, bw, bh = W - 3.6 * 72, 2.75 * 72, 2.85 * 72, 1.85 * 72
    canv.setFillColor(C("#1f7a4a"))
    canv.setStrokeColor(C("#2fa56a"))
    canv.roundRect(bx, by, bw, bh, 10, fill=1, stroke=1)
    canv.setFillColor(C("#e2b33c"))
    for i in range(20):
        for r in range(2):
            canv.rect(bx + 14 + i * 8.6, by + bh - 20 + r * 7, 5, 5, fill=1, stroke=0)
    canv.setFillColor(C("#c9ced6"))
    canv.rect(bx + 30, by + 30, 48, 48, fill=1, stroke=0)
    canv.setFillColor(C("#2b2f36"))
    canv.rect(bx + 92, by + 38, 34, 30, fill=1, stroke=0)
    canv.setFillColor(C(BLUE))
    canv.rect(bx + bw - 34, by + 12, 40, 28, fill=1, stroke=0)
    canv.rect(bx + bw - 34, by + 48, 40, 28, fill=1, stroke=0)
    canv.setFillColor(C("#b0b7c1"))
    canv.rect(bx + bw - 34, by + 84, 40, 30, fill=1, stroke=0)
    canv.setFillColor(C("#ec4647"))
    canv.circle(bx + 150, by + 60, 6, fill=1, stroke=0)
    canv.setFont("Mono", 8.5)
    canv.setFillColor(C("#00b894"))
    canv.drawString(bx, by - 18, "you@pi-lab:~ $ python3 honeypot.py")
    canv.setFillColor(C("#cce3fd"))
    canv.drawString(bx, by - 31, "knock from 192.168.1.66 ... LED on")
    canv.setFillColor(C(BLUE_200))
    canv.setFont("Sans", 9.5)
    canv.drawString(x, 1.35 * 72, "Raspberry Pi OS  \u2022  nmap  \u2022  Pi-hole  \u2022  tcpdump  \u2022  "
                                  "Juice Shop  \u2022  Honeypots  \u2022  GPIO  \u2022  Wi-Fi")
    canv.setFont("Sans-Oblique", 8.5)
    canv.drawString(x, 1.0 * 72, "Companion to The Coding & Ethical Hacking Handbook. Printable edition \u2022 "
                                 "US Letter. Only test what you own.")
    canv.restoreState()


def build():
    s = [NextPageTemplate("body"), PageBreak()] + toc_page() + story()
    s = glue_headings(s)
    Doc(OUT).multiBuild(s)
    print("wrote", os.path.abspath(OUT))


if __name__ == "__main__":
    build()
