#!/usr/bin/env node
// Draws the share picture: what people see when someone sends a link to the website (1200 x 630, on black).
//   node make-share-image.js [<out.png>]     -> fiercoin-site/og.png, or the file you name
// Apps remember a picture by its address: after changing it, raise the number in og.png?v=2 on every page of the site.
const path = require('path');
const { inline, draw } = require('./draw');

const WIDTH = 1200, HEIGHT = 630, MAX_KB = 300; // some apps leave out a share picture that is heavier

// The letters are large on purpose: apps often show this picture only 400 pixels wide, and every line must still be readable.
const html = `<!DOCTYPE html>
<meta charset="utf-8">
<style>
  @font-face { font-family: Cinzel; src: url(${inline('style/fonts/cinzel-fier.woff2', 'font/woff2')}) format('woff2'); font-weight: 400 700; }
  * { box-sizing: border-box; margin: 0; }
  body { position: relative; width: ${WIDTH}px; height: ${HEIGHT}px; overflow: hidden; color: #f3ead8; font-family: Inter, system-ui, 'Segoe UI', Roboto, Arial, sans-serif;
    background: radial-gradient(circle at 300px 310px, rgba(242, 193, 78, .1), rgba(242, 193, 78, .05) 260px, rgba(242, 193, 78, 0) 640px), #000; }
  body > * { position: absolute; }

  /* Two thin gold lines all around, with a small diamond in the middle of the top and the bottom. */
  .line { inset: 21px; border: 2px solid rgba(242, 193, 78, .36); }
  .line + .line { inset: 29px; border: 1px solid rgba(242, 193, 78, .2); }
  .diamond { width: 10px; height: 10px; background: #f2c14e; transform: rotate(45deg); }
  .top, .bottom { left: 595px; box-shadow: 0 0 0 6px #000; }
  .top { top: 17px; }
  .bottom { bottom: 17px; }

  /* The coin, with a fine ring around it. */
  .ring { left: 109px; top: 119px; width: 382px; height: 382px; border: 1px solid rgba(242, 193, 78, .2); border-radius: 50%; }
  .coin { left: 134px; top: 144px; width: 332px; height: 332px; }

  .name { left: 556px; top: 88px; font: 700 25px/1 Cinzel; letter-spacing: .18em; color: #d4ad5c; }
  .motto { left: 554px; top: 130px; font: 600 66px/1.1 Cinzel; letter-spacing: .03em; }
  .motto b { font-weight: 700; color: #f2c14e; text-shadow: 0 0 22px rgba(242, 193, 78, .45); }
  .rule { left: 556px; top: 376px; width: 300px; height: 1px; background: linear-gradient(90deg, rgba(242, 193, 78, .6) 134px, transparent 134px 166px, rgba(242, 193, 78, .6) 166px, transparent); }
  .middle { left: 701px; top: 371px; }
  .words { left: 556px; top: 404px; font-size: 31px; line-height: 1.4; color: #efe6d4; }
  .address { left: 70px; bottom: 53px; font-size: 25px; line-height: 1; color: #c9bfac; }
  p { white-space: nowrap; }
</style>
<div class="line"></div><div class="line"></div>
<div class="diamond top"></div><div class="diamond bottom"></div>
<div class="ring"></div>
<img class="coin" src="${inline('logo.svg', 'image/svg+xml')}" alt="">
<p class="name">FIERCOIN &middot; FIRC</p>
<p class="motto"><b>F</b>reedom <b>I</b>s<br><b>E</b>veryone&rsquo;s<br><b>R</b>ight</p>
<div class="rule"></div><div class="diamond middle"></div>
<p class="words" data-room="586">A coin nobody owns.<br>Mine it free on your phone or PC.<br>No ID, no bank, no permission.</p>
<p class="address" data-room="460">nest4fier.github.io/gittest/fiercoin</p>`;

const file = path.resolve(process.argv[2] || path.join(__dirname, '../../fiercoin-site/og.png'));
draw([{ file, width: WIDTH, height: HEIGHT, maxKb: MAX_KB, html }]).catch((e) => { console.error(e); process.exit(1); });
