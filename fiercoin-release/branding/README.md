# FierCoin's look: onyx and gold

The logo, the lettering and the colors live here once. The website, the explorer, the web wallet and the Android app
each carry a copy, so every page works on its own and nothing is loaded from other companies' servers.

| File | What it is |
|---|---|
| `logo.svg` | The coin. Use it where it is seen at 65 px or more. |
| `logo-small.svg` | The same coin without the small lettering, for 64 px or less. |
| `style/fier-gold.css` | Colors, lettering, buttons, cards, header and footer. Every page loads this one first. |
| `style/fier-gold-app.css` | The screens of the Android app and the web wallet. |
| `style/fonts/cinzel-fier.woff2` | The Roman capitals (Cinzel), cut down to the letters we use. |

## Changing the look

1. Change the file **here**, never one of the copies.
2. Run `./sync.sh`. It copies the files to all four places. In the web wallet the style goes inside the page itself
   (`wallet/index.html`, between marks), so a phone with a bad signal never gets the page without its look.
   (`./sync.sh --check` only says if a copy is different.)
3. The explorer and the web wallet are built into the explorer's programs, so those must be built again too
   (the exact commands are in `.github/workflows/fiercoin-mesh-test.yml`), and the Android app as well
   (`../android-app/README.md`).
4. On the website, raise the number behind the changed file in every page (`fier-gold.css?v=1` becomes `?v=2`), so
   browsers don't keep the old one.

## The programs

| Program | What it makes | Needs |
|---|---|---|
| `make-logo.py` | `logo.svg` and `logo-small.svg` | Python with `fonttools` |
| `make-font.sh` | `style/fonts/cinzel-fier.woff2` | Python with `fonttools` and `brotli` |
| `make-icons.py` | every icon, put where it is used | Node with Playwright; Python with Pillow and NumPy |
| `make-share-image.js` | `fiercoin-site/og.png`, the picture shown when someone shares a link | Node with Playwright |

## Good to know

- **The Roman capitals have no arrows and no accented letters.** Their small letters are small capitals. So addresses,
  amounts to copy, people's names and the name `wFIER` always use the normal font (class `fg-plain`).
- **Old Android phones:** the app's own style uses only simple selectors (no `:is()` or `:where()`), because an old
  WebView skips a whole rule when it doesn't know one part of it.
- **The pay-me card** is drawn by `fierpay.js` in the Android app and the web wallet. Both copies must stay the same.
- **License:** Cinzel is free to use under the SIL Open Font License (`font/OFL.txt`). The license travels with every copy.
