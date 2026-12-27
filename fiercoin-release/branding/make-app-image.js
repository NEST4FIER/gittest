#!/usr/bin/env node
// Takes the picture of the Android app that stands on the website's "Android app" card: the app's real mining screen.
//   node make-app-image.js [<out.webp>]     -> fiercoin-site/app.webp, or the file you name
// Look at the new picture before it goes online. Then raise the number in app.webp?v=1 on the home page. If its size changed, write the
// new width and height there, too: without them the page jumps when the picture comes.
const fs = require('fs');
const path = require('path');
const { appScreen } = require('./app-screen');

const HEIGHT = 452; // down to Low, Medium, High: the sentence below them would be cut in half
const SCALE = 2, MAX_KB = 60; // small, so that it comes quickly on a phone with a bad signal

(async () => {
  const file = path.resolve(process.argv[2] || path.join(__dirname, '../../fiercoin-site/app.webp'));
  const picture = await appScreen('mining', HEIGHT, SCALE, { type: 'webp', quality: 90 });
  const kb = Math.ceil(picture.length / 1024);
  if (kb >= MAX_KB) throw new Error(`the picture is ${kb} KB, it must stay under ${MAX_KB} KB`);
  fs.writeFileSync(file, picture);
  console.log(`${file}: ${390 * SCALE} x ${HEIGHT * SCALE}, ${kb} KB`);
})().catch((e) => { console.error(e); process.exit(1); });
