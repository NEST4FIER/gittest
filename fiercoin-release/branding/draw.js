// What the picture programs share: it draws a page of HTML and saves it as a picture.
// Used by make-share-image.js and make-post-images.js.
const { chromium } = require('playwright');
const fs = require('fs');
const path = require('path');
const zlib = require('zlib');

// A file from this folder, written into the page itself: nothing is loaded from anywhere else.
const inline = (name, type) => `data:${type};base64,` + fs.readFileSync(path.join(__dirname, name)).toString('base64');

// Runs in the page: waits for the coin and the letters, and says so if something is missing.
async function ready() {
  await Promise.all([...document.images].map((img) => img.decode()));
  const letters = await Promise.all(['600 66px Cinzel', '700 66px Cinzel'].map((f) => document.fonts.load(f).catch(() => [])));
  if (letters.some((l) => !l.length)) throw new Error('the Cinzel letters did not load');
  // Another computer may have wider everyday letters: make them smaller rather than let a line run into the frame.
  for (const el of document.querySelectorAll('[data-room]')) {
    for (let size = parseFloat(getComputedStyle(el).fontSize); el.offsetWidth > el.dataset.room; size -= .5) el.style.fontSize = size + 'px';
  }
}

// Runs in the page: reads a picture back as plain red, green and blue numbers.
async function pixels(src) {
  const img = new Image();
  img.src = src;
  await img.decode();
  const canvas = document.createElement('canvas');
  canvas.width = img.width;
  canvas.height = img.height;
  const draw = canvas.getContext('2d');
  draw.drawImage(img, 0, 0);
  const { data } = draw.getImageData(0, 0, img.width, img.height);
  let rgb = '';
  for (let i = 0; i < data.length; i += 4) rgb += String.fromCharCode(data[i], data[i + 1], data[i + 2]);
  return btoa(rgb);
}

// The browser packs its PNG files loosely (the share picture would be over 400 KB). This packs the same pixels tightly, none of them
// changed: each number is stored as the difference to the pixel on its left, then squeezed as hard as possible.
function pack(rgb, width, height) {
  const row = width * 3, lines = Buffer.alloc(height * (row + 1));
  for (let y = 0, at = 0; y < height; y++) {
    lines[at++] = 1; // "difference to the left"
    for (let i = y * row; i < (y + 1) * row; i++) lines[at++] = rgb[i] - (i % row < 3 ? 0 : rgb[i - 3]);
  }
  const head = Buffer.alloc(13);
  head.writeUInt32BE(width, 0);
  head.writeUInt32BE(height, 4);
  head.set([8, 2], 8); // 8 bits each for red, green and blue
  return Buffer.concat([Buffer.from('\x89PNG\r\n\x1a\n', 'latin1'), part('IHDR', head), part('IDAT', zlib.deflateSync(lines, { level: 9 })), part('IEND', Buffer.alloc(0))]);
}
function part(kind, body) { // one part of a PNG file: length, name, content, checksum
  const named = Buffer.concat([Buffer.from(kind, 'latin1'), body]), length = Buffer.alloc(4), check = Buffer.alloc(4);
  let sum = ~0;
  for (const byte of named) { sum ^= byte; for (let k = 0; k < 8; k++) sum = (sum >>> 1) ^ (sum & 1 ? 0xedb88320 : 0); }
  length.writeUInt32BE(body.length);
  check.writeUInt32BE(~sum >>> 0);
  return Buffer.concat([length, named, check]);
}

// Draws the pictures one after the other: [{ file, width, height, scale, maxKb, html }, ...]. With scale 2 the picture gets twice as many
// pixels each way as its page.
async function draw(pictures) {
  const browser = await chromium.launch();
  try {
    for (const { file, width, height, scale = 1, maxKb, html } of pictures) {
      const page = await browser.newPage({ viewport: { width, height }, deviceScaleFactor: scale });
      await page.setContent(html);
      await page.evaluate(ready);
      const loose = await page.screenshot();
      const png = pack(Buffer.from(await page.evaluate(pixels, 'data:image/png;base64,' + loose.toString('base64')), 'base64'), width * scale, height * scale);
      await page.close();
      const kb = Math.ceil(png.length / 1024);
      if (kb >= maxKb) throw new Error(`${file} is ${kb} KB, it must stay under ${maxKb} KB`);
      fs.writeFileSync(file, png);
      console.log(`${file}: ${width * scale} x ${height * scale}, ${kb} KB`);
    }
  } finally {
    await browser.close();
  }
}

module.exports = { inline, draw };
