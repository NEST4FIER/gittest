# FierCoin swaps (BasicSwap)

This folder lets people **swap FierCoin (FIRC) directly with other coins**, with no company in the middle and no sign-up.

It uses **BasicSwap**, a free, open-source swap app (https://basicswap.org).
Swaps are *atomic*: both sides get paid, or both sides get their coins back. Nobody can run off with the money.

## What's in here

| File | What it is |
|---|---|
| `basicswap-fiercoin.patch` | FierCoin for BasicSwap: the plug-in, its logo, your signing key, and FierCoin in BasicSwap's own tests. |
| `test_firc.py` | The big FierCoin test: it runs BasicSwap's whole swap test set with FIRC, on a private test network. (It's also inside the patch.) |
| `request-to-basicswap.md` | The ready-to-send pull request text for the BasicSwap team. |
| `basicswap-wallets.png` | A picture of FierCoin inside BasicSwap (Wallets page, test network). |
| `fiercoin-releases.asc` | Your public signing key (safe to share). |
| `release/v0.21.4.4/` | The FierCoin files BasicSwap downloads (for PCs and for Raspberry Pi), and the checksum list `SHA256SUMS`. The signature file `SHA256SUMS.asc` is added in step 1 below. |
| `release/v0.21.4.3/` | The earlier files. Version 0.21.4.4 replaces them. |

## Why there is a new version (0.21.4.4)

A careful review before sending found things to fix in the 0.21.4.3 files. None of them touched anyone's coins, but the BasicSwap team would have noticed them:

- **Credit.** FierCoin is built from Litecoin's code, and the programs must say so. The old ones named only "FierCoin Core developers". The new ones name the Litecoin Core developers too.
- **Links.** The old programs pointed to `fiercoin.org` and `github.com/fiercoin-project`. The project owns neither, so someone else could have registered them. The new ones point to the real website and source.
- **Version number.** The old programs called themselves `v0.21.4.3-073a747-dirty`. The new ones say exactly `v0.21.4.4`.
- **The note inside the download.** It was the home-node guide by mistake. Now it describes the download itself.
- **Test-network ports.** FierCoin's private test network used the same port numbers as Litecoin's, so the two could block each other inside BasicSwap's own tests. It now has its own numbers. The real network is not changed.

Nothing about the coin's rules changed. A 0.21.4.4 node and a 0.21.4.3 node work together like before.

## How FierCoin gets into BasicSwap (3 steps)

1. **Sign the FierCoin release.** *Not done yet. This is the next step, and only you can do it.*
   BasicSwap only installs wallets that are signed, so nobody can swap in a fake.
   - Signing key: **FierCoin Releases**, fingerprint `A788 AC66 A0EB A187 FF95 0AD7 9AA6 9F24 0069 FD32`.
   - What to sign: the two lines in `release/v0.21.4.4/SHA256SUMS`. "How to sign a new release" below has the steps.
   - The signed text goes into `release/v0.21.4.4/SHA256SUMS.asc`.
2. **Send FierCoin to BasicSwap.** BasicSwap's team reviews new coins as pull requests on https://github.com/basicswap/basicswap.
   1. On that page, click **Fork** (top right), then **Create fork**. This makes your own copy, `NEST4FIER/basicswap`.
   2. Tell Claude it's done. Claude uploads the ready branch `add-fiercoin` to your copy.
   3. Open your copy on GitHub and click **Compare & pull request**. Paste the title and text from `request-to-basicswap.md`, then click **Create pull request**.
   The pull request is public and shows your GitHub name. The BasicSwap team decides whether to add FierCoin.
3. **Grow the network.** BasicSwap's team, and the people who trade, want to see a coin with several nodes and miners. More nodes = more trust.

Do step 1 before step 2: BasicSwap's automatic checks download the signed files, so they fail until the signature is in place.

## Try it yourself before it's official

Once step 1 (the signature) is done, anyone can use FierCoin swaps with their own copy of BasicSwap:

```
git clone https://github.com/basicswap/basicswap.git
cd basicswap
git apply /path/to/basicswap-fiercoin.patch
pip install -r requirements.txt --require-hashes && pip install .
basicswap-prepare --withcoins=fiercoin
```

