#!/usr/bin/env node
// Draws the pictures for Discord, Telegram and X, in the same black and gold as the website and the app.
//   node make-post-images.js [<folder>]     -> fiercoin-release/marketing/images, or the folder you name
const fs = require('fs');
const path = require('path');
const { inline, draw } = require('./draw');

const MAX_KB = 1900; // X takes pictures up to 2 MB

// Colors, lettering, coin and divider come from the shared style, by name: when the look changes, run this again.
const style = fs.readFileSync(path.join(__dirname, 'style/fier-gold.css'), 'utf8')
  .replace('fonts/cinzel-fier.woff2', inline('style/fonts/cinzel-fier.woff2', 'font/woff2'));
const coin = inline('logo.svg', 'image/svg+xml');
const smallCoin = inline('logo-small.svg', 'image/svg+xml'); // without the small lettering: these icons are mostly seen at 40 to 54 px

const gold = (part) => `color-mix(in srgb, var(--fg-gold) ${part * 100}%, transparent)`; // see-through gold

const MOTTO = '<b>F</b>reedom <b>I</b>s<br><b>E</b>veryone&rsquo;s <b>R</b>ight';

const page = (width, height, css, body) => `<!DOCTYPE html>
<meta charset="utf-8">
<style>${style}</style>
<style>
  * { box-sizing: border-box; margin: 0; }
  body { position: relative; width: ${width}px; height: ${height}px; overflow: hidden; background: var(--fg-onyx); color: var(--fg-text); font-family: Inter, var(--fg-font-body); text-align: center; }
  .all { position: absolute; inset: 0; display: flex; flex-direction: column; align-items: center; }
  p { white-space: nowrap; }

  /* Two thin gold lines all around, with a small diamond in the middle of the top and the bottom. */
  .frame { position: absolute; inset: 21px; border: 2px solid ${gold(.36)}; }
  .frame i { position: absolute; inset: 6px; border: 1px solid ${gold(.2)}; }
  .frame::before, .frame::after { content: ""; position: absolute; left: 50%; width: 10px; height: 10px; margin-left: -5px; background: var(--fg-gold); transform: rotate(45deg); box-shadow: 0 0 0 6px var(--fg-onyx); }
  .frame::before { top: -6px; }
  .frame::after { bottom: -6px; }

  .name { padding-left: .18em; font: 700 28px/1 var(--fg-font-display); letter-spacing: .18em; color: var(--fg-gold-label); }
  .motto { font: 600 88px/1.1 var(--fg-font-display); letter-spacing: .03em; }
  .motto b { font-weight: 700; color: var(--fg-gold); text-shadow: 0 0 22px ${gold(.45)}; }
  .fg-divider { flex: none; width: 460px; margin: 0; }
  .words { line-height: 1.42; }
  .fg-coin img { box-shadow: none; filter: drop-shadow(0 12px 13px rgba(0, 0, 0, .62)); } /* the coin's own shadow: the shared one starts a little outside its rim */
  svg { position: absolute; inset: 0; fill: none; stroke: var(--fg-gold); }
  ${css}
</style>
${body}`;

const icon = (size) => page(size, size, `
  body { background: radial-gradient(circle, ${gold(.2)}, transparent 67%), var(--fg-onyx-1); }
  img { position: absolute; inset: 5%; width: 90%; height: 90%; }`,
`<img src="${smallCoin}" alt="">`);

// Fine gold rings around a point, the first one the strongest. "fade" is the distance after which about a third of that strength is left.
const rings = (x, y, first, strength, fade) => `<g transform="translate(${x} ${y})">` + Array.from({ length: Math.ceil(4 * fade / 26) }, (_, k) =>
  `<circle r="${first + k * 26}" stroke-opacity="${(strength * Math.exp(-k * 26 / fade)).toFixed(3)}"/>`).join('') + '</g>';

