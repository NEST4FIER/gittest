// Tests how the website's wrap page (fiercoin-site/wrap.html) makes people send the exact amount: the
// page's own script runs here with a stand-in for the browser, and nothing goes out to the internet.
// Run: node --test fiercoin-release/tests/website/wrap-amount.test.js
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('fs');
const path = require('path');
const vm = require('vm');

const html = fs.readFileSync(path.join(__dirname, '../../../fiercoin-site/wrap.html'), 'utf8');
const script = [...html.matchAll(/<script>([\s\S]*?)<\/script>/g)].pop()[1];

const CUSTODIAN = 'firc1qr59zyxgxd3kujd3k4qcrxyfayvwjc99k46f8u5';
const ADDRESS = '0x5aAeb6053F3E94C9b9A09f33669435E7Ef1BeAed'; // published in EIP-55
const TXID = 'ab'.repeat(32);
const now = () => Math.floor(Date.now() / 1000);

// An element that keeps its text, also the text of what is put in it.
function element() {
  const el = {
    value: '', className: '', disabled: false, dataset: {}, style: { setProperty() {} }, parts: [],
    append(...more) { el.parts.push(...more); }, focus() {}, insertAdjacentHTML() {},
    get textContent() { return el.parts.map(p => typeof p === 'object' ? p.textContent : String(p)).join(''); },
    set textContent(text) { el.parts = text === '' ? [] : [text]; },
  };
  return el;
}

test('the page says how to reach the operator, whichever tab is open', () => {
  const body = html.slice(html.indexOf('<body'), html.indexOf('<footer'));
  const at = body.indexOf('id="contact"');
  assert.ok(at > 0, 'there is a contact box');
  assert.match(body.slice(at), /Need help\?[\s\S]*href="https:\/\/x\.com\/Fier_Coin"[\s\S]*never give them to anyone/);
  // it must sit outside the tabs' panes: only one pane is shown at a time
  const last = body.slice(body.lastIndexOf('<div class="tab-pane', at), body.lastIndexOf('<div', at));
  assert.equal(last.match(/<div\b/g).length, last.match(/<\/div>/g).length, 'the last pane is closed before it');
  assert.match(script, /see \\"Need help\?\\" below/);
});

// Opens the page. `answer` is what the server says to a registration; `earlier` is a wrap asked for in
// an earlier visit; `clipboard` and `byHand` say whether the browser lets the page copy.
function open({ exact = '100.00527174', created = now(), answer, earlier = false, clipboard = true, byHand = false } = {}) {
  const els = {}, posted = [], copied = [], qr = [];
  const el = id => els[id] ||= element();
  const wrap = { id: 'w1', status: 'waiting', amount: exact, created, expires: now() + 86400,
    fiercoin_address: CUSTODIAN, evm_address: ADDRESS };
  const reply = (status, body) => ({ ok: status === 200, status, json: async () => body });
  const page = vm.createContext({
    document: { getElementById: el, querySelectorAll: () => [], createElement: element,
      execCommand: () => byHand },
    window: { getSelection: () => ({ selectAllChildren() {}, removeAllRanges() {} }) },
    navigator: { clipboard: { writeText: async text => { if (!clipboard) throw new Error('not allowed'); copied.push(text); } } },
    localStorage: { getItem: () => earlier ? 'w1' : null, setItem() {}, removeItem() {} },
    setInterval: () => 0, clearInterval() {}, setTimeout: () => 0, TextEncoder, console,
    drawQR: (_, text) => qr.push(text),
    fetch: async (url, options) => {
      if (url.includes('/api/wrap/request')) return reply(200, wrap);
      if (!options) throw new Error('offline');
      posted.push(JSON.parse(options.body));
      return reply(...answer);
    },
  });
  vm.runInContext(script, page);
  return { page, el, posted, copied, qr, text: id => el(id).textContent,
    async ask(amount) { el('evm-addr').value = ADDRESS; el('wrap-amount').value = amount; await page.askForWrap(); },
    async check(txid) { el('paid-txid').value = txid; await page.registerTxid(); },
    settled: () => new Promise(r => setImmediate(r)) };
}

