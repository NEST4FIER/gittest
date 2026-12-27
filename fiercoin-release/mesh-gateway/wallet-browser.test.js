// Browser test of the web wallet with no internet: it must open from its offline copy, and
// a whole mesh payment must work through the real screens. Needs Edge, Chrome or Chromium
// (set BROWSER=/path/to/browser if it isn't found). Skips if none is installed.
// Run: node --test 'fiercoin-release/mesh-gateway/*.test.js'
const test = require('node:test');
const assert = require('node:assert/strict');
const http = require('http');
const fs = require('fs');
const os = require('os');
const path = require('path');
const { spawn } = require('child_process');
const crypto = require('crypto');
const vm = require('vm');
const V = require('./test-vectors.json');

const WEB = path.join(__dirname, '../explorer/web');
const WORDS = 'abandon abandon abandon abandon abandon abandon abandon abandon abandon abandon abandon about';
const TYPES = { '.html': 'text/html', '.js': 'text/javascript', '.json': 'application/json', '.png': 'image/png', '.svg': 'image/svg+xml', '.css': 'text/css', '.woff2': 'font/woff2' };

function findBrowser() {
  const c = [process.env.BROWSER,
    'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe', 'C:/Program Files/Microsoft/Edge/Application/msedge.exe',
    'C:/Program Files/Google/Chrome/Application/chrome.exe', '/usr/bin/google-chrome', '/usr/bin/chromium', '/usr/bin/chromium-browser'];
  return c.find((p) => p && fs.existsSync(p));
}

// The stand-in server's welcome coins (S.welcome = {bits, paid: [], available}), checked like
// the real ones (explorer/welcome.go): the work is checked here with Node's own SHA-256.
const zeroBits = (h) => { let n = 0; for (const x of h) { if (x) return n + Math.clz32(x) - 24; n += 8; } return n; };
function welcomeApi(S, req, res) {
  const W = S.welcome, send = (code, o) => { res.writeHead(code, { 'Content-Type': 'application/json', 'Access-Control-Allow-Origin': '*' }); res.end(JSON.stringify(o)); };
  if (!W) return send(200, { enabled: false });
  if (req.method === 'GET') {
    W.challenge = Math.floor(Date.now() / 1000) + '.' + crypto.randomBytes(8).toString('hex') + '.' + crypto.randomBytes(16).toString('hex');
    return send(200, { enabled: true, available: W.available !== false, amount: 25, bits: W.bits, challenge: W.challenge });
  }
  let body = '';
  req.on('data', (d) => { body += d; });
  req.on('end', () => {
    const j = JSON.parse(body);
    W.contentType = req.headers['content-type'];
    const h = crypto.createHash('sha256').update(j.challenge + '|' + j.address + '|' + j.nonce).digest();
    if (j.challenge !== W.challenge || !/^[0-9]{1,20}$/.test(j.nonce) || zeroBits(h) < W.bits) return send(400, { error: "That proof of work isn't right." });
    W.challenge = null; // works once
    if (W.paid.includes(j.address)) return send(409, { error: 'This wallet already got its welcome coins.' });
    W.paid.push(j.address);
    send(200, { txid: 'ee'.repeat(32), amount: 25 });
  });
}

// A small bech32 encoder (BIP173), separate from the wallet's, to check vault addresses.
function segwitAddress(hrp, program) {
  const CH = 'qpzry9x8gf2tvdw0s3jn54khce6mua7l', G = [0x3b6a57b2, 0x26508e6d, 0x1ea119fa, 0x3d4233dd, 0x2a1462b3];
  const poly = (v) => { let c = 1; for (const x of v) { const b = c >>> 25; c = ((c & 0x1ffffff) << 5) ^ x; for (let i = 0; i < 5; i++) if ((b >> i) & 1) c ^= G[i]; } return c >>> 0; };
  const data = [0]; let acc = 0, bits = 0;
  for (const b of program) { acc = ((acc << 8) | b) & 0xffff; bits += 8; while (bits >= 5) { bits -= 5; data.push((acc >> bits) & 31); } }
  if (bits) data.push((acc << (5 - bits)) & 31);
  const hx = [...hrp].map((c) => c.charCodeAt(0) >> 5).concat([0], [...hrp].map((c) => c.charCodeAt(0) & 31));
  const m = (poly([...hx, ...data, 0, 0, 0, 0, 0, 0]) ^ 1) >>> 0;
  return hrp + '1' + data.map((d) => CH[d]).join('') + [0, 1, 2, 3, 4, 5].map((i) => CH[(m >>> (5 * (5 - i))) & 31]).join('');
}
const vaultAddr = (scriptHex) => segwitAddress('firc', crypto.createHash('sha256').update(Buffer.from(scriptHex, 'hex')).digest());

// The stand-in server's coin vaults (S.vaults = {}), checked the way explorer/vault.go does.
function vaultApi(S, req, res) {
  const send = (code, o) => { res.writeHead(code, { 'Content-Type': 'application/json' }); res.end(JSON.stringify(o)); };
  if (req.url.startsWith('/api/vaults')) {
    const pub = new URL(req.url, 'http://x').searchParams.get('pubkey');
    const list = Object.entries(S.vaults || {}).filter(([, v]) => !pub || v.pubkey === pub).map(([address, v]) => ({ address, ...v }));
    return send(200, { mediantime: S.mediantime || 0, locked: 0, vaults: list });
  }
  let body = '';
  req.on('data', (d) => { body += d; });
  req.on('end', () => {
    const h = JSON.parse(body).script, b = Buffer.from(h, 'hex'), n = b[0];
    if (!(n === 4 && b.length === 42 && b[5] === 0xb1 && b[6] === 0x75 && b[7] === 0x21 && b[41] === 0xac)) return send(400, { error: "That isn't a coin vault script." });
    const address = vaultAddr(h);
    S.vaults = S.vaults || {};
    S.vaults[address] = { script: h, unlock: b.readUInt32LE(1), pubkey: b.subarray(8, 41).toString('hex') };
    send(200, { address, unlock: S.vaults[address].unlock, pubkey: S.vaults[address].pubkey });
  });
}

// A stand-in FierCoin server: the wallet files plus a tiny API. `S` changes how it behaves:
// S.down = 502 for every wallet file (like Caddy with the Explorer stopped), S.slowMs = answer
// wallet files late, S.apiDown = no live data (no internet), S.version = a marker put into index.html, S.utxos = the online coin list,
// S.files = {path: text} sent instead of the real files, S.lost = (file name) => true for wallet files that don't arrive.
function startServer(S = {}) {
  const calls = [];
  const srv = http.createServer((req, res) => {
    calls.push(req.url);
    if (S.apiDown && req.url.startsWith('/api/')) { res.writeHead(502); return res.end(); }
    if (req.url === '/api/welcome') return welcomeApi(S, req, res);
    if (req.url === '/api/vault' || req.url.startsWith('/api/vaults')) return vaultApi(S, req, res);
    if (req.url === '/api/status') return res.end(JSON.stringify({ blocks: 100, hashps: 1, mediantime: S.mediantime || 0 }));
    if (req.url.startsWith('/api/utxos/')) {
      // S.utxosFor: coins of other addresses (a vault, a gift). S.strict: no coins at any other address.
      const a = decodeURIComponent(req.url.slice(11).split('?')[0]);
      return res.end(JSON.stringify({ tip: 100, utxos: S.utxosFor && a in S.utxosFor ? S.utxosFor[a] : S.strict ? [] : S.utxos || [], pending: [] }));
    }
    if (req.url.startsWith('/api/address/')) { // S.addrs: what the explorer knows about an address
      const a = decodeURIComponent(req.url.slice(13).split('?')[0]);
      if (!/^firc1[02-9ac-hj-np-z]{39,59}$/.test(a)) { res.writeHead(400); return res.end(JSON.stringify({ error: 'Not a FierCoin address.' })); }
      return res.end(JSON.stringify({ address: a, balance: 0, received: 0, sent: 0, txcount: 0, txs: [], ...((S.addrs || {})[a] || {}) }));
    }
    if (req.url === '/api/stats') return res.end(JSON.stringify(S.stats || {}));
    if (req.url === '/api/network') return res.end(JSON.stringify(S.network || {}));
    if (req.url === '/api/richlist') return res.end(JSON.stringify(S.richlist || []));
    if (req.url === '/api/broadcast') {
      let body = '';
      req.on('data', (d) => { body += d; });
      return req.on('end', () => { (S.sent = S.sent || []).push(JSON.parse(body).hex); res.end(JSON.stringify({ txid: 'ff'.repeat(32) })); });
    }
    if (req.url.startsWith('/api/')) { res.writeHead(404); return res.end('{}'); }
    if (S.down || (S.lost && S.lost(path.basename(req.url.split('?')[0])))) { res.writeHead(502); return res.end('Bad Gateway'); }
    const other = S.files && S.files[req.url.split('?')[0]];
    if (other) { res.writeHead(200, { 'Content-Type': TYPES[path.extname(req.url)] || 'text/html', 'Cache-Control': 'no-store' }); return res.end(other); }
    let p = path.join(WEB, decodeURIComponent(req.url.split('?')[0]));
    if (p.endsWith(path.sep) || p.endsWith('/')) p = path.join(p, 'index.html');
    fs.readFile(p, (err, data) => {
      if (err) { res.writeHead(404); return res.end(); }
      if (S.version && p.endsWith('index.html')) data = Buffer.from(String(data).replace('<head>', `<head><meta name="x-version" content="${S.version}">`));
      setTimeout(() => {
        res.writeHead(200, { 'Content-Type': TYPES[path.extname(p)] || 'application/octet-stream', 'Cache-Control': 'no-store' });
        res.end(data);
      }, S.slowMs || 0);
    });
  });
  return new Promise((ok) => srv.listen(0, '127.0.0.1', () => ok({ srv, calls, port: srv.address().port })));
}

// Minimal Chrome DevTools Protocol client.
async function launch(exe) {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'firc-browser-'));
  const ci = process.env.CI ? ['--no-sandbox', '--disable-gpu', '--disable-dev-shm-usage'] : [];
  const proc = spawn(exe, ['--headless=new', '--remote-debugging-port=0', `--user-data-dir=${dir}`, '--no-first-run', '--no-default-browser-check', ...ci, 'about:blank'], { stdio: ['ignore', 'ignore', 'pipe'] });
  let errText = '';
  proc.stderr.on('data', (d) => { errText = (errText + d).slice(-3000); });
  let port;
  for (let i = 0; i < 300 && !port; i++) {
    try { port = fs.readFileSync(path.join(dir, 'DevToolsActivePort'), 'utf8').split('\n')[0]; } catch (e) { await new Promise((r) => setTimeout(r, 100)); }
  }
  if (!port) { proc.kill(); throw new Error('The browser did not start within 30 s. Its messages:\n' + errText); }
  const { webSocketDebuggerUrl } = await (await fetch(`http://127.0.0.1:${port}/json/version`)).json();
  const ws = new WebSocket(webSocketDebuggerUrl);
  await new Promise((ok) => ws.addEventListener('open', ok, { once: true }));
  let id = 0; const waiting = new Map();
  ws.addEventListener('message', (e) => { const m = JSON.parse(e.data); if (m.id && waiting.has(m.id)) { waiting.get(m.id)(m); waiting.delete(m.id); } });
  const send = (method, params = {}, sessionId) => new Promise((ok, bad) => {
    const n = ++id; waiting.set(n, (m) => (m.error ? bad(new Error(m.error.message)) : ok(m.result)));
    ws.send(JSON.stringify({ id: n, method, params, sessionId }));
  });
  const { targetId } = await send('Target.createTarget', { url: 'about:blank' });
  const { sessionId } = await send('Target.attachToTarget', { targetId, flatten: true });
  const page = (m, p) => send(m, p, sessionId);
  const evaluate = async (expression) => {
    const r = await page('Runtime.evaluate', { expression, awaitPromise: true, returnByValue: true });
    if (r.exceptionDetails) throw new Error(r.exceptionDetails.exception?.description || r.exceptionDetails.text);
    return r.result.value;
  };
  const close = () => { try { ws.close(); } catch (e) {} proc.kill(); };
  // SHOTS=<folder> saves phone-size screenshots, for a person to look at.
  const shot = async (name) => {
    if (!process.env.SHOTS) return;
    await page('Emulation.setDeviceMetricsOverride', { width: 390, height: 844, deviceScaleFactor: 2, mobile: true });
    const { data } = await page('Page.captureScreenshot', { format: 'png' });
    fs.writeFileSync(path.join(process.env.SHOTS, name + '.png'), Buffer.from(data, 'base64'));
  };
  return { page, evaluate, close, shot };
}

async function until(evaluate, expr, what, ms = 15000) {
  const end = Date.now() + ms;
  while (Date.now() < end) {
    try { if (await evaluate(expr)) return; } catch (e) { /* page still loading */ }
    await new Promise((r) => setTimeout(r, 200));
  }
  throw new Error('Timed out waiting for: ' + what);
}

const exe = findBrowser();
if (!exe && process.env.REQUIRE_BROWSER) throw new Error('No browser found, and REQUIRE_BROWSER is set.');
test('wallet opens with no internet, and pays over the mesh', { skip: !exe && 'no Edge/Chrome/Chromium found' }, async () => {
  const { srv, calls, port } = await startServer();
  let b;
  try {
    b = await launch(exe);
    // Online once: the wallet saves its offline copy.
    await b.page('Page.navigate', { url: `http://127.0.0.1:${port}/wallet/` });
    await until(b.evaluate, '!!(navigator.serviceWorker && navigator.serviceWorker.controller)', 'offline copy to be ready');

    // Internet gone: the server stops. The wallet must still open, with everything it needs.
    await new Promise((ok) => srv.close(ok));
    srv.closeAllConnections();
    await b.page('Page.reload', { ignoreCache: false });
    await until(b.evaluate, "document.readyState === 'complete' && typeof FIRC === 'object' && typeof FIRCMesh === 'object'", 'wallet to open offline');

    // Restore the test wallet (keys are made on the device, no server needed).
    await b.evaluate(`(async () => { show('s-restore'); $('r-words').value = '${WORDS}'; $('r-pass').value = 'secret1'; await restore(); })()`);
    assert.equal(await b.evaluate('wallet.address'), V.coins.address);

    // Step 1: ask for coins, paste the gateway's answer.
    await b.evaluate('openMesh()');
    assert.equal(await b.evaluate("$('mesh-ask').textContent"), 'FIRC U ' + V.coins.address);
    assert.equal(await b.evaluate("$('mesh-pay').disabled"), true);
    await b.evaluate(`$('mesh-in').value = ${JSON.stringify(V.coins.lines.join('\n'))}; meshReadCoins()`);
    assert.equal(await b.evaluate("$('mesh-pay').disabled"), false);
    // 6 biggest coins came over the radio (84,000,052.50112444 FIRC), and 1 more stayed behind.
    assert.match(await b.evaluate("$('mesh-coins').textContent"), /84,000,052\.50\d* FIRC/);
    assert.match(await b.evaluate("$('mesh-coins').textContent"), /1 smaller coin/);
    await b.shot('1-mesh-screen');

    // Switching to another wallet must not leave the first wallet's radio coins on screen.
    await b.evaluate(`(async () => { startAdd('s-restore'); $('r-words').value = 'zoo zoo zoo zoo zoo zoo zoo zoo zoo zoo zoo wrong'; $('r-pass').value = 'secret2'; await restore(); })()`);
    assert.notEqual(await b.evaluate('wallet.address'), V.coins.address);
    assert.equal(await b.evaluate("$('mesh-pay').disabled"), true, 'mesh screen must reset for the other wallet');
    assert.equal(await b.evaluate("$('mesh-coins').textContent"), '');
    assert.equal(await b.evaluate("$('mesh-in').value"), '');
    await b.evaluate(`switchWallet('${V.coins.address}')`);
    await b.evaluate(`openMesh(); $('mesh-in').value = ${JSON.stringify(V.coins.lines.join('\n'))}; meshReadCoins()`);
    assert.equal(await b.evaluate("$('mesh-pay').disabled"), false);

    // Step 2: pay. The wallet must show radio lines instead of using the internet.
    await b.evaluate(`(async () => { openSend(true); $('to').value = 'firc1q4rsdpgwhsqmgjjq5jzm8kcvq7ulhu4ws0k55t6'; $('amt').value = '1'; $('s-pass').value = 'secret1'; await doSend(); })()`);
    await until(b.evaluate, "$('ov-confirm').classList.contains('on')", 'confirm pop-up');
    await b.evaluate("$('cf-ok').click()");
    await until(b.evaluate, "$('ov-mesh').classList.contains('on')", 'mesh lines pop-up');
    const lines = await b.evaluate("[...document.querySelectorAll('#mesh-lines .addr')].map((e) => e.textContent)");
    assert.ok(lines.length >= 1 && lines.length <= 20, lines.length);
    for (const l of lines) { assert.match(l, /^FIRC T [0-9a-z]{4} \d+\/\d+ [A-Za-z0-9_-]+$/); assert.ok(l.length <= 200); }
    const hex = Buffer.from(lines.map((l) => l.split(' ')[4]).join(''), 'base64url').toString('hex');
    assert.match(hex, /^02000000000101/); // a signed segwit payment with 1 input (the 84M coin)

    // The gateway's answer, pasted back.
    const id = lines[0].split(' ')[2];
    await b.evaluate(`$('mesh-res').value = 'Gateway: FIRC ok ${id} ${V.payment.txid}'; meshReadResult()`);
    assert.match(await b.evaluate("$('mesh-done').textContent"), /Sent/);
    await b.shot('2-radio-messages');
    assert.equal(await b.evaluate("$('mesh-pay').disabled"), true, 'coins must be asked for again before the next payment');
    assert.equal(calls.filter((u) => u.startsWith('/api/broadcast')).length, 0);
  } finally {
    if (b) b.close();
    srv.close();
    srv.closeAllConnections();
  }
});

