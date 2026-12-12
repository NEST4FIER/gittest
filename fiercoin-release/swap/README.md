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

## What has been tested

On a private test network (regtest), using the real `fiercoind` from `server/bin`:

- Particl → FierCoin and FierCoin → Particl swaps
- Bitcoin → FierCoin and FierCoin → Bitcoin swaps
- Refunds when the other side doesn't pay, and when a payment is wrong

See the results table at the bottom.

## How FierCoin gets into BasicSwap (3 steps)

1. **Publish a signed FierCoin release.** BasicSwap only downloads wallets that are signed, so nobody can swap in a fake.
   - Make a GPG key for releases (once).
   - Put `fiercoin-0.21.4.3-x86_64-linux-gnu.tar.gz` (with `fiercoind`, `fiercoin-cli`, `fiercoin-tx`, `fiercoin-wallet` inside a `fiercoin-0.21.4.3/bin/` folder) on a GitHub release named `v0.21.4.3`.
   - Add `SHA256SUMS` and its signature `SHA256SUMS.sig` to that release.
   - Put the key's fingerprint in `basicswap/interface/firc/core.py` (`fiercoin_signers`).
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
