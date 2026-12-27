// Tests how the website's wrap page (fiercoin-site/wrap.html) unwraps with any wallet: the page's own script
// runs here with a stand-in for the browser and for the wallets. Nothing goes out to the internet, and
// nothing is burned.
// Run: node --test 'fiercoin-release/tests/website/*.test.js'
const test = require('node:test');
const assert = require('node:assert/strict');
const crypto = require('crypto');
const fs = require('fs');
const path = require('path');
const vm = require('vm');

const SITE = path.join(__dirname, '../../../fiercoin-site');
const html = fs.readFileSync(path.join(SITE, 'wrap.html'), 'utf8');
const script = [...html.matchAll(/<script>([\s\S]*?)<\/script>/g)].pop()[1];

const CONTRACT = '0xBd450459D86bACC61D590EAbfa025A592E7a29c8';
const CUSTODIAN = 'firc1qr59zyxgxd3kujd3k4qcrxyfayvwjc99k46f8u5';
const FIRC = 'firc1qdxrsx708839zk3sknwgres7k77vye438np9t4r'; // a valid address that isn't the bridge's
const ME = '0x5aAeb6053F3E94C9b9A09f33669435E7Ef1BeAed', OTHER = '0xfB6916095ca1df60bB79Ce92cE3Ea74c37c5d359';
const HASH = '0x' + 'ab'.repeat(32);
const TOPIC = '0x603e0c50f3394d237d95615a50bc4b0e094974f0777f7dbb61390b20bbc53d25';
const no = (code, message) => Object.assign(new Error(message), { code });
const word = n => '0x' + BigInt(n).toString(16).padStart(64, '0');

// A wallet: `answers` replaces what it says to a request; `asked` is every request it got.
function wallet(answers = {}, { address = ME, chain = '0x2105' } = {}) {
  const ears = {}, asked = [];
  const w = { address, chain, asked, ears,
    say: (name, ...what) => (ears[name] || []).slice().forEach(fn => fn(...what)),
    sent: () => asked.filter(a => a.method === 'eth_sendTransaction').map(a => a.params[0]),
    provider: {
      on(name, fn) { (ears[name] ||= []).push(fn); },
      removeListener(name, fn) { ears[name] = (ears[name] || []).filter(f => f !== fn); },
      async request(r) {
        asked.push(r);
        if (r.method in answers) return typeof answers[r.method] === 'function' ? answers[r.method](r.params, w) : answers[r.method];
        if (r.method === 'eth_requestAccounts') return [w.address];
        if (r.method === 'eth_chainId') return w.chain;
        if (r.method === 'wallet_switchEthereumChain') { w.chain = r.params[0].chainId; return null; }
        if (r.method === 'eth_call') return word(500000000);
        if (r.method === 'eth_sendTransaction') return HASH;
        if (r.method === 'eth_getTransactionReceipt') return { status: '0x1', logs: [{ address: CONTRACT.toLowerCase(), topics: [TOPIC] }] };
        throw no(-32601, 'not supported');
      },
    } };
  return w;
}

