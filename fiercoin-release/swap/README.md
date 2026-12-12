# FierCoin swaps (BasicSwap)

This folder lets people **swap FierCoin (FIRC) directly with other coins**, with no company in the middle and no sign-up.

It uses **BasicSwap**, a free, open-source swap app (https://basicswap.org).
Swaps are *atomic*: both sides get paid, or both sides get their coins back. Nobody can run off with the money.

## What's in here

| File | What it is |
|---|---|
| `basicswap-fiercoin.patch` | The FierCoin plug-in for BasicSwap (adds FIRC to the app, with its logo). |
| `test_firc.py` | The test that runs real FIRC swaps on a private test network. |
| `request-to-basicswap.md` | Ready-to-send text asking the BasicSwap team to add FierCoin. |
| `release/v0.21.4.3/` | The FierCoin release files BasicSwap downloads, and their checksum list `SHA256SUMS`. |

## What has been tested

On a private test network (regtest), using the real `fiercoind` from `server/bin`:

- Particl → FierCoin and FierCoin → Particl swaps
- Bitcoin → FierCoin and FierCoin → Bitcoin swaps
- Refunds when the other side doesn't pay, and when a payment is wrong

See the results table at the bottom.

## How FierCoin gets into BasicSwap (3 steps)

1. **Sign the FierCoin release.** BasicSwap only installs wallets that are signed, so nobody can swap in a fake.
   - The release files are in `release/v0.21.4.3/` (Linux, x86_64 and ARM64: `fiercoind` and `fiercoin-cli`).
   - Signing key: **FierCoin Releases**, fingerprint `A788 AC66 A0EB A187 FF95 0AD7 9AA6 9F24 0069 FD32`.
   - Still needed: the public key file (`fiercoin-releases.asc` in this folder) and the signature (`release/v0.21.4.3/SHA256SUMS.sig`). See "How to sign" below.
2. **Send the plug-in to BasicSwap.** Open a pull request on https://github.com/basicswap/basicswap with this patch, using the text in `request-to-basicswap.md`. Their team decides whether to add it.
3. **Grow the network.** BasicSwap's team, and the people who trade, want to see a coin with several nodes and miners. More nodes = more trust.

## Try it yourself before it's official

Anyone can use FierCoin swaps right away with their own copy of BasicSwap:

```
git clone https://github.com/basicswap/basicswap.git
cd basicswap
git apply /path/to/basicswap-fiercoin.patch
pip install -r requirements.txt --require-hashes && pip install .
```

Then point it at a running FierCoin node (the home-node kit works) in `basicswap.json` under `"fiercoin"`, with `"manage_daemon": false`, the node's RPC port (29332), RPC user and password.

## Settings used for FierCoin

| Setting | Value |
|---|---|
| Ticker | FIRC |
| Coin ID in BasicSwap | 22 |
| Address start (bech32) | `firc1…` |
| Block time | 2.5 minutes |
| Confirmations before a swap moves on | 6 (about 15 minutes) |
| Swap types | Secret-hash (HTLC) and adaptor-signature |
| MWEB | Off (never active on FierCoin) |

## Test results (2026-12-12)

Run on a private test network with the real `fiercoind` (v0.21.4.3), BasicSwap `ba9db2e`, Particl 27.2.7.2 and Bitcoin Core 29.0.

| Swap | Kind | Result |
|---|---|---|
| Particl → FierCoin | secret-hash | ✅ passed |
| FierCoin → Particl | secret-hash | ✅ passed |
| Particl → FierCoin, wrong payment sent | secret-hash refund | ✅ passed (both got coins back) |
| FierCoin → Particl, wrong payment sent | secret-hash refund | ✅ passed (both got coins back) |
| Particl → FierCoin, other side refunds | secret-hash refund | ✅ passed |
| FierCoin → Particl, other side refunds | secret-hash refund | ✅ passed |
| FierCoin → Bitcoin | adaptor-signature | ✅ passed |
| Bitcoin → FierCoin | adaptor-signature | ✅ passed |
| FierCoin → Particl | adaptor-signature | ✅ passed |
| Particl → FierCoin | adaptor-signature | ✅ passed |
| Bitcoin → FierCoin | secret-hash | ⚠️ swap finished and both sides were paid the right amounts, but the test's strict "steps in order" check failed: two status notes ("PTX Confirmed", "Bid Participating") were skipped because the test network mines blocks very fast |
| FierCoin → Bitcoin | secret-hash | ⚠️ same as above |

The same "skipped status note" also showed up once, then passed on a re-run, for FierCoin → Particl, so it depends on timing, not on FierCoin.
Monero swaps were not tested (Monero was not installed for this run).

To run the tests: apply the patch, put `fiercoind` in `~/.basicswap/bin/fiercoin/`, then

```
pytest tests/basicswap/extended/test_firc.py -k "sh_ or full_swap_coin_btc or full_swap_btc_coin or full_swap_to_part or full_swap_from_part"
```

## How to sign (on your own computer, with Kleopatra)

1. Download `release/v0.21.4.3/SHA256SUMS` from GitHub (open it, then click the download button).
2. In Kleopatra: **File → Sign/Encrypt…**, pick that file.
3. Tick **Sign as: FierCoin Releases**. Untick **Encrypt**.
4. Under **Output**, tick **ASCII armor** so the signature is text.
5. Click **Sign**, then type your passphrase. You get `SHA256SUMS.asc`, a short text file starting with `-----BEGIN PGP SIGNATURE-----`.
6. Also export the public key: right-click the key → **Export** → `fiercoin-releases.asc` (starts with `-----BEGIN PGP PUBLIC KEY BLOCK-----`).

Both are safe to share. They go into this folder as `fiercoin-releases.asc` and `release/v0.21.4.3/SHA256SUMS.sig`.
Never share the **secret** key or its backup.

The download → signature check → unpack path was tested with a throwaway key: a good file installed, a changed file was rejected.
