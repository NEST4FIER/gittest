"""Turn FierCoin-Guide.txt into a print-ready PDF.

    python3 fiercoin-release/printable-guide/build_guide.py

It reads fiercoin-release/FierCoin-Guide.txt, so after any change to the guide text, run it
again. It writes fiercoin-release/FierCoin-Guide.pdf and the same file to
fiercoin-site/download/FierCoin-Guide.pdf (the copy the website offers), and puts the PDF's
fingerprint in fiercoin-site/download/SHA256SUMS.txt.

Every colour on the page is listed in PALETTE. check_print.py checks that each one still
reads clearly when a black-and-white printer turns it grey, and that every page does.

Needs: Python 3 with reportlab (pip install reportlab).
"""
import hashlib
import os
import re
import shutil
import sys
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import inch
from reportlab.platypus import (BaseDocTemplate, Frame, ListFlowable, ListItem, PageTemplate, Paragraph,
                                Preformatted, Spacer, Table, TableStyle)

HERE = os.path.dirname(os.path.abspath(__file__))
RELEASE = os.path.dirname(HERE)
SRC = os.path.join(RELEASE, "FierCoin-Guide.txt")
OUT = os.path.join(RELEASE, "FierCoin-Guide.pdf")
SITE_COPY = os.path.join(os.path.dirname(RELEASE), "fiercoin-site", "download", "FierCoin-Guide.pdf")
SUMS = os.path.join(os.path.dirname(SITE_COPY), "SHA256SUMS.txt")

# Every colour used on the page, and what it is used for:
#   text: words and numbers. Must stay dark when printed in grey.
#   line: rules and box edges. Must stay dark too, or they vanish on a black-only printer.
#   fill: backgrounds behind text. Must stay light, so black text on them still reads.
PALETTE = {
    "ink":       ("#111111", "text"),   # body text
    "muted":     ("#4a4a4a", "text"),   # footer
    "fire":      ("#a63c00", "text"),   # headings and rules: FierCoin orange, darkened for paper
    "code_rule": ("#5c5c5c", "line"),   # left edge of command boxes
    "code_bg":   ("#f1f1f1", "fill"),   # behind commands
    "band":      ("#fbe9dd", "fill"),   # behind the title
}
C = {name: colors.HexColor(value) for name, (value, _role) in PALETTE.items()}

PAGE_W, PAGE_H = letter
MARGIN = 0.7 * inch
BOTTOM = 0.8 * inch
TEXT_W = PAGE_W - 2 * MARGIN
FOOTER = "FierCoin (FIRC) guide  ·  nest4fier.github.io/gittest/fiercoin/"

BODY = ParagraphStyle("body", fontName="Helvetica", fontSize=10.5, leading=14.5, textColor=C["ink"], spaceAfter=5)
ITEM_STYLE = ParagraphStyle("item", parent=BODY, spaceAfter=2)
SUB = ParagraphStyle("sub", parent=BODY, fontName="Helvetica-Bold", spaceBefore=4, spaceAfter=3, keepWithNext=1)
H1 = ParagraphStyle("h1", fontName="Helvetica-Bold", fontSize=13.5, leading=17, textColor=C["fire"],
                    spaceBefore=12, spaceAfter=6, keepWithNext=1)
TITLE = ParagraphStyle("title", fontName="Helvetica-Bold", fontSize=23, leading=28, textColor=C["ink"])
TAG = ParagraphStyle("tag", fontName="Helvetica", fontSize=12, leading=16, textColor=C["ink"])
CODE = ParagraphStyle("code", fontName="Courier-Bold", fontSize=9.5, leading=12.5, textColor=C["ink"])
TECH_KEY = ParagraphStyle("techkey", fontName="Helvetica-Bold", fontSize=8.8, leading=11.5, textColor=C["ink"])
TECH_VAL = ParagraphStyle("techval", fontName="Helvetica", fontSize=8.8, leading=11.5, textColor=C["ink"])

