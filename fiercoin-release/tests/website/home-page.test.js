// Tests the website's home page (fiercoin-site/index.html) in a real browser, on small and big screens: where the
// picture of the app stands, that it leads to the Download button and never hides it, and that nothing moves when it
// comes late. Nothing goes out to the internet.
// Needs Playwright. Run: NODE_PATH=$(npm root -g) node --test 'fiercoin-release/tests/website/*.test.js'
const test = require('node:test');
const assert = require('node:assert/strict');
const path = require('path');
const { pathToFileURL } = require('url');
const { chromium } = require('playwright');

const HOME = pathToFileURL(path.join(__dirname, '../../../fiercoin-site/index.html')).href;
const SCREENS = [[280, 653], [320, 568], [390, 844], [640, 900], [860, 1100], [861, 1100], [1024, 768], [1280, 800], [1920, 1080]];
const PHONE = [390, 844];
const isBig = ([width]) => width > 860; // from here on the three cards stand side by side

let browser;
test.before(async () => { browser = await chromium.launch(); });
test.after(() => browser.close());

// Opens the home page. The picture of the app comes only after show(), as on a slow connection.
async function open([width, height], hash = '') {
  const page = await browser.newPage({ viewport: { width, height } });
  let show, asked = false;
  const late = new Promise((resolve) => { show = resolve; });
  const files = []; // what the browser asks for, one after the other
  page.on('request', (request) => { if (request.url().startsWith('file:')) files.push(path.basename(request.url())); });
  await page.route(/^https?:/, (route) => route.abort());
  await page.route('**/app.webp*', async (route) => { asked = true; await late; await route.continue(); });
  await page.goto(HOME + hash, { waitUntil: 'domcontentloaded' });
  await page.evaluate(() => document.fonts.ready);
  return { page, files, async show() {
    const picture = page.locator('img[src^="app.webp"]');
    assert.equal(await picture.count(), 1, 'the page has no picture of the app');
    show();
    await picture.evaluate((img) => img.decode());
    assert.ok(asked, 'the picture was there before the browser asked for it');
  } };
}

// Where everything with words stands on the page: [the words, left, top, right, bottom]. The three steps count as a whole, with their
// round numbers, because the numbers are drawn by the style.
const words = (page) => page.evaluate(() => [...document.querySelectorAll('h1, h2, h3, p, li, summary, .fg-btn')].filter((e) => e.checkVisibility()).map((e) => {
  const lines = document.createRange();
  lines.selectNodeContents(e);
  const { left, top, right, bottom } = (e.matches('.fg-roman > li') ? e : lines).getBoundingClientRect();
  return [e.textContent.trim().slice(0, 30), ...[left + scrollX, top + scrollY, right + scrollX, bottom + scrollY].map(Math.round)];
}));

// Where these parts stand on the page.
const places = (page, ...parts) => page.evaluate((parts) => parts.map((part) => {
  const { left, top, right, bottom } = document.querySelector(part).getBoundingClientRect();
  return { left: left + scrollX, top: top + scrollY, right: right + scrollX, bottom: bottom + scrollY };
}), parts);

// The words behind the phone: there must never be any.
async function covered(page) {
  const [phone] = await places(page, '.device__app');
  return (await words(page)).filter(([, left, top, right, bottom]) => left < phone.right && right > phone.left && top < phone.bottom && bottom > phone.top);
}

test('the app stands on the Android card, on small screens right below the Download button, and covers no words', async () => {
  for (const screen of SCREENS) {
    const { page, show } = await open(screen);
    await show();
    const [phone, picture, card, button, help] = await places(page, '.device__app', '.device__app img', '.device', '.device .fg-btn', '.device .fold');
    const on = `on a screen of ${screen.join(' x ')}`;
    if (isBig(screen)) assert.ok(phone.top < card.top - 150 && phone.bottom > card.top && phone.bottom < button.top, `the phone doesn't stand on the card ${on}`);
    else assert.ok(phone.top > button.bottom + 15 && phone.top < button.bottom + 40 && phone.bottom < help.top - 10, `the phone doesn't stand between the button and the help ${on}`);
    assert.ok(Math.abs(phone.left + phone.right - card.left - card.right) <= 2, `the phone isn't in the middle of the card ${on}`);
    assert.ok(Math.abs(phone.bottom - picture.bottom) <= 1, `the app ends before the phone does ${on}`);
    assert.deepEqual(await covered(page), [], `the phone covers words ${on}`);
    await page.evaluate(() => { document.documentElement.dir = 'rtl'; }); // what a translation to Arabic or Hebrew does: the Android card goes to the right
    assert.deepEqual(await covered(page), [], `the phone covers words that run from right to left ${on}`);
    await page.close();
  }
});

