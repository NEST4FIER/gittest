"""Build the handbook PDF:  python3 handbook/src/build.py"""
import os
import sys

sys.path.insert(0, os.path.dirname(__file__))

from reportlab.lib import colors
from reportlab.lib.styles import ParagraphStyle
from reportlab.platypus import (KeepTogether, BaseDocTemplate, PageTemplate, Frame, PageBreak, NextPageTemplate, Spacer,
                                Paragraph)
from reportlab.platypus.tableofcontents import TableOfContents

from engine import (C, S, PAGE_W, PAGE_H, MARGIN, TEXT_W, NAVY, ORANGE, BLUE, BLUE_200, BLUE_300, BLUE_600,
                    INK_2, GRID, AQUA, VIOLET, Heading, chapter)
from part1_coding import front_matter, part1
from part2_hacking import part2
from appendices import appendices

TITLE = "The Coding & Ethical Hacking Handbook"
OUT = os.path.join(os.path.dirname(__file__), "..", "Coding-and-Ethical-Hacking-Handbook.pdf")


class Doc(BaseDocTemplate):
    def __init__(self, path):
        super().__init__(path, pagesize=(PAGE_W, PAGE_H), leftMargin=MARGIN, rightMargin=MARGIN,
                         topMargin=MARGIN, bottomMargin=MARGIN, title=TITLE,
                         author="Generated with Claude Code", subject="Beginner's guide to coding and ethical hacking")
        frame = Frame(MARGIN, MARGIN, TEXT_W, PAGE_H - 2 * MARGIN, id="body", leftPadding=0, rightPadding=0,
                      topPadding=0, bottomPadding=0)
        self.addPageTemplates([
            PageTemplate("cover", frames=[frame], onPage=draw_cover),
            PageTemplate("body", frames=[frame], onPageEnd=draw_chrome),
        ])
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
    canv.drawString(MARGIN, MARGIN - 32, "Hack only with permission.")
    canv.restoreState()


def draw_cover(canv, doc):
    W, H = PAGE_W, PAGE_H
    canv.saveState()
    canv.setFillColor(C(NAVY))
    canv.rect(0, 0, W, H, fill=1, stroke=0)
    # binary rain texture
    import random
    rnd = random.Random(7)
    canv.setFont("Mono", 8)
    for col in range(0, int(W), 15):
        for row in range(0, int(H), 13):
            if rnd.random() < 0.33:
                shade = rnd.choice(["#16305a", "#1a3866", "#14294b"])
                canv.setFillColor(C(shade))
                canv.drawString(col, row, rnd.choice("01"))
    # accent bars
    canv.setFillColor(C(ORANGE))
    canv.rect(0, H - 2.1 * 72, W, 10, fill=1, stroke=0)
    canv.setFillColor(C(BLUE))
    canv.rect(0, 2.2 * 72, W, 6, fill=1, stroke=0)
    # title block
    x = 0.85 * 72
    canv.setFillColor(C(BLUE_300))
    canv.setFont("Sans-Bold", 13)
    canv.drawString(x, H - 2.75 * 72, "A PLAIN-ENGLISH GUIDE FOR TOTAL BEGINNERS")
    canv.setFillColor(colors.white)
    canv.setFont("Sans-Bold", 46)
    canv.drawString(x, H - 3.65 * 72, "Coding &")
    canv.drawString(x, H - 4.4 * 72, "Ethical Hacking")
    canv.setFillColor(C(ORANGE))
    canv.drawString(x, H - 5.15 * 72, "Handbook")
    canv.setFillColor(C(BLUE_200))
    canv.setFont("Sans", 14)
    canv.drawString(x, H - 5.75 * 72, "From your first line of Python to your first legal hack.")
    # feature list
    feats = ["20 chapters + cheat sheets", "60+ diagrams, charts & tables", "Hands-on exercises every chapter",
             "Ethics & law built in from page one"]
    canv.setFont("Sans", 11)
    for i, f in enumerate(feats):
        y = H - 6.55 * 72 - i * 22
        canv.setFillColor(C(AQUA))
        canv.circle(x + 5, y + 4, 4, fill=1, stroke=0)
        canv.setFillColor(colors.white)
        canv.drawString(x + 18, y, f)
    # terminal motif
    tx, ty, tw, th = W - 3.55 * 72, 2.75 * 72, 2.8 * 72, 1.55 * 72
    canv.setFillColor(C("#0a1830"))
    canv.setStrokeColor(C("#2b4a73"))
    canv.roundRect(tx, ty, tw, th, 8, fill=1, stroke=1)
    for i, col in enumerate(["#ec4647", "#f2a600", "#00b894"]):
        canv.setFillColor(C(col))
        canv.circle(tx + 14 + i * 13, ty + th - 13, 4, fill=1, stroke=0)
    canv.setFont("Mono", 9.5)
    lines = [("$ ", "python3 hello.py", "#00b894"), ("", "Hello, world!", "#cce3fd"),
             ("$ ", "nmap -sV my-lab", "#00b894"), ("", "22/tcp open ssh", "#cce3fd"),
             ("$ ", "echo \"build the impossible\"", "#00b894")]
    for i, (p, t, colr) in enumerate(lines):
        yy = ty + th - 34 - i * 15
        canv.setFillColor(C("#f47230"))
        canv.drawString(tx + 12, yy, p)
        canv.setFillColor(C(colr))
        canv.drawString(tx + 12 + (14 if p else 0), yy, t)
    # footer
    canv.setFillColor(C(BLUE_200))
    canv.setFont("Sans", 9.5)
    canv.drawString(x, 1.35 * 72, "Python  •  Linux  •  Networking  •  Web  •  OWASP Top 10  "
                                  "•  Crypto  •  Labs  •  Careers")
    canv.setFont("Sans-Oblique", 8.5)
    canv.drawString(x, 1.0 * 72, "For education and authorized testing only. Printable edition • US Letter.")
    canv.restoreState()


def toc_page():
    toc = TableOfContents()
    toc.dotsMinLevel = 0
    toc.levelStyles = [
        ParagraphStyle("toc0", fontName="Sans-Bold", fontSize=10.5, leading=15, leftIndent=0, firstLineIndent=0,
                       spaceBefore=5, textColor=C(NAVY)),
        ParagraphStyle("toc1", fontName="Sans", fontSize=8.8, leading=11.5, leftIndent=22, firstLineIndent=0,
                       textColor=C("#333333")),
    ]
    out = [Paragraph("Contents", S["h1"]), Spacer(1, 6), toc, PageBreak()]
    return out


def glue_headings(story):
    """Keep a section heading on the same page as the figure/table/code right after it."""
    out, i = [], 0
    while i < len(story):
        f = story[i]
        if isinstance(f, Heading) and f.toc_level == 1 and i + 1 < len(story) and isinstance(story[i + 1], KeepTogether):
            f.glued = True
            out.append(KeepTogether([f] + list(story[i + 1]._content)))
            i += 2
            continue
        out.append(f)
        i += 1
    return out


def build():
    story = [NextPageTemplate("body"), PageBreak()]
    story += toc_page()
    story += front_matter()
    story += part1()
    story += part2()
    story += appendices()
    story = glue_headings(story)
    doc = Doc(OUT)
    doc.multiBuild(story)
    print("wrote", os.path.abspath(OUT))


if __name__ == "__main__":
    build()
