"""Check that the printable FierCoin guide reads clearly when it is printed in black and white.

    python3 fiercoin-release/printable-guide/check_print.py
    python3 fiercoin-release/printable-guide/check_print.py some.pdf --save pages/

With no PDF named, it checks fiercoin-release/FierCoin-Guide.pdf and its copy on the website.

1. Colours. Every colour in build_guide.PALETTE is turned grey the way a black-and-white
   printer does it. Text and lines need a contrast of at least 4.5 to 1 against white paper.
   Fills need at least 7 to 1 against the body text, so text on them still reads.
2. Pages. Each page is drawn in colour, then that picture is converted to greyscale
   explicitly with Pillow's convert("L"), which mixes red, green and blue as
   0.299 R + 0.587 G + 0.114 B, like a printer or a photocopier. The two pictures are
   compared dot by dot: every dot that is ink on the colour page must still be dark
   (under 50% grey) on the grey page. Pale colours, such as bright orange text, fade to a
   light grey on a black-only printer, so a page that uses them fails.
   The grey conversion has to come first. Bright orange has no blue in it at all, so a
   comparison made on the colour picture would see a "dark" channel and pass it.
3. Text. The PDF must still hold every line of FierCoin-Guide.txt, so a change to the text
   guide without a rebuild of the PDF is caught. Run build_guide.py to rebuild it.
4. With no PDF named: the website's copy is the same file, and SHA256SUMS.txt has its
   fingerprint.

--save DIR writes each page as the grey printer sees it, plus a copy with any faded ink
marked in red. Exits with 1 if anything fails.
Needs: pdftoppm and pdftotext (poppler-utils), and Python 3 with Pillow and reportlab.
"""
import argparse
import filecmp
import os
import re
import subprocess
import sys
import tempfile

from PIL import Image, ImageChops

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import build_guide  # noqa: E402  (for PALETTE, FOOTER and the file paths)

DPI = 100
INK = 200          # a dot is ink if one of its colour channels is under this: it isn't white paper
DARK = 128         # a dot prints dark if its grey level is under this (50% grey)
MAX_FADED = 0.005  # at most 0.5% of a page's ink may fade
TEXT_CONTRAST = 4.5
FILL_CONTRAST = 7.0


def grey_level(hex_colour):
    """The grey level (0 black to 255 white) that convert("L") gives a colour."""
    return Image.new("RGB", (1, 1), hex_colour).convert("L").getpixel((0, 0))


