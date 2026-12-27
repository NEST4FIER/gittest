#!/usr/bin/env node
// Draws the pictures for Discord, Telegram and X, in the same black and gold as the website and the app.
//   node make-post-images.js [<folder>]     -> fiercoin-release/marketing/images, or the folder you name
const fs = require('fs');
const path = require('path');
const { inline, draw } = require('./draw');
const { appScreen } = require('./app-screen');

const MAX_KB = 1900; // X takes profile pictures up to 2 MB

// Colors, lettering, coin and divider come from the shared style, by name: when the look changes, run this again.
const style = fs.readFileSync(path.join(__dirname, 'style/fier-gold.css'), 'utf8')
  .replace('fonts/cinzel-fier.woff2', inline('style/fonts/cinzel-fier.woff2', 'font/woff2'));
const coin = inline('logo.svg', 'image/svg+xml');
const smallCoin = inline('logo-small.svg', 'image/svg+xml'); // without the small lettering: these icons are mostly seen at 40 to 54 px

const gold = (part) => `color-mix(in srgb, var(--fg-gold) ${part * 100}%, transparent)`; // see-through gold
const dim = (part) => `color-mix(in srgb, var(--fg-gold) ${part * 100}%, var(--fg-onyx))`; // the same gold with less light on it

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

// For the news about the Android app: a wallet of onyx and gold, with the coin as its clasp and a plain phone (no real brand) in it.
// On the phone is the real app. The light comes from behind the coin, at 540, 540.
const pocket = 'M40 1120V576A36 36 0 0 1 76 540H416A22 22 0 0 1 437.7 558.2A104 104 0 0 0 642.3 558.2A22 22 0 0 1 664 540H1004A36 36 0 0 1 1040 576V1120Z';
const appNews = (screen) => page(1080, 1080, `
  body { background: radial-gradient(ellipse 760px 600px at 540px 300px, ${gold(.5)}, ${gold(.2)} 24%, ${gold(.07)} 45%, transparent 76%), var(--fg-onyx); }
  .phone { position: absolute; left: 163px; top: 24px; width: 754px; height: 560px; overflow: hidden; padding: 4px 4px 0; border-radius: 80px 80px 0 0; background: linear-gradient(90deg, ${dim(.5)}, ${dim(.75)} 30%, var(--fg-gold) 50%, ${dim(.75)} 70%, ${dim(.5)}); }
  .glass { height: 100%; padding: 64px 13px 0; border-radius: 76px 76px 0 0; background: radial-gradient(circle at 373px 38px, var(--fg-onyx-4), #000 10px, ${dim(.18)} 10.5px, ${dim(.18)} 11.5px, transparent 12px), var(--fg-onyx-1); box-shadow: inset 0 0 0 13px #000; }
  .glass img { width: 100%; }
  .phone::after { content: ""; position: absolute; inset: 0; background: radial-gradient(circle at 377px 516px, ${gold(.7)} 92px, ${gold(.3)} 118px, ${gold(.12)} 158px, transparent 225px), linear-gradient(transparent 480px, #000a 516px); }
  .rings { mask: linear-gradient(#000 300px, transparent 700px); }
  .coin { position: absolute; left: 448px; top: 448px; width: 184px; height: 184px; filter: drop-shadow(0 2px 4px #0008); }
  .all { padding-top: 666px; }
  .name { padding-left: .14em; font-size: 38px; letter-spacing: .14em; }
  .motto { margin-top: 12px; font-size: 100px; line-height: 96px; letter-spacing: .02em; }
  .motto b { font-weight: 600; }
  .words { margin-top: 12px; font-size: 38px; line-height: 48px; }
  .address { margin-top: 10px; font-size: 34px; font-weight: 500; line-height: 42px; }`,
`<svg class="rings" width="1080" height="1080">${rings(540, 540, 330, .3, 190)}</svg>
<div class="phone"><div class="glass"><img src="${screen}" alt=""></div></div>
<svg width="1080" height="1080"><defs>
<radialGradient id="light" gradientUnits="userSpaceOnUse" cx="540" cy="540" r="340"><stop offset=".3" stop-color="var(--fg-gold)"/><stop offset="1" stop-color="${gold(0)}"/></radialGradient>
<radialGradient id="ring"><stop offset=".86" stop-color="${dim(.38)}"/><stop offset="1" stop-color="var(--fg-gold)"/></radialGradient>
<radialGradient id="onyx" gradientUnits="userSpaceOnUse" cx="540" cy="556" r="600"><stop stop-color="${dim(.23)}"/><stop offset=".3" stop-color="${dim(.12)}"/><stop offset=".6" stop-color="${dim(.065)}"/><stop offset="1" stop-color="${dim(.035)}"/></radialGradient>
<linearGradient id="edge"><stop stop-color="${dim(.6)}"/><stop offset=".3" stop-color="${dim(.78)}"/><stop offset=".5" stop-color="var(--fg-gold-pale)"/><stop offset=".7" stop-color="${dim(.78)}"/><stop offset="1" stop-color="${dim(.6)}"/></linearGradient>
<filter id="soft"><feGaussianBlur stdDeviation="9"/></filter></defs>
<path d="${pocket}" stroke="url(#light)" stroke-width="18" filter="url(#soft)"/><circle cx="540" cy="540" r="104" fill="url(#ring)" stroke="none"/>
<path d="${pocket}" fill="url(#onyx)" stroke="url(#edge)" stroke-width="3.5"/>
<path d="M63 578V1080M1017 578V1080" stroke="${dim(.34)}" stroke-width="3.4" stroke-linecap="round" stroke-dasharray="10 8"/></svg>
<img class="coin" src="${coin}" alt="">
<div class="all"><p class="name">THE FIERCOIN APP FOR ANDROID</p><p class="motto">Now in Black<br><b>and Gold</b></p><p class="words">Takes better care of your wallets.</p><p class="address">Free at nest4fier.github.io/gittest/fiercoin</p></div>`);

(async () => {
  const folder = path.resolve(process.argv[2] || path.join(__dirname, '../marketing/images'));
  const wallet = await appScreen('wallet', 800, 6, { type: 'png' }); // many pixels: app-news.png shows the app almost twice as large as a phone does
  pictures['app-news.png'] = [1080, 1080, appNews('data:image/png;base64,' + wallet.toString('base64')), 2];
  await draw(Object.entries(pictures).map(([name, [width, height, html, scale]]) => ({ file: path.join(folder, name), width, height, scale, maxKb: MAX_KB, html })));
})().catch((e) => { console.error(e); process.exit(1); });
