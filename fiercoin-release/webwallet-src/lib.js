// FierCoin web wallet core: keys, addresses and signing. Runs only in the browser;
// private keys never leave the device.
import * as btc from '@scure/btc-signer';
import { generateMnemonic, mnemonicToSeedSync, validateMnemonic } from '@scure/bip39';
import { wordlist } from '@scure/bip39/wordlists/english';
import { HDKey } from '@scure/bip32';
import { base58check } from '@scure/base';
import { sha256 } from '@noble/hashes/sha256';
import { hex } from '@scure/base';
import { secp256k1 } from '@noble/curves/secp256k1';

export const NETWORKS = {
  main: { bech32: 'firc', pubKeyHash: 35, scriptHash: 5, wif: 163 },
  regtest: { bech32: 'rfirc', pubKeyHash: 111, scriptHash: 58, wif: 239 },
};
const PATH = "m/84'/2026'/0'/0/0";
const b58 = base58check(sha256);

export function newMnemonic() { return generateMnemonic(wordlist, 128); }
export function isMnemonic(m) { return validateMnemonic(norm(m), wordlist); }
function norm(m) { return m.trim().toLowerCase().split(/\s+/).join(' '); }

export function keyFromMnemonic(m, net = 'main') {
  const key = HDKey.fromMasterSeed(mnemonicToSeedSync(norm(m))).derive(PATH);
  const pay = btc.p2wpkh(key.publicKey, NETWORKS[net]);
  return { address: pay.address, script: hex.encode(pay.script), priv: hex.encode(key.privateKey) };
}

// Turns any FierCoin address into its locking script, or throws.
export function addressScript(addr, net = 'main') {
  addr = addr.trim();
  try { return btc.OutScript.encode(btc.Address(NETWORKS[net]).decode(addr)); } catch (e) {}
  if (net === 'main') {
    try {
      const raw = b58.decode(addr);
      if (raw.length === 21 && raw[0] === 95) return btc.OutScript.encode({ type: 'sh', hash: raw.slice(1) });
    } catch (e) {}
  }
  throw new Error('That is not a FierCoin address.');
}
export function isAddress(addr, net = 'main') { try { addressScript(addr, net); return true; } catch (e) { return false; } }

// utxos: [{txid, vout, value}] (value in satoshis). Spends the biggest coins first.
export function buildPayment({ utxos, to, amount, sendAll, feeRate, priv, net = 'main' }) {
  const N = NETWORKS[net];
  const privKey = hex.decode(priv);
  const me = btc.p2wpkh(secp256k1.getPublicKey(privKey, true), N);
  const toScript = addressScript(to, net);
  const coins = [...utxos].sort((a, b) => b.value - a.value);
  const vsize = (ins, outs) => 11 + 68 * ins + 43 * outs;
  let chosen = [], total = 0n, fee = 0n, change = 0n;
  amount = BigInt(amount || 0);
  if (sendAll) {
    chosen = coins; total = coins.reduce((s, c) => s + BigInt(c.value), 0n);
    fee = BigInt(Math.ceil(vsize(chosen.length, 1) * feeRate));
    amount = total - fee;
    if (amount <= 1000n) throw new Error('Not enough FIRC to pay the network fee.');
  } else {
    for (const c of coins) {
      chosen.push(c); total += BigInt(c.value);
      fee = BigInt(Math.ceil(vsize(chosen.length, 2) * feeRate));
      if (total >= amount + fee) break;
    }
    if (total < amount + fee) throw new Error('Not enough spendable FIRC (fee included).');
    change = total - amount - fee;
    if (change < 1000n) { fee += change; change = 0n; } // too small to keep: goes to the fee
  }
  const tx = new btc.Transaction();
  for (const c of chosen) tx.addInput({ txid: c.txid, index: c.vout, witnessUtxo: { script: me.script, amount: BigInt(c.value) } });
  tx.addOutput({ script: toScript, amount });
  if (change > 0n) tx.addOutput({ script: me.script, amount: change });
  tx.sign(privKey); tx.finalize();
  return { hex: tx.hex, txid: tx.id, fee: Number(fee), amount: Number(amount) };
}

// ---------- coin vaults: coins locked until a date ----------
// A vault is paid to as P2WSH, with this script:
//   <unlock time> OP_CHECKLOCKTIMEVERIFY OP_DROP <public key> OP_CHECKSIG
// The network refuses any payment out of it before the unlock time; after that, only this key
// can move the coins. The Explorer (explorer/vault.go) checks the same script.
export function pubKey(priv) { return hex.encode(secp256k1.getPublicKey(hex.decode(priv), true)); }

