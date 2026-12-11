"""Tests for the printable FierCoin guide.

    python3 -m unittest discover -v -s fiercoin-release/printable-guide
"""
import os
import shutil
import sys
import tempfile
import unittest

from PIL import Image, ImageChops
from reportlab.lib.pagesizes import letter
from reportlab.pdfgen import canvas

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import build_guide  # noqa: E402
import check_print  # noqa: E402

SITE_ORANGE = "#ff8f00"   # the website's orange: fine on a screen, pale on a black-only printer


def one_page_pdf(path, colour):
    c = canvas.Canvas(path, pagesize=letter)
    c.setFillColor(colour)
    c.setFont("Helvetica-Bold", 14)
    for row in range(30):
        c.drawString(72, 700 - row * 20, "Send FIRC with a link: type the amount and your password.")
    c.save()


class PrintTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp)

    def test_guide_pages_pass_in_black_and_white(self):
        pdf = build_guide.build(build_guide.SRC, os.path.join(self.tmp, "guide.pdf"), None)
        rows = check_print.check_pages(pdf)
        self.assertGreater(len(rows), 1)
        for n, ink, faded, ok in rows:
            self.assertTrue(ok, "page %d: %d of %d ink dots fade in grey" % (n, faded, ink))

    def test_every_line_of_the_text_guide_is_in_the_pdf(self):
        pdf = build_guide.build(build_guide.SRC, os.path.join(self.tmp, "guide.pdf"), None)
        self.assertEqual(check_print.missing_text(pdf, build_guide.SRC), [])

    def test_a_changed_text_guide_is_caught(self):
        pdf = build_guide.build(build_guide.SRC, os.path.join(self.tmp, "guide.pdf"), None)
        changed = os.path.join(self.tmp, "changed.txt")
        with open(build_guide.SRC, encoding="utf-8") as f:
            text = f.read()
        with open(changed, "w", encoding="utf-8") as f:
            f.write(text.rstrip("\n") + "\n- A new line that the PDF hasn't got yet.\n")
        self.assertEqual([part for _n, part in check_print.missing_text(pdf, changed)],
                         ["A new line that the PDF hasn't got yet."])

    def test_palette_reads_in_grey(self):
        for name, hex_colour, role, g, c, need, ok in check_print.check_palette():
            self.assertTrue(ok, "%s %s: contrast %.1f, needs %.1f" % (name, hex_colour, c, need))

    def test_pale_orange_text_fails(self):
        pdf = os.path.join(self.tmp, "orange.pdf")
        one_page_pdf(pdf, SITE_ORANGE)
        [(n, ink, faded, ok)] = check_print.check_pages(pdf)
        self.assertFalse(ok)
        self.assertEqual(faded, ink)

    def test_pale_orange_in_the_palette_fails(self):
        palette = dict(build_guide.PALETTE, fire=(SITE_ORANGE, "text"))
        bad = [row[0] for row in check_print.check_palette(palette) if not row[-1]]
        self.assertEqual(bad, ["fire"])

    def test_a_colour_comparison_would_have_missed_it(self):
        # Why the page is converted to grey before comparing: in the colour picture, orange
        # has a blue channel of 0, so "is any channel dark?" says yes and the page passes.
        pdf = os.path.join(self.tmp, "orange.pdf")
        one_page_pdf(pdf, SITE_ORANGE)
        [page] = check_print.render_pages(pdf)
        r, g, b = page.split()
        darkest = ImageChops.darker(ImageChops.darker(r, g), b)
        ink = darkest.point(lambda v: 255 if v < check_print.INK else 0)
        pale_in_colour = darkest.point(lambda v: 255 if v >= check_print.DARK else 0)
        self.assertEqual(ImageChops.multiply(ink, pale_in_colour).histogram()[255], 0)
        # ...while the grey picture shows the text prints as a light grey
        self.assertGreater(page.convert("L").getextrema()[0], check_print.DARK)

    def test_dark_text_passes(self):
        pdf = os.path.join(self.tmp, "dark.pdf")
        one_page_pdf(pdf, build_guide.PALETTE["fire"][0])
        [(n, ink, faded, ok)] = check_print.check_pages(pdf)
        self.assertTrue(ok)
        self.assertGreater(ink, 0)

    def test_grey_level_matches_pillow(self):
        self.assertEqual(check_print.grey_level("#ffffff"), 255)
        self.assertEqual(check_print.grey_level("#000000"), 0)
        im = Image.new("RGB", (1, 1), SITE_ORANGE)
        self.assertEqual(check_print.grey_level(SITE_ORANGE), im.convert("L").getpixel((0, 0)))


if __name__ == "__main__":
    unittest.main()