CODE_CHARS = 78                       # longest command line before it wraps (fits inside a list step)
ITEM = re.compile(r"^(\d+)\.\s+(.*)$|^-\s+(.*)$")
LABEL = re.compile(r"^[A-Z][^:.]{0,30}:\s")


def indent_of(line):
    return len(line) - len(line.lstrip(" "))


def inline(text):
    """Escape text for a Paragraph and set links in a typewriter font."""
    return re.sub(r"(https?://\S+)", r'<font name="Courier">\1</font>', escape(text))


def code_box(lines):
    pre = Preformatted("\n".join(lines), CODE, maxLineLength=CODE_CHARS, splitChars="/ ", newLineChars="")
    box = Table([[pre]], colWidths=["100%"])
    box.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), C["code_bg"]),
        ("LINEBEFORE", (0, 0), (0, -1), 2.5, C["code_rule"]),
        ("LEFTPADDING", (0, 0), (-1, -1), 9), ("RIGHTPADDING", (0, 0), (-1, -1), 6),
        ("TOPPADDING", (0, 0), (-1, -1), 5), ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
    ]))
    box.hAlign = "LEFT"
    return box


def parse(text):
    """Split the text guide into (title_lines, [(heading, body_lines), ...]).

    A heading is a line with a line of dashes under it. The title is the block between the
    two lines of "=" at the top.
    """
    lines = text.splitlines()
    i, title = 0, []
    if lines and lines[0].strip() and set(lines[0].strip()) == {"="}:
        i = 1
        while i < len(lines) and not (lines[i].strip() and set(lines[i].strip()) == {"="}):
            if lines[i].strip():
                title.append(lines[i].strip())
            i += 1
        i += 1
    sections, heading, body = [], None, []
    while i < len(lines):
        line = lines[i]
        under = lines[i + 1].strip() if i + 1 < len(lines) else ""
        if line.strip() and len(under) >= 3 and set(under) == {"-"}:
            if heading is not None or any(b.strip() for b in body):
                sections.append((heading, body))
            heading, body = line.strip(), []
            i += 2
            continue
        body.append(line)
        i += 1
    sections.append((heading, body))
    return title, sections


def read_code(body, i):
    """Read a block of lines indented 5 or more spaces, starting at body[i]."""
    code = []
    while i < len(body):
        if body[i].strip() and indent_of(body[i]) >= 5:
            code.append(body[i].strip())
            i += 1
        elif not body[i].strip() and i + 1 < len(body) and body[i + 1].strip() and indent_of(body[i + 1]) >= 5:
            i += 1
        else:
            break
    return code, i


def next_filled(body, i):
    while i < len(body) and not body[i].strip():
        i += 1
    return i


def read_list(body, i):
    """Read a numbered list or a bullet list. Returns (kind, items, next_i).

    Each item is a list of parts: ("text", str), ("break",), ("code", lines) or ("sub", str)
    for a "- " line inside a numbered step.
    """
    first = ITEM.match(body[i].strip())
    kind = "num" if first.group(1) else "bul"
    items = []
    while i < len(body):
        line = body[i]
        s = line.strip()
        m = ITEM.match(s) if s else None
        ind = indent_of(line)
        if m and ind < 2 and bool(m.group(1)) == (kind == "num"):
            items.append({"n": int(m.group(1)) if m.group(1) else None,
                          "parts": [("text", m.group(2) or m.group(3))]})
            i += 1
        elif s and 2 <= ind < 5 and items:
            parts = items[-1]["parts"]
            if m and not m.group(1):
                parts.append(("sub", m.group(3)))
            elif parts[-1][0] == "sub":
                parts[-1] = ("sub", parts[-1][1] + " " + s)
            elif LABEL.match(s) and parts[-1][0] == "text" and parts[-1][1].endswith("."):
                parts += [("break",), ("text", s)]
            elif parts[-1][0] == "text":
                parts[-1] = ("text", parts[-1][1] + " " + s)
            else:
                parts.append(("text", s))
            i += 1
        elif s and ind >= 5 and items:
            code, i = read_code(body, i)
            items[-1]["parts"].append(("code", code))
        elif not s:
            j = next_filled(body, i)
            if j >= len(body):
                break
            nxt = body[j]
            m2 = ITEM.match(nxt.strip())
            same_kind = m2 and indent_of(nxt) < 2 and bool(m2.group(1)) == (kind == "num")
            if indent_of(nxt) >= 2 or same_kind:
                i = j
            else:
                break
        else:
            break
    return kind, items, i


