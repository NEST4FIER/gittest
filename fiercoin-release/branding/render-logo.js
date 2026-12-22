#!/usr/bin/env node
// Draws a logo SVG as a PNG of an exact size, see-through outside the coin. Used by make-icons.py.
//   node render-logo.js <out-folder> <logo.svg>:<size> [<logo.svg>:<size> ...]     -> <out-folder>/<logo>-<size>.png
const { chromium } = require('playwright');
const fs = require('fs');
const path = require('path');

(async () => {
  const [out, ...jobs] = process.argv.slice(2);
  if (!out || !jobs.length) { console.error('usage: node render-logo.js <out-folder> <logo.svg>:<size> ...'); process.exit(2); }
  const browser = await chromium.launch();
  for (const job of jobs) {
    const cut = job.lastIndexOf(':'), svg = job.slice(0, cut), size = parseInt(job.slice(cut + 1), 10);
    const page = await browser.newPage({ viewport: { width: size, height: size }, deviceScaleFactor: 1 });
    const data = 'data:image/svg+xml;base64,' + fs.readFileSync(path.resolve(svg)).toString('base64');
    await page.setContent(`<body style="margin:0;background:transparent"><img id="i" src="${data}" style="display:block;width:${size}px;height:${size}px">`);
    await page.waitForFunction(() => document.getElementById('i').complete && document.getElementById('i').naturalWidth > 0);
    await page.screenshot({ path: path.join(out, path.basename(svg, '.svg') + '-' + size + '.png'), omitBackground: true });
    await page.close();
  }
  await browser.close();
})().catch((e) => { console.error(e); process.exit(1); });