test('on a zoomed page, a bit wider than a small screen and not yet a big one, the phone covers no words', async () => {
  const zoomed = await chromium.launch({ args: ['--force-device-scale-factor=1.07', '--window-size=860,900'] }); // the page gets 860.75 wide
  try {
    const page = await zoomed.newPage({ viewport: null });
    await page.route(/^https?:/, (route) => route.abort());
    await page.goto(HOME);
    await page.evaluate(() => document.fonts.ready);
    assert.equal(await page.evaluate(() => matchMedia('(max-width: 860px), (min-width: 861px)').matches), false, 'this page is not between the two');
    assert.deepEqual(await covered(page), []);
  } finally { await zoomed.close(); }
});

test('the phone is not see-through: the edge of the card stays behind it', async () => {
  for (const screen of SCREENS.filter(isBig)) {
    const { page, show } = await open(screen);
    await show();
    const clip = await page.evaluate(() => { // a strip of the phone, where the top edge of the card runs behind it
      const { left, width } = document.querySelector('.device__app').getBoundingClientRect();
      return { x: Math.ceil(left + scrollX), y: Math.round(document.querySelector('.device').getBoundingClientRect().top + scrollY) - 5, width: Math.floor(width) - 1, height: 10 };
    });
    const strip = () => page.screenshot({ fullPage: true, clip, animations: 'disabled' });
    const before = await strip();
    await page.addStyleTag({ content: '.device { border-color: red !important; }' });
    assert.ok(before.equals(await strip()), `the edge of the card shines through the phone on a screen of ${screen.join(' x ')}`);
    await page.close();
  }
});

test('on a computer the names on the three cards stand level', async () => {
  for (const screen of SCREENS.filter(isBig)) {
    const { page } = await open(screen);
    const tops = await page.locator('.device > h3').evaluateAll((names) => names.map((e) => Math.round(e.getBoundingClientRect().top)));
    assert.deepEqual(tops, [tops[0], tops[0], tops[0]], `on a screen of ${screen.join(' x ')}`);
    await page.close();
  }
});

test('the help rows on the Android card stand close together while they are closed, and keep their distance when they are open', async () => {
  for (const screen of [PHONE, [1280, 800]]) {
    const { page } = await open(screen);
    const room = () => page.locator('.device--app > .fold').evaluateAll(([first, second]) => Math.round(second.getBoundingClientRect().top - first.getBoundingClientRect().bottom));
    assert.equal(await room(), 0, `on a screen of ${screen.join(' x ')}`);
    await page.locator('.device--app > .fold summary').first().click();
    assert.equal(await room(), 20, `with the first row open on a screen of ${screen.join(' x ')}`);
    await page.close();
  }
});

test('nothing moves when the picture comes late, the phone around it neither', async () => {
  for (const screen of SCREENS) {
    const { page, show } = await open(screen);
    const look = async () => [...await places(page, '.device__app'), ...await words(page)];
    const before = await look();
    await show();
    assert.deepEqual(await look(), before, `on a screen of ${screen.join(' x ')}`);
    await page.close();
  }
});

test('the browser asks for the picture last, so that the logo and the letters at the top come first', async () => {
  for (const screen of [PHONE, [1280, 800]]) {
    const { page, files, show } = await open(screen);
    await show();
    assert.match(files.at(-1), /^app\.webp/, `on a screen of ${screen.join(' x ')} it asks for ${files.join(', ')}`);
    await page.close();
  }
});

// Where the real Download button is on the screen now, and if anything covers it.
const download = (page) => page.locator('.device a[href$="FierCoin-Android.apk"]').evaluate((button) => {
  const { left, top, width, height } = button.getBoundingClientRect();
  return { top, bottom: top + height, free: button.contains(document.elementFromPoint(left + width / 2, top + height / 2)) };
});

