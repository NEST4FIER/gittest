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

1. Change the file **here**, never one of the copies. **Another gold is more than one search.** The gold is many shades,
   each written out by hand: about 90 for the coin in `make-logo.py` (run it afterwards), and more in both style files,
   `make-icons.py`, `make-share-image.js`, both copies of `fierpay.js`, the explorer's `explorer.css`, the website's
   `site.css` and some pages. `f2c14e` (also written `242, 193, 78`) is only the main one. Change only that one, and the
   big coin stays gold, while the small coin, the buttons and the headlines get a stripe in the new color.
2. Run `./sync.sh`. It copies the files to all four places. In the web wallet the style goes inside the page itself
   (`wallet/index.html`, between marks), so a phone with a bad signal never gets the page without its look.
   (`./sync.sh --check` only says if a copy is different.)
3. Draw the pictures again: `make-icons.py`, `make-share-image.js` and `make-post-images.js` (below). Do it before you
   build anything, because the icons go into the explorer, the web wallet and the app. Only `make-app-image.js` waits
   until the new app goes on the website: its picture shows what people download there.
4. Raise the number behind each changed file in every page, so browsers and chat apps don't keep the old one:
   `fier-gold.css?v=1` becomes `?v=2`, `site.css?v=3` becomes `?v=4`, `app.webp?v=1` becomes `?v=2`, `og.png?v=2`
   becomes `?v=3` (this one also in `../explorer/web/index.html`).
5. The explorer and the web wallet are built into the explorer's programs, so those must be built again too (the
   commands are in `../explorer/README.md`). Put the new programs in `../server/bin/fiercoin-explorer` and
   `../../fiercoin-site/download/FierCoin-Explorer.exe`, and their new fingerprints in `SHA256SUMS` and `SHA256SUMS.txt`
   beside them: GitHub's check compares all of them. Once that is merged, run the server's installer again
   (`../server/README.md`), or the live explorer and the iPhone web wallet keep the old look. Build the Android app
   again as well (`../android-app/README.md`).
6. The pictures on Discord, Telegram and X don't change by themselves: the steps are in `../marketing/account-kit.md`.

## The programs

| Program | What it makes | Needs |
|---|---|---|
| `make-logo.py` | `logo.svg` and `logo-small.svg` | Python with `fonttools` |
| `make-font.sh` | `style/fonts/cinzel-fier.woff2` | Python with `fonttools` and `brotli` |
| `make-icons.py` | every icon, put where it is used | Node with Playwright; Python with Pillow and NumPy |
| `make-share-image.js` | `fiercoin-site/og.png`, the picture shown when someone shares a link | Node with Playwright; the font Inter |
| `make-post-images.js` | the six pictures in `../marketing/images/`, for Discord, Telegram and X | Node with Playwright; the font Inter |
| `make-app-image.js` | `fiercoin-site/app.webp`, the app's mining screen on the website's "Android app" card (without the number of peers and the small line "Tap to earn FIRC") | Node with Playwright 1.62 or newer |

Start them from the project's main folder. The first part of the line helps Node to find Playwright:

    NODE_PATH=$(npm root -g) node fiercoin-release/branding/make-app-image.js

Look at every new picture. If a page has a number behind its name (`app.webp`, `og.png`), raise that number (step 4 above).

`draw.js` is what `make-share-image.js` and `make-post-images.js` share: it turns a page into a picture. `app-screen.js` is
what the last two share: it opens the app's own page and takes the picture of one of its screens. Neither does anything on
its own. When the app looks different, run `make-post-images.js` again, and `make-app-image.js` together with the new app on
the website (step 3 above). Without the font Inter (package `fonts-inter`) the pictures still come out, but their small
words get other letters.

## Good to know

- **The Roman capitals have no arrows and no accented letters.** Their small letters are small capitals. So addresses,
  amounts to copy, people's names and the name `wFIER` always use the normal font (class `fg-plain`).
- **Old Android phones:** the app's own style uses only simple selectors (no `:is()` or `:where()`), because an old
  WebView skips a whole rule when it doesn't know one part of it.
- **The pay-me card** is drawn by `fierpay.js` in the Android app and the web wallet. Both copies must stay the same.
- **License:** Cinzel is free to use under the SIL Open Font License (`font/OFL.txt`). The license travels with every copy.
