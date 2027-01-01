"""Layout engine: fonts, colours, paragraph styles and reusable flowables."""
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_LEFT
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import inch
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (
    Flowable, KeepTogether, Paragraph, Preformatted, Spacer, Table, TableStyle,
    ListFlowable, ListItem, CondPageBreak,
)

# ---------------------------------------------------------------- fonts
FONT_DIR = "/usr/share/fonts/truetype/dejavu/"
LIB_DIR = "/usr/share/fonts/truetype/liberation/"
for name, file in [
    ("Sans", FONT_DIR + "DejaVuSans.ttf"), ("Sans-Bold", FONT_DIR + "DejaVuSans-Bold.ttf"),
    ("Sans-Oblique", LIB_DIR + "LiberationSans-Italic.ttf"),
    ("Sans-BoldOblique", LIB_DIR + "LiberationSans-BoldItalic.ttf"),
    ("Serif", LIB_DIR + "LiberationSerif-Regular.ttf"), ("Serif-Bold", LIB_DIR + "LiberationSerif-Bold.ttf"),
    ("Serif-Italic", LIB_DIR + "LiberationSerif-Italic.ttf"),
    ("Serif-BoldItalic", LIB_DIR + "LiberationSerif-BoldItalic.ttf"),
    ("Mono", FONT_DIR + "DejaVuSansMono.ttf"), ("Mono-Bold", FONT_DIR + "DejaVuSansMono-Bold.ttf"),
    ("Mono-Oblique", FONT_DIR + "DejaVuSansMono-Oblique.ttf"),
]:
    pdfmetrics.registerFont(TTFont(name, file))
from reportlab.pdfbase.pdfmetrics import registerFontFamily
registerFontFamily("Sans", normal="Sans", bold="Sans-Bold", italic="Sans-Oblique", boldItalic="Sans-BoldOblique")
registerFontFamily("Serif", normal="Serif", bold="Serif-Bold", italic="Serif-Italic", boldItalic="Serif-BoldItalic")
registerFontFamily("Mono", normal="Mono", bold="Mono-Bold", italic="Mono-Oblique", boldItalic="Mono-Bold")

# ---------------------------------------------------------------- colours
# Categorical slots (validated reference palette, light mode) - fixed order.
BLUE, ORANGE, AQUA, YELLOW = "#257de0", "#f47230", "#00b894", "#f2a600"
MAGENTA, GREEN, VIOLET, RED = "#ee7fac", "#008a17", "#6a4ce2", "#ec4647"
# Status palette (reserved for good/warning/serious/critical meaning).
S_GOOD, S_WARN, S_SERIOUS, S_CRIT = "#0aac23", "#fbb315", "#f18a59", "#dc3c3d"
# Blue ramp for diagram fills.
BLUE_100, BLUE_200, BLUE_300, BLUE_600, BLUE_700 = "#cce3fd", "#9dc8f7", "#6aabf1", "#1757ac", "#0e3d7e"
INK, INK_2, GRID, PAPER_TINT = "#191919", "#666666", "#d6d6d6", "#f4f6f9"
NAVY = "#0e2240"

C = colors.HexColor

PAGE_W, PAGE_H = 8.5 * inch, 11 * inch
MARGIN = 0.85 * inch
TEXT_W = PAGE_W - 2 * MARGIN

# ---------------------------------------------------------------- styles
base = ParagraphStyle("base", fontName="Serif", fontSize=11, leading=15,
                      textColor=C(INK), spaceAfter=6)