test('after "Start mining free" the heading and the Download button are on the screen', async () => {
  for (const screen of [[393, 730], [412, 785], [430, 760], [768, 954], [1280, 800], [1366, 630], [1536, 730], [1920, 950]]) { // what browsers leave of usual screens
    const { page, show } = await open(screen);
    await show();
    await page.locator('.home-hero a[href="#start"]').click();
    const button = await download(page), [menu, heading] = await places(page, '.fg-tabs', '#start h2');
    assert.ok(button.free && button.bottom <= screen[1], `on a screen of ${screen.join(' x ')}: ${JSON.stringify(button)}`);
    assert.ok(heading.top >= menu.bottom, `the menu covers the heading on a screen of ${screen.join(' x ')}`);
    await page.close();
  }
});

test('a tap on the button in the picture leads to the real Download button', async () => {
  for (const screen of [[360, 640], PHONE, [1024, 768], [1280, 800]]) {
    const { page, show } = await open(screen, '#start');
    await show();
    const drawn = await page.locator('img[src^="app.webp"]').evaluate((img) => { // brings the drawn button to the middle of the screen
      const { left, top, width, height } = img.getBoundingClientRect();
      scrollBy({ top: top + height * 0.55 - innerHeight / 2, behavior: 'instant' });
      return { x: left + width / 2, y: innerHeight / 2 };
    });
    await page.mouse.click(drawn.x, drawn.y);
    const button = await download(page);
    assert.ok(button.free && button.top > 52 && button.bottom < screen[1] / 2, `on a screen of ${screen.join(' x ')}: ${JSON.stringify(button)}`);
    await page.close();
  }
});

test('the Tab key and screen readers go to the real Download button, never to the one in the picture', async () => {
  const { page, show } = await open(PHONE, '#start');
  await show();
  assert.equal(await page.locator('.device__app').getByRole('link').count(), 0, 'a screen reader finds a second link, without words');
  const stops = []; // where the Tab key stops on the Android card
  for (let stop; stops.length < 20; stops.push(stop)) {
    await page.keyboard.press('Tab');
    stop = await page.evaluate(() => { const e = document.activeElement; return e.closest('.device--app') && (e.getAttribute('href') || e.textContent); });
    if (!stop) break;
  }
  assert.equal(stops[0], 'download/FierCoin-Android.apk');
  assert.ok(!stops.includes('#android'), `the Tab key stops at the picture: ${stops.join(' > ')}`);
  await page.close();
});

test('a link to the update steps opens them, with the first step on the screen', async () => {
  const { page, show } = await open(PHONE, '#update-android');
  const look = () => page.evaluate(() => {
    const steps = document.getElementById('update-android'), first = steps.querySelector('li').getBoundingClientRect();
    return { open: steps.open, onScreen: first.top > 0 && first.bottom < innerHeight, top: Math.round(first.top) };
  });
  const before = await look();
  assert.ok(before.open && before.onScreen, JSON.stringify(before));
  await show();
  assert.deepEqual(await look(), before, 'the steps moved away when the picture came');
  await page.close();
});

test('on paper there is no black phone, and no empty room for it', async () => {
  for (const [paper, width] of [['upright', 740], ['lying', 1070]]) { // about as wide as a printed page
    const { page } = await open([width, 1000]);
    await page.emulateMedia({ media: 'print' });
    assert.equal(await page.locator('.device__app').isVisible(), false);
    const { room, steps, names, starts } = await page.evaluate(() => {
      const top = (e) => Math.round(e.getBoundingClientRect().top), tops = (what) => [...document.querySelectorAll(what)].map(top);
      const room = document.querySelector('.devices').getBoundingClientRect().top - document.querySelector('.home-start .fg-roman').getBoundingClientRect().bottom;
      const starts = [...document.querySelectorAll('.device')].map((card) => top([...card.children].find((e) => e.checkVisibility())));
      return { room, steps: tops('.home-start .fg-roman > li'), names: tops('.device > h3'), starts };
    });
    assert.ok(room > 0 && room < 60, `${room} px between the steps and the cards on ${paper} paper`);
    if (paper === 'lying') for (const [what, row] of Object.entries({ steps, names, 'first parts of the cards': starts })) assert.deepEqual(row, [row[0], row[0], row[0]], `the ${what} don't stand level on lying paper`);
    await page.close();
  }
});

test('the page never slides sideways', async () => {
  for (const screen of SCREENS) {
    const { page } = await open(screen);
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth - innerWidth), 0, `on a screen of ${screen.join(' x ')}`);
    await page.close();
  }
});