The last line downloads FierCoin, checks your signature, and sets up a FierCoin wallet inside BasicSwap.
Until the signature is there, that line stops with an error, because there is nothing to check the download against.
FierCoin downloads are for Linux only (regular PCs and Raspberry Pi) for now. On Windows or a Mac that last line stops with a message saying so.

If you already set FierCoin up in BasicSwap with an earlier copy of this kit: open `basicswap.json` in BasicSwap's data folder, add the line `"override_feerate": 0.0001,` inside the `"fiercoin"` part, and restart BasicSwap. The swap fee setting changed (see below), and two people can only swap when their apps use the same one.

## Settings used for FierCoin

| Setting | Value |
|---|---|
| Ticker | FIRC |
| Coin ID in BasicSwap | 22 |
| Address start | `F…` (classic) or `firc1…` (bech32) |
| Block time | 2.5 minutes |
| Confirmations before a swap moves on | 6 (about 15 minutes) |
| Swap types | Secret-hash (HTLC) and adaptor-signature |
| SegWit and Taproot | On |
| MWEB | Off (never active on FierCoin) |
| Network port | 29333 |
| Network fee for swaps | One fixed, small rate: 0.0001 FIRC per 1,000 bytes (the wallet's normal minimum). |
| Price | None yet. No price website lists FIRC, so BasicSwap shows no dollar value for it. |

**Why the fee is fixed.** Before a swap, the two apps check that the other side's network fee looks sensible. Normally each app asks its own FierCoin node to guess a fee. On a quiet network like FierCoin's, some nodes can make a guess and some can't, and then the two apps disagree and refuse the swap ("fee rate too high"). The testing caught exactly this. With one fixed fee, every app uses the same number, so that can't happen. BasicSwap does the same for its own coin, Particl.

## Test results (December 13, 2026, on Linux, with version 0.21.4.4)

![FierCoin on BasicSwap's Wallets page](basicswap-wallets.png)

Every automatic check BasicSwap would run on the FierCoin change was run here first, plus the big FierCoin test.

| What was checked | Result |
|---|---|
| Code style (BasicSwap's 3 style tools) | Clean |
| BasicSwap's quick tests | 360 of 360 pass, and 69 of 69 messaging tests |
| BasicSwap's setup test | [pending] |
| BasicSwap's Bitcoin and Monero swap tests (the 3 groups that run on every change) | [pending] |
| BasicSwap's browser tests (the Settings, Offers and Wallets pages) | [pending] |
| FierCoin ↔ Bitcoin swaps, the exact test BasicSwap runs for a new coin | 5 pass, 2 skipped (those two need an Ethereum-type coin). Run [pending] times: FierCoin → Bitcoin and Bitcoin → FierCoin |
| The big FierCoin test (72 tests: swaps with Monero, Particl and Bitcoin in both directions, refunds when one side stops, cheating attempts, wallet features) | [pending] |
| Download and signature check | Waiting for the signature (step 1) |

Not tested: Windows and Mac. There are no FierCoin files for them in this kit yet.

**What the testing caught, and what was done about it:**

- *Two apps could refuse to swap with each other* ("fee rate too high"). Fixed with the one fixed fee described above.
- *One of BasicSwap's shared tests failed by chance, about 1 run in 4.* The test gives a swap only a short time, and waiting for 6 confirmations used almost all of it. In the tests FierCoin now waits for 1 confirmation. For real swaps it stays at 6.
- *FierCoin's private test network used Litecoin's port numbers.* Fixed in version 0.21.4.4 (see above).

## How to sign a new release (on your own computer, with Kleopatra)

The checksum list is signed as text ("clear-signed"), the same way Bitcoin Cash does it.

1. In Kleopatra, click **Notepad** (top toolbar).
2. Paste the lines from the new release's `SHA256SUMS` into it.
3. Click the **Recipients** tab: tick **Sign as: FierCoin Releases**, untick every **Encrypt** box.
4. Go back to **Notepad** and click **Sign Notepad**. Type your passphrase.
5. The text now starts with `-----BEGIN PGP SIGNED MESSAGE-----` and shows the checksum lines. Copy all of it.

It goes into the release folder as `SHA256SUMS.asc`.
The public key is `fiercoin-releases.asc`. Never share the **secret** key or its backup.