// Opens the page. `installed` are [wallet, name, icon] that announce themselves; `old` is window.ethereum;
// `phone` is a stand-in for the WalletConnect library; `named` is the contract the server names.
async function open({ installed = [], old, phone, named = CONTRACT, base } = {}) {
  const els = {}, ears = {}, reads = [], copied = [], codes = [], focused = [];
  const element = id => { const el = {
    id, value: '', className: '', disabled: false, dataset: {}, style: { setProperty() {}, display: '' }, parts: [], src: '',
    append(...more) { el.parts.push(...more); }, focus() { focused.push(id); }, insertAdjacentHTML() {},
    get textContent() { return el.parts.map(p => typeof p === 'object' ? p.textContent : String(p)).join(''); },
    set textContent(text) { el.parts = text === '' ? [] : [String(text)]; },
  }; return el; };
  const el = id => els[id] ||= element(id);
  for (const [, id] of html.matchAll(/id="([\w-]+)"[^>]*style="display:none;"/g)) el(id).style.display = 'none';
  el('burn-btn').disabled = true; // as in the page's HTML
  const window = {
    ethereum: old && old.provider,
    addEventListener(name, fn) { (ears[name] ||= []).push(fn); },
    dispatchEvent(e) {
      if (e.type === 'eip6963:requestProvider') installed.forEach(([w, name, icon], i) => ears['eip6963:announceProvider'].forEach(fn =>
        fn({ detail: { info: { uuid: 'u' + i, name, icon, rdns: 'x' }, provider: w.provider } })));
    },
  };
  if (phone) window['@walletconnect/sign-client'] = { SignClient: phone };
  const page = vm.createContext({
    window, document: { getElementById: el, querySelectorAll: () => [], createElement: element },
    navigator: { clipboard: { writeText: async text => { copied.push(text); } } },
    localStorage: { getItem: () => null, setItem() {}, removeItem() {} },
    setInterval: () => 0, clearInterval() {}, clearTimeout() {}, TextEncoder, URL, console,
    setTimeout: (fn, ms) => { if (ms < 5000) setImmediate(fn); return 0; },
    Event: class { constructor(type) { this.type = type; } },
    drawQR: (_, text) => codes.push(text),
    fetch: async (url, options) => {
      if (url.includes('/api/wrap/custodian')) return { ok: true, json: async () => ({ contract_address: named, fiercoin_address: CUSTODIAN, website_wraps: true }) };
      if (options && !url.includes('sslip')) {
        const body = JSON.parse(options.body);
        reads.push([url, body.method]);
        const result = base ? base(url, body) : body.method === 'eth_call' ? word(500000000)
          : { status: '0x1', logs: [{ address: CONTRACT.toLowerCase(), topics: [TOPIC] }] };
        return { ok: true, json: async () => ({ result }) };
      }
      throw new Error('offline');
    },
  });
  vm.runInContext(phone ? script.replace('const WC_PROJECT_ID = ""', 'const WC_PROJECT_ID = "' + 'a1'.repeat(16) + '"') : script, page);
  const settled = async () => { for (let i = 0; i < 30; i++) await new Promise(r => setImmediate(r)); };
  await settled();
  const p = { page, el, reads, copied, codes, focused, settled, window,
    text: id => el(id).textContent, shown: id => el(id).style.display !== 'none',
    message: () => el('unwrap-msg').textContent, ready: () => !el('burn-btn').disabled,
    names: () => el('wallet-list').parts.map(row => row.textContent),
    async choose(n = 0) { page.chooseWallet(); el('wallet-list').parts[n].onclick(); await settled(); },
    fill(amount = '1.5', address = FIRC) { el('firc-addr').value = address; el('unwrap-amount').value = amount; },
    async burn(answer = true) { const done = page.doBurn(); await settled(); if (answer !== null) page.answerReview(answer); await settled(); return done; },
  };
  return p;
}

test('every wallet in the browser is offered by its own name, and only the picked one is used', async () => {
  const a = wallet(), b = wallet();
  const p = await open({ installed: [[a, 'MetaMask', 'data:image/svg+xml,x'], [b, 'Rabby Wallet', 'https://bad.example/spy.png']], old: a });
  p.page.chooseWallet();
  assert.deepEqual(p.names(), ['MetaMask', 'Rabby Wallet']); // window.ethereum is MetaMask again: not listed twice
  assert.equal(p.el('wallet-list').parts[0].parts.length, 2);
  assert.equal(p.el('wallet-list').parts[1].parts.length, 1, 'a picture from somewhere else is not loaded');
  await p.choose(1);
  assert.equal(p.text('wallet-name'), 'Rabby Wallet');
  assert.match(p.message(), /holds 5 wFIER/);
  assert.ok(p.ready());
  assert.equal(a.asked.length, 0);
});

test('an older wallet, or a wallet app\'s own browser, is found as window.ethereum', async () => {
  const w = wallet();
  const p = await open({ old: w });
  p.page.chooseWallet();
  assert.deepEqual(p.names(), ['The wallet in this browser']);
  await p.choose();
  assert.ok(p.ready());
});