def item_flowables(parts):
    """Lay out one list step: its text, then any commands and "- " lines, in the order written."""
    out, text, subs = [], [], []

    def flush_text():
        if text:
            out.append(Paragraph("<br/>".join(inline(" ".join(t)) for t in text), ITEM_STYLE))
            text.clear()

    def flush_subs():
        if subs:
            out.append(ListFlowable([ListItem(Paragraph(inline(s), ITEM_STYLE), leftIndent=12) for s in subs],
                                    bulletType="bullet", start="–", leftIndent=12, bulletFontName="Helvetica",
                                    bulletFontSize=10, bulletColor=C["ink"]))
            subs.clear()

    for part in parts:
        if part[0] != "sub":
            flush_subs()
        if part[0] == "text":
            if not text:
                text.append([])
            text[-1].append(part[1])
        elif part[0] == "break":
            text.append([])
        elif part[0] == "sub":
            flush_text()
            subs.append(part[1])
        else:
            flush_text()
            out += [Spacer(1, 3), code_box(part[1]), Spacer(1, 4)]
    flush_text()
    flush_subs()
    return out


def tech_table(body):
    rows = []
    for line in body:
        if not line.strip():
            continue
        m = re.match(r"^(\S[^:]*:)\s+(.*)$", line)
        if m and indent_of(line) == 0:
            rows.append([m.group(1), m.group(2).strip()])
        elif rows:
            rows[-1][1] += " " + line.strip()
    cells = [[Paragraph(inline(k), TECH_KEY), Paragraph(inline(re.sub(r"\s{2,}", "   ", v)), TECH_VAL)]
             for k, v in rows]
    t = Table(cells, colWidths=[1.45 * inch, TEXT_W - 1.45 * inch])
    t.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 6), ("RIGHTPADDING", (0, 0), (-1, -1), 6),
        ("TOPPADDING", (0, 0), (-1, -1), 2.5), ("BOTTOMPADDING", (0, 0), (-1, -1), 2.5),
        ("ROWBACKGROUNDS", (0, 0), (-1, -1), [C["code_bg"], colors.white]),
    ]))
    t.hAlign = "LEFT"
    return t


def section_flowables(heading, body):
    out = []
    if heading:
        out.append(Paragraph(inline(heading), H1))
    if heading and heading.upper().startswith("TECH DETAILS"):
        return out + [tech_table(body)]

    para = []

    def flush():
        if para:
            out.append(Paragraph(inline(" ".join(para)), BODY))
            para.clear()

    def add_code(lines):
        # keep "type this:" on the same page as the command it introduces
        if out and isinstance(out[-1], Paragraph) and out[-1].text.rstrip().endswith(":"):
            out[-1].keepWithNext = 1
        out.extend([code_box(lines), Spacer(1, 5)])

    i = 0
    while i < len(body):
        line = body[i]
        s = line.strip()
        ind = indent_of(line)
        if not s:
            flush()
            i += 1
        elif ind >= 5:
            flush()
            code, i = read_code(body, i)
            add_code(code)
        elif ind < 2 and ITEM.match(s):
            flush()
            kind, items, i = read_list(body, i)
            list_items = []
            for item in items:
                kw = {"value": item["n"]} if item["n"] is not None else {}
                list_items.append(ListItem(item_flowables(item["parts"]), leftIndent=18, **kw))
            out.append(ListFlowable(list_items, bulletType="1" if kind == "num" else "bullet",
                                    start=None if kind == "num" else "•", leftIndent=18,
                                    bulletFontName="Helvetica-Bold", bulletFontSize=10, bulletColor=C["ink"],
                                    spaceAfter=5))
        elif 2 <= ind < 5 and para and para[-1].endswith(":"):
            # a command on its own line, after "paste this ...:"
            flush()
            add_code([s])
            i += 1
        elif not para and ind == 0 and s.endswith(":") and len(s) < 90 \
                and i + 1 < len(body) and body[i + 1].strip():
            out.append(Paragraph(inline(s), SUB))
            i += 1
        else:
            para.append(s)
            i += 1
    flush()
    return out