test('the page shows the exact amount, and warns against the one that was typed', async () => {
  const p = open();
  await p.ask('100');
  assert.equal(p.text('pay-amount'), '100.00527174');
  assert.equal(p.text('check-amount'), '100.00527174');
  assert.equal(p.text('round-amount'), '100');
  assert.equal(p.text('check-round'), '100');
  assert.match(p.text('wrap-status'), /exactly 100\.00527174 FIRC/);
  assert.deepEqual(p.qr, ['fiercoin:' + CUSTODIAN + '?amount=100.00527174']);
});

test('the amount to avoid is written as people write it', async () => {
  for (const [typed, shown] of [['100.00', '100'], ['0100', '100'], ['100,50', '100.5'], ['10', '10'], ['1.05', '1.05']]) {
    const p = open();
    await p.ask(typed);
    assert.equal(p.text('round-amount'), shown);
  }
});

test('back on the page later, the amount to avoid is the exact one without its tag', async () => {
  for (const [exact, shown] of [['100.00527174', '100'], ['12.50731942', '12.5'], ['1.00880455', '1']]) {
    const p = open({ exact, earlier: true });
    await p.settled();
    assert.equal(p.text('pay-amount'), exact);
    assert.equal(p.text('round-amount'), shown);
  }
});

test('Copy copies the exact amount and nothing else, and says so', async () => {
  const p = open();
  await p.ask('100');
  await p.page.copyText('pay-amount', element(), 'amount-said');
  assert.deepEqual(p.copied, ['100.00527174']);
  assert.match(p.text('amount-said'), /^Copied 100\.00527174\./);
});

test('copying the address reminds of the exact amount', async () => {
  const p = open();
  await p.ask('100');
  await p.page.copyText('custodian-addr', element(), 'addr-said');
  assert.deepEqual(p.copied, [CUSTODIAN]);
  assert.equal(p.text('addr-said'), 'Address copied. The amount that goes with it is 100.00527174, not 100.');
});

test('where the browser refuses to copy, the page never says "Copied"', async () => {
  const p = open({ clipboard: false }), button = element();
  button.textContent = 'Copy exact amount';
  await p.ask('100');
  await p.page.copyText('pay-amount', button, 'amount-said');
  assert.match(p.text('amount-said'), /Press and hold/);
  assert.equal(button.textContent, 'Copy exact amount');
});

test('where only the older way to copy works, the page uses it', async () => {
  const p = open({ clipboard: false, byHand: true }), button = element();
  await p.ask('100');
  await p.page.copyText('pay-amount', button, 'amount-said');
  assert.equal(button.textContent, 'Copied');
});

test('a wrap still unpaid after 15 minutes says what to do about another amount', async () => {
  const fresh = open();
  await fresh.ask('100');
  assert.doesNotMatch(fresh.text('wrap-status'), /Already paid/);
  const old = open({ created: now() - 1000 });
  await old.ask('100');
  assert.match(old.text('wrap-status'), /if it was 100 or any other amount, don't pay again/);
});

test('checking a round payment says that the amount was wrong, and not to pay again', async () => {
  const p = open({ answer: [404, { error: 'No wrap request asked for exactly 100.00000000 FIRC. A deposit is matched to its request by its exact amount; please contact the bridge operator about this one.' }] });
  await p.ask('100');
  await p.check(TXID);
  assert.deepEqual(p.posted, [{ txid: TXID, evm_address: ADDRESS }]); // the server decides, and is told the address of this wrap
  assert.match(p.text('paid-msg'), /^This payment was 100 FIRC, not the exact 100\.00527174 FIRC of this wrap/);
  assert.match(p.text('paid-msg'), /Don't pay again/);
  assert.equal(p.el('paid-msg').className, 'msg err');
});

test("any other answer of the server is shown in the server's own words", async () => {
  for (const [status, error, look] of [
    [403, 'This deposit paid a wrap request for another address.', 'msg err'],
    [409, "This payment isn't in a block yet.", 'msg info'],
    [404, 'No transaction with this ID was found.', 'msg err'],
  ]) {
    const p = open({ answer: [status, { error }] });
    await p.ask('100');
    await p.check(TXID);
    assert.equal(p.text('paid-msg'), error);
    assert.equal(p.el('paid-msg').className, look);
  }
});

test("the words the page looks for are still the server's", () => {
  const server = fs.readFileSync(path.join(__dirname, '../../explorer/wrap.go'), 'utf8');
  assert.ok(server.includes('"No wrap request asked for exactly " + formatFIRC(dep.Sats) + " FIRC. '));
});
