# FierCoin swaps (BasicSwap)

This folder lets people **swap FierCoin (FIRC) directly with other coins**, with no company in the middle and no sign-up.

It uses **BasicSwap**, a free, open-source swap app (https://basicswap.org).
Swaps are *atomic*: both sides get paid, or both sides get their coins back. Nobody can run off with the money.

## What's in here

| File | What it is |
|---|---|
| `basicswap-fiercoin.patch` | FierCoin for BasicSwap: the plug-in, its logo, your signing key, and FierCoin in BasicSwap's own tests. |
| `test_firc.py` | The extra test that runs FIRC swaps against Particl and Bitcoin on a private test network. |
| `request-to-basicswap.md` | The ready-to-send pull request text for the BasicSwap team. |
| `basicswap-wallets.png` | A picture of FierCoin inside BasicSwap (Wallets page, test network). |
| `fiercoin-releases.asc` | Your public signing key (safe to share). |
| `release/v0.21.4.3/` | The FierCoin files BasicSwap downloads, and the signed checksum list `SHA256SUMS.asc`. |

## How FierCoin gets into BasicSwap (3 steps)

1. **Sign the FierCoin release.** ✅ Done.
   BasicSwap only installs wallets that are signed, so nobody can swap in a fake.
   - Signing key: **FierCoin Releases**, fingerprint `A788 AC66 A0EB A187 FF95 0AD7 9AA6 9F24 0069 FD32`.
   - Signed checksum list: `release/v0.21.4.3/SHA256SUMS.asc` (signed 2026-12-12).
   - BasicSwap's own installer downloads the files from GitHub and checks your signature. Tested, it works.
2. **Send FierCoin to BasicSwap.** BasicSwap's team reviews new coins as pull requests on https://github.com/basicswap/basicswap.
   1. On that page, click **Fork** (top right), then **Create fork**. This makes your own copy, `NEST4FIER/basicswap`.
   2. Tell Claude it's done. Claude uploads the ready branch `add-fiercoin` to your copy.
   3. Open your copy on GitHub and click **Compare & pull request**. Paste the title and text from `request-to-basicswap.md`, then click **Create pull request**.
   The pull request is public and shows your GitHub name. The BasicSwap team decides whether to add FierCoin.
3. **Grow the network.** BasicSwap's team, and the people who trade, want to see a coin with several nodes and miners. More nodes = more trust.

## Try it yourself before it's official

Anyone can use FierCoin swaps right away with their own copy of BasicSwap:

```
git clone https://github.com/basicswap/basicswap.git
cd basicswap
git apply /path/to/basicswap-fiercoin.patch
pip install -r requirements.txt --require-hashes && pip install .
basicswap-prepare --withcoins=fiercoin
```

The last line downloads FierCoin, checks your signature, and sets up a FierCoin wallet inside BasicSwap.
FierCoin downloads are for Linux (x86_64 and ARM64) for now.

## Settings used for FierCoin

| Setting | Value |
|---|---|
| Ticker | FIRC |
| Coin ID in BasicSwap | 22 |
| Address start | `F…` (classic) or `firc1…` (bech32) |
| Block time | 2.5 minutes |
| Confirmations before a swap moves on | 6 (about 15 minutes) |
| Swap types | Secret-hash (HTLC) and adaptor-signature |
| MWEB | Off (never active on FierCoin) |

## Test results (December 12, 2026, on Linux)

![FierCoin on BasicSwap's Wallets page](basicswap-wallets.png)

| Test | Result |
|---|---|
| BasicSwap's standard coin test, FierCoin → Bitcoin (the same test their CI runs) | ✅ 5 passed (2 skipped: they need an Ethereum-type coin) |
| The same test the other way, Bitcoin → FierCoin | ✅ 5 passed (the same 2 skipped) |
| FierCoin's extra test, `test_firc.py` (swaps with Particl and Bitcoin, including refunds) | ✅ 10 passed |
| BasicSwap's own unit tests | ✅ 126 passed |
| Download and signature check (`basicswap-prepare`) | ✅ Passed |
| Code style checks (black, flake8, codespell) | ✅ Clean |

## How to sign a new release (on your own computer, with Kleopatra)

The checksum list is signed as text ("clear-signed"), the same way Bitcoin Cash does it.

1. In Kleopatra, click **Notepad** (top toolbar).
2. Paste the lines from the new release's `SHA256SUMS` into it.
3. Click the **Recipients** tab: tick **Sign as: FierCoin Releases**, untick every **Encrypt** box.
4. Go back to **Notepad** and click **Sign Notepad**. Type your passphrase.
5. The text now starts with `-----BEGIN PGP SIGNED MESSAGE-----` and shows the checksum lines. Copy all of it.

It goes into the release folder as `SHA256SUMS.asc`.
The public key is `fiercoin-releases.asc`. Never share the **secret** key or its backup.