test('without a wallet the page says so and shows the other ways, and doesn\'t send people to MetaMask', async () => {
  const p = await open();
  p.page.chooseWallet();
  assert.ok(p.shown('wallet-none') && p.shown('app-way') && p.shown('hand-way'));
  assert.ok(!p.shown('phone-way'), 'no wallet apps without a WalletConnect project number');
  const unwrap = html.slice(html.indexOf('<!-- UNWRAP TAB -->'), html.indexOf('<!-- HOW IT WORKS TAB -->'));
  assert.doesNotMatch(unwrap, /MetaMask/);
  assert.doesNotMatch(script.slice(script.indexOf('/* ── Unwrap')), /MetaMask/);
});

test('a wallet\'s name is only ever shown as short plain text', async () => {
  const p = await open({ installed: [[wallet(), '\u202Eevil\u0000<b>x</b>' + 'y'.repeat(99)], [wallet(), '']] });
  p.page.chooseWallet();
  assert.equal(p.names()[0], ('evil<b>x</b>' + 'y'.repeat(99)).slice(0, 40));
  assert.equal(p.names()[1], 'Your wallet');
});

test('the network is understood however the wallet writes it', async () => {
  for (const chain of ['0x2105', '0x02105', '0X2105', '8453', 8453]) {
    const p = await open({ old: wallet({ eth_chainId: chain }) });
    await p.choose();
    assert.ok(p.ready(), String(chain));
  }
  for (const chain of ['0x1', 56, 'base', null, undefined]) {
    const p = await open({ old: wallet({ eth_chainId: chain, wallet_switchEthereumChain: () => { throw no(4200, 'unsupported'); } }) });
    await p.choose();
    assert.ok(!p.ready(), String(chain));
    assert.match(p.message(), /is not on Base/);
  }
});

test('a wallet that doesn\'t know Base is asked to add it', async () => {
  for (const error of [no(4902, 'x'), Object.assign(no(-32603, 'x'), { data: { originalError: { code: 4902 } } }), no(-32603, 'Unrecognized chain ID "0x2105"')]) {
    const w = wallet({ wallet_switchEthereumChain: () => { throw error; }, wallet_addEthereumChain: (_, me) => { me.chain = '0x2105'; return null; } }, { chain: '0x1' });
    const p = await open({ old: w });
    await p.choose();
    assert.ok(p.ready());
  }
});

test('before the wallet is asked, the page shows the network, the contract, the amount and both addresses', async () => {
  const w = wallet(), p = await open({ installed: [[w, 'Rabby Wallet']] });
  await p.choose();
  p.fill('1.50');
  const done = p.burn(null);
  await p.settled();
  assert.ok(p.shown('review') && !p.shown('unwrap-form'));
  assert.equal(p.text('review-amount'), '1.5');
  assert.equal(p.text('review-dest'), FIRC);
  assert.equal(p.text('review-from'), ME);
  assert.equal(p.text('review-contract'), CONTRACT);
  assert.equal(p.text('review-wallet'), 'Rabby Wallet');
  assert.match(html, /<dt>Network<\/dt><dd>Base \(chain 8453\)/);
  assert.equal(w.sent().length, 0, 'nothing is asked before the answer');
  p.page.answerReview(false);
  await done;
  assert.equal(w.sent().length, 0);
  assert.equal(p.message(), 'Nothing was burned.');
  assert.ok(p.shown('unwrap-form') && !p.shown('review'));
});

test('the burn goes to the wFIER contract on Base, with the amount and address that were shown', async () => {
  const w = wallet(), p = await open({ old: w });
  await p.choose();
  p.fill('1.5');
  await p.burn();
  assert.equal(w.sent().length, 1);
  const { from, to, data, chainId, value } = w.sent()[0];
  assert.deepEqual({ from, to, chainId, value }, { from: ME.toLowerCase(), to: CONTRACT, chainId: '0x2105', value: '0x0' });
  assert.equal(data.slice(0, 10), '0x24b76fd5'); // redeem(uint256,string)
  assert.equal(BigInt('0x' + data.slice(10, 74)), 150000000n);
  const length = Number('0x' + data.slice(138, 202));
  assert.equal(Buffer.from(data.slice(202), 'hex').subarray(0, length).toString(), FIRC);
  assert.match(p.message(), /^Burned 1\.5 wFIER/);
});

