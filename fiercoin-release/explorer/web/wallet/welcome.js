// FierCoin welcome coins: asks the FierCoin server for a small gift of FIRC for a new wallet.
// The server first wants a little proof of work, which keeps robots out:
// sha256("<challenge>|<address>|<nonce>") must start with `bits` zero bits (a few seconds on a phone).
// The iPhone web wallet (explorer/web/wallet/welcome.js) and the Android app
// (android-app/assets/welcome.js) use this same file: keep the two copies identical.
(function (root) {
  'use strict';
  const K = [
    0x428a2f98, 0x71374491, 0xb5c0fbcf, 0xe9b5dba5, 0x3956c25b, 0x59f111f1, 0x923f82a4, 0xab1c5ed5,
    0xd807aa98, 0x12835b01, 0x243185be, 0x550c7dc3, 0x72be5d74, 0x80deb1fe, 0x9bdc06a7, 0xc19bf174,
    0xe49b69c1, 0xefbe4786, 0x0fc19dc6, 0x240ca1cc, 0x2de92c6f, 0x4a7484aa, 0x5cb0a9dc, 0x76f988da,
    0x983e5152, 0xa831c66d, 0xb00327c8, 0xbf597fc7, 0xc6e00bf3, 0xd5a79147, 0x06ca6351, 0x14292967,
    0x27b70a85, 0x2e1b2138, 0x4d2c6dfc, 0x53380d13, 0x650a7354, 0x766a0abb, 0x81c2c92e, 0x92722c85,
    0xa2bfe8a1, 0xa81a664b, 0xc24b8b70, 0xc76c51a3, 0xd192e819, 0xd6990624, 0xf40e3585, 0x106aa070,
    0x19a4c116, 0x1e376c08, 0x2748774c, 0x34b0bcb5, 0x391c0cb3, 0x4ed8aa4a, 0x5b9cca4f, 0x682e6ff3,
    0x748f82ee, 0x78a5636f, 0x84c87814, 0x8cc70208, 0x90befffa, 0xa4506ceb, 0xbef9a3f7, 0xc67178f2].map((x) => x | 0);
  const IV = [0x6a09e667, 0xbb67ae85, 0x3c6ef372, 0xa54ff53a, 0x510e527f, 0x9b05688c, 0x1f83d9ab, 0x5be0cd19].map((x) => x | 0);

  function compress(st, w) {
    for (let i = 16; i < 64; i++) {
      const a = w[i - 15], b = w[i - 2];
      const s0 = (a >>> 7 | a << 25) ^ (a >>> 18 | a << 14) ^ (a >>> 3);
      const s1 = (b >>> 17 | b << 15) ^ (b >>> 19 | b << 13) ^ (b >>> 10);
      w[i] = (w[i - 16] + s0 + w[i - 7] + s1) | 0;
    }
    let a = st[0], b = st[1], c = st[2], d = st[3], e = st[4], f = st[5], g = st[6], h = st[7];
    for (let i = 0; i < 64; i++) {
      const t1 = (h + ((e >>> 6 | e << 26) ^ (e >>> 11 | e << 21) ^ (e >>> 25 | e << 7)) + ((e & f) ^ (~e & g)) + K[i] + w[i]) | 0;
      const t2 = (((a >>> 2 | a << 30) ^ (a >>> 13 | a << 19) ^ (a >>> 22 | a << 10)) + ((a & b) ^ (a & c) ^ (b & c))) | 0;
      h = g; g = f; f = e; e = (d + t1) | 0; d = c; c = b; b = a; a = (t1 + t2) | 0;
    }
    st[0] = (st[0] + a) | 0; st[1] = (st[1] + b) | 0; st[2] = (st[2] + c) | 0; st[3] = (st[3] + d) | 0;
    st[4] = (st[4] + e) | 0; st[5] = (st[5] + f) | 0; st[6] = (st[6] + g) | 0; st[7] = (st[7] + h) | 0;
  }
  function fill(w, bytes, o) {
    for (let i = 0; i < 16; i++) w[i] = bytes[o + 4 * i] << 24 | bytes[o + 4 * i + 1] << 16 | bytes[o + 4 * i + 2] << 8 | bytes[o + 4 * i + 3];
  }

  // Hashes "<prefix><nonce>" for many nonces: the prefix's full 64-byte blocks are done once.
  // Returns a function nonce -> the hash as 8 numbers. Text is ASCII (addresses, digits).
  function hasher(prefix) {
    const p = Uint8Array.from(prefix, (ch) => ch.charCodeAt(0) & 255);
    const full = p.length - (p.length % 64);
    const mid = Int32Array.from(IV), w = new Int32Array(64), st = new Int32Array(8), buf = new Uint8Array(128);
    for (let o = 0; o < full; o += 64) { fill(w, p, o); compress(mid, w); }
    const tail = p.subarray(full);
    return function (nonce) {
      const digits = String(nonce);
      buf.fill(0); buf.set(tail);
      let n = tail.length;
      for (let i = 0; i < digits.length; i++) buf[n++] = digits.charCodeAt(i);
      buf[n] = 0x80;
      const end = n + 9 <= 64 ? 64 : 128, bitLen = (full + n) * 8;
      buf[end - 4] = bitLen >>> 24; buf[end - 3] = bitLen >>> 16 & 255; buf[end - 2] = bitLen >>> 8 & 255; buf[end - 1] = bitLen & 255;
      st.set(mid);
      for (let o = 0; o < end; o += 64) { fill(w, buf, o); compress(st, w); }
      return st;
    };
  }
  function zeroBits(st) {
    for (let i = 0, n = 0; i < 8; i++, n += 32) if (st[i] !== 0) return n + Math.clz32(st[i]);
    return 256;
  }
  const toHex = (st) => Array.from(st, (x) => (x >>> 0).toString(16).padStart(8, '0')).join('');

  // Finds a nonce for the server's challenge, letting the screen update between rounds.
  async function solve(challenge, address, bits, onProgress) {
    const h = hasher(challenge + '|' + address + '|'), started = Date.now();
    for (let n = 0; ;) {
      for (const stop = n + 25000; n < stop; n++) if (zeroBits(h(n)) >= bits) return String(n);
      if (onProgress) onProgress(Date.now() - started);
      await new Promise((r) => setTimeout(r, 0));
    }
  }

  async function status(base) {
    const r = await fetch(base + '/api/welcome', { cache: 'no-store' });
    if (!r.ok) throw new Error('The FierCoin server didn’t answer.');
    return r.json();
  }

  // Asks for the welcome coins for `address`. Resolves {txid, amount}; errors carry .status.
  async function claim(base, address, onProgress) {
    const st = await status(base);
    if (!st.enabled) throw Object.assign(new Error('This server doesn’t give welcome coins.'), { status: 404 });
    if (!st.available) throw Object.assign(new Error('The welcome coins have run out for now. They refill as the server mines. Please try again later.'), { status: 503 });
    const nonce = await solve(st.challenge, address, st.bits, onProgress);
    // text/plain keeps this a simple request, so it works from the Android app's page too.
    const r = await fetch(base + '/api/welcome', { method: 'POST', headers: { 'Content-Type': 'text/plain' }, body: JSON.stringify({ address, challenge: st.challenge, nonce }) });
    const j = await r.json().catch(() => ({}));
    if (!r.ok) throw Object.assign(new Error(j.error || 'The FierCoin server didn’t answer. Please try again.'), { status: r.status });
    return j;
  }

  const api = { hashHex: (challenge, address, nonce) => toHex(hasher(challenge + '|' + address + '|')(nonce)), zeroBits, solve, status, claim };
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  else root.FierWelcome = api;
})(typeof window !== 'undefined' ? window : globalThis);