def _luminance(level):
    c = level / 255
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def contrast(level_a, level_b):
    """Contrast ratio between two grey levels, as in the web's accessibility rules (1 to 21)."""
    hi, lo = sorted((_luminance(level_a), _luminance(level_b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


def check_palette(palette=None):
    """Returns one row per colour: (name, hex, role, grey level, contrast, needed, ok)."""
    palette = palette or build_guide.PALETTE
    body = grey_level(palette["ink"][0])
    rows = []
    for name, (hex_colour, role) in palette.items():
        g = grey_level(hex_colour)
        if role == "fill":
            c, need = contrast(g, body), FILL_CONTRAST
        else:
            c, need = contrast(g, 255), TEXT_CONTRAST
        rows.append((name, hex_colour, role, g, c, need, c >= need))
    return rows


def render_pages(pdf, dpi=DPI):
    """Draw every page in colour. Smoothing is off, so every dot is a real ink colour."""
    with tempfile.TemporaryDirectory() as tmp:
        subprocess.run(["pdftoppm", "-r", str(dpi), "-aa", "no", "-aaVector", "no", "-png", pdf,
                        os.path.join(tmp, "p")], check=True)
        names = sorted(os.listdir(tmp), key=lambda n: int(re.search(r"(\d+)\.png$", n).group(1)))
        pages = []
        for n in names:
            with Image.open(os.path.join(tmp, n)) as im:
                pages.append(im.convert("RGB"))
        return pages


def compare_page(colour):
    """Compare one colour page with its greyscale version.

    Returns (ink_dots, faded_dots, grey_page, faded_mask).
    """
    colour = colour.convert("RGB")
    grey = colour.convert("L")  # explicit greyscale: what a black-and-white printer works from
    r, g, b = colour.split()
    darkest = ImageChops.darker(ImageChops.darker(r, g), b)
    ink = darkest.point(lambda v: 255 if v < INK else 0)
    pale = grey.point(lambda v: 255 if v >= DARK else 0)
    faded = ImageChops.multiply(ink, pale)
    return ink.histogram()[255], faded.histogram()[255], grey, faded


def check_pages(pdf, save_dir=None):
    """Returns one row per page: (page, ink_dots, faded_dots, ok)."""
    rows = []
    for n, page in enumerate(render_pages(pdf), 1):
        ink, faded, grey, mask = compare_page(page)
        ok = ink > 0 and faded <= MAX_FADED * ink
        rows.append((n, ink, faded, ok))
        if save_dir:
            os.makedirs(save_dir, exist_ok=True)
            grey.save(os.path.join(save_dir, "page-%02d-grey.png" % n))
            if faded:
                marked = grey.convert("RGB")
                marked.paste((220, 0, 0), mask=mask)
                marked.save(os.path.join(save_dir, "page-%02d-faded.png" % n))
    return rows


def _squash(text):
    return re.sub(r"\s+", "", text)


def missing_text(pdf, txt):
    """Lines (or parts of lines) of the text guide that the PDF doesn't have: [(line_no, text)]."""
    out = subprocess.run(["pdftotext", "-enc", "UTF-8", pdf, "-"], capture_output=True, text=True,
                         check=True).stdout
    footer = _squash(build_guide.FOOTER)
    kept = [l for l in out.splitlines()
            if _squash(l) != footer and not re.fullmatch(r"Page \d+", l.strip())]
    pdf_text = _squash("\n".join(kept))
    missing = []
    with open(txt, encoding="utf-8") as f:
        for n, line in enumerate(f, 1):
            s = line.strip()
            if not s or set(s) <= {"=", "-"}:
                continue
            s = re.sub(r"^(\d+\.|-)\s+", "", s)
            for part in re.split(r"\s{2,}", s):
                if _squash(part) not in pdf_text:
                    missing.append((n, part))
    return missing


def main(argv=None):
    ap = argparse.ArgumentParser(description="Check the printable FierCoin guide in black and white.")
    ap.add_argument("pdf", nargs="?", help="PDF to check (default: fiercoin-release/FierCoin-Guide.pdf)")
    ap.add_argument("--text", help="text guide the PDF must hold (default with no PDF named: FierCoin-Guide.txt)")
    ap.add_argument("--save", metavar="DIR", help="save each page as the grey printer sees it")
    args = ap.parse_args(argv)
    pdf = args.pdf or build_guide.OUT
    text = args.text or (None if args.pdf else build_guide.SRC)
    failed = False

    print("Colours, turned grey:")
    for name, hex_colour, role, g, c, need, ok in check_palette():
        print("  %-4s %-10s %s %-5s grey %3d  contrast %5.1f (needs %.1f)"
              % ("ok" if ok else "FAIL", name, hex_colour, role, g, c, need))
        failed |= not ok

    print("Pages, colour compared with greyscale:")
    for n, ink, faded, ok in check_pages(pdf, args.save):
        print("  %-4s page %d: %d ink dots, %d fade in grey (%.2f%%)"
              % ("ok" if ok else "FAIL", n, ink, faded, 100.0 * faded / ink if ink else 100.0))
        failed |= not ok

    if text:
        gone = missing_text(pdf, text)
        print("Text: %s" % ("every line of %s is in the PDF" % os.path.basename(text) if not gone
                            else "%d parts of %s are not in the PDF; run build_guide.py"
                            % (len(gone), os.path.basename(text))))
        for n, part in gone[:20]:
            print("  FAIL line %d: %s" % (n, part))
        failed |= bool(gone)

    if not args.pdf:
        same = os.path.exists(build_guide.SITE_COPY) and filecmp.cmp(build_guide.OUT, build_guide.SITE_COPY,
                                                                     shallow=False)
        print("Website copy: %s" % ("same as the release PDF" if same
                                    else "FAIL, differs from the release PDF; run build_guide.py"))
        failed |= not same
        name = os.path.basename(build_guide.SITE_COPY)
        listed = ""
        if os.path.exists(build_guide.SUMS):
            with open(build_guide.SUMS, encoding="utf-8") as f:
                listed = next((l.split()[0] for l in f if l.split() and l.split()[-1] == name), "")
        right = same and listed == build_guide.sha256(build_guide.SITE_COPY)
        print("SHA256SUMS.txt: %s" % ("has the PDF's fingerprint" if right
                                      else "FAIL, wrong or missing fingerprint for %s; run build_guide.py" % name))
        failed |= not right

    print("FAILED" if failed else "All pages pass in black and white.")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
