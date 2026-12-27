// Tests how the website's wrap page (fiercoin-site/wrap.html) takes a Base address: the page's own
// script runs here with a stand-in for the browser, and nothing goes out to the internet.
// Run: node --test fiercoin-release/tests/website/wrap-address.test.js
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('fs');
const path = require('path');
const vm = require('vm');

const html = fs.readFileSync(path.join(__dirname, '../../../fiercoin-site/wrap.html'), 'utf8');
const script = [...html.matchAll(/<script>([\s\S]*?)<\/script>/g)].pop()[1];

// The addresses published in EIP-55 itself (https://eips.ethereum.org/EIPS/eip-55).
const PUBLISHED = [
  '0x52908400098527886E0F7030069857D2E4169EE7',
  '0x8617E340B3D01FA5F11F306F4090FD50E238070D',
  '0xde709f2102306220921060314715629080e2fb77',
  '0x27b1fdb04752bbc536007a920d24acb045561c26',
  '0x5aAeb6053F3E94C9b9A09f33669435E7Ef1BeAed',
  '0xfB6916095ca1df60bB79Ce92cE3Ea74c37c5d359',
  '0xdbF03B407c01E7cD3CBea99509d93f8DDDC8C6FB',
  '0xD1220A0cf47c7B9Be7A2E6BA89F429762e7b9aDb',
];
const GOOD  = '0x5aAeb6053F3E94C9b9A09f33669435E7Ef1BeAed';
const SMALL = GOOD.toLowerCase();
const CAPS  = '0x' + GOOD.slice(2).toUpperCase();

// Opens the page and fills in the form. `sent` lists the wrap requests that left the page.
function open(address, amount = '12.5', server = { ok: true, status: 200 }) {
  const els = {}, sent = [];
  const element = id => els[id] ||= {
    value: '', textContent: '', className: '', disabled: false, style: { setProperty() {} },
    append() {}, focus() {}, insertAdjacentHTML() {},
  };
  const page = vm.createContext({
    document: { getElementById: element, querySelectorAll: () => [], createElement: () => element('new') },
    window: {}, localStorage: { getItem: () => null, setItem() {}, removeItem() {} },
    setInterval: () => 0, clearInterval() {}, setTimeout, TextEncoder, drawQR() {}, console,
    fetch: async (url, options) => {
      if (!options) throw new Error('offline');
      const body = JSON.parse(options.body);
      sent.push(body);
      return { ok: server.ok, status: server.status, json: async () => server.ok
        ? { id: 'w1', status: 'waiting', amount: '12.50123456', expires: 2000000000,
            fiercoin_address: 'firc1qr59zyxgxd3kujd3k4qcrxyfayvwjc99k46f8u5', evm_address: body.evm_address }
        : { error: 'no' } };
    },
  });
  vm.runInContext(script, page);
  element('evm-addr').value = address;
  element('wrap-amount').value = amount;
  element('confirm-addr').style.display = 'none'; // as in the page's HTML
  return { page, sent, el: element,
    asking: () => element('confirm-addr').style.display !== 'none',
    message: () => element('wrap-msg').textContent };
}

test('the capitals match every address published in EIP-55', () => {
  const { page } = open('');
  for (const a of PUBLISHED) {
    assert.equal(page.checksumAddress(a.toLowerCase()), a);
    assert.equal(page.checksumAddress('0x' + a.slice(2).toUpperCase()), a);
  }
});

for (const [what, typed] of [['small letters', SMALL], ['capital letters', CAPS]]) {
  test(`an address in all ${what} is shown with its capitals, and nothing is sent yet`, async () => {
    const p = open('  ' + typed + ' ');
    await p.page.askForWrap();
    assert.equal(p.asking(), true);
    assert.equal(p.el('confirm-evm').textContent, GOOD);
    assert.equal(p.message(), '');
    assert.deepEqual(p.sent, []);
  });
}

test('after the person confirms, the address goes out with its capitals', async () => {
  const p = open(SMALL);
  await p.page.askForWrap();
  await p.page.confirmAddress();
  assert.deepEqual(p.sent, [{ evm_address: GOOD, amount: '12.5' }]);
  assert.equal(p.el('pay-evm').textContent, GOOD);
  assert.equal(p.asking(), false);
});

test('a second press on the confirm button sends nothing more', async () => {
  const p = open(SMALL);
  await p.page.askForWrap();
  await Promise.all([p.page.confirmAddress(), p.page.confirmAddress()]);
  assert.equal(p.sent.length, 1);
});

test('going back sends nothing, and a later press on confirm does nothing', async () => {
  const p = open(SMALL);
  await p.page.askForWrap();
  p.page.changeAddress();
  assert.equal(p.asking(), false);
  await p.page.confirmAddress();
  assert.deepEqual(p.sent, []);
});

test('an address with its right capitals goes straight through', async () => {
  const p = open(GOOD);
  await p.page.askForWrap();
  assert.equal(p.asking(), false);
  assert.deepEqual(p.sent, [{ evm_address: GOOD, amount: '12.5' }]);
});

test('an address whose right form has only small letters is asked about too', async () => {
  const p = open('0xde709f2102306220921060314715629080e2fb77'); // published in EIP-55
  await p.page.askForWrap();
  assert.equal(p.asking(), true);
  assert.deepEqual(p.sent, []);
});

test('mixed capitals that are wrong are a typing mistake: refused, never repaired', async () => {
  for (const typed of [
    '0x5aAeb6053F3E94C9b9A09f33669435E7Ef1BeAeD', // one letter's case changed
    '0x5aAeb6053F3E94C9b9A09f33669435E7Ef1BeAee', // one character changed
  ]) {
    const p = open(typed);
    await p.page.askForWrap();
    assert.equal(p.asking(), false);
    assert.match(p.message(), /typing mistake/);
    assert.deepEqual(p.sent, []);
  }
});

test('something that is not an address, or a wrong amount, is refused before the question', async () => {
  for (const [typed, amount] of [[SMALL.slice(0, -1), '12.5'], ['0x' + 'g'.repeat(40), '12.5'], ['', '12.5'], [SMALL, '0.5'], [SMALL, 'ten']]) {
    const p = open(typed, amount);
    await p.page.askForWrap();
    assert.equal(p.asking(), false);
    assert.match(p.message(), /^Enter /);
    assert.deepEqual(p.sent, []);
  }
});

test('if the server says no, the page says so and the form is back', async () => {
  const p = open(SMALL, '12.5', { ok: false, status: 503 });
  await p.page.askForWrap();
  await p.page.confirmAddress();
  assert.equal(p.message(), 'no');
  assert.equal(p.asking(), false);
  assert.equal(p.el('ask-btn').disabled, false);
});

test('while wrapping is switched off, confirming sends nothing', async () => {
  const p = open(SMALL);
  await p.page.askForWrap();
  p.el('ask-btn').disabled = true; // loadInfo() does this
  await p.page.confirmAddress();
  assert.deepEqual(p.sent, []);
});