const pictures = {
  // The Discord server's icon and the Telegram group's picture. Discord rounds the corners, Telegram cuts out a circle.
  'discord-icon.png': [512, 512, icon(512)],
  'x-profile.png': [400, 400, icon(400)],

  'discord-banner.png': [960, 540, page(960, 540, `
  body { background: radial-gradient(circle at 480px 170px, ${gold(.13)}, transparent 420px), var(--fg-onyx); }
  svg { clip-path: inset(30px); mask: linear-gradient(#000 225px, transparent 270px); }
  .all { padding-top: 66px; }
  .fg-coin { --fg-coin-size: 172px; }
  .motto { margin-top: 30px; font-size: 71px; }
  .words { margin-top: 18px; font-size: 27px; }`,
`<svg width="960" height="540">${rings(480, 152, 128, .17, 80)}</svg><div class="frame"><i></i></div>
<div class="all"><span class="fg-coin"><img src="${coin}" alt=""></span><p class="motto">${MOTTO}</p><p class="words" data-room="820">FierCoin (FIRC) &middot; a coin nobody owns &middot; mine it free</p></div>`)],

  // Since December 16, 2026 X shows every header 5:2 (its template is 3000 x 1200) and puts a camera, buttons and the round picture on top.
  // The words stand in the part that stays free: the name and "Freedom Is" left of the buttons, the rest below them, all of it right of the round picture.
  'x-header.png': [1500, 600, page(1500, 600, `
  body { background: radial-gradient(circle at 210px 600px, ${gold(.2)}, transparent 680px), var(--fg-onyx); }
  svg { stroke-width: 1.5; }
  .all { left: 418px; right: auto; padding-top: 270px; align-items: flex-start; }
  .name { padding: 0; font-size: 34px; }
  .motto { margin-top: 22px; font-size: 71px; line-height: 1.19; text-align: left; }
  .words { margin-top: 4px; font-size: 38px; }`,
`<svg width="1500" height="600"><filter id="soft"><feGaussianBlur stdDeviation="14"/></filter>
<mask id="around-the-words"><path fill="#fff" stroke="none" d="M0 0h1500v600H0z"/><path fill="#000" stroke="none" filter="url(#soft)" d="M398 252h494v146h520v162H398z"/></mask>
<g mask="url(#around-the-words)">${rings(210, 600, 194, .46, 290)}${rings(1500, 0, 60, .4, 200)}</g></svg>
<div class="all"><p class="name">FIERCOIN &middot; FIRC</p><p class="motto">${MOTTO}</p><p class="words" data-room="1010">A coin nobody owns. Mine it free on your phone or PC.</p></div>`), 2],

  'post-square.png': [1080, 1080, page(1080, 1080, `
  body { background: radial-gradient(circle at 540px 270px, ${gold(.13)}, transparent 620px), var(--fg-onyx); }
  svg { clip-path: inset(30px); mask: linear-gradient(#000 385px, transparent 440px); }
  .all { padding-top: 104px; }
  .fg-coin { --fg-coin-size: 292px; }
  .name { margin-top: 48px; font-size: 32px; }
  .motto { margin-top: 26px; }
  .fg-divider { margin-top: 30px; }
  .words { margin-top: 28px; font-size: 38px; }
  .address { margin-top: 34px; font-size: 30px; color: var(--fg-text-soft); }`,
`<svg width="1080" height="1080">${rings(540, 250, 199, .17, 100)}</svg><div class="frame"><i></i></div>
<div class="all"><span class="fg-coin"><img src="${coin}" alt=""></span><p class="name">FIERCOIN &middot; FIRC</p><p class="motto">${MOTTO}</p><div class="fg-divider"></div>
<p class="words" data-room="900">A coin nobody owns.<br>Mine it free on your phone or PC.<br>No ID, no bank, no permission.</p><p class="address" data-room="900">nest4fier.github.io/gittest/fiercoin</p></div>`)],
};

const folder = path.resolve(process.argv[2] || path.join(__dirname, '../marketing/images'));
draw(Object.entries(pictures).map(([name, [width, height, html, scale]]) => ({ file: path.join(folder, name), width, height, scale, maxKb: MAX_KB, html })))
  .catch((e) => { console.error(e); process.exit(1); });