def title_block(title):
    rows = [[Paragraph(inline(title[0] if title else "FierCoin guide"), TITLE)]]
    rows += [[Paragraph(inline(t), TAG)] for t in title[1:]]
    t = Table(rows, colWidths=[TEXT_W])
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), C["band"]),
        ("LINEBELOW", (0, -1), (-1, -1), 3, C["fire"]),
        ("LEFTPADDING", (0, 0), (-1, -1), 14), ("RIGHTPADDING", (0, 0), (-1, -1), 14),
        ("TOPPADDING", (0, 0), (-1, 0), 14), ("BOTTOMPADDING", (0, -1), (-1, -1), 12),
    ]))
    return t


def footer(canvas, doc):
    canvas.saveState()
    canvas.setStrokeColor(C["fire"])
    canvas.setLineWidth(0.8)
    canvas.line(MARGIN, 0.55 * inch, PAGE_W - MARGIN, 0.55 * inch)
    canvas.setFont("Helvetica", 8.5)
    canvas.setFillColor(C["muted"])
    canvas.drawString(MARGIN, 0.38 * inch, FOOTER)
    canvas.drawRightString(PAGE_W - MARGIN, 0.38 * inch, "Page %d" % doc.page)
    canvas.restoreState()


def sha256(path):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def update_sums(path, sums=SUMS):
    """Put a file's fingerprint in the website's SHA256SUMS.txt, keeping the lines in name order."""
    name = os.path.basename(path)
    lines = []
    if os.path.exists(sums):
        with open(sums, encoding="utf-8") as f:
            lines = [l for l in f.read().splitlines() if l.strip() and l.split()[-1] != name]
    lines.append("%s  %s" % (sha256(path), name))
    lines.sort(key=lambda l: l.split()[-1])
    with open(sums, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")


def build(src=SRC, out=OUT, site_copy=SITE_COPY):
    with open(src, encoding="utf-8") as f:
        title, sections = parse(f.read())
    doc = BaseDocTemplate(out, pagesize=letter, leftMargin=MARGIN, rightMargin=MARGIN, topMargin=MARGIN,
                          bottomMargin=BOTTOM, title="FierCoin (FIRC) guide", author="FierCoin",
                          subject="How to install, mine, send and receive FierCoin", invariant=1)
    frame = Frame(MARGIN, BOTTOM, TEXT_W, PAGE_H - MARGIN - BOTTOM, id="body",
                  leftPadding=0, rightPadding=0, topPadding=0, bottomPadding=0)
    doc.addPageTemplates([PageTemplate(id="page", frames=[frame], onPage=footer)])
    story = [title_block(title), Spacer(1, 6)]
    for heading, body in sections:
        story += section_flowables(heading, body)
    doc.build(story)
    if site_copy:
        shutil.copyfile(out, site_copy)
        update_sums(site_copy)
    return out


if __name__ == "__main__":
    print(build(sys.argv[1], sys.argv[2], None) if len(sys.argv) > 2 else build())