S = {
    "body": base,
    "lead": ParagraphStyle("lead", parent=base, fontSize=11.5, leading=16.5, textColor=C("#333333")),
    "h1": ParagraphStyle("h1", fontName="Sans-Bold", fontSize=24, leading=29, textColor=C(NAVY),
                         spaceBefore=4, spaceAfter=10),
    "h2": ParagraphStyle("h2", fontName="Sans-Bold", fontSize=14.5, leading=19, textColor=C(BLUE_600),
                         spaceBefore=12, spaceAfter=5),
    "h3": ParagraphStyle("h3", fontName="Sans-Bold", fontSize=11.2, leading=15, textColor=C(INK),
                         spaceBefore=8, spaceAfter=3, keepWithNext=1),
    "chapno": ParagraphStyle("chapno", fontName="Sans-Bold", fontSize=11, leading=14,
                             textColor=C(ORANGE), spaceAfter=2),
    "caption": ParagraphStyle("caption", fontName="Sans-Oblique", fontSize=8.6, leading=11.5,
                              textColor=C(INK_2), alignment=TA_CENTER, spaceBefore=3, spaceAfter=10),
    "cell": ParagraphStyle("cell", fontName="Sans", fontSize=8.6, leading=11.2, textColor=C(INK)),
    "cellb": ParagraphStyle("cellb", fontName="Sans-Bold", fontSize=8.6, leading=11.2, textColor=colors.white),
    "cellmono": ParagraphStyle("cellmono", fontName="Mono", fontSize=8.2, leading=11, textColor=C(INK)),
    "callout": ParagraphStyle("callout", fontName="Sans", fontSize=9.2, leading=13, textColor=C(INK)),
    "calloutlabel": ParagraphStyle("calloutlabel", fontName="Sans-Bold", fontSize=8.4, leading=11,
                                   textColor=colors.white, alignment=TA_CENTER),
    "code": ParagraphStyle("code", fontName="Mono", fontSize=8.3, leading=11, textColor=C(INK)),
    "bullet": ParagraphStyle("bullet", parent=base, spaceAfter=2),
    "toc": ParagraphStyle("toc", fontName="Sans", fontSize=10),
}


# ---------------------------------------------------------------- helpers
def P(text, style="body"):
    return Paragraph(text, S[style])


def H2(text):
    return Heading(text, "h2", level=1)


def H3(text):
    return P(text, "h3")


def bullets(items, style="bullet", numbered=False):
    flow = [ListItem(Paragraph(t, S[style]), leftIndent=14) for t in items]
    kw = dict(bulletType="1" if numbered else "bullet", start=None if numbered else "•",
              leftIndent=14, bulletFontName="Sans-Bold" if numbered else "Sans",
              bulletFontSize=9.5, bulletColor=C(BLUE_600))
    if numbered:
        kw.pop("start")
        kw["bulletFormat"] = "%s."
    return ListFlowable(flow, **kw)


def code(text, title=None):
    """A shaded, monospaced code block."""
    text = text.strip("\n")
    pre = Preformatted(text, S["code"])
    rows = []
    if title:
        rows.append([Paragraph(title, ParagraphStyle("ct", fontName="Sans-Bold", fontSize=7.8,
                                                     leading=10, textColor=C(INK_2)))])
    rows.append([pre])
    t = Table(rows, colWidths=[TEXT_W])
    style = [
        ("BACKGROUND", (0, 0), (-1, -1), C(PAPER_TINT)),
        ("LINEBEFORE", (0, 0), (0, -1), 3, C(BLUE)),
        ("LEFTPADDING", (0, 0), (-1, -1), 10), ("RIGHTPADDING", (0, 0), (-1, -1), 8),
        ("TOPPADDING", (0, 0), (-1, -1), 5), ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
    ]
    t.setStyle(TableStyle(style))
    return KeepTogether([Spacer(1, 2), t, Spacer(1, 8)])


CALLOUTS = {
    "tip": ("TIP", AQUA, "#e6f8f4"),
    "warning": ("WARNING", S_CRIT, "#fdeced"),
    "remember": ("REMEMBER", VIOLET, "#efecfc"),
    "legal": ("LEGAL CHECK", NAVY, "#e7ebf2"),
    "try": ("TRY IT", ORANGE, "#fef0e8"),
    "jargon": ("JARGON", BLUE_600, "#eaf3fe"),
}


def callout(kind, text):
    label, strong, tint = CALLOUTS[kind]
    body = Paragraph(text, S["callout"])
    lab = Paragraph(label, S["calloutlabel"])
    t = Table([[lab, body]], colWidths=[0.95 * inch, TEXT_W - 0.95 * inch])
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (0, 0), C(strong)),
        ("BACKGROUND", (1, 0), (1, 0), C(tint)),
        ("VALIGN", (0, 0), (0, 0), "MIDDLE"), ("VALIGN", (1, 0), (1, 0), "MIDDLE"),
        ("LEFTPADDING", (1, 0), (1, 0), 10), ("RIGHTPADDING", (1, 0), (1, 0), 10),
        ("TOPPADDING", (0, 0), (-1, -1), 7), ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
    ]))
    return KeepTogether([Spacer(1, 3), t, Spacer(1, 9)])


