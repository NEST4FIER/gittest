// Takes pictures of the Android app: its wallet for app-news.png (make-post-images.js), its mining screen for the
// website (make-app-image.js). It opens the app's own page and plays the phone behind it, so it needs no phone, no wallet and no internet.
const { chromium } = require('playwright');
const path = require('path');

// What the FierCoin node on that phone answers: a wallet with the 25 welcome coins, and no mining yet. The pictures must not promise
// more than people get.
const answers = {
  listwallets: ['phone'],
  getblockchaininfo: { blocks: 10430 },
  getconnectioncount: 1,
  getbalances: { mine: { trusted: 25 } },
  listtransactions: [],
  getgenerate: { generating: false, blocksfound: 0, hashespersec: 0 },
  getwalletinfo: {},
  getnewaddress: '', // no address in a picture
};

// Each screen: its tab, and the words that must be in the picture, each at the start of the part of the page with this id. "below" are words
// under the picture: they come when the node has answered. Then the parts that the picture leaves out, and how. If something of this isn't
// there, or if it is cut off or covered in the picture, no picture is made.
const peers = { '#pill': 'visibility: hidden' }; // how many computers this phone is connected to: another number on every phone
const screens = {
  wallet: { tab: 'tab-home', words: { fcName: 'My wallet', bal: '25FIRC' },
    without: { ...peers, '.fc-qr': 'visibility: hidden' } }, // nobody should ever be able to scan a QR code in a news picture
  mining: { tab: 'tab-mine', words: { mineBtn: 'Start mining', chips: 'LowMediumHigh' }, below: { mineStats: 'Blocks found0' },
    without: { ...peers, '#mineBtn small': 'display: none' } }, // "Tap to earn FIRC": "tap to earn" is also the name of coin games that scammers like to copy
};

// Runs in the page, before the app's own programs. It notes every question that has no answer here.
function phone(answers) {
  window.unanswered = new Set();
  const rpc = (question) => { if (!(question in answers)) unanswered.add(question); return JSON.stringify({ result: answers[question] }); };
  const can = {
    rpc, walletRpc: rpc, running: () => true, turningOff: () => false, lastError: () => '', activeWallet: () => 'phone',
    walletFiles: () => '["phone"]', walletsBack: () => '{}', cpuCount: () => 8, nodes: () => '',
  };
  window.Fier = new Proxy(can, { get: (can, what) => can[what] || (() => { unanswered.add('Fier.' + String(what)); }) });
  window.fetch = () => Promise.reject(new Error('no internet needed'));
}

// Runs in the page: what is wrong on the screen that is open now.
function wrong({ words, below }) {
  if (document.getElementById('loading')?.checkVisibility()) return ['it is still starting'];
  return Object.entries({ ...words, ...below }).flatMap(([id, text]) => {
    const part = document.getElementById(id);
    if (!part) return [`it has no part with the id ${id}`];
    if (!part.checkVisibility()) return [`"${text}" is not on the tab that is open`];
    if (!part.textContent.startsWith(text)) return [`it says "${part.textContent.slice(0, 30)}" where "${text}" should be`];
    const { left, top, width, height } = part.getBoundingClientRect(); // its middle and its four ends must be in the picture, with nothing over them
    const free = [[.5, .5], [.02, .5], [.98, .5], [.5, .02], [.5, .98]].every(([x, y]) => part.contains(document.elementFromPoint(left + x * width, top + y * height)));
    return free || !(id in words) ? [] : [`"${text}" is cut off or covered: maybe the picture must be taller`];
  });
}

// The upper part of a screen, 390 wide as on a phone, with "scale" times as many pixels each way. "file" says how it is saved: { type: 'png' }, for example.
async function appScreen(name, height, scale, file) {
  const { tab, words, below = {}, without } = screens[name];
  const browser = await chromium.launch();
  try {
    const page = await browser.newPage({ viewport: { width: 390, height }, deviceScaleFactor: scale, locale: 'en-US' });
    const mistakes = [];
    page.on('pageerror', (e) => mistakes.push(e.message));
    page.on('requestfailed', (r) => mistakes.push(`${path.basename(r.url())} is missing`));
    await page.addInitScript(phone, answers);
    await page.goto('file://' + path.join(__dirname, '../android-app/assets/index.html'));
    const style = Object.entries(without).map(([part, how]) => `${part} { ${how}; }`);
    style.push('* { pointer-events: auto !important; }'); // wrong() finds only covers that a finger would hit, so here nothing lets taps through
    await page.addStyleTag({ content: style.join('\n') });
    if (!await page.evaluate((tab) => { const button = document.getElementById(tab); button?.click(); return !!button; }, tab)) mistakes.push(`it has no tab with the id ${tab}`);
    for (const end = Date.now() + 15000; !mistakes.length && Date.now() < end && (await page.evaluate(wrong, { words, below })).length;) await page.waitForTimeout(100);
    mistakes.push(...await page.evaluate(wrong, { words, below }));
    for (const question of await page.evaluate(() => [...unanswered])) mistakes.push(`it asks ${question}, and app-screen.js has no answer for that`);
    for (const part in without) if (!await page.locator(part).count()) mistakes.push(`it has no ${part}, a part that the picture leaves out`);
    const letters = await page.evaluate(() => document.fonts.load('600 66px Cinzel').then((loaded) => loaded.length, () => 0));
    if (!letters) mistakes.push('its Cinzel letters did not load');
    if (mistakes.length) throw new Error(`no picture, because the app's page is not as it should be: ${mistakes.join('; ')}. If the app was changed on purpose, change app-screen.js too.`);
    return await page.screenshot({ ...file, animations: 'disabled' });
  } finally {
    await browser.close();
  }
}

module.exports = { appScreen };
