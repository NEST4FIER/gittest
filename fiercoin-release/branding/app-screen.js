// Takes the picture of the Android app's wallet screen, for app-news.png in make-post-images.js.
// It opens the app's own page and plays the phone behind it, so it needs no phone, no wallet and no internet.
const { chromium } = require('playwright');
const path = require('path');

// What the FierCoin node on that phone answers: a wallet with the 25 welcome coins.
const answers = {
  listwallets: ['phone'],
  getblockchaininfo: { blocks: 10430 },
  getconnectioncount: 5,
  getbalances: { mine: { trusted: 25 } },
  listtransactions: [],
};
// So these words must be on its screen, each in the part of the page with this id. If they aren't, no picture is made.
const words = { pill: '5 peers', fcName: 'My wallet', bal: '25FIRC' };

// Runs in the page, before the app's own programs.
function phone(answers) {
  const rpc = (question) => JSON.stringify({ result: answers[question] });
  window.Fier = {
    rpc, walletRpc: rpc, running: () => true, turningOff: () => false, lastError: () => '', activeWallet: () => 'phone',
    walletFiles: () => '["phone"]', walletsBack: () => '{}', cpuCount: () => 8, nodes: () => '',
  };
  window.fetch = () => Promise.reject(new Error('no internet needed'));
}

// 390 x 800, with 6 times as many pixels each way: app-news.png shows the app almost twice as large as a phone does.
async function walletScreen() {
  const browser = await chromium.launch();
  try {
    const page = await browser.newPage({ viewport: { width: 390, height: 800 }, deviceScaleFactor: 6, locale: 'en-US' });
    const mistakes = [];
    page.on('pageerror', (e) => mistakes.push(e.message));
    page.on('requestfailed', (r) => mistakes.push(`${path.basename(r.url())} is missing`));
    await page.addInitScript(phone, answers);
    await page.goto('file://' + path.join(__dirname, '../android-app/assets/index.html'));
    const shown = await page.waitForFunction((words) => getComputedStyle(document.getElementById('loading')).display === 'none'
      && Object.entries(words).every(([id, text]) => document.getElementById(id).textContent === text), words, { timeout: 15000 }).catch(() => false);
    if (!shown) mistakes.push(`it did not show ${Object.values(words).join(', ')} within 15 seconds (maybe the app asks something that has no answer in app-screen.js)`);
    const letters = await page.evaluate(() => document.fonts.load('600 66px Cinzel').then((loaded) => loaded.length, () => 0));
    if (!letters) mistakes.push('its Cinzel letters did not load');
    if (mistakes.length) throw new Error(`the app's page is not as it should be: ${mistakes.join('; ')}`);
    await page.addStyleTag({ content: '.fc-qr { visibility: hidden; }' }); // nobody should ever be able to scan a QR code in a news picture
    return 'data:image/png;base64,' + (await page.screenshot({ animations: 'disabled' })).toString('base64');
  } finally {
    await browser.close();
  }
}

module.exports = { walletScreen };