def table(rows, widths=None, header=True, mono_cols=(), head_color=NAVY, zebra=True, font_size=None):
    """Rows of strings -> styled table. widths are fractions of the text width."""
    cell = S["cell"] if font_size is None else ParagraphStyle("c2", parent=S["cell"], fontSize=font_size,
                                                               leading=font_size * 1.3)
    out = []
    for r, row in enumerate(rows):
        line = []
        for c, val in enumerate(row):
            if header and r == 0:
                line.append(Paragraph(val, S["cellb"]))
            elif c in mono_cols:
                line.append(Paragraph(val, S["cellmono"]))
            else:
                line.append(Paragraph(val, cell))
        out.append(line)
    n = len(rows[0])
    widths = widths or [1.0 / n] * n
    t = Table(out, colWidths=[w * TEXT_W for w in widths], repeatRows=1 if header else 0)
    st = [
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LINEBELOW", (0, 0), (-1, -1), 0.4, C(GRID)),
        ("LEFTPADDING", (0, 0), (-1, -1), 6), ("RIGHTPADDING", (0, 0), (-1, -1), 6),
        ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
    ]
    if header:
        st.append(("BACKGROUND", (0, 0), (-1, 0), C(head_color)))
    if zebra:
        for r in range(1 if header else 0, len(rows)):
            if (r % 2 == 0) == header:
                st.append(("BACKGROUND", (0, r), (-1, r), C(PAPER_TINT)))
    t.setStyle(TableStyle(st))
    return KeepTogether([Spacer(1, 2), t, Spacer(1, 10)]) if len(rows) < 14 else t


def figure(drawing, caption):
    return KeepTogether([Spacer(1, 4), drawing, Paragraph(caption, S["caption"])])


class Heading(Paragraph):
    """Paragraph that registers itself in the TOC and the PDF outline."""
    def __init__(self, text, style, level, chap_label=None):
        super().__init__(text, S[style])
        self.toc_level = level
        self.toc_text = text if chap_label is None else f"{chap_label}  {text}"
        self.is_chapter = level == 0

    # Section headings refuse to sit at the very bottom of a page: if less than
    # RESERVE points remain, they report "doesn't fit" and move to the next page.
    RESERVE = 115

    def wrap(self, aw, ah):
        w, h = super().wrap(aw, ah)
        if self.toc_level == 1 and not getattr(self, "glued", False) and ah < h + self.RESERVE:
            return w, ah + 1
        return w, h

    def split(self, aw, ah):
        if self.toc_level == 1 and not getattr(self, "glued", False) and ah < self.RESERVE + 20:
            return []
        return super().split(aw, ah)


class ChapterOpener(Flowable):
    """Coloured band with the chapter number and title."""
    def __init__(self, number, title, part=None):
        super().__init__()
        self.number, self.title, self.part = number, title, part
        self.width, self.height = TEXT_W, 1.35 * inch

    def wrap(self, aw, ah):
        return self.width, self.height

    def draw(self):
        c = self.canv
        c.setFillColor(C(NAVY))
        c.roundRect(0, 0, self.width, self.height, 8, fill=1, stroke=0)
        c.setFillColor(C(ORANGE))
        c.rect(0, 0, 10, self.height, fill=1, stroke=0)
        c.setFillColor(C(BLUE_300))
        c.setFont("Sans-Bold", 10)
        c.drawString(28, self.height - 26, (self.number if self.number else "").upper())
        c.setFillColor(colors.white)
        size = 24
        while pdfmetrics.stringWidth(self.title, "Sans-Bold", size) > self.width - 50:
            size -= 0.5
        c.setFont("Sans-Bold", size)
        c.drawString(28, self.height - 62, self.title)
        if self.part:
            c.setFont("Sans", 9)
            c.setFillColor(C(BLUE_200))
            c.drawRightString(self.width - 18, 16, self.part)
        # decorative binary strip
        c.setFont("Mono", 7)
        c.setFillColor(C("#2b4a73"))
        c.drawRightString(self.width - 18, self.height - 24, "01000011 01001111 01000100 01000101")


def chapter(number, title, part=None):
    """Return the flowables that open a chapter."""
    label = f"Chapter {number}" if isinstance(number, int) else number
    if isinstance(number, int):
        tl = f"{number}."
    elif number.startswith(("Appendix", "Project")):
        tl = number + ":"
    else:
        tl = None
    head = Heading(title, "h1", level=0, chap_label=tl)
    head.style = ParagraphStyle("hidden", parent=S["h1"], fontSize=1, leading=1, textColor=colors.white,
                                spaceAfter=0, spaceBefore=0)
    return [head, ChapterOpener(label, title, part), Spacer(1, 14)]
