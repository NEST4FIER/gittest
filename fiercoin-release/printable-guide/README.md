# Printable FierCoin guide

`FierCoin-Guide.pdf` is the FierCoin guide laid out for paper (US Letter). It is made from
`../FierCoin-Guide.txt`, so the text file stays the one place to edit the guide.

After changing the text guide, rebuild the PDF and check it:

```
python3 fiercoin-release/printable-guide/build_guide.py
python3 fiercoin-release/printable-guide/check_print.py
```

`build_guide.py` writes `fiercoin-release/FierCoin-Guide.pdf`, the website's copy in
`fiercoin-site/download/`, and the PDF's line in `fiercoin-site/download/SHA256SUMS.txt`.

`check_print.py` makes sure the guide reads clearly on a black-and-white printer:

- It draws every page in colour, converts each picture to greyscale explicitly (Pillow's
  `convert("L")`, the way a printer or photocopier turns colour into grey), and compares the
  two. Every dot of ink on the colour page must still be dark on the grey page.
- Every colour the guide uses (`PALETTE` in `build_guide.py`) needs enough contrast once it
  is grey: 4.5 to 1 for text and lines against white paper, 7 to 1 for backgrounds behind text.
- The PDF must hold every line of the text guide, and the website's copy and its fingerprint
  must match. So a text change without a rebuild is caught.

`--save DIR` writes each page as the grey printer sees it, with any faded ink marked in red.
The pull request check `Test printable FierCoin guide` runs the tests and the check.

Needs `pdftoppm` and `pdftotext` (poppler-utils) and Python 3 with reportlab and Pillow
(on Ubuntu: `sudo apt install poppler-utils python3-reportlab python3-pil`).