test('a second click while a burn is open does nothing', async () => {
  const w = wallet(), p = await open({ old: w });
  await p.choose();
  p.fill();
  const first = p.page.doBurn();
  await p.settled();
  await p.page.doBurn();
  p.page.answerReview(true);
  p.page.answerReview(true);
  await first;
  assert.equal(w.sent().length, 1);
});

test('nothing is sent when the account, the network or the wallet changed while the page was asking', async () => {
  for (const [change, says] of [
    [(p, w) => w.say('accountsChanged', [OTHER]), /Another account was chosen/],
    [(p, w) => { w.chain = '0x1'; w.say('chainChanged', '0x1'); }, /is not on Base any more/],
    [(p, w) => { w.chain = '0x1'; }, /is not on Base any more/], // also when the wallet doesn't tell
    [(p, w) => w.say('accountsChanged', []), /no longer connected/],
  ]) {
    const w = wallet(), p = await open({ old: w });
    await p.choose();
    p.fill();
    const done = p.page.doBurn();
    await p.settled();
    change(p, w);
    await p.settled();
    p.page.answerReview(true);
    await done;
    assert.equal(w.sent().length, 0);
    assert.match(p.message(), says);
  }
});

test('the page only says that nothing was burned when the person clearly said no', async () => {
  for (const e of [no(4001, 'x'), no(5000, 'x'), no(-32000, 'User rejected the request'), no(undefined, 'Transaction was rejected by user')]) {
    const p = await open({ old: wallet({ eth_sendTransaction: () => { throw e; } }) });
    await p.choose(); p.fill(); await p.burn();
    assert.match(p.message(), /You said no .* nothing was burned/, e.message);
  }
  for (const e of [no(-32603, 'timeout'), no(0, 'Request expired. Please try again.'), new Error('identity of the user is unknown')]) {
    const p = await open({ old: wallet({ eth_sendTransaction: () => { throw e; } }) });
    await p.choose(); p.fill(); await p.burn();
    assert.match(p.message(), /can't tell if the burn was sent/);
    assert.doesNotMatch(p.message(), /nothing was burned/);
  }
  const p = await open({ old: wallet({ eth_sendTransaction: null }) });
  await p.choose(); p.fill(); await p.burn();
  assert.match(p.message(), /can't tell if the burn was sent/);
});

test('more than the wallet holds, too little, and wrong addresses are stopped before the wallet is asked', async () => {
  for (const [amount, address, says] of [['6', FIRC, /holds 5 wFIER, less than 6/], ['0.05', FIRC, /0\.1 wFIER or more/],
    ['1,5', FIRC, /like 1\.5/], ['1', FIRC.slice(0, -1) + 'q', /typing mistake/], ['1', CUSTODIAN, /bridge's own address/]]) {
    const w = wallet(), p = await open({ old: w });
    await p.choose(); p.fill(amount, address); await p.burn();
    assert.equal(w.sent().length, 0);
    assert.match(p.message(), says);
  }
});

test('when the server names another contract, no way to unwrap is left open', async () => {
  const w = wallet(), p = await open({ old: w, named: '0x80dF93531922dc14e9cb1C8197c112A73D8fb0E0' });
  p.page.chooseWallet();
  assert.ok(!p.shown('wallet-panel'));
  p.fill();
  p.page.prepareByHand();
  assert.ok(!p.shown('by-hand'));
  assert.match(p.message(), /another wFIER contract/);
  assert.ok(!p.ready());
});

test('a wallet that can\'t read from Base is helped by Base\'s public servers, the second when the first is down', async () => {
  const w = wallet({ eth_call: () => { throw no(-32601, 'no'); }, eth_getTransactionReceipt: null });
  const p = await open({ old: w, base: (url, body) => {
    if (url.includes('mainnet.base.org')) throw new Error('down');
    return body.method === 'eth_call' ? word(300000000) : { status: '0x1', logs: [{ address: CONTRACT, topics: [TOPIC] }] };
  } });
  await p.choose();
  assert.match(p.message(), /holds 3 wFIER/);
  p.fill(); await p.burn();
  assert.match(p.message(), /^Burned/);
});

test('disconnecting forgets the wallet, and what it says afterwards changes nothing', async () => {
  const w = wallet(), p = await open({ old: w });
  await p.choose();
  p.page.leaveWallet();
  assert.ok(!p.ready() && p.shown('connect-line') && !p.shown('wallet-line'));
  w.say('accountsChanged', [OTHER]);
  await p.settled();
  assert.equal(p.text('wallet-addr'), '');
  await p.choose(); // and again: it is heard once, not twice
  assert.equal(w.ears.accountsChanged.length, 1);
});

test('an answer that comes after another wallet was picked is dropped', async () => {
  let late;
  const slow = wallet({ eth_requestAccounts: () => new Promise(r => { late = r; }) }), quick = wallet({}, { address: OTHER });
  const p = await open({ installed: [[slow, 'Slow'], [quick, 'Quick']] });
  await p.choose(0);
  await p.choose(1);
  late([ME]);
  await p.settled();
  assert.equal(p.text('wallet-name'), 'Quick');
  assert.match(p.text('wallet-addr'), /^0xfb69/);
});

test('for BaseScan the page gives the exact two values, and takes them away when the form changes', async () => {
  const p = await open();
  p.fill('0.12345678');
  p.page.prepareByHand();
  assert.ok(p.shown('by-hand'));
  assert.equal(p.text('hand-amount'), '12345678');
  assert.equal(p.text('hand-says'), '0.12345678');
  assert.equal(p.text('hand-addr'), FIRC);
  assert.equal(p.text('hand-contract'), CONTRACT);
  assert.equal(p.el('hand-link').href, 'https://basescan.org/address/' + CONTRACT + '#writeContract');
  await p.page.copyText('hand-amount', p.el('x'), 'hand-said', 'Amount copied.');
  assert.deepEqual(p.copied, ['12345678']);
  p.page.hideByHand();
  assert.ok(!p.shown('by-hand'));
  for (const id of ['firc-addr', 'unwrap-amount']) assert.match(html, new RegExp('id="' + id + '"[^>]*oninput="hideByHand\\(\\)"'));
  p.fill('0.01');
  p.page.prepareByHand();
  assert.ok(!p.shown('by-hand'));
});

// ── Wallet apps, with a stand-in for the WalletConnect library ──
function phoneLibrary({ accounts = ['eip155:1:' + OTHER, 'eip155:8453:' + ME], answer = async () => HASH, connect } = {}) {
  const ears = {}, ended = [], asked = [], opened = [];
  let approve, refuse;
  const session = { topic: 't1', namespaces: { eip155: { accounts } }, peer: { metadata: { name: 'CoolWallet' } } };
  const client = { on: (name, fn) => (ears[name] ||= []).push(fn), session: { getAll: () => [{ topic: 'old' }], get: () => session },
    disconnect: async ({ topic }) => { ended.push(topic); },
    request: async r => { asked.push(r); return answer(r); },
    connect: connect || (async q => { opened.push(q); return { uri: 'wc:abc@2?x=1', approval: () => new Promise((y, n) => { approve = () => y(session); refuse = n; }) }; }) };
  return { init: async options => { client.options = options; return client; }, client, ears, ended, asked, opened,
    approve: () => approve(), refuse: e => refuse(e), say: (name, e) => ears[name].forEach(fn => fn(e)) };
}

test('a wallet app connects with a code, for Base only, and burns there', async () => {
  const phone = phoneLibrary(), p = await open({ phone });
  p.page.chooseWallet();
  assert.ok(p.shown('phone-way'));
  p.page.connectPhone();
  await p.settled();
  assert.deepEqual(p.codes, ['wc:abc@2?x=1']);
  assert.equal(p.el('wc-open').href, 'wc:abc@2?x=1');
  assert.deepEqual(JSON.parse(JSON.stringify(phone.opened[0])).optionalNamespaces.eip155.chains, ['eip155:8453']);
  assert.deepEqual(JSON.parse(JSON.stringify(phone.opened[0])).optionalNamespaces.eip155.methods, ['eth_sendTransaction']);
  assert.equal(phone.client.options.telemetryEnabled, false);
  assert.deepEqual(phone.ended, ['old']);
  phone.approve();
  await p.settled();
  assert.equal(p.text('wallet-name'), 'CoolWallet');
  assert.match(p.text('wallet-addr'), /^0x5aae/);
  assert.match(p.message(), /holds 5 wFIER/);
  p.fill('2'); await p.burn();
  assert.equal(phone.asked.length, 1);
  assert.equal(phone.asked[0].chainId, 'eip155:8453');
  assert.equal(phone.asked[0].request.params[0].to, CONTRACT);
  assert.match(p.message(), /^Burned 2 wFIER/);
  p.page.leaveWallet();
  assert.deepEqual(phone.ended, ['old', 't1']);
});

test('a wallet app without an address on Base is not used', async () => {
  const phone = phoneLibrary({ accounts: ['eip155:1:' + ME] }), p = await open({ phone });
  p.page.connectPhone(); await p.settled(); phone.approve(); await p.settled();
  assert.ok(!p.ready());
  assert.match(p.message(), /didn't share an address on Base/);
  assert.ok(phone.ended.includes('t1'));
});

test('saying no, a code that ran out, and no connection each leave the other ways open', async () => {
  for (const [e, says] of [[no(5000, 'User rejected.'), /You said no/], [new Error('Proposal expired'), /code ran out/]]) {
    const phone = phoneLibrary(), p = await open({ phone });
    p.page.connectPhone(); await p.settled(); phone.refuse(e); await p.settled();
    assert.match(p.message(), says);
    assert.ok(p.shown('wallet-panel') && !p.shown('phone-panel'));
  }
  const p = await open({ phone: phoneLibrary({ connect: async () => { throw new Error('Unauthorized: invalid key'); } }) });
  p.page.connectPhone(); await p.settled();
  assert.match(p.message(), /can't be reached right now/);
  assert.ok(p.shown('wallet-panel'));
});

test('a wallet app that connects after "Go back" is disconnected again', async () => {
  const phone = phoneLibrary(), p = await open({ phone });
  p.page.connectPhone(); await p.settled();
  p.page.cancelPhone();
  phone.approve(); await p.settled();
  assert.ok(!p.ready() && phone.ended.includes('t1'));
});

test('a wallet app that disconnects, or names an address it doesn\'t share, can\'t burn', async () => {
  const phone = phoneLibrary(), p = await open({ phone });
  p.page.connectPhone(); await p.settled(); phone.approve(); await p.settled();
  phone.say('session_event', { topic: 't1', params: { chainId: 'eip155:8453', event: { name: 'accountsChanged', data: [OTHER] } } });
  await p.settled();
  assert.match(p.text('wallet-addr'), /^0x5aae/, 'it shares ' + OTHER + ' on Ethereum only');
  phone.say('session_delete', { topic: 'another' });
  assert.ok(p.ready());
  phone.say('session_delete', { topic: 't1' });
  assert.ok(!p.ready());
  assert.match(p.message(), /CoolWallet disconnected/);
});

test('the WalletConnect library is the tested copy, and nothing of it loads by itself', () => {
  const file = script.match(/const WC_FILE = "([^"]+)"/)[1], hash = script.match(/const WC_HASH = "sha384-([^"]+)"/)[1];
  assert.equal(crypto.createHash('sha384').update(fs.readFileSync(path.join(SITE, file))).digest('base64'), hash);
  assert.ok(!html.includes('<script src="vendor'));
  assert.match(script.match(/const WC_PROJECT_ID = "([^"]*)"/)[1], /^([0-9a-f]{32})?$/);
});