// Gateway-style coin line for the test wallet.
const toLine = (coins, i = 1, n = 1) => `FIRC u ${V.coins.address.slice(-6)} ${i}/${n} ` +
  coins.map((c) => `${Buffer.from(c.txid, 'hex').toString('base64url')}.${c.vout.toString(36)}.${c.value.toString(36)}`).join(' ');
const CA = { txid: '0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef', vout: 2 };
const CB = { txid: 'fedcba9876543210fedcba9876543210fedcba9876543210fedcba9876543210', vout: 0 };
const CC = { txid: '1111111111111111111111111111111111111111111111111111111111111111', vout: 1 };

async function withWallet(S, fn) {
  const { srv, port } = await startServer(S);
  let b;
  try {
    b = await launch(exe);
    await b.page('Page.navigate', { url: `http://127.0.0.1:${port}/wallet/` });
    await until(b.evaluate, '!!(navigator.serviceWorker && navigator.serviceWorker.controller)', 'offline copy to be ready');
    await fn(b);
  } finally {
    if (b) b.close();
    srv.close();
    srv.closeAllConnections();
  }
}

test('fake radio answers: changed amounts, forged "not sent", mixed answers, coins gone', { skip: !exe && 'no Edge/Chrome/Chromium found' }, async () => {
  const S = { apiDown: true }; // no internet: only the radio
  await withWallet(S, async (b) => {
    await b.evaluate(`(async () => { show('s-restore'); $('r-words').value = '${WORDS}'; $('r-pass').value = 'secret1'; await restore(); })()`);
    await b.evaluate('openMesh()');
    const read = async (text) => { await b.evaluate(`$('mesh-in').value = ${JSON.stringify(text)}; meshReadCoins()`); return b.evaluate("$('mesh-coins').textContent"); };

    // 1. A faker answers A=10, B=2, and later A=7, B=5 (the "two signatures" trick).
    await read(toLine([{ ...CA, value: 10e8 }, { ...CB, value: 2e8 }]));
    assert.equal(await b.evaluate("$('mesh-pay').disabled"), false);
    assert.match(await read(toLine([{ ...CA, value: 7e8 }, { ...CB, value: 5e8 }])), /fake/i);
    assert.equal(await b.evaluate("$('mesh-pay').disabled"), true, 'must not sign with changed amounts');
    // Still refused after a page reload (the amounts are remembered on the phone).
    await b.page('Page.reload', {});
    await until(b.evaluate, "document.readyState === 'complete' && typeof wallet === 'object' && !!wallet", 'wallet to reload');
    await b.evaluate('openMesh()');
    assert.match(await read(toLine([{ ...CA, value: 7e8 }, { ...CB, value: 5e8 }])), /fake/i);

    // 2. Online, the server's real amounts replace what the radio said.
    S.apiDown = false;
    S.utxos = [{ ...CA, value: 10e8, mature: true, height: 5 }, { ...CB, value: 5e8, mature: true, height: 5 }];
    await b.evaluate('refresh()');
    await b.evaluate('openMesh()');
    assert.doesNotMatch(await read(toLine([{ ...CA, value: 10e8 }, { ...CB, value: 5e8 }])), /fake/i);
    assert.equal(await b.evaluate("$('mesh-pay').disabled"), false);

    // 3. Lines that disagree with each other.
    assert.match(await read(toLine([{ ...CA, value: 10e8 }], 1, 1) + '\n' + toLine([{ ...CC, value: 1e8 }], 2, 1)), /don't agree/i);
    assert.equal(await b.evaluate("$('mesh-pay').disabled"), true);
    await read(toLine([{ ...CA, value: 10e8 }, { ...CB, value: 5e8 }]));

    // 4. Pay; a forged "not sent" must not make it look safe to pay again.
    await b.evaluate(`(async () => { openSend(true); $('to').value = 'firc1q4rsdpgwhsqmgjjq5jzm8kcvq7ulhu4ws0k55t6'; $('amt').value = '1'; $('s-pass').value = 'secret1'; await doSend(); })()`);
    await until(b.evaluate, "$('ov-confirm').classList.contains('on')", 'confirm pop-up');
    await b.evaluate("$('cf-ok').click()");
    await until(b.evaluate, "$('ov-mesh').classList.contains('on')", 'mesh lines pop-up');
    const id = await b.evaluate("document.querySelector('#mesh-lines .addr').textContent.split(' ')[2]");
    await b.evaluate(`$('mesh-res').value = 'FIRC err ${id} Not sent'; meshReadResult()`);
    assert.match(await b.evaluate("$('mesh-done').textContent"), /ask for your coins again/i);
    await b.evaluate(`$('mesh-res').value = ${JSON.stringify(`FIRC err ${id} Not sent\n`)} + 'FIRC ok ${id} ${V.payment.txid}'; meshReadResult()`);
    assert.match(await b.evaluate("$('mesh-done').textContent"), /both/i);

    // 5. The next coin answer no longer has the coins the payment used: it went through.
    await b.evaluate("closeOv('ov-mesh')");
    assert.match(await read(toLine([{ ...CC, value: 3e8 }])), /went through/i);
  });
});

test('the pay-me card, mesh radio and welcome coins code is the same in the web wallet and the Android app', () => {
  for (const f of ['fierpay.js', 'mesh.js', 'welcome.js']) {
    const web = fs.readFileSync(path.join(WEB, 'wallet', f));
    const app = fs.readFileSync(path.join(__dirname, '../android-app/assets', f));
    assert.ok(web.equals(app), `copy explorer/web/wallet/${f} to android-app/assets/${f}`);
  }
});

// The Android app's engine (fiercoind behind window.Fier), played by a stand-in whose wallet
// "signs" the test-vector payment. Runs inside the page, before the app's own scripts.
function androidStandIn(pay) {
  const st = { hex: pay.hex, txid: pay.txid, sent: 0, peers: 0, conf: 0 };
  const ok = (r) => JSON.stringify({ result: r, error: null });
  const rpc = (m, a) => {
    a = JSON.parse(a);
    switch (m) {
      case 'listwallets': return ok(['phone']);
      case 'getnewaddress': return ok('firc1qxy2kgdygjrsqtzq2n0yrf2493p83kkfjhx0wlh');
      case 'getaddressinfo': return ok({ ismine: true });
      case 'validateaddress': return ok({ isvalid: /^firc1/.test(a[0]) });
      case 'getblockchaininfo': return ok({ blocks: 100 });
      case 'getconnectioncount': return ok(st.peers);
      case 'getbalances': return ok({ mine: { trusted: 84000052.5, immature: 0, untrusted_pending: 0 } });
      case 'getwalletinfo': return ok({});
      case 'listtransactions': return ok([]);
      case 'walletcreatefundedpsbt': return ok({ psbt: 'cHNidP8B' });
      case 'walletprocesspsbt': return ok({ psbt: 'cHNidP8C', complete: true });
      case 'finalizepsbt': return ok({ hex: st.hex, complete: true });
      case 'sendrawtransaction': st.sent++; return ok(st.txid);
      case 'gettransaction': return ok({ confirmations: st.conf });
      default: return ok(null);
    }
  };
  window.__st = st;
  window.confirm = () => true;
  // The app asks the real FierCoin server for welcome coins: here that goes to a stand-in, or nowhere.
  const realFetch = window.fetch;
  window.fetch = (u, o) => realFetch.call(window, String(u).replace('https://68-183-155-121.sslip.io', window.__welcomeServer || 'http://127.0.0.1:9'), o);
  window.Fier = { activeWallet: () => 'phone', setActiveWallet: () => {}, rpc, walletRpc: rpc, running: () => true, turningOff: () => false, start: () => {}, stop: () => {},
    cpuCount: () => 4, lastError: () => '', nodes: () => '', addNode: () => {}, removeNode: () => {}, copy: () => {}, share: () => {}, shareText: () => {},
    openUrl: () => {}, backup: () => '', restoreWallet: () => '', walletsBack: () => '{}', walletFiles: () => '["phone"]', storageFull: () => '', batterySettings: () => {}, print: () => {}, saveImage: () => '', assetDataUrl: () => '' };
}

test("Android app: the page calls only what the app's Java code has, and the stand-in for it here has exactly the same", () => {
  const app = path.join(__dirname, '../android-app');
  const has = [...fs.readFileSync(path.join(app, 'src/org/fiercoin/wallet/Bridge.java'), 'utf8').matchAll(/@JavascriptInterface\s+public \w+ (\w+)\(/g)].map((m) => m[1]).sort();
  const calls = new Set([...fs.readFileSync(path.join(app, 'assets/index.html'), 'utf8').matchAll(/\bFier\.(\w+)/g)].map((m) => m[1]));
  assert.deepEqual([...calls].filter((f) => !has.includes(f)), []);
  const page = fs.readFileSync(path.join(app, 'assets/index.html'), 'utf8');
  assert.deepEqual([...fs.readFileSync(path.join(app, 'src/org/fiercoin/wallet/MainActivity.java'), 'utf8').matchAll(/evaluateJavascript\("(\w+)\(/g)].map((m) => page.includes(`\nfunction ${m[1]}(`) && m[1]), ['storageAnswer']);
  const window = {};
  vm.runInNewContext(`(${androidStandIn})({})`, { window });
  assert.deepEqual(Object.keys(window.Fier).sort(), has);
  // These matter only on a bad day, so a try on a phone wouldn't show that one of them is wrong.
  const java = (file) => fs.readFileSync(path.join(app, 'src/org/fiercoin/wallet', file + '.java'), 'utf8');
  for (const [file, f, does] of [
    ['Bridge', 'storageFull', 'WalletFolders.storageFull('], ['Bridge', 'walletFiles', 'WalletFolders.names('],
    ['Bridge', 'turningOff', 'NodeService.isTurningOff('], ['NodeService', 'isTurningOff', 'node.isStopping()'],
    // If the phone's storage is full, the node says so, but it leaves half a backup behind. The app must not save that one.
    ['Bridge', 'backup', 'if (error != null) throw new IOException('],
    ['Bridge', 'backup', 'getContentResolver().delete('], // on Android 10 and newer, if the storage gets full while the app copies it into Downloads
    // The page asks document.hidden whether the app is on the screen. When only the screen goes off, it has to be told.
    ['MainActivity', 'onStop', 'web.onPause();'], ['MainActivity', 'onStart', 'web.onResume();'],
    ['MainActivity', 'onDestroy', 'web.destroy();'], // or an old page would go on working next to the one of a new screen
  ]) assert.ok((java(file).split(` ${f}() {`)[1] || '').split('\n    }')[0].includes(does), f);
  assert.ok(java('Node').includes('return err("Node is not reachable (" + e.getClass().getSimpleName() + ")")'), 'the page knows by these words that a wallet has crashed the node');
});

test('Android app: pays over the mesh radio with its own wallet, with no internet', { skip: !exe && 'no Edge/Chrome/Chromium found' }, async () => {
  const b = await launch(exe);
  try {
    await b.page('Page.enable'); // needed for the stand-in to be added to the next page
    await b.page('Page.addScriptToEvaluateOnNewDocument', { source: `(${androidStandIn})(${JSON.stringify(V.payment)})` });
    await b.page('Page.navigate', { url: 'file://' + path.join(__dirname, '../android-app/assets/index.html') });
    await until(b.evaluate, "typeof meshMake === 'function' && getComputedStyle(document.getElementById('loading')).display === 'none'", 'the Android app page to start');
    await b.evaluate("openMesh(); $('meshTo').value = 'firc1q4rsdpgwhsqmgjjq5jzm8kcvq7ulhu4ws0k55t6'; $('meshAmt').value = '1'; meshMake()");
    const lines = await b.evaluate("[...document.querySelectorAll('#meshLines .mline')].map((e) => e.textContent)");
    // The same pieces the gateway is tested with (only the random payment id differs).
    const body = (l) => l.split(' ').slice(3).join(' ');
    assert.deepEqual(lines.map(body), V.payment.lines.map(body));
    for (const l of lines) assert.match(l, /^FIRC T [0-9a-z]{4} \d+\/\d+ [A-Za-z0-9_-]+$/);
    assert.equal(await b.evaluate('__st.sent'), 1, 'the phone keeps the payment (it goes out over the internet when online)');
    const id = lines[0].split(' ')[2];
    const answer = (t) => b.evaluate(`$('meshRes').value = ${JSON.stringify(t)}; meshReadResult(); $('meshDone').textContent`);
    assert.match(await answer(`FIRC ok ${id} ${'0'.repeat(64)}`), /wrong payment number/);
    assert.match(await answer(`FIRC err ${id} Not sent\nFIRC ok ${id} ${V.payment.txid}`), /faking/);
    assert.match(await answer(`Gateway: FIRC ok ${id} ${V.payment.txid}`), /Sent!/);
    // Back online, the kept payment is sent out again, and forgotten once it's in a block.
    await b.evaluate('__st.peers = 2; refresh()');
    assert.equal(await b.evaluate('__st.sent'), 2);
    await b.evaluate('__st.conf = 1; radioSentAt = 0; refresh()');
    assert.equal(await b.evaluate("localStorage.getItem('radio:phone')"), '[]');
    // Too big for the radio: nothing is sent.
    await b.evaluate("meshNew(); __st.hex = '02' + 'ab'.repeat(3000); $('meshTo').value = 'firc1q4rsdpgwhsqmgjjq5jzm8kcvq7ulhu4ws0k55t6'; $('meshAmt').value = '2'; meshMake()");
    assert.match(await b.evaluate("$('meshMsg').textContent"), /too big/);
    assert.equal(await b.evaluate('__st.sent'), 2);
  } finally {
    b.close();
  }
});

test('Android app: a QR code with a broken amount still fills in the address, and a refresh keeps the place of the keyboard', { skip: !exe && 'no Edge/Chrome/Chromium found' }, async () => {
  const b = await launch(exe);
  try {
    await b.page('Page.enable');
    await b.page('Page.addScriptToEvaluateOnNewDocument', { source: `(${androidStandIn})(${JSON.stringify(V.payment)})` });
    await b.page('Page.navigate', { url: 'file://' + path.join(__dirname, '../android-app/assets/index.html') });
    await until(b.evaluate, "typeof handleQr === 'function' && getComputedStyle(document.getElementById('loading')).display === 'none'", 'the Android app page to start');
    const to = 'firc1q4rsdpgwhsqmgjjq5jzm8kcvq7ulhu4ws0k55t6';
    const scan = (code) => b.evaluate(`(() => { $('sendTo').value = $('sendAmt').value = ''; try { handleQr(${JSON.stringify(code)}); } catch (e) {} return [$('sendTo').value, $('sendAmt').value]; })()`);
    assert.deepEqual(await scan(`fiercoin:${to}?amount=2.5`), [to, '2.5']);
    assert.deepEqual(await scan(`fiercoin:${to}?amount=%`), [to, '']);
    // The app asks for the payments every few seconds. While nothing is new, whoever is on a row (keyboard, screen reader) stays on it.
    const pays = (confirmations) => JSON.stringify([1, 2, 3].map((n) => ({ category: 'receive', amount: n, txid: 'ab'.repeat(32), vout: n, confirmations, time: 1794600000 + n })));
    assert.equal(await b.evaluate(`(() => { tab('history'); renderActivity(${pays(1)}); const row = $('activity').children[1]; row.focus(); renderActivity(${pays(1)}); return document.activeElement === row; })()`), true);
    assert.match(await b.evaluate(`renderActivity(${pays(2)}); $('activity').textContent`), /2 of 6 confirmations/);
  } finally {
    b.close();
  }
});

// On top of androidStandIn: a phone with several wallets. s = { active, wallets: { name: { addr, coins, broken } },
// backup: the wallet in the backup file, back: the wallets that WalletFolders.java put back in the list,
// refuses: how many times Android refuses to start the node, runs: false if it isn't running yet, fails: why it can't start,
// error: why it couldn't start some time ago, turningOff: true while it is still turning off,
// full: the storage is full, and what the node says about every wallet then (a key of SAYS),
// asks: Android has to ask first whether the app may save to Downloads and Pictures (only Android 8 and 9 do that) }.
// No wallet is open at the start, except those in s.opened. It tells which ones are open, and whether the node opens them by itself the next time;
// s.tried has every try. A broken wallet is one of the keys of SAYS.
function androidWallets(s) {
  Object.assign(s, { opened: s.opened || {}, tried: [], runs: s.runs !== false && !s.refuses, broke: (name) => (s.wallets[name] || {}).broken });
  const ok = (r) => JSON.stringify({ result: r, error: null }), no = (code, message) => JSON.stringify({ result: null, error: { code, message } });
  const folder = '/data/user/0/org.fiercoin.wallet/files/fiercoin/';
  // What the node of 0.21.4.4 says, word for word. "crash": it says nothing more (1 of 4,000 randomly damaged wallets did that).
  const SAYS = {
    format: (x) => no(-18, `Wallet file verification failed. Failed to load database path '${folder}${x}'. Data is not in recognized format.`),
    noFile: (x) => SAYS.format(x), // the folder is there, without a wallet.dat
    noFolder: (x) => no(-18, `Wallet file verification failed. Failed to load database path '${folder}${x}'. Path does not exist.`),
    page: (x) => no(-4, `Wallet file verification failed. "${folder}${x}/wallet.dat" corrupt. Try using the wallet tool bitcoin-wallet to salvage or restoring a backup.`),
    record: (x) => no(-4, `Wallet loading failed. Error loading ${folder}${x}/wallet.dat: Wallet corrupted`),
    seed: () => no(-4, 'DeriveNewChildKey: seed not found'),
    open: () => no(-1, "BerkeleyDatabase: Error 22, can't open database wallet.dat"),
    changes: (x) => no(-4, `Wallet file verification failed. Error initializing wallet database environment "${folder}${x}"! This error could occur if this wallet was not shutdown cleanly and was last loaded using a build with a newer version of Berkeley DB. If so, please use the software that last loaded this wallet`),
    crash: () => { s.runs = false; return no(-1, 'Node is not reachable (ConnectException)'); },
    slow: () => no(-1, 'Node is not reachable (SocketTimeoutException)'),
    newer: (x) => no(-4, `Wallet loading failed. Error loading ${folder}${x}/wallet.dat: Wallet requires newer version of FierCoin Core`),
  };
  const other = Fier.rpc, open = () => s.wallets[s.active];
  const walletRpc = (m, a) => !s.runs || s.active in s.opened ? rpc(m, a) : no(-18, 'Requested wallet does not exist or is not loaded');
  const rpc = (m, a) => {
    if (!s.runs || s.turningOff) return no(-1, 'Node is not reachable (ConnectException)');
    const [x, nextTime, to, , , , nextTimeToo] = JSON.parse(a);
    switch (m) {
      case 'setgenerate': s.minesTo = x ? to : ''; return ok(null);
      case 'getgenerate': return ok({ generating: !!s.minesTo });
      case 'listwallets': return ok(Object.keys(s.opened));
      case 'loadwallet':
        s.tried.push(x);
        if (s.full) return SAYS[s.full](x);
        if (!s.wallets[x]) return SAYS.noFolder(x);
        if (s.broke(x)) return SAYS[s.broke(x)](x);
        s.opened[x] = nextTime; return ok({ name: x });
      case 'createwallet':
        if (s.full) return SAYS[s.full](x);
        if (s.broke(x) === 'format') return SAYS.page(x);
        if (s.wallets[x] && s.broke(x) !== 'noFile') return no(-4, `Wallet file verification failed. Failed to create database path '${folder}${x}'. Database already exists.`);
        s.wallets[x] = { addr: 'firc1new' + x, coins: 0 }; s.opened[x] = nextTimeToo; return ok({ name: x });
      case 'getnewaddress': return open().addr ? ok(open().addr) : no(-4, 'Error: This wallet has no available keys');
      case 'getaddressinfo': return ok({ ismine: x === open().addr });
      case 'getbalances': return ok({ mine: { trusted: open().coins, immature: open().mined || 0, untrusted_pending: 0 } });
      default: return other(m, a);
    }
  };
  window.__s = s;
  window.alert = (text) => { s.alert = text; };
  Object.defineProperty(document, 'hidden', { configurable: true, get: () => !!s.away }); // the app is not on the screen
  Object.assign(Fier, { rpc, walletRpc, activeWallet: () => s.active, setActiveWallet: (n) => { s.active = n; },
    backup: () => { s.backups = (s.backups || 0) + 1; return s.asks ? '' : s.full ? 'Backup failed. ' + Fier.storageFull() : s.active in s.opened ? 'Saved to your Downloads folder as backup.dat.' : 'Backup failed: ' + JSON.parse(walletRpc('backupwallet', '[]')).error.message; },
    saveImage: () => { s.cards = (s.cards || 0) + 1; return s.asks ? '' : 'Saved to your photos, in the FierCoin album.'; },
    restoreWallet: () => { if (s.full) return 'ERROR: ' + Fier.storageFull(); s.wallets['restored-20261223-101500'] = s.backup; return 'restored-20261223-101500'; },
    walletsBack: () => JSON.stringify(s.back || {}),
    walletFiles: () => JSON.stringify(Object.keys(s.wallets).filter((name) => s.broke(name) !== 'noFile')),
    lastError: () => { const e = s.error || ''; s.error = ''; return e; }, // the app tells it only once
    storageFull: () => s.full ? "This phone's storage is full. Make some room, then try again." : '',
    running: () => s.runs, turningOff: () => !!s.turningOff,
    stop: () => { s.turningOff = true; }, // it needs some seconds. The test says when it is off (OFF).
    start: () => {
      if (s.refuses-- > 0) throw new Error('Java exception was raised during method invocation');
      Object.assign(s, { opened: {}, runs: !s.fails, error: s.fails || s.error });
    } });
}
// Opens the Android app's page on that phone, and waits until it has started (or until the start screen says something).
async function openAndroid(b, s, says) {
  await b.page('Page.enable');
  await b.page('Page.addScriptToEvaluateOnNewDocument', { source: `(${androidStandIn})(${JSON.stringify(V.payment)}); (${androidWallets})(${JSON.stringify(s)})` });
  await b.page('Page.navigate', { url: 'about:blank' }); // so that the wait below can't see the page from the last start
  await b.page('Page.navigate', { url: 'file://' + path.join(__dirname, '../android-app/assets/index.html') });
  await until(b.evaluate, says ? `document.getElementById('loadText').textContent.includes('${says}')`
    : "typeof restoreBackup === 'function' && ready && getComputedStyle(document.getElementById('loading')).display === 'none'", says || 'the Android app page to start');
}
// The same on a phone where nothing is noted from before.
async function openFresh(b, s, says) { await b.evaluate("location.protocol === 'file:' && localStorage.clear()"); await openAndroid(b, s, says); }
const OFF = '__s.runs = __s.turningOff = false';
// Taps "Start FierCoin", and waits until it has started.
async function startAgain(b) {
  await b.evaluate("$('loadBtn').click()");
  await until(b.evaluate, "ready && getComputedStyle($('loading')).display === 'none'", 'FierCoin to start again', 5000);
}
const balance = (b) => b.evaluate("$('bal').textContent");
// What somebody sees of the card about damaged wallets: its text ('' without a card), and its buttons.
const badCard = (b) => b.evaluate("[...document.querySelectorAll('#badCard')].filter((c) => c.offsetParent).map((c) => c.querySelector('.sub').textContent).join()");
const badButtons = (b) => b.evaluate("[...document.querySelectorAll('#badCard button')].filter((x) => x.offsetParent).map((x) => x.textContent)");
const tapBad = (b, text) => b.evaluate(`[...document.querySelectorAll('#badCard button')].find((x) => x.offsetParent && x.textContent === '${text}').click()`);
// What "You can send" and the list of payments say.
const money = (b) => b.evaluate("[$('canSend').textContent, $('activity').textContent]");
const UNKNOWN = ['…', "The app can't show the payments right now."], NOTHING_YET = 'Nothing yet. Mine some coins or ask someone to send you FIRC.';
// Why the open wallet doesn't open, under the balance.
const walletErr = (b) => b.evaluate("$('walletErr').offsetParent ? $('walletErr').textContent : ''");
// Restores s.backup, and returns what the app says.
async function restoreAndroid(b) {
  await b.evaluate("$('safeMsg').textContent = ''; restoreBackup({ files: [new File(['a wallet'], 'backup.dat')], value: '' })");
  await until(b.evaluate, "/^(Restored!|Could not|This phone's storage)/.test($('safeMsg').textContent)", 'the backup to be restored');
  return b.evaluate("$('safeMsg').textContent");
}
const walletList = (b) => b.evaluate("[...$('walletPick').options].map((o) => o.value + ': ' + o.textContent)");

test("Android app: if Android doesn't start the node (the phone was locked at that moment), the app tries again", { skip: !exe && 'no Edge/Chrome/Chromium found' }, async () => {
  const b = await launch(exe);
  try {
    await openAndroid(b, { active: 'phone', wallets: { phone: { addr: 'firc1phone', coins: 90 } }, refuses: 2 });
    assert.match(await b.evaluate("$('bal').textContent"), /^90 ?FIRC$/);
  } finally {
    b.close();
  }
});
test('Android app: after restoring a backup, the message says where the other wallets are, and calls a copy a copy', { skip: !exe && 'no Edge/Chrome/Chromium found' }, async () => {
  const b = await launch(exe);
  try {
    const s = { active: 'phone', wallets: { phone: { addr: 'firc1phone', coins: 90 }, Savings: { addr: 'firc1savings', coins: 7 } }, backup: { addr: 'firc1other', coins: 3 } };
    await openAndroid(b, s);
    await b.evaluate("call('setgenerate', [true, 1, 'firc1phone']); refresh()");
    assert.match(await restoreAndroid(b), /now shows your backup wallet.*Your other wallets are still here.*under Wallets.*backup of one of them, both show the same coins, not extra/);
    assert.deepEqual(await walletList(b), ['phone: This phone (original)', 'Savings: Savings', 'restored-20261223-101500: Restored backup 20261223-101500']);
    assert.match(await balance(b), /^3 ?FIRC$/);
    assert.equal(await b.evaluate('__s.minesTo'), 'firc1other', 'it mines into the wallet on the screen');
    await b.evaluate("switchWallet('phone')");
    assert.match(await balance(b), /^90 ?FIRC$/);
    // A backup of this phone's own wallet: the same coins are in the list twice now.
    await openAndroid(b, { ...s, backup: s.wallets.phone });
    assert.match(await restoreAndroid(b), /copy of a wallet that is already on this phone.*This phone \(original\).*same coins, not extra/);
    assert.match(await balance(b), /^90 ?FIRC$/);
    // A wallet that opens but has no keys: the app stays with the one from before (it couldn't start with this one).
    await openAndroid(b, { ...s, backup: { addr: '', coins: 0 } });
    assert.match(await restoreAndroid(b), /^Could not/);
    assert.match(await b.evaluate('__s.alert'), /no available keys/);
    assert.equal(await b.evaluate('W()'), 'phone');
    assert.match(await balance(b), /^90 ?FIRC$/);
  } finally {
    b.close();
  }
});

test('Android app: wallets that an older version had hidden are back, and a card says so until it is read', { skip: !exe && 'no Edge/Chrome/Chromium found' }, async () => {
  const b = await launch(exe);
  try {
    const card = () => b.evaluate("$('backCard').classList.contains('hidden') ? '' : $('backText').textContent");
    const mark = (k) => b.evaluate(`localStorage.getItem('${k}')`);
    // The older version hid the first wallet and Savings, and made a new "phone". It noted a backup, the gift and a radio payment.
    await openAndroid(b, { active: 'phone', wallets: { phone: { addr: 'firc1new', coins: 0 } } });
    assert.equal(await card(), '');
    await b.evaluate("for (const k of ['backedUp:phone', 'backedUp:Savings', 'welcome:phone', 'radio:phone']) localStorage.setItem(k, '1')");
    // This version: the first wallet is "phone-original" now, and the app opens that one.
    const s = { active: 'phone', wallets: { phone: { addr: 'firc1new', coins: 0 }, 'phone-original': { addr: 'firc1phone', coins: 90 }, Savings: { addr: 'firc1savings', coins: 7 } } };
    await openAndroid(b, { ...s, back: { phone: 'phone-original', Savings: 'Savings' } });
    assert.match(await card(), /No wallet was deleted.*This phone \(original\), Savings\. .*made in the meantime.*its own coins: This phone \(newer\)\. The app has opened This phone \(original\)\. To open another.*More.*Wallets\. If you restored a backup of one.*same coins, not extra ones\.$/);
    await b.shot('6-wallets-back');
    assert.match(await balance(b), /^90 ?FIRC$/);
    assert.deepEqual(await b.evaluate('__s.opened'), { phone: true, 'phone-original': true, Savings: true }, 'the node opens them all by itself the next time');
    assert.equal(await b.evaluate("$('fcName').textContent"), 'My wallet');
    assert.deepEqual(await walletList(b), ['phone: This phone (newer)', 'phone-original: This phone (original)', 'Savings: Savings']);
    // Nobody knows which of the two "phone" wallets has the backup, so the app asks for both. The gift stays one per wallet.
    assert.equal(await mark('backedUp:phone'), null);
    assert.equal(await mark('backedUp:Savings'), '1');
    assert.equal(await mark('welcome:phone-original'), '1');
    assert.equal(await mark('radio:phone-original'), '1');
    // Not read yet: the card is still there the next time. The wallet picked since then stays open, and a backup made since then counts.
    await b.evaluate("localStorage.setItem('backedUp:phone', '1')");
    await openAndroid(b, { ...s, back: { phone: 'phone-original', Savings: 'Savings' } });
    assert.match(await card(), /The app has opened This phone \(newer\)\./);
    assert.equal(await mark('backedUp:phone'), '1');
    await b.evaluate("$('backCard').querySelector('button').click()");
    assert.equal(await card(), '');
    // Read: the card stays away. The names stay right.
    await openAndroid(b, { ...s, back: { phone: 'phone-original', Savings: 'Savings' } });
    assert.equal(await card(), '');
    assert.deepEqual(await walletList(b), ['phone: This phone (newer)', 'phone-original: This phone (original)', 'Savings: Savings']);
    // Later the first wallet loses its file, so the app's Java code doesn't know any more that it had come back. The page does: the names stay right.
    await openAndroid(b, { active: 'phone', wallets: { phone: s.wallets.phone, Savings: s.wallets.Savings }, back: { Savings: 'Savings' } });
    assert.match(await badCard(b), /“My wallet” \(in the list: “This phone \(original\)”\), because its file on this phone is damaged/);
    assert.deepEqual(await walletList(b), ['phone: This phone (newer)', 'Savings: Savings', 'phone-original: This phone (original) (damaged)']);
    assert.equal(await card(), '');
    // Damaged files can't lock the app. The first wallet's: the app says so, and works with the newer one.
    await openFresh(b, { ...s, wallets: { ...s.wallets, 'phone-original': { broken: 'page' } }, back: { phone: 'phone-original' } });
    assert.match(await badCard(b), /“My wallet” \(in the list: “This phone \(original\)”\), because its file on this phone is damaged/);
    assert.equal(await b.evaluate('__s.alert'), undefined, 'the card is enough');
    assert.match(await card(), /The app has opened This phone \(newer\)\./);
    assert.match(await balance(b), /^0 ?FIRC$/);
    // The newer one's: the first wallet opens.
    await openFresh(b, { ...s, wallets: { ...s.wallets, phone: { broken: 'page' } }, back: { phone: 'phone-original' } });
    assert.match(await card(), /The app has opened This phone \(original\)\./);
    assert.match(await balance(b), /^90 ?FIRC$/);
    // The beginning of two files is damaged, so the node doesn't even find these wallets. The app does.
    await openFresh(b, { ...s, wallets: { ...s.wallets, 'phone-original': { broken: 'format' }, Savings: { broken: 'format' } }, back: { phone: 'phone-original', Savings: 'Savings' } });
    assert.match(await badCard(b), /“My wallet” \(in the list: “This phone \(original\)”\), “Savings”, because their files on this phone are damaged/);
    assert.deepEqual(await walletList(b), ['phone: This phone (newer)', 'phone-original: This phone (original) (damaged)', 'Savings: Savings (damaged)']);
    // The restored wallet's, which was open: the app says why it doesn't open, and the others can be picked.
    const restored = 'restored-20261223-101500';
    await openFresh(b, { active: restored, wallets: { phone: s.wallets['phone-original'], [restored]: { broken: 'page' } }, back: { phone: 'phone' } });
    assert.match(await badCard(b), /“Restored backup 20261223-101500”, because its file on this phone is damaged/);
    assert.match(await card(), /again: This phone \(original\)\./);
    assert.doesNotMatch(await card(), /has opened/, 'it did not open');
    assert.deepEqual(await walletList(b), ['phone: This phone (original)', restored + ': Restored backup 20261223-101500 (damaged)']);
    await b.evaluate("switchWallet('phone')");
    assert.match(await balance(b), /^90 ?FIRC$/);
    // The same with a hidden wallet that was open before: no alert at every start, only the reason.
    await openFresh(b, { active: 'Savings', wallets: { ...s.wallets, Savings: { broken: 'page' } }, back: { Savings: 'Savings' } });
    assert.equal(await b.evaluate('__s.alert'), undefined);
    assert.match(await badCard(b), /“Savings”, because its file on this phone is damaged/);
    assert.doesNotMatch(await card(), /has opened/);
    // It is open, and it is a copy of the first wallet: the app stays with it, and says that the coins aren't there twice.
    await openFresh(b, { active: 'phone', wallets: { phone: s.wallets['phone-original'] } });   // what the older version noted before the restore
    await openAndroid(b, { active: restored, wallets: { phone: s.wallets['phone-original'], [restored]: s.wallets['phone-original'] }, back: { phone: 'phone' } });
    assert.match(await card(), /again: This phone \(original\)\. The app has opened Restored backup 20261223-101500\. It is a copy of This phone \(original\): both show the same coins, not extra ones\. To open another one, tap More, then Wallets\.$/);
    // Nothing was ever hidden, but somebody called a wallet "phone original": the first one keeps its name.
    await openFresh(b, { active: 'phone', wallets: { phone: { addr: 'firc1phone', coins: 90 }, 'phone-original': { addr: 'firc1mine', coins: 1 } } });
    assert.equal(await card(), '');
    assert.deepEqual(await walletList(b), ['phone: This phone (original)', 'phone-original: phone original']);
  } finally {
    b.close();
  }
});

test("Android app: one damaged wallet doesn't lock the others, and a card says which one it is", { skip: !exe && 'no Edge/Chrome/Chromium found' }, async () => {
  const b = await launch(exe);
  try {
    // The node couldn't start with its list of wallets to open, so the app put that aside, and no wallet is open yet.
    const s = { active: 'phone', wallets: { phone: { addr: 'firc1phone', coins: 90 }, Savings: { broken: 'format' }, Shop: { addr: 'firc1shop', coins: 1 } } };
    await openAndroid(b, s);
    assert.match(await balance(b), /^90 ?FIRC$/);
    assert.deepEqual(await b.evaluate('__s.opened'), { phone: true, Shop: true }, 'the node opens the healthy ones by itself again the next time');
    assert.match(await badCard(b), /^The app can't open “Savings”, because its file on this phone is damaged\. Nothing was deleted, and your other wallets work\. If you have a backup of it, you can restore it\. .*don't uninstall/);
    assert.deepEqual(await badButtons(b), ['Restore a backup', 'OK']);
    await b.shot('7-damaged-wallet');
    assert.deepEqual(await walletList(b), ['phone: This phone (original)', 'Savings: Savings (damaged)', 'Shop: Shop']);
    // The app asks for the backup file at once: Android opens its file picker only for a moment after the tap, and the node's answers can take longer.
    await b.evaluate("{ const rpc = Fier.rpc; let asked = 0; Fier.rpc = (...a) => { asked++; return rpc.apply(Fier, a); }; $('restoreFile').onclick = () => { __s.asked = asked; }; }");
    await tapBad(b, 'Restore a backup');
    assert.equal(await b.evaluate('__s.asked'), 0);
    assert.equal(await b.evaluate("$('scr-more').classList.contains('on') && $('dSafe').open"), true);
    // Not read yet: the card is still there at the next start. The app doesn't try the damaged wallet again by itself.
    await openAndroid(b, { ...s, opened: { phone: true, Shop: true } });
    assert.match(await badCard(b), /“Savings”/);
    assert.deepEqual(await b.evaluate('__s.tried'), []);
    await tapBad(b, 'OK');
    assert.equal(await badCard(b), '');
    // Read: the card stays away. The list still says it.
    await openAndroid(b, s);
    assert.equal(await badCard(b), '');
    assert.ok((await walletList(b)).includes('Savings: Savings (damaged)'));
    // Somebody picks it: the app says why it doesn't open, and stays with the wallet from before.
    await b.evaluate("switchWallet('Savings')");
    assert.match(await b.evaluate('__s.alert'), /^Could not open that wallet\. The file of “Savings” on this phone is damaged\. If you have a backup of it, you can restore it/);
    assert.equal(await b.evaluate('W()'), 'phone');
    assert.match(await balance(b), /^90 ?FIRC$/);
    // It opens after all: it isn't called damaged any more.
    await b.evaluate("__s.wallets.Savings = { addr: 'firc1savings', coins: 7 }; switchWallet('Savings')");
    assert.match(await balance(b), /^7 ?FIRC$/);
    assert.equal(await badCard(b), '');
    assert.deepEqual(await walletList(b), ['phone: This phone (original)', 'Savings: Savings', 'Shop: Shop']);
    // Savings has been read, and then Shop gets damaged too: the card is about Shop, and doesn't say that all others work.
    await openFresh(b, s);
    await tapBad(b, 'OK');
    await openAndroid(b, { ...s, wallets: { ...s.wallets, Shop: { broken: 'format' } } });
    assert.match(await badCard(b), /^The app can't open “Shop”, because its file on this phone is damaged\. Nothing was deleted\. If you have a backup/);
    // The app was closed just after it had opened the first one: the others come now.
    await openFresh(b, { ...s, opened: { phone: true } });
    assert.deepEqual(await b.evaluate('__s.tried'), ['Savings', 'Shop']);
    assert.match(await badCard(b), /“Savings”/);
    // Two of them.
    await openFresh(b, { ...s, wallets: { ...s.wallets, Shop: { broken: 'record' } } });
    assert.match(await badCard(b), /^The app can't open “Savings”, “Shop”, because their files on this phone are damaged\. .*a backup of one of them, you can restore it/);
    // Its file is gone, or even its folder. The app has a note of every wallet that was ever open, so it doesn't vanish without a word.
    const { Savings, ...others } = s.wallets;
    for (const broken of ['noFile', 'noFolder']) {
      await openFresh(b, { ...s, wallets: { ...others, Savings: { addr: 'firc1savings', coins: 7 } } });
      await b.evaluate("switchWallet('Savings'); switchWallet('phone')");
      await openAndroid(b, { ...s, wallets: broken === 'noFolder' ? others : { ...others, Savings: { broken } } });
      assert.match(await badCard(b), /^The app can't open “Savings”, because its file on this phone is damaged\. Nothing was deleted, and your other wallets work\./, broken);
      assert.deepEqual(await walletList(b), ['phone: This phone (original)', 'Shop: Shop', 'Savings: Savings (damaged)'], broken);
      await b.evaluate("$('newWalletName').value = 'Savings'; createNewWallet()");
      assert.match(await b.evaluate("$('walletMsg').textContent"), /already have a wallet called Savings/, 'no new, empty one in its place');
    }
  } finally {
    b.close();
  }
});

test('Android app: if the open wallet is damaged, the app says so in plain words, and another one can be opened', { skip: !exe && 'no Edge/Chrome/Chromium found' }, async () => {
  const b = await launch(exe);
  try {
    const phone = { addr: 'firc1phone', coins: 90 }, tried = () => b.evaluate('__s.tried');
    for (const broken of ['format', 'noFile', 'noFolder', 'page', 'record', 'seed', 'open', 'changes']) {
      await openFresh(b, { active: 'Savings', wallets: broken === 'noFolder' ? { phone } : { phone, Savings: { broken } } });
      assert.match(await badCard(b), /^The app can't open “Savings”, because its file on this phone is damaged\. Nothing was deleted\. You can open another wallet, or make a new one\. If you have a backup of it, you can restore it\. .*don't uninstall/, broken);
      assert.deepEqual(await badButtons(b), ['Open another wallet', 'Restore a backup', 'Try again'], broken);
      assert.equal(await walletErr(b), '', "the node's own words are for experts");
      await b.evaluate('refresh(); refresh()');
      assert.deepEqual((await tried()).sort(), ['Savings', 'phone'], 'the app tries it once, not every few seconds');
    }
    await b.shot('8-open-wallet-damaged');
    // Nothing on the screen is about a wallet that isn't open.
    assert.deepEqual(await b.evaluate("['fcard', 'setupCard', 'recent', 'actionBar'].filter((id) => $(id).getClientRects().length)"), []);
    assert.equal(await b.evaluate("document.querySelectorAll('[title=\"Scan a QR code to pay\"]')[0].getClientRects().length"), 0, 'nobody can pay with it');
    assert.deepEqual(await money(b), UNKNOWN);
    // Nobody can mine into it.
    await b.evaluate("localStorage.setItem('addr:Savings', 'firc1savings'); tab('mine'); $('mineBtn').click()");
    assert.match(await b.evaluate('__s.alert'), /^The file of “Savings” on this phone is damaged/);
    assert.equal(await b.evaluate('__s.minesTo'), undefined);
    // Its other buttons say why too, and not in the node's own words.
    await b.evaluate("$('meshTo').value = 'firc1q4rsdpgwhsqmgjjq5jzm8kcvq7ulhu4ws0k55t6'; $('meshAmt').value = '1'");
    for (const [button, msg] of [['Set a wallet password', 'safeMsg'], ['Back up wallet (saves to Downloads)', 'safeMsg'], ['Make the radio messages', 'meshMsg']]) {
      await b.evaluate(`$('${msg}').textContent = ''; [...document.querySelectorAll('button')].find((x) => x.textContent === '${button}').click()`);
      assert.match(await b.evaluate(`$('${msg}').textContent`), /^The file of “Savings” on this phone is damaged\. If you have a backup/, button);
    }
    await b.evaluate("tab('home')");
    await tapBad(b, 'Open another wallet');
    assert.equal(await b.evaluate("$('scr-more').classList.contains('on') && $('dWallets').open"), true);
    await b.evaluate("switchWallet('phone'); tab('home')");
    assert.match(await balance(b), /^90 ?FIRC$/);
    assert.match(await badCard(b), /“Savings”.*your other wallets work/);
    assert.deepEqual(await money(b), ['90', NOTHING_YET]);
    // The wallet is open, but the node doesn't answer just now. "Nothing yet" would look as if the payments were gone.
    await b.evaluate("window.__rpc = Fier.walletRpc; Fier.walletRpc = (m, a) => m === 'listtransactions' ? JSON.stringify({ error: { message: 'Node is not reachable (SocketTimeoutException)' } }) : __rpc(m, a); refresh()");
    assert.deepEqual(await money(b), UNKNOWN);
    await b.evaluate('Fier.walletRpc = __rpc; refresh()');
    assert.deepEqual(await money(b), ['90', NOTHING_YET]);
    assert.deepEqual(await b.evaluate("['fcard', 'setupCard', 'recent', 'actionBar'].filter((id) => $(id).getClientRects().length)"), ['fcard', 'setupCard', 'recent', 'actionBar']);
    // The next start with the damaged one: the app doesn't try it by itself. The button does.
    await b.evaluate("__s.active = 'Savings'");
    await openAndroid(b, { active: 'Savings', wallets: { phone, Savings: { broken: 'page' } } });
    assert.deepEqual(await tried(), ['phone']);
    await tapBad(b, 'Try again');
    assert.match(await b.evaluate('__s.alert'), /^Could not open that wallet\. The file of “Savings” on this phone is damaged/);
    assert.match(await badCard(b), /“Savings”/);
    await b.evaluate("__s.wallets.Savings = { addr: 'firc1savings', coins: 7 }");
    await tapBad(b, 'Try again');
    assert.match(await balance(b), /^7 ?FIRC$/);
    assert.equal(await badCard(b), '');
    // Other reasons are no damage: the app says what the node says, and goes on trying.
    for (const [broken, says] of [['slow', /^Opening your wallet… .*Timeout/], ['newer', /^Opening your wallet… .*requires newer version/]]) {
      await openFresh(b, { active: 'Savings', wallets: { phone, Savings: { broken } } });
      assert.equal(await badCard(b), '');
      assert.match(await walletErr(b), says);
      const before = (await tried()).length;
      await b.evaluate('refresh()');
      assert.ok((await tried()).length > before);
    }
  } finally {
    b.close();
  }
});

test('Android app: Android 8 and 9 ask once whether the app may save to Downloads, and only a saved backup is ticked', { skip: !exe && 'no Edge/Chrome/Chromium found' }, async () => {
  const b = await launch(exe);
  try {
    const ticked = () => b.evaluate("refresh(); $('stepBackup').classList.contains('done')"), phone = { addr: 'firc1phone', coins: 90 };
    const old = 'Mozilla/5.0 (Linux; Android 9; A Phone Build/PQ1A; wv) AppleWebKit/537.36 (KHTML, like Gecko) Version/4.0 Chrome/69.0.3497.100 Mobile Safari/537.36';
    for (const [button, msg] of [["$('stepBackup')", 'setupMsg'], ["[...document.querySelectorAll('button')].find((x) => x.textContent === 'Back up wallet (saves to Downloads)')", 'safeMsg']]) {
      const tap = () => b.evaluate(button + '.click()'), says = () => b.evaluate(`$('${msg}').textContent`), red = () => b.evaluate(`$('${msg}').classList.contains('bad')`);
      await openFresh(b, { active: 'phone', wallets: { phone }, asks: true });
      await tap();
      assert.match(await says(), /Tap “Allow”/, 'why Android asks');
      assert.equal(await red(), false);
      assert.equal(await ticked(), false);
      await b.evaluate('storageAnswer(false)');
      assert.match(await says(), /^Not saved.*tap “Allow”.*Settings > Apps > FierCoin > Permissions/);
      assert.equal(await red(), true);
      assert.equal(await ticked(), false);
      await tap(); // it asks again
      await b.evaluate("__s.asks = false; __s.full = 'page'; storageAnswer(true)");
      assert.equal(await says(), "Backup failed. This phone's storage is full. Make some room, then try again.");
      assert.equal(await red(), true);
      assert.equal(await ticked(), false);
      await b.evaluate('__s.full = false; storageAnswer(true)');
      assert.equal(await says(), 'Saved to your Downloads folder as backup.dat.');
      assert.equal(await ticked(), true);
    }
    // The tick stays after a restart. But one from a version before 0.21.4.4-3 doesn't count there: that backup is in a folder that Android
    // deletes together with the app. On newer phones it was in Downloads already.
    for (const [userAgent, mark, counts] of [[old, null, true], [old.replace('Android 9', 'Android 10'), '1', true], [old.replace('Android 9', 'Android 8.1.0'), '1', false], [old, '1', false]]) {
      if (mark) await b.evaluate(`localStorage.setItem('backedUp:phone', '${mark}')`);
      await b.page('Emulation.setUserAgentOverride', { userAgent });
      await openAndroid(b, { active: 'phone', wallets: { phone } });
      assert.equal(await ticked(), counts, userAgent + ' ' + mark);
      assert.match(await b.evaluate("$('stepBackup').textContent"), counts ? /Back up your wallet$/ : /Back up your wallet once more: .* deletes the last backup/);
    }
    await b.evaluate('backup(true)');
    assert.match(await b.evaluate("$('stepBackup').textContent"), /Back up your wallet$/);
    // There, every wallet from before needs a new backup, but the first screen shows only the open one.
    const wallets = { phone, Holiday: { addr: 'firc1holiday', coins: 1, broken: 'page' }, Savings: { addr: 'firc1savings', coins: 7 } };
    for (const userAgent of [old, old.replace('Android 9', 'Android 10')]) {
      await b.evaluate("localStorage.clear(); for (const w of ['phone', 'Holiday', 'Savings']) localStorage.setItem('backedUp:' + w, '1')");
      await b.page('Emulation.setUserAgentOverride', { userAgent });
      await openAndroid(b, { active: 'phone', wallets });
      const says = async (open) => { await b.evaluate(`${open}; storageAnswer(true)`); return b.evaluate("$('safeMsg').textContent"); };
      await b.evaluate('__s.asks = true; backup(); __s.asks = false');
      assert.match(await b.evaluate("$('safeMsg').textContent"), /Downloads folder\.$/, 'nothing is saved yet');
      assert.equal(await says(''), 'Saved to your Downloads folder as backup.dat.' + (userAgent === old ? ' Your wallet “Savings” needs a new backup too: open it under More > Wallets.' : ''));
      assert.equal(await says("switchWallet('Savings')"), 'Saved to your Downloads folder as backup.dat.');
    }
  } finally {
    b.close();
  }
});

test('Android app: Android 8 and 9 ask once whether the app may save the pay-me card, and the answer belongs to the card or to the backup', { skip: !exe && 'no Edge/Chrome/Chromium found' }, async () => {
  const b = await launch(exe);
  try {
    const save = "[...document.querySelectorAll('#paycard button')].find((x) => x.textContent === 'Save as a picture').click()";
    const says = (id) => b.evaluate(`$('${id}').textContent`), red = () => b.evaluate("$('pcMsg').classList.contains('bad')");
    const count = () => b.evaluate('[__s.cards || 0, __s.backups || 0]');
    await openFresh(b, { active: 'phone', wallets: { phone: { addr: 'firc1phone', coins: 90 } }, asks: true });
    await b.evaluate(`openPayCard(); ${save}; ${save}`);
    assert.deepEqual(await count(), [1, 0], 'the second half of a double tap does nothing while Android asks');
    assert.match(await says('pcMsg'), /^Tap “Allow”.*photos/, 'why Android asks');
    assert.equal(await red(), false);
    await b.evaluate('storageAnswer(false)');
    assert.match(await says('pcMsg'), /^Not saved.*tap “Allow”.*Settings > Apps > FierCoin > Permissions/);
    assert.equal(await red(), true);
    assert.deepEqual(await count(), [1, 0]);
    await b.evaluate(save); // it asks again
    await b.evaluate('__s.asks = false; storageAnswer(true)');
    assert.equal(await says('pcMsg'), 'Saved to your photos, in the FierCoin album.');
    assert.equal(await red(), false);
    assert.deepEqual(await count(), [3, 0], 'a yes for the card makes no backup');
    // The other way round: after a card, a yes for a backup saves the backup.
    await b.evaluate("$('paycard').style.display = 'none'; openMore('dSafe'); __s.asks = true; backup(); __s.asks = false; storageAnswer(true)");
    assert.deepEqual(await count(), [3, 2], 'a yes for the backup saves no card');
    assert.equal(await says('safeMsg'), 'Saved to your Downloads folder as backup.dat.');
    // Allowed already, or Android 10 and newer: saved at the first tap.
    await b.evaluate(`openPayCard(); ${save}`);
    assert.deepEqual(await count(), [4, 2]);
    assert.equal(await says('pcMsg'), 'Saved to your photos, in the FierCoin album.');
  } finally {
    b.close();
  }
});

test('Android app: the answer to "Back up your wallet" is on the screen until it is read, and only where it belongs', { skip: !exe && 'no Edge/Chrome/Chromium found' }, async () => {
  const b = await launch(exe);
  try {
    // A small phone: 360 x 640, of which Android needs some for itself.
    await b.page('Emulation.setDeviceMetricsOverride', { width: 360, height: 568, deviceScaleFactor: 1, mobile: true });
    // Its WebView is old (before version 69, like on an Android 9 phone without updates): it doesn't know scroll-padding.
    const open = async (state) => { await openFresh(b, state); await b.evaluate("document.documentElement.style.scrollPadding = '0px'"); };
    const phone = { addr: 'firc1phone', coins: 90 }, onScreen = (id) => b.evaluate(`$('${id}').getClientRects().length > 0`);
    // The message can be seen from its first to its last line: nothing lies on top of it, like the bar with Send and Receive.
    const readable = (id) => b.evaluate(`(() => { const e = $('${id}'), r = e.getBoundingClientRect(); return [r.top + 4, r.bottom - 4].every((y) => document.elementFromPoint(r.left + 9, y) === e) })()`);
    await open({ active: 'phone', wallets: { phone, Savings: { addr: 'firc1savings', coins: 7 } }, backup: { addr: 'firc1other', coins: 3 }, asks: true });
    // A double tap makes one backup, also on a slow phone: there, the page gets the second tap only after it has shown the answer to the first.
    await b.evaluate("(() => { const fast = refresh; refresh = () => { fast(); const t = performance.now(); while (performance.now() - t < 1100); }; $('stepBackup').click(); refresh = fast; $('stepBackup').click(); })()");
    assert.equal(await b.evaluate('__s.backups'), 1, 'the second half of a double tap does nothing');
    assert.equal(await readable('setupMsg'), true, 'why Android asks');
    await b.evaluate('storageAnswer(false)');
    assert.equal(await readable('setupMsg'), true, 'not saved');
    // Saved from the More tab: the Balance tab doesn't go on saying "Not saved".
    await b.evaluate("__s.asks = false; openMore('dSafe'); backup()");
    assert.equal(await readable('safeMsg'), true, 'saved');
    await b.evaluate("tab('home')");
    assert.equal(await onScreen('setupCard'), true, 'there is no password yet');
    assert.equal(await onScreen('setupMsg'), false);
    // Another wallet needs its own backup, so it doesn't say "Saved" about the first one.
    await b.evaluate("switchWallet('Savings')");
    assert.equal(await onScreen('setupCard'), true);
    await b.evaluate("openMore('dSafe')");
    assert.equal(await onScreen('safeMsg'), false);
    // With the last step done, the card stays until the person has read where the backup is, and leaves this screen.
    await b.evaluate("(() => { const rpc = Fier.walletRpc; Fier.walletRpc = (m, a) => m === 'getwalletinfo' ? JSON.stringify({ result: { unlocked_until: 0 }, error: null }) : rpc(m, a); })(); tab('home')"); // it has a password
    await until(b.evaluate, "($('stepBackup').click(), $('setupMsg').getClientRects().length > 0)", 'the backup');
    await b.evaluate('refresh()');
    assert.equal(await b.evaluate("$('setupMsg').textContent"), 'Saved to your Downloads folder as backup.dat.');
    assert.equal(await readable('setupMsg'), true, 'saved, on the Balance tab');
    await b.evaluate("tab('history'); tab('home')");
    assert.equal(await onScreen('setupCard'), false);
    // The answer to "Restore from a backup file" too, even if that button was at the very bottom of the screen.
    for (const [full, words] of [[true, /^This phone's storage is full/], [false, /^Restored! /]]) {
      await b.evaluate(`__s.full = ${full}; tab('more'); $('dSafe').open = true; scrollTo(0, scrollY + $('restoreFile').previousElementSibling.getBoundingClientRect().bottom - innerHeight + 4)`);
      assert.match(await restoreAndroid(b), words);
      assert.equal(await readable('safeMsg'), true, String(words));
    }
    // The other way round, the password is the last step.
    for (const [mark, next] of [[false, ' Next: back up your wallet.'], [true, '']]) {
      await open({ active: 'phone', wallets: { phone } });
      await b.evaluate("(() => { let n = 0; window.prompt = () => 'password ' + n++; })(); $('stepPass').click()");
      assert.equal(await b.evaluate("$('setupMsg').textContent"), 'The passwords did not match. Nothing changed.');
      assert.equal(await readable('setupMsg'), true, 'the passwords did not match');
      await b.evaluate('scrollTo(0, 0)');
      if (mark) await b.evaluate('backup(true)');
      await b.evaluate(`(() => { let has = false; const rpc = Fier.walletRpc; window.prompt = () => 'a password';
        Fier.walletRpc = (m, a) => m === 'encryptwallet' ? (has = true, JSON.stringify({ result: 'encrypted', error: null })) : m === 'getwalletinfo' && has ? JSON.stringify({ result: { unlocked_until: 0 }, error: null }) : rpc(m, a); })(); $('stepPass').click()`);
      assert.equal(await b.evaluate("$('setupMsg').textContent"), 'Password set. You will need it to send coins.' + next);
      assert.equal(await readable('setupMsg'), true, 'password set');
    }
  } finally {
    b.close();
  }
});

test('Android app: nobody is asked to pay into a wallet that turns out to be damaged', { skip: !exe && 'no Edge/Chrome/Chromium found' }, async () => {
  const b = await launch(exe);
  try {
    // A shop waits for 2.5 FIRC, or shows its pay-me card. The node stops, and at its next start the wallet's file is damaged.
    for (const shows of ["$('rcInput').value = '2.5'; chargeInput()", 'openPayCard()']) {
      await openFresh(b, { active: 'Savings', wallets: { phone: { addr: 'firc1phone', coins: 90 }, Savings: { addr: 'firc1savings', coins: 7, mined: 150 } } });
      const sees = (id) => b.evaluate(`$('${id}').getClientRects().length > 0`);
      assert.equal(await sees('balSub'), true);
      await b.evaluate(`openReceive(); ${shows}`);
      assert.equal(await sees(shows === 'openPayCard()' ? 'paycard' : 'scr-receive'), true);
      await b.evaluate(`__s.runs = false; __s.wallets.Savings = { broken: 'page' }; refresh()`);
      await startAgain(b);
      assert.match(await badCard(b), /“Savings”/, 'the first thing somebody sees now');
      for (const id of ['paycard', 'scr-receive', 'fcard', 'balSub']) assert.equal(await sees(id), false, id);
      assert.doesNotMatch(await b.evaluate('document.body.innerText'), /firc1|Waiting for|from mining/);
    }
  } finally {
    b.close();
  }
});

test("Android app: a new phone gets its first wallet, but never a new, empty one in the place of a damaged one", { skip: !exe && 'no Edge/Chrome/Chromium found' }, async () => {
  const b = await launch(exe);
  try {
    const wallets = () => b.evaluate('__s.wallets'), empty = { addr: 'firc1newphone', coins: 0 };
    await openAndroid(b, { active: 'phone', wallets: {} });
    assert.deepEqual(await wallets(), { phone: empty });
    assert.match(await balance(b), /^0 ?FIRC$/);
    // The very first start was cut off, and left only the wallet's folder.
    await openFresh(b, { active: 'phone', wallets: { phone: { broken: 'noFile' } } });
    assert.deepEqual(await wallets(), { phone: empty });
    // This phone has had a wallet: an empty one without a word would look as if the coins were gone.
    for (const broken of ['noFile', 'noFolder', 'format', 'page', 'record']) {
      await openFresh(b, { active: 'phone', wallets: { phone: { addr: 'firc1phone', coins: 90 } } });
      const damaged = broken === 'noFolder' ? {} : { phone: { broken } };
      await openAndroid(b, { active: 'phone', wallets: damaged });
      assert.deepEqual(await wallets(), damaged, broken);
      assert.match(await badCard(b), /^The app can't open “My wallet” \(in the list: “This phone \(original\)”\), because its file on this phone is damaged\./, broken);
    }
    // Its damaged file is there, but the app has no notes: the node doesn't let the app make a new one over it.
    await openFresh(b, { active: 'phone', wallets: { phone: { broken: 'format' } } });
    assert.match(await badCard(b), /“This phone \(original\)”/);
    // A new wallet can't get the name of a damaged one either.
    await b.evaluate("$('newWalletName').value = 'Savings'; damaged.set('Savings', false); createNewWallet()");
    assert.match(await b.evaluate("$('walletMsg').textContent"), /already have a wallet called Savings/);
  } finally {
    b.close();
  }
});

test("Android app: a wallet that crashes the node can't lock the app", { skip: !exe && 'no Edge/Chrome/Chromium found' }, async () => {
  const b = await launch(exe);
  try {
    const wallets = { phone: { addr: 'firc1phone', coins: 90 }, Savings: { broken: 'crash' }, Shop: { addr: 'firc1shop', coins: 1 } };
    for (const active of ['Savings', 'phone']) {
      await openFresh(b, { active, wallets }, 'FierCoin is off');
      await startAgain(b);
      assert.deepEqual((await b.evaluate('__s.tried')).filter((name) => name === 'Savings'), ['Savings'], 'not a second time');
      assert.match(await badCard(b), /“Savings”, because its file on this phone is damaged/);
      await b.evaluate("switchWallet('phone')");
      assert.deepEqual(await b.evaluate('__s.opened'), { phone: true, Shop: true }, 'the others open');
      assert.match(await balance(b), /^90 ?FIRC$/);
      assert.deepEqual(await walletList(b), ['phone: This phone (original)', 'Savings: Savings (damaged)', 'Shop: Shop'], 'only that one is damaged');
    }
    // The node was stopped for another reason, just after it had opened the wallet. The next time it opens it by itself.
    await openAndroid(b, { active: 'Savings', wallets: { ...wallets, Savings: { addr: 'firc1savings', coins: 7 } }, opened: { Savings: true } });
    assert.match(await balance(b), /^7 ?FIRC$/);
    assert.equal(await badCard(b), '');
    assert.deepEqual(await walletList(b), ['phone: This phone (original)', 'Savings: Savings', 'Shop: Shop']);
    // An older version had hidden two wallets, and one of them crashes the node. The app still opens the other one by itself, not the newer, empty one.
    await openFresh(b, { active: 'phone', wallets: { phone: { addr: 'firc1newer', coins: 0 }, 'phone-original': wallets.phone, Savings: { broken: 'crash' } }, back: { phone: 'phone-original', Savings: 'Savings' } }, 'FierCoin is off');
    await startAgain(b);
    assert.equal(await b.evaluate('W() + __s.alert'), 'phone-originalundefined');
    assert.match(await balance(b), /^90 ?FIRC$/);
    // A backup that crashes the node: twice at most.
    await openFresh(b, { active: 'phone', wallets: { phone: wallets.phone }, backup: { broken: 'crash' } });
    assert.match(await restoreAndroid(b), /^Could not open the backup, because FierCoin stopped/);
    for (const again of [1, 2]) {
      await b.evaluate('refresh()');
      await until(b.evaluate, "$('loadText').textContent.includes('FierCoin is off')", 'the start screen');
      await b.evaluate("$('loadBtn').click()");
    }
    await until(b.evaluate, "ready && Fier.running()", 'the app to start again');
    assert.deepEqual(await walletList(b), ['phone: This phone (original)', 'restored-20261223-101500: Restored backup 20261223-101500 (damaged)']);
  } finally {
    b.close();
  }
});

test("Android app: if the phone's storage is full, no healthy wallet or backup is called damaged", { skip: !exe && 'no Edge/Chrome/Chromium found' }, async () => {
  const b = await launch(exe);
  try {
    const Savings = { addr: 'firc1savings', coins: 7 }, wallets = { phone: { addr: 'firc1phone', coins: 90 }, Savings }, full = "This phone's storage is full. Make some room, then try again.";
    for (const says of ['record', 'changes']) { // the node of 0.21.4.4 says both about healthy wallets then
      await openFresh(b, { active: 'phone', wallets, backup: Savings });
      await b.evaluate(`__s.full = '${says}'; delete __s.opened.Savings; switchWallet('Savings')`);
      assert.equal(await b.evaluate('__s.alert'), 'Could not open that wallet. ' + full);
      assert.equal(await restoreAndroid(b), full);
      await b.evaluate("$('newWalletName').value = 'Shop'; createNewWallet()");
      assert.equal(await b.evaluate("$('walletMsg').textContent"), 'Could not make the wallet: ' + full);
      await b.evaluate("tab('home')");
      assert.equal(await badCard(b), '');
      await b.evaluate("__s.full = ''; switchWallet('Savings')");
      assert.match(await balance(b), /^7 ?FIRC$/);
      assert.deepEqual(await walletList(b), ['phone: This phone (original)', 'Savings: Savings']);
      // The open wallet: the app says why, and opens it as soon as there is room again.
      await openFresh(b, { active: 'phone', wallets, full: says });
      assert.equal(await badCard(b), '');
      assert.equal(await walletErr(b), `Opening your wallet… (${full})`);
      assert.deepEqual(await money(b), UNKNOWN);
      await b.evaluate("__s.full = ''; refresh(); refresh()");
      assert.match(await balance(b), /^90 ?FIRC$/);
      assert.deepEqual(await money(b), ['90', NOTHING_YET]);
    }
  } finally {
    b.close();
  }
});

test('Android app: turned on again while it is still turning off, FierCoin starts as soon as it is off', { skip: !exe && 'no Edge/Chrome/Chromium found' }, async () => {
  const b = await launch(exe);
  try {
    const s = { active: 'phone', wallets: { phone: { addr: 'firc1phone', coins: 90 } } };
    await openAndroid(b, s);
    await b.evaluate("stopNode(); $('loadBtn').click()"); // the button is there at once
    assert.match(await b.evaluate("$('loadText').textContent"), /^Getting FierCoin ready/);
    await b.evaluate(OFF);
    await until(b.evaluate, 'ready', 'FierCoin to start again', 5000);
    assert.match(await balance(b), /^90 ?FIRC$/);
    // Somebody leaves the app in that time. Android 12 and newer let it start the node for 5 more seconds, and close it if it
    // tries that later. So FierCoin starts if it is off soon enough, and else when the app is on the screen again.
    const away = (yes) => b.evaluate(`__s.away = ${yes}; document.dispatchEvent(new Event('visibilitychange'))`), wait = (ms) => new Promise((r) => setTimeout(r, ms));
    for (const soon of [true, false]) {
      await b.evaluate("stopNode(); $('loadBtn').click()");
      await away(true);
      if (!soon) await wait(3500);
      await b.evaluate(OFF);
      await wait(2000);
      assert.equal(await b.evaluate('Fier.running()'), soon);
      await away(false);
      await until(b.evaluate, 'ready', 'FierCoin to start', 5000);
      assert.match(await balance(b), /^90 ?FIRC$/);
    }
    // Somebody closes the app in that time, and opens it again. If they leave it before its page is there, the page doesn't know when that was.
    for (const left of [false, true]) {
      await openAndroid(b, { ...s, turningOff: true, away: left }, 'Getting FierCoin ready');
      await b.evaluate(OFF);
      await wait(left ? 2000 : 0);
      assert.equal(await b.evaluate('Fier.running() && __s.away'), false);
      await away(false);
      await until(b.evaluate, 'ready', 'FierCoin to start', 5000);
      assert.match(await balance(b), /^90 ?FIRC$/);
    }
  } finally {
    b.close();
  }
});

test("Android app: if the node can't start, the start screen says why", { skip: !exe && 'no Edge/Chrome/Chromium found' }, async () => {
  const b = await launch(exe);
  try {
    const s = { active: 'phone', wallets: { phone: { addr: 'firc1phone', coins: 90 } }, runs: false };
    await openAndroid(b, { ...s, fails: 'Disk space is too low!' }, 'FierCoin could not start');
    assert.equal(await b.evaluate("$('loadText').innerText"), 'FierCoin could not start:\nDisk space is too low!');
    await b.evaluate("__s.fails = ''");
    await startAgain(b);
    assert.match(await balance(b), /^90 ?FIRC$/);
    // It couldn't start some time ago, when nobody was looking. This time it can.
    await openAndroid(b, { ...s, error: 'Disk space is too low!' });
    assert.match(await balance(b), /^90 ?FIRC$/);
  } finally {
    b.close();
  }
});

test('Android app: a backup of the damaged wallet brings it back', { skip: !exe && 'no Edge/Chrome/Chromium found' }, async () => {
  const b = await launch(exe);
  try {
    const phone = { addr: 'firc1phone', coins: 90 }, Savings = { addr: 'firc1savings', coins: 7 };
    await openAndroid(b, { active: 'Savings', wallets: { phone, Savings } }); // the app notes its address
    const s = { active: 'Savings', wallets: { phone, Savings: { broken: 'page' } } };
    await openAndroid(b, { ...s, backup: Savings });
    assert.equal(await restoreAndroid(b), 'Restored! The app now shows “Savings” from your backup. The damaged one stays in the list too, marked as damaged.');
    await b.evaluate("tab('home')");
    assert.match(await balance(b), /^7 ?FIRC$/);
    assert.equal(await badCard(b), '', 'there is nothing left to do');
    assert.deepEqual(await walletList(b), ['phone: This phone (original)', 'Savings: Savings (damaged)', 'restored-20261223-101500: Restored backup 20261223-101500']);
    // The backup is damaged too.
    await openAndroid(b, { ...s, backup: { broken: 'record' } });
    assert.equal(await restoreAndroid(b), 'Could not open the backup: that file is damaged.');
    assert.deepEqual(await walletList(b), ['phone: This phone (original)', 'Savings: Savings (damaged)', 'restored-20261223-101500: Restored backup 20261223-101500 (damaged)']);
    await openFresh(b, { active: 'phone', wallets: { phone }, backup: { broken: 'page' } });
    assert.equal(await restoreAndroid(b), 'Could not open the backup: that file is damaged.');
    await b.evaluate("tab('home')");
    assert.equal(await badCard(b), '', 'that is no wallet of this phone');
    // Android has stopped the node while somebody was looking for the file. That says nothing about the file.
    await openFresh(b, { active: 'phone', wallets: { phone }, backup: Savings });
    await b.evaluate(OFF);
    assert.equal(await restoreAndroid(b), 'Could not open the backup, because FierCoin stopped. Start it again, then open “Restored backup 20261223-101500” under Wallets.');
    await b.evaluate('refresh()');
    await startAgain(b);
    assert.deepEqual(await walletList(b), ['phone: This phone (original)', 'restored-20261223-101500: Restored backup 20261223-101500']);
    await b.evaluate("switchWallet('restored-20261223-101500')");
    assert.match(await balance(b), /^7 ?FIRC$/);
  } finally {
    b.close();
  }
});

test('Android app: a new wallet can\'t get a name that would hide the other wallets or that the node uses', { skip: !exe && 'no Edge/Chrome/Chromium found' }, async () => {
  const b = await launch(exe);
  try {
    await openAndroid(b, { active: 'phone', wallets: { phone: { addr: 'firc1phone', coins: 90 } } });
    const make = (name) => b.evaluate(`(() => { $('newWalletName').value = '${name}'; createNewWallet(); return [Object.keys(__s.wallets).join(), $('walletMsg').textContent]; })()`);
    for (const name of ['wallets', 'Wallets', 'blocks', 'chainstate', 'indexes', '.', '..']) {
      const [wallets, said] = await make(name);
      assert.equal(wallets, 'phone', `no wallet called ${name}`);
      assert.match(said, /Pick another name/);
    }
    assert.equal((await make('Savings'))[0], 'phone,Savings');
  } finally {
    b.close();
  }
});

test('welcome.js does the same work as the server (same SHA-256, any length)', async () => {
  const FW = require('../explorer/web/wallet/welcome.js');
  // The vector explorer/welcome_test.go checks too.
  assert.equal(FW.hashHex('1700000000.0011223344556677.0123456789abcdef0123456789abcdef', 'firc1qxy2kgdygjrsqtzq2n0yrf2493p83kkfjhx0wlh', 12345),
    '2b848e4780fde664f3059479a274432ff7ca68321bed05344a5d465fb8f45a2c');
  // Every length around the 64-byte blocks, and short and long nonces.
  for (let len = 0; len < 150; len++) {
    const c = crypto.randomBytes(80).toString('hex').slice(0, len);
    for (const n of [0, 9, 12345, 4294967296, 99999999999999]) {
      assert.equal(FW.hashHex(c, 'firc1q', n), crypto.createHash('sha256').update(c + '|firc1q|' + n).digest('hex'), `length ${len}, nonce ${n}`);
    }
  }
  const nonce = await FW.solve('1.2.3', 'firc1qtest', 14);
  assert.ok(zeroBits(crypto.createHash('sha256').update('1.2.3|firc1qtest|' + nonce).digest()) >= 14);
});

test('welcome coins in the web wallet: one gift per wallet, after a little work', { skip: !exe && 'no Edge/Chrome/Chromium found' }, async () => {
  const S = { welcome: { bits: 12, paid: [] } };
  await withWallet(S, async (b) => {
    await b.evaluate(`(async () => { show('s-restore'); $('r-words').value = '${WORDS}'; $('r-pass').value = 'secret1'; await restore(); })()`);
    const addr = V.coins.address;
    await until(b.evaluate, "$('wl-card').style.display === 'block'", 'the welcome offer');
    assert.equal(await b.evaluate("$('wl-btn').textContent"), 'Get my 25 free FIRC');
    await b.shot('5-welcome');
    await b.evaluate('claimWelcome()');
    assert.match(await b.evaluate("$('wl-text').textContent"), /^25 FIRC are on the way/);
    assert.deepEqual(S.welcome.paid, [addr]);
    assert.equal(S.welcome.contentType, 'text/plain', 'a simple request, so no CORS preflight is needed');
    // Done once: no offer again for this wallet.
    await b.evaluate('checkWelcome()');
    assert.equal(await b.evaluate("$('wl-card').style.display"), 'none');
    // The same wallet on another phone: the server says no, and the button goes away.
    await b.evaluate(`store('firc.welcome.${addr}', null); checkWelcome()`);
    await until(b.evaluate, "$('wl-card').style.display === 'block'", 'the welcome offer again');
    await b.evaluate('claimWelcome()');
    assert.match(await b.evaluate("$('wl-text').textContent"), /already got its welcome coins/);
    assert.equal(await b.evaluate("$('wl-btn').style.display"), 'none');
    assert.equal(await b.evaluate(`store('firc.welcome.${addr}')`), 'done');
    assert.equal(S.welcome.paid.length, 1);
    // The pot is empty: no offer.
    S.welcome.available = false;
    await b.evaluate(`store('firc.welcome.${addr}', null); checkWelcome()`);
    await new Promise((r) => setTimeout(r, 500));
    assert.equal(await b.evaluate("$('wl-card').style.display"), 'none');
  });
});

test('Android app: welcome coins from the FierCoin server', { skip: !exe && 'no Edge/Chrome/Chromium found' }, async () => {
  const S = { welcome: { bits: 12, paid: [] } };
  const { srv, port } = await startServer(S);
  const b = await launch(exe);
  try {
    await b.page('Page.enable');
    await b.page('Page.addScriptToEvaluateOnNewDocument', { source: `window.__welcomeServer = 'http://127.0.0.1:${port}'; (${androidStandIn})(${JSON.stringify(V.payment)})` });
    await b.page('Page.navigate', { url: 'file://' + path.join(__dirname, '../android-app/assets/index.html') });
    await until(b.evaluate, "typeof claimWelcome === 'function' && !$('wlCard').classList.contains('hidden')", 'the welcome offer');
    assert.equal(await b.evaluate("$('wlBtn').textContent"), 'Get my 25 free FIRC');
    await b.evaluate('claimWelcome()');
    assert.match(await b.evaluate("$('wlText').textContent"), /^25 FIRC are on the way/);
    assert.deepEqual(S.welcome.paid, ['firc1qxy2kgdygjrsqtzq2n0yrf2493p83kkfjhx0wlh']);
    assert.equal(await b.evaluate("localStorage.getItem('welcome:phone')"), 'ee'.repeat(32));
    await b.evaluate('checkWelcome()');
    assert.ok(await b.evaluate("$('wlCard').classList.contains('hidden')"));
  } finally {
    b.close();
    srv.close();
    srv.closeAllConnections();
  }
});

// Reads a raw transaction: version, inputs (sequence), outputs, witnesses and lock time.
function readTx(h) {
  const b = Buffer.from(h, 'hex'); let o = 0;
  const u8 = () => b[o++], u32 = () => { const v = b.readUInt32LE(o); o += 4; return v; };
  const vint = () => { const v = u8(); if (v < 0xfd) return v; if (v === 0xfd) { const x = b.readUInt16LE(o); o += 2; return x; } return u32(); };
  const bytes = (n) => { const x = b.subarray(o, o + n); o += n; return x.toString('hex'); };
  const tx = { version: u32(), ins: [], outs: [] };
  assert.equal(u8(), 0); assert.equal(u8(), 1); // segwit marker and flag
  for (let i = vint(); i > 0; i--) tx.ins.push({ prev: bytes(32), vout: u32(), scriptSig: bytes(vint()), sequence: u32() });
  for (let i = vint(); i > 0; i--) { const lo = u32(), hi = u32(); tx.outs.push({ value: hi * 2 ** 32 + lo, script: bytes(vint()) }); }
  for (const inp of tx.ins) { inp.witness = []; for (let i = vint(); i > 0; i--) inp.witness.push(bytes(vint())); }
  tx.lockTime = u32();
  assert.equal(o, b.length);
  return tx;
}

test('coin vault: the wallet makes the same script and address as the server, and its unlock payment carries the lock', () => {
  vm.runInThisContext(fs.readFileSync(path.join(WEB, 'wallet', 'firc-lib.js'), 'utf8'));
  const priv = '00'.repeat(31) + '01';
  const script = FIRC.vaultScript(FIRC.pubKey(priv), 1830000000);
  // The vector explorer/vault_test.go checks, worked out separately in Python.
  assert.equal(script, '048095136db175210279be667ef9dcbbac55a06295ce870b07029bfcdb2dce28d959f2815b16f81798ac');
  assert.equal(FIRC.vaultAddress(script), 'firc1qmrd798cc8t76qt9z57ef69g7hucjecssrpe9r2u96388h9jlsg9sgxpn8d');
  assert.equal(vaultAddr(script), FIRC.vaultAddress(script));
  assert.deepEqual(FIRC.parseVault(script), { unlock: 1830000000, pubkey: '0279be667ef9dcbbac55a06295ce870b07029bfcdb2dce28d959f2815b16f81798' });
  assert.match(FIRC.vaultScript(FIRC.pubKey(priv), 2 ** 31), /^050000008000b17521/); // after 2038 the number needs a 5th byte
  assert.throws(() => FIRC.vaultScript(FIRC.pubKey(priv), 400000), /date/);

  const coins = [{ txid: 'aa'.repeat(32), vout: 1, value: 10e8 }, { txid: 'bb'.repeat(32), vout: 0, value: 2e8 }];
  const u = FIRC.buildVaultUnlock({ utxos: coins, script, priv, to: V.coins.address, feeRate: 5 });
  assert.equal(u.amount + u.fee, 12e8);
  const tx = readTx(u.hex);
  assert.equal(tx.lockTime, 1830000000, 'the lock time reaches the unlock time');
  assert.equal(tx.ins.length, 2);
  for (const inp of tx.ins) {
    assert.equal(inp.sequence, 0xfffffffe, 'not "final", so the lock time counts');
    assert.equal(inp.scriptSig, '');
    assert.equal(inp.witness.length, 2);
    assert.match(inp.witness[0], /^30[0-9a-f]+01$/, 'a DER signature, SIGHASH_ALL');
    assert.equal(inp.witness[1], script);
  }
  assert.deepEqual(tx.outs, [{ value: u.amount, script: Buffer.from(FIRC.addressScript(V.coins.address)).toString('hex') }]);
  // The fee estimate covers the real size (each input is 41 bytes + its witness / 4).
  const weight = (Buffer.from(u.hex, 'hex').length - tx.ins.reduce((n, i) => n + 1 + i.witness.reduce((m, w) => m + 1 + w.length / 2, 0), 0) - 2) * 4 +
    tx.ins.reduce((n, i) => n + 1 + i.witness.reduce((m, w) => m + 1 + w.length / 2, 0), 0) + 2;
  assert.ok(u.fee >= Math.ceil(weight / 4) * 5, `fee ${u.fee} for ${Math.ceil(weight / 4)} vbytes`);
  assert.throws(() => FIRC.buildVaultUnlock({ utxos: coins, script, priv: '00'.repeat(31) + '02', to: V.coins.address, feeRate: 5 }), /different wallet/);
});

test('coin vault in the web wallet: make one, see it locked, move the coins back after the date, find it on a new phone', { skip: !exe && 'no Edge/Chrome/Chromium found' }, async () => {
  const S = { utxos: [{ txid: 'cc'.repeat(32), vout: 0, value: 5e8, height: 90, coinbase: false, mature: true }], utxosFor: {}, mediantime: Math.floor(Date.now() / 1000) };
  vm.runInThisContext(fs.readFileSync(path.join(WEB, 'wallet', 'firc-lib.js'), 'utf8'));
  const myPub = FIRC.pubKey(FIRC.keyFromMnemonic(WORDS).priv);
  await withWallet(S, async (b) => {
    await b.evaluate(`(async () => { show('s-restore'); $('r-words').value = '${WORDS}'; $('r-pass').value = 'secret1'; await restore(); })()`);
    // Make a vault: a year from now by default.
    await b.evaluate('openVault()');
    const day = await b.evaluate("$('v-date').value");
    await b.evaluate("$('v-pass').value = 'secret1'; makeVault()");
    await until(b.evaluate, "myVaults().length === 1 && /Locked until/.test($('vault-list').textContent)", 'the new vault');
    const v = await b.evaluate('myVaults()[0]');
    assert.equal(v.unlock, Date.parse(day + 'T12:00:00Z') / 1000, 'locked until noon UTC on the chosen day');
    assert.equal(v.address, vaultAddr(v.script), 'the address is the hash of the script (checked by the stand-in server too)');
    assert.equal(S.vaults[v.address].pubkey, myPub, "the vault opens with this wallet's key");
    assert.match(await b.evaluate("$('vault-list').textContent"), /(365|366) days left/);

    // Paying into a vault says so before sending.
    await b.evaluate('refresh()');
    await until(b.evaluate, 'spendable().length === 1', 'the wallet coins');
    await b.evaluate("vaultFill(0); $('amt').value = '1'; $('s-pass').value = 'secret1'; doSend()");
    await until(b.evaluate, "$('ov-confirm').classList.contains('on')", 'the confirm box');
    assert.match(await b.evaluate("$('cf-text').textContent"), /This is a coin vault\. These coins can't be moved until/);
    await b.evaluate("closeOv('ov-confirm'); openVault()");

    // Coins in the vault: locked, and no way to move them.
    S.utxosFor[v.address] = [{ txid: 'dd'.repeat(32), vout: 0, value: 10e8, height: 101, coinbase: false, mature: true }];
    await b.evaluate('renderVaults()');
    let text = await b.evaluate("$('vault-list').textContent");
    assert.match(text, /10\s*FIRC/);
    assert.doesNotMatch(text, /Move/);
    await b.shot('6-vault-locked');

    // The date passes (the network's clock, the median time of the last blocks, goes past it).
    S.mediantime = v.unlock + 3600;
    await b.evaluate('renderVaults()');
    text = await b.evaluate("$('vault-list').textContent");
    assert.match(text, /Unlocked since/);
    assert.match(text, /Move 10 FIRC to my wallet/);
    await b.evaluate('unlockVault(0); 1');
    await until(b.evaluate, "$('ov-pass').classList.contains('on')", 'the password box');
    await b.evaluate("$('ov-pass-in').value = 'secret1'; $('ov-pass-ok').click()");
    await until(b.evaluate, "$('ov-confirm').classList.contains('on')", 'the confirm box');
    assert.match(await b.evaluate("$('cf-text').textContent"), /Move 9\.\d+ FIRC from your vault back to this wallet/);
    await b.evaluate("$('cf-ok').click()");
    for (let i = 0; i < 50 && !(S.sent && S.sent.length); i++) await new Promise((r) => setTimeout(r, 100));
    const tx = readTx(S.sent[0]);
    assert.equal(tx.lockTime, v.unlock);
    assert.equal(tx.ins[0].prev, Buffer.from('dd'.repeat(32), 'hex').reverse().toString('hex'));
    assert.equal(tx.ins[0].witness[1], v.script);
    assert.equal(tx.outs[0].script, Buffer.from(FIRC.addressScript(V.coins.address)).toString('hex'), 'back to this wallet');

    // A new phone: nothing saved here, but the server knows the vault by the wallet's key.
    await b.evaluate("store(vaultsKey(), null); store('firc.vaultpub.' + wallet.address, null); renderVaults()");
    await until(b.evaluate, "/Find them/.test($('vault-list').textContent)", 'the find button');
    await b.evaluate('findVaults(); 1');
    await until(b.evaluate, "$('ov-pass').classList.contains('on')", 'the password box');
    await b.evaluate("$('ov-pass-in').value = 'secret1'; $('ov-pass-ok').click()");
    await until(b.evaluate, 'myVaults().length === 1', 'the vault found again');
    assert.equal(await b.evaluate('myVaults()[0].address'), v.address);
  });
});

const scriptOf = (addr) => Buffer.from(FIRC.addressScript(addr)).toString('hex');
async function waitFor(cond, what, ms = 15000) {
  const end = Date.now() + ms;
  while (Date.now() < end) { if (cond()) return; await new Promise((r) => setTimeout(r, 100)); }
  throw new Error('Timed out waiting for: ' + what);
}
async function typePassword(b, pass) {
  await until(b.evaluate, "$('ov-pass').classList.contains('on')", 'the password box');
  await b.evaluate(`$('ov-pass-in').value = '${pass}'; $('ov-pass-ok').click()`);
}

test('gift links: make one, open it with no wallet or in a wallet, take one back, find them again', { skip: !exe && 'no Edge/Chrome/Chromium found' }, async () => {
  vm.runInThisContext(fs.readFileSync(path.join(WEB, 'wallet', 'firc-lib.js'), 'utf8'));
  const G = FIRC.giftKeys(WORDS, 0, 3); // the gift keys this wallet will use
  const friend = FIRC.giftKeys(WORDS, 9, 1)[0].address; // some other address
  const S = { strict: true, sent: [], addrs: {}, utxosFor: { [V.coins.address]: [{ txid: 'cc'.repeat(32), vout: 0, value: 50e8, height: 90, coinbase: false, mature: true }] } };
  const fund = (g, value, txid) => {
    S.utxosFor[g.address] = [{ txid, vout: 0, value, height: 0, coinbase: false, mature: true }];
    S.addrs[g.address] = { txcount: 1, received: value / 1e8, balance: value / 1e8, txs: [{ txid, height: 0, time: 1796000000, delta: value }] };
  };
  const pickedUp = (g) => { S.utxosFor[g.address] = []; Object.assign(S.addrs[g.address], { balance: 0, txcount: 2 }); };
  const makeGift = async (b, amount, note) => {
    await b.evaluate(`openGift(); $('g-amt').value = '${amount}'; $('g-note').value = ${JSON.stringify(note)}; $('g-pass').value = 'secret1'; makeGift()`);
    await until(b.evaluate, "$('ov-confirm').classList.contains('on')", 'the confirm box');
    const text = await b.evaluate("$('cf-text').textContent");
    const n = S.sent.length;
    await b.evaluate("$('cf-ok').click()");
    await until(b.evaluate, "$('gift-made').style.display === 'block'", 'the gift link');
    await waitFor(() => S.sent.length === n + 1, 'the gift payment');
    return { text, link: await b.evaluate("$('g-link').textContent"), tx: readTx(S.sent[n]) };
  };
  await withWallet(S, async (b) => {
    await b.evaluate(`(async () => { show('s-restore'); $('r-words').value = '${WORDS}'; $('r-pass').value = 'secret1'; await restore(); })()`);
    await until(b.evaluate, 'spendable().length === 1', 'the wallet coins');
    const origin = await b.evaluate('location.origin');

    // 1. A gift of 1.5 FIRC with a message. The pickup fee is added, so the friend pays nothing.
    let g = await makeGift(b, '1.5', 'Happy birthday!');
    assert.match(g.text, /Put 1\.5 FIRC in a gift link/);
    assert.equal(g.link, origin + '/wallet/#gift=' + G[0].wif + '&note=' + encodeURIComponent('Happy birthday!'));
    assert.ok(g.tx.outs.some((o) => o.value === 150001000 && o.script === scriptOf(G[0].address)), 'the gift key gets 1.5 FIRC + the pickup fee');
    fund(G[0], 150001000, 'a0'.repeat(32));
    await b.evaluate('renderGifts()');
    assert.match(await b.evaluate("$('gift-list').textContent"), /1\.5 FIRC.*Not opened yet/);
    await b.shot('7-gift-made');

    // 2. Someone with no wallet opens it, and sends it to an address they already have.
    const r = await launch(exe);
    try {
      await r.page('Page.navigate', { url: g.link });
      await until(r.evaluate, "$('gift-banner').style.display === 'block' && /1\\.50001/.test($('gb-amt').textContent)", 'the gift on the welcome screen');
      assert.match(await r.evaluate("$('gb-text').textContent"), /Happy birthday!/);
      assert.equal(await r.evaluate('location.hash'), '', 'the key is gone from the address bar');
      await r.shot('8-gift-opened');
      await r.evaluate('showGift()');
      await until(r.evaluate, "$('ov-gift').classList.contains('on') && !$('gf-send').disabled", 'the gift box');
      assert.equal(await r.evaluate("getComputedStyle($('gf-take')).display"), 'none', 'no wallet here to add it to');
      await r.evaluate(`$('gf-to').value = '${friend}'; takeGift(true)`);
      await waitFor(() => S.sent.length === 2, 'the gift picked up');
    } finally { r.close(); }
    let tx = readTx(S.sent[1]);
    assert.equal(tx.ins[0].prev, Buffer.from('a0'.repeat(32), 'hex').reverse().toString('hex'));
    assert.equal(tx.outs.length, 1);
    assert.equal(tx.outs[0].script, scriptOf(friend));
    assert.ok(tx.outs[0].value >= 150000000, 'at least the full 1.5 FIRC arrives');
    pickedUp(G[0]);
    await b.evaluate('renderGifts()');
    assert.match(await b.evaluate("$('gift-list').textContent"), /Picked up/);

    // 3. Someone with a wallet opens the next gift, and it goes into their wallet.
    g = await makeGift(b, '2', '');
    assert.ok(g.tx.outs.some((o) => o.script === scriptOf(G[1].address)), 'a new key for each gift');
    fund(G[1], 200001000, 'a1'.repeat(32));
    const r2 = await launch(exe);
    try {
      await r2.page('Page.navigate', { url: origin + '/wallet/' });
      await until(r2.evaluate, "typeof FIRC === 'object' && typeof restore === 'function'", 'the other wallet');
      await r2.evaluate("(async () => { show('s-restore'); $('r-words').value = FIRC.newMnemonic(); $('r-pass').value = 'secret2'; await restore(); })()");
      const theirs = await r2.evaluate('wallet.address');
      await r2.page('Page.navigate', { url: origin + '/wallet/?again=1#gift=' + G[1].wif });
      await until(r2.evaluate, "$('ov-gift').classList.contains('on') && !$('gf-take').disabled && /2\\.00001/.test($('gf-amt').textContent)", 'the gift box');
      await r2.evaluate('takeGift(false)');
      await waitFor(() => S.sent.length === 4, 'the gift added');
      assert.equal(readTx(S.sent[3]).outs[0].script, scriptOf(theirs));
    } finally { r2.close(); }

    // 4. A gift nobody opened yet can be taken back; the link then no longer works.
    g = await makeGift(b, '0.5', 'for Sam');
    fund(G[2], 50001000, 'a2'.repeat(32));
    await b.evaluate('renderGifts()');
    await b.evaluate('giftBack(giftView.findIndex((x) => x.n === 2)); 1');
    await typePassword(b, 'secret1');
    await waitFor(() => S.sent.length === 6, 'the gift taken back');
    tx = readTx(S.sent[5]);
    assert.equal(tx.outs[0].script, scriptOf(V.coins.address), 'back to this wallet');
    pickedUp(G[2]);
    await b.evaluate('renderGifts()');
    assert.match(await b.evaluate("$('gift-list').textContent"), /Taken back/);

    // 5. On a new phone, the 12 words find all three gifts again.
    await b.evaluate('store(giftsKey(), null); renderGifts()');
    await b.evaluate('findGifts(); 1');
    await typePassword(b, 'secret1');
    await until(b.evaluate, 'myGifts().length === 3', 'the gifts found again');
    assert.deepEqual(await b.evaluate('myGifts().map((x) => x.n).sort()'), [0, 1, 2]);
  });
});

test('Pay with FierCoin page: price and QR code, Paid when new coins arrive, back to the shop', { skip: !exe && 'no Edge/Chrome/Chromium found' }, async () => {
  vm.runInThisContext(fs.readFileSync(path.join(WEB, 'wallet', 'firc-lib.js'), 'utf8'));
  const shop = FIRC.giftKeys(WORDS, 20, 1)[0].address;
  const S = { strict: true, utxosFor: { [shop]: [{ txid: 'e0'.repeat(32), vout: 0, value: 10e8, height: 50, coinbase: false, mature: true }] } };
  const { srv, port } = await startServer(S);
  const b = await launch(exe);
  const status = "document.getElementById('status') ? document.getElementById('status').textContent : ''";
  const open = async (q) => {
    await b.page('Page.navigate', { url: `http://127.0.0.1:${port}/pay/?` + new URLSearchParams(q) });
    await until(b.evaluate, "document.readyState === 'complete' && !/Loading/.test(document.getElementById('main').textContent)", 'the payment page');
  };
  try {
    await open({ to: shop, amount: '2.5', label: 'Test Shop', memo: 'Order 42', return: 'https://shop.example/done?x=1' });
    const text = await b.evaluate("document.getElementById('main').textContent");
    assert.match(text, /Pay Test Shop/);
    assert.match(text, /Order 42/);
    assert.match(text, /2\.5\s*FIRC/);
    await b.evaluate("new Promise((ok) => { const s = document.createElement('script'); s.src = '/wallet/jsQR.js'; s.onload = ok; document.head.appendChild(s); })");
    assert.equal(await readQr(b, '.qr svg'), 'fiercoin:' + shop + '?amount=2.5');
    assert.match(await b.evaluate("document.querySelector('a.btn').href"), /\/wallet\/#pay=fiercoin%3A/);
    await b.shot('9-pay-page');
    // The 10 FIRC already at the address don't count.
    await new Promise((r) => setTimeout(r, 3500));
    assert.match(await b.evaluate(status), /Waiting for your payment/);
    S.utxosFor[shop].push({ txid: 'e1'.repeat(32), vout: 0, value: 1e8, height: 0, coinbase: false, mature: true });
    await until(b.evaluate, `/Got 1 of 2\\.5 FIRC/.test(${status})`, 'a part payment');
    S.utxosFor[shop].push({ txid: 'e2'.repeat(32), vout: 1, value: 1.5e8, height: 0, coinbase: false, mature: true });
    await until(b.evaluate, `/Paid/.test(${status})`, 'Paid');
    assert.equal(await b.evaluate("document.querySelector('#status a.btn').href"), 'https://shop.example/done?x=1&fiercoin_tx=' + 'e1'.repeat(32));
    await b.shot('10-pay-paid');
    // Broken links say so, and a return link that isn't a web page gets no button.
    await open({ to: 'nonsense', amount: '1' });
    assert.match(await b.evaluate("document.getElementById('main').textContent"), /valid FierCoin address/);
    await open({ to: shop, amount: 'abc' });
    assert.match(await b.evaluate("document.getElementById('main').textContent"), /isn't a number of FIRC/);
    await open({ to: shop, amount: '1', return: 'javascript:alert(1)' });
    S.utxosFor[shop].push({ txid: 'e3'.repeat(32), vout: 0, value: 1e8, height: 0, coinbase: false, mature: true });
    await until(b.evaluate, `/Paid/.test(${status})`, 'Paid again');
    assert.equal(await b.evaluate("document.querySelector('#status a.btn')"), null);
  } finally {
    b.close();
    srv.close();
    srv.closeAllConnections();
  }
});

test('a Pay with FierCoin link opens the wallet with Send filled in', { skip: !exe && 'no Edge/Chrome/Chromium found' }, async () => {
  const shop = FIRC.giftKeys(WORDS, 21, 1)[0].address;
  await withWallet({}, async (b) => {
    await b.evaluate(`(async () => { show('s-restore'); $('r-words').value = '${WORDS}'; $('r-pass').value = 'secret1'; await restore(); })()`);
    const origin = await b.evaluate('location.origin');
    await b.page('Page.navigate', { url: origin + '/wallet/?p=1#pay=' + encodeURIComponent('fiercoin:' + shop + '?amount=1.25') });
    await until(b.evaluate, "$('s-send').classList.contains('on') && $('to').value.length > 0", 'the Send screen');
    assert.equal(await b.evaluate("$('to').value"), shop);
    assert.equal(await b.evaluate("$('amt').value"), '1.25');
  });
});

test('Network page: counters, payments per day, and computers by country on the map', { skip: !exe && 'no Edge/Chrome/Chromium found' }, async () => {
  const days = Array.from({ length: 30 }, (_, i) => ({ day: '2026-11-' + String(i + 1).padStart(2, '0'), payments: i % 7, blocks: 100 + i }));
  const S = {
    stats: { height: 3940, since: 1794600000, payments: { day: 12, week: 80, total: 1234 }, blocks_day: 540, miners_week: 4, server_blocks_week: 30, days, locked: 100, welcome_given: 7 },
    network: { total: 15, countries: { US: 2, DE: 1, BR: 10 }, private: 1, unknown: 1, geo: true },
  };
  const { srv, port } = await startServer(S);
  const b = await launch(exe);
  const errors = [];
  try {
    await b.page('Runtime.enable');
    await b.page('Page.navigate', { url: `http://127.0.0.1:${port}/#/network` });
    await until(b.evaluate, "!!document.querySelector('#map svg') && !!document.querySelector('#pchart svg')", 'the network page');
    const text = await b.evaluate("document.getElementById('main').textContent");
    for (const want of [/Payments in all\s*1,234/, /Miners this week\s*4\s*this server counts as one/, /Welcome gifts given\s*7/, /Countries\s*3/, /Computers connected\s*15/, /Locked in coin vaults\s*100/, /Through Tor or a local network\s*1/]) assert.match(text, want);
    assert.deepEqual(await b.evaluate("['US', 'DE', 'BR', 'FR'].map((c) => document.getElementById(c).getAttribute('class') || '')"), ['n2', 'n1', 'n4', '']);
    assert.match(text, /United States of America\s*2/, 'the table names the countries');
    assert.equal(await b.evaluate("document.querySelectorAll('#pchart rect[data-tip]').length"), 30);
    assert.equal(await b.evaluate("document.querySelectorAll('#pchart path.bar').length"), days.filter((d) => d.payments > 0).length);
    // Hovering a bar or a country tells its numbers.
    await b.evaluate("(() => { const r = document.querySelectorAll('#pchart rect[data-tip]')[5]; r.dispatchEvent(new MouseEvent('mousemove', { bubbles: true, clientX: 300, clientY: 300 })); })()");
    assert.match(await b.evaluate("document.getElementById('tip').textContent"), /5 payments, 105 blocks/);
    await b.evaluate("document.getElementById('BR').dispatchEvent(new MouseEvent('mousemove', { bubbles: true, clientX: 300, clientY: 300 }))");
    assert.match(await b.evaluate("document.getElementById('tip').textContent"), /: 10 computers/);
    await b.shot('11-network');
  } finally {
    b.close();
    srv.close();
    srv.closeAllConnections();
  }
});

test('Explorer: an address is whole on paper, and on a computer the browser can find it', { skip: !exe && 'no Edge/Chrome/Chromium found' }, async () => {
  const { srv, port } = await startServer({ richlist: [{ address: V.coins.address, balance: 5 }] });
  const b = await launch(exe);
  try {
    const found = `(() => { getSelection().removeAllRanges(); return window.find('${V.coins.address}', false, false, true); })()`;
    const width = (w) => b.page('Emulation.setDeviceMetricsOverride', { width: w, height: 900, deviceScaleFactor: 1, mobile: false });
    await width(1280);
    await b.page('Page.navigate', { url: `http://127.0.0.1:${port}/#/rich` });
    await until(b.evaluate, "!!document.querySelector('#main a.ex-code')", 'the rich list');
    assert.equal(await b.evaluate(found), true, 'on a computer');
    await b.page('Emulation.setEmulatedMedia', { media: 'print' });
    await width(480); // a narrow sheet: the address needs two lines
    assert.equal(await b.evaluate(found), true, 'on paper');
  } finally {
    b.close();
    srv.close();
    srv.closeAllConnections();
  }
});

// Reads a QR code on the page with the same scanner code the wallet uses.
const readQr = (b, sel) => b.evaluate(`(async () => {
  const xml = new XMLSerializer().serializeToString(document.querySelector(${JSON.stringify(sel)}));
  const img = new Image(); img.src = 'data:image/svg+xml;base64,' + btoa(xml); await img.decode();
  const c = document.createElement('canvas'); c.width = c.height = 400;
  const g = c.getContext('2d'); g.fillStyle = '#fff'; g.fillRect(0, 0, 400, 400); g.drawImage(img, 20, 20, 360, 360);
  const code = jsQR(g.getImageData(0, 0, 400, 400).data, 400, 400);
  return code && code.data;
})()`);

test('wallet card, charging an amount, and the printable pay-me card', { skip: !exe && 'no Edge/Chrome/Chromium found' }, async () => {
  const S = { utxos: [] };
  await withWallet(S, async (b) => {
    await b.evaluate(`(async () => { show('s-restore'); $('r-words').value = '${WORDS}'; $('r-pass').value = 'secret1'; await restore(); })()`);
    const addr = V.coins.address;
    // The wallet shows as a card with its name, a short address and a QR code of the address.
    assert.equal(await b.evaluate("$('fc-name').textContent"), 'My wallet');
    assert.equal(await b.evaluate("$('addr-mini').textContent"), addr.slice(0, 10) + '…' + addr.slice(-6));
    assert.equal(await readQr(b, '#qrmini svg'), 'fiercoin:' + addr);

    // Charge 2.5 FIRC: the QR code asks for it (the scanner fills in the amount from this).
    await b.evaluate("openReceive(); $('rc-input').value = '2.5'; chargeInput()");
    assert.equal(await readQr(b, '#qr svg'), 'fiercoin:' + addr + '?amount=2.5');
    await until(b.evaluate, "/Waiting for 2\\.5 FIRC/.test($('rc-status').textContent)", 'the charge to start');
    // A freshly mined coin is not a payment.
    S.utxos = [{ txid: 'aa'.repeat(32), vout: 0, value: 50e8, height: 100, coinbase: true, mature: false }];
    await new Promise((r) => setTimeout(r, 3500));
    assert.equal(await b.evaluate("$('rc-paid').style.display"), 'none');
    // Part of it, then the rest (not confirmed yet): Paid.
    S.utxos.push({ txid: 'bb'.repeat(32), vout: 1, value: 1e8, height: 0, coinbase: false, mature: true });
    await until(b.evaluate, "/Got 1 of 2\\.5 FIRC/.test($('rc-status').textContent)", 'a part payment');
    S.utxos.push({ txid: 'cc'.repeat(32), vout: 0, value: 1.5e8, height: 0, coinbase: false, mature: true });
    await until(b.evaluate, "$('rc-paid').style.display === 'block'", 'Paid');
    assert.equal(await b.evaluate("$('rc-paid-amt').textContent"), '2.5 FIRC');
    assert.match(await b.evaluate("$('rc-status').textContent"), /about 2\.5 minutes/);
    await b.shot('3-paid');
    // The payment disappears before it confirms (spent twice): no longer Paid, with a warning.
    S.utxos.pop();
    await until(b.evaluate, "/cancelled/.test($('rc-status').textContent)", 'the cancelled-payment warning', 20000);
    assert.equal(await b.evaluate("$('rc-paid').style.display"), 'none');
    // Paid again, and confirmed in a block.
    S.utxos[1].height = 101;
    S.utxos.push({ txid: 'dd'.repeat(32), vout: 0, value: 1.5e8, height: 101, coinbase: false, mature: true });
    await until(b.evaluate, "/Confirmed/.test($('rc-status').textContent)", 'Confirmed', 20000);
    // Leaving the screen ends the charge.
    await b.evaluate("tab('s-home')");
    assert.equal(await b.evaluate('charge'), null);

    // Pay-me card: 3.5 x 2 in at 300 dots per inch, its QR code has the address (no amount).
    await b.evaluate("openPayCard(); $('pc-name').value = 'Test Shop'; drawPayCard()");
    const card = await b.evaluate(`(() => { const c = payCardCanvas(); const code = jsQR(c.getContext('2d').getImageData(0, 0, c.width, c.height).data, c.width, c.height);
      return { w: c.width, h: c.height, qr: code && code.data }; })()`);
    assert.deepEqual(card, { w: 1050, h: 600, qr: 'fiercoin:' + addr });
    assert.equal(await b.evaluate("localStorage.getItem('firc.cardname.' + wallet.address)"), 'Test Shop');
    await b.shot('4-pay-me-card');
    // Printing: a sheet of 10 cards, and nothing else from the wallet.
    await b.evaluate('window.__printed = 0; window.print = () => { window.__printed++; }; printPayCards()');
    await until(b.evaluate, 'window.__printed === 1', 'the print window');
    assert.equal(await b.evaluate("$('printSheet').querySelectorAll('img').length"), 10);
    await b.page('Emulation.setEmulatedMedia', { media: 'print' });
    assert.equal(await b.evaluate("getComputedStyle($('printSheet')).display"), 'grid');
    assert.equal(await b.evaluate("getComputedStyle(document.querySelector('.top')).display"), 'none');
    assert.equal(await b.evaluate("getComputedStyle($('ov-paycard')).display"), 'none');
    await b.page('Emulation.setEmulatedMedia', { media: '' });

    // On an iPhone home screen, printing can't open, so the share menu gets a PDF of the sheet.
    const shared = async (call) => b.evaluate(`(async () => {
      isIOS = () => true; standalone = () => true;
      let got = null;
      Object.defineProperty(navigator, 'canShare', { configurable: true, value: () => true });
      Object.defineProperty(navigator, 'share', { configurable: true, value: async (d) => { got = d.files[0]; } });
      ${call};
      for (let i = 0; i < 50 && !got; i++) await new Promise((r) => setTimeout(r, 20));
      const bytes = new Uint8Array(await got.arrayBuffer());
      return { name: got.name, type: got.type, b64: btoa(Array.from(bytes, (x) => String.fromCharCode(x)).join('')) };
    })()`);
    const pdf = await shared('printPayCards()');
    assert.equal(pdf.name, 'FierCoin-pay-me-cards.pdf');
    assert.equal(pdf.type, 'application/pdf');
    const t = Buffer.from(pdf.b64, 'base64').toString('latin1');
    assert.ok(t.startsWith('%PDF-1.4\n') && t.endsWith('%%EOF\n'));
    assert.equal(t.match(/\/Card Do/g).length, 10);
    assert.match(t, /\/MediaBox \[0 0 612 792\]/);
    assert.match(t, /\/Width 1050 \/Height 600 /);
    const xref = Number(t.match(/startxref\n(\d+)\n%%EOF\n$/)[1]);
    assert.equal(t.slice(xref, xref + 5), 'xref\n');
    const offs = [...t.slice(xref).matchAll(/^(\d{10}) 00000 n $/gm)].map((m) => Number(m[1]));
    assert.equal(offs.length, 6);
    offs.forEach((o, i) => assert.equal(t.slice(o, o + 8), `${i + 1} 0 obj\n`));
    // Save as a picture: a PNG of one card.
    const png = await shared('savePayCard()');
    assert.equal(png.name, 'FierCoin-pay-me-card.png');
    assert.equal(Buffer.from(png.b64, 'base64').subarray(1, 4).toString(), 'PNG');
  });
});

test('offline copy: a server error page or a slow update never breaks the wallet', { skip: !exe && 'no Edge/Chrome/Chromium found' }, async () => {
  const S = {};
  await withWallet(S, async (b) => {
    const ready = "document.readyState === 'complete' && typeof FIRC === 'object' && typeof FIRCMesh === 'object'";
    // The server is up but the Explorer behind it isn't: every file is a 502 error page.
    S.down = true;
    await b.page('Page.reload', {});
    await until(b.evaluate, ready, 'wallet to open from its saved copy');
    // A file that isn't in the saved copy is missing. It must not come back as the wallet's page.
    assert.equal(await b.evaluate("fetch('not-saved.css').then((r) => r.headers.get('content-type'), () => 'missing')"), 'missing');
    // A new version arrives on a very slow link: this time the saved copy opens...
    S.down = false; S.version = 'v2'; S.slowMs = 6500;
    await b.page('Page.reload', {});
    await until(b.evaluate, ready, 'wallet to open while the network is slow');
    assert.equal(await b.evaluate("document.querySelector('meta[name=x-version]')"), null);
    await new Promise((r) => setTimeout(r, 4000)); // ...and the late answer still updates the copy.
    S.down = true; S.slowMs = 0;
    await b.page('Page.reload', {});
    await until(b.evaluate, ready, 'wallet to open from its saved copy');
    assert.equal(await b.evaluate("document.querySelector('meta[name=x-version]')?.content"), 'v2');
  });
});

// The wallet published before December 22, 2026 has a worker that knows only its own files. For any other file it can't
// get, it hands out the wallet's page. A style sheet that comes back as a page is no style at all: then every screen is
// open at once. So the wallet's page must carry its style inside itself.
test('an update on a bad line: the new page keeps its look with the old worker', { skip: !exe && 'no Edge/Chrome/Chromium found' }, async () => {
  const had = ['firc-lib.js', 'mesh.js', 'fierpay.js', 'welcome.js', 'qrcode.js', 'jsQR.js', 'miner.js', 'manifest.json', 'icon-180.png', 'icon-192.png', 'icon-512.png', 'coin.png'];
  const oldWorker = fs.readFileSync(path.join(WEB, 'wallet/sw.js'), 'utf8')
    .replace(/const FILES = \[[^\]]*\]/, 'const FILES = ' + JSON.stringify(['./', 'index.html', ...had]))
    .replace(/\(r\) => r \|\| .*;$/m, "(r) => r || caches.match('index.html'));");
  assert.match(oldWorker, /FILES = \["\.\/","index\.html","firc-lib\.js"/);
  const oldPage = '<!doctype html><title>old</title><script>navigator.serviceWorker.register("sw.js")</script>';
  const S = { files: { '/wallet/': oldPage, '/wallet/index.html': oldPage, '/wallet/sw.js': oldWorker } };
  const { srv, port } = await startServer(S);
  let b;
  try {
    b = await launch(exe);
    await b.page('Page.navigate', { url: `http://127.0.0.1:${port}/wallet/` });
    await until(b.evaluate, '!!(navigator.serviceWorker && navigator.serviceWorker.controller)', 'the old version to be saved');
    const look = async (when) => {
      await b.page('Page.reload', {});
      await until(b.evaluate, "document.readyState === 'complete' && typeof FIRC === 'object' && !!document.querySelector('.screen.on')", 'the new page to open, ' + when);
      const r = await b.evaluate(`({
        screens: [...document.querySelectorAll('.screen')].filter((e) => e.offsetHeight).length,
        gold: getComputedStyle(document.documentElement).getPropertyValue('--fg-gold').trim() !== '',
        app: getComputedStyle(document.documentElement).getPropertyValue('--pie-track').trim() !== '',
        broken: [...document.images].filter((i) => i.offsetWidth && !i.naturalWidth && getComputedStyle(i).visibility !== 'hidden').map((i) => i.getAttribute('src')),
        logo: document.querySelector('.brand img').naturalWidth > 0 })`);
      await b.shot('update-' + when.replace(/ /g, '-'));
      return r;
    };
    // The new page arrives. The new files don't.
    S.files = { '/wallet/sw.js': oldWorker };
    S.lost = (name) => name.includes('.') && name !== 'index.html' && name !== 'sw.js' && !had.includes(name);
    const good = { screens: 1, gold: true, app: true, broken: [], logo: false };
    assert.deepEqual(await look('new files lost'), good);
    S.down = true; // no signal at all: the saved copy of the new page
    assert.deepEqual(await look('no signal'), good);
    S.down = false; S.lost = null; S.files = {}; // the signal is back
    assert.deepEqual(await look('signal back'), { ...good, logo: true });
  } finally {
    if (b) b.close();
    srv.close();
    srv.closeAllConnections();
  }
});