export function vaultScript(pubHex, unlock) {
  const pub = hex.decode(pubHex);
  if (pub.length !== 33 || (pub[0] !== 2 && pub[0] !== 3)) throw new Error('That is not a public key.');
  if (!Number.isInteger(unlock) || unlock < 500000000 || unlock > 0xffffffff) throw new Error('The unlock time must be a date.');
  const n = [];
  for (let x = unlock; x > 0; x = Math.floor(x / 256)) n.push(x % 256);
  if (n[n.length - 1] & 0x80) n.push(0); // keeps the number positive
  return hex.encode(Uint8Array.from([n.length, ...n, 0xb1, 0x75, 0x21, ...pub, 0xac]));
}

// Reads a vault script back: {unlock, pubkey}, or throws.
export function parseVault(scriptHex) {
  const s = hex.decode(scriptHex);
  const n = s[0];
  if (!(n >= 1 && n <= 5) || s.length !== 1 + n + 3 + 33 + 1 || s[1 + n] !== 0xb1 || s[2 + n] !== 0x75 || s[3 + n] !== 0x21 || s[s.length - 1] !== 0xac) {
    throw new Error('That is not a coin vault.');
  }
  let unlock = 0;
  for (let i = n; i >= 1; i--) unlock = unlock * 256 + s[i];
  return { unlock, pubkey: hex.encode(s.slice(4 + n, 37 + n)) };
}

export function vaultAddress(scriptHex, net = 'main') {
  return btc.Address(NETWORKS[net]).encode({ type: 'wsh', hash: sha256(hex.decode(scriptHex)) });
}

// Moves everything in a vault to `to`, once the unlock time has passed.
// utxos: [{txid, vout, value}] of the vault's address (value in satoshis).
export function buildVaultUnlock({ utxos, script, priv, to, feeRate, net = 'main' }) {
  const ws = hex.decode(script);
  const { unlock, pubkey } = parseVault(script);
  const privKey = hex.decode(priv);
  if (hex.encode(secp256k1.getPublicKey(privKey, true)) !== pubkey) throw new Error('This vault belongs to a different wallet.');
  const spk = btc.OutScript.encode({ type: 'wsh', hash: sha256(ws) });
  const total = utxos.reduce((s, c) => s + BigInt(c.value), 0n);
  const vsize = 11 + 72 * utxos.length + 31; // each input: 41 bytes, plus (signature + script) / 4
  const fee = BigInt(Math.ceil(vsize * feeRate));
  const amount = total - fee;
  if (!utxos.length || amount <= 1000n) throw new Error('Not enough FIRC in the vault to pay the network fee.');
  // The lock time must reach the unlock time, and the inputs must not be "final" (sequence below
  // 0xffffffff), or the network ignores the lock time and the vault's check fails.
  const tx = new btc.Transaction({ lockTime: unlock, allowUnknownInputs: true });
  for (const c of utxos) {
    tx.addInput({ txid: c.txid, index: c.vout, sequence: 0xfffffffe, witnessUtxo: { script: spk, amount: BigInt(c.value) } });
  }
  tx.addOutput({ script: addressScript(to, net), amount });
  utxos.forEach((c, i) => {
    const hash = tx.preimageWitnessV0(i, ws, btc.SigHash.ALL, BigInt(c.value));
    const sig = secp256k1.sign(hash, privKey).toDERRawBytes(); // low-S, deterministic (RFC 6979)
    tx.updateInput(i, { finalScriptWitness: [Uint8Array.from([...sig, btc.SigHash.ALL]), ws] }, true);
  });
  return { hex: tx.hex, txid: tx.id, fee: Number(fee), amount: Number(amount) };
}

// ---------- gift links: coins that whoever has the link can take ----------
// Each gift has its own key, m/84'/2026'/1'/0'/<n>'. It's hardened, so giving one away in a link
// reveals nothing about the wallet's other keys, and the 12 words can find every gift again.
// The link carries the key as WIF (base58check: version, 32-byte key, 0x01 = compressed).
function giftFromPriv(p, net) {
  return {
    priv: hex.encode(p),
    wif: b58.encode(Uint8Array.from([NETWORKS[net].wif, ...p, 1])),
    address: btc.p2wpkh(secp256k1.getPublicKey(p, true), NETWORKS[net]).address,
  };
}
// Gift keys n, n+1, ... (count of them) of a wallet.
export function giftKeys(m, start, count, net = 'main') {
  const acct = HDKey.fromMasterSeed(mnemonicToSeedSync(norm(m))).derive("m/84'/2026'/1'/0'");
  const out = [];
  for (let n = start; n < start + count; n++) out.push({ n, ...giftFromPriv(acct.deriveChild(0x80000000 + n).privateKey, net) });
  return out;
}
export function giftFromWif(wif, net = 'main') {
  let raw;
  try { raw = b58.decode(String(wif).trim()); } catch (e) { raw = null; }
  if (!raw || raw.length !== 34 || raw[0] !== NETWORKS[net].wif || raw[33] !== 1) throw new Error('That gift link is damaged or incomplete.');
  return giftFromPriv(raw.slice(1, 33), net);
}
