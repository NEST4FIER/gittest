# FierCoin swaps (BasicSwap)

This folder lets people **swap FierCoin (FIRC) directly with other coins**, with no company in the middle and no sign-up.

It uses **BasicSwap**, a free, open-source swap app (https://basicswapdex.com).
Swaps are *atomic*: both sides get paid, or both sides get their coins back. Nobody can run off with the money.

## What's in here

| File | What it is |
|---|---|
| `basicswap-fiercoin.patch` | FierCoin for BasicSwap: the plug-in, its logo, your signing key, and FierCoin in BasicSwap's own tests. |
| `test_firc.py` | The big FierCoin test: it runs BasicSwap's whole swap test set with FIRC, on a private test network. (It's also inside the patch.) |
| `request-to-basicswap.md` | The pull request text for the BasicSwap team. Step 2 below says when and how to send it. |
| `basicswap-wallets.png` | A picture of FierCoin inside BasicSwap (Wallets page, test network). |
| `fiercoin-releases.asc` | Your public signing key (safe to share). |
| `release/v0.21.4.4/` | The FierCoin files BasicSwap downloads (for PCs and for Raspberry Pi), the checksum list `SHA256SUMS`, and your signature on that list, `SHA256SUMS.asc`. |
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

1. **Sign the FierCoin release.** *Done on December 13, 2026.*
   BasicSwap only installs FierCoin programs that match your signed list, so nobody can slip in a fake.
   - Signing key: **FierCoin Releases**, fingerprint `A788 AC66 A0EB A187 FF95 0AD7 9AA6 9F24 0069 FD32`.
   - What was signed: the two lines in `release/v0.21.4.4/SHA256SUMS`.
   - The signed text is in `release/v0.21.4.4/SHA256SUMS.asc`. "How to sign a new release" below has the steps for next time.
2. **Send FierCoin to BasicSwap.** BasicSwap's team reviews new coins as pull requests on https://github.com/basicswap/basicswap.
   1. On that page, click **Fork** (top right), then **Create fork**. This makes your own copy, `NEST4FIER/basicswap`.
   2. Tell Claude it's done. Claude uploads the ready branch `add-fiercoin` to your copy.
   3. Open your copy on GitHub and click **Compare & pull request**.
      If there is no such button: click the branch menu (it says `master`), pick `add-fiercoin`, then click **Contribute** and **Open pull request**.
   4. Check the line at the top. It should say **base repository: basicswap/basicswap** and **base: master**.
   5. Open `request-to-basicswap.md` on GitHub and click **Raw**, so you see the plain text. GitHub has already filled in the title box and the big text box: delete what is in both. Then copy from below the `---` line: the words after **Title:** go in the title box, and everything under **Body:** goes in the big text box. Then click **Create pull request**.

   The pull request is public and shows your GitHub name. The BasicSwap team decides whether to add FierCoin.
3. **Grow the network.** BasicSwap's team, and the people who trade, want to see a coin with several nodes and miners. More nodes = more trust.

Step 1 has to come before step 2: BasicSwap's automatic checks download the signed files from this repository's main branch, and they fail if the signature is not there.

## Try it yourself before it's official

You can try FierCoin swaps now with your own copy of BasicSwap. Until BasicSwap adds FierCoin, you can only swap with people who set it up the same way.

This needs 64-bit Linux with Python 3.11 or newer, for example Ubuntu 24.04 or Debian 12 on a regular PC. To check, open a terminal (on Ubuntu, press Ctrl+Alt+T) and type `python3 --version`. On older systems such as Ubuntu 22.04, the `pip3` line stops with an error. A Raspberry Pi with the 64-bit Raspberry Pi OS (Bookworm or newer) should work too, but it has not been tested on a real Pi yet. On Windows or a Mac the setup stops with a message saying there is no FierCoin download for it.

The patch fits BasicSwap version 0.19.6. These are BasicSwap's own install steps for Ubuntu, with FierCoin in place of Monero. They set up FierCoin and Particl (BasicSwap always includes Particl), so at first you can swap FIRC for Particl. To swap with Bitcoin or Monero too, stop BasicSwap and add that coin with the "Add a coin" steps in BasicSwap's guide (the file `doc/install.md` in the `coinswaps/basicswap` folder). Type them in the same window, or in a new window after the first two lines under "To start it again" below.

Before you start, download the patch: open `basicswap-fiercoin.patch` in this folder on GitHub and click the **Download raw file** button (the arrow pointing down, top right). It goes to your Downloads folder.

Read the notes under the box first. Then type these lines into a terminal, one line at a time:

```
sudo apt-get update
sudo apt-get install --no-install-recommends git python3-venv libpython3-dev gnupg pkg-config gcc libc-dev curl jq
export SWAP_DATADIR=$HOME/coinswaps
python3 -m venv "$SWAP_DATADIR/venv"
. $SWAP_DATADIR/venv/bin/activate
cd $SWAP_DATADIR
git clone https://github.com/basicswap/basicswap.git
cd basicswap
git checkout v0.19.6
git apply ~/Downloads/basicswap-fiercoin.patch
pip3 install -r requirements.txt --require-hashes && pip3 install .
basicswap-prepare --datadir=$SWAP_DATADIR --withcoins=fiercoin
basicswap-run --datadir=$SWAP_DATADIR
```

- The `sudo` lines ask for your computer password. You may see nothing, or only stars, while you type it; that is normal. Press Enter when done. If it asks "Do you want to continue? [Y/n]", type `y` and press Enter.
- The `git checkout` line prints a long note about a "detached HEAD". That is normal. Go on to the next line.
- The `git apply` line expects the patch in your Downloads folder. If you saved it somewhere else, change that part.
- The `basicswap-prepare` line downloads FierCoin, checks your signature, and sets up a FierCoin wallet inside BasicSwap. It also prints **recovery words**, under the heading "Save your particl wallet recovery phrase". These words are for all your BasicSwap wallets, FierCoin's too. Write them down on paper and keep them safe: they are the only way to get the wallets back.
- The last line keeps running. Leave that window open. After a few minutes, open `http://localhost:12700` in a browser on the same computer.
- To stop BasicSwap, click in that window and press Ctrl+C.
- To start it again later, open a terminal and type these three lines:

  ```
  export SWAP_DATADIR=$HOME/coinswaps
  . $SWAP_DATADIR/venv/bin/activate
  basicswap-run --datadir=$SWAP_DATADIR
  ```

If you already set FierCoin up in BasicSwap with an earlier copy of this kit, change two settings by hand and install the new patch. Stop BasicSwap first. Then open BasicSwap's data folder. With the old steps it is `.basicswap` in your home folder. It is hidden: press Ctrl+H in the file manager to see it.

1. Open `basicswap.json` and find the line `"fiercoin": {`. Look at the lines after it, up to the next `}`. If one of them is an `"override_feerate"` line, leave the file as it is. If not, add the line `"override_feerate": 0.0001,` directly under `"fiercoin": {`.
2. If there is a `fiercoin` folder with a `fiercoin.conf` file in it, open that file and add the line `upnp=0` at the end.

3. Install the new patch. It has all the code fixes, including the quiet-network fix (see "What the testing and the review caught" below). If an older `basicswap-fiercoin.patch` is still in your Downloads folder, delete it, then download the new one as described above. Open a terminal set up the same way as the first time (if you used a Python venv then, turn it on again first), and type these lines one at a time:

   ```
   git clone https://github.com/basicswap/basicswap.git basicswap-new
   cd basicswap-new
   git checkout v0.19.6
   git apply ~/Downloads/basicswap-fiercoin.patch
   pip3 install -r requirements.txt --require-hashes && pip3 install .
   ```

   Don't run `basicswap-prepare` again: your wallets and settings stay where they are.

Then start BasicSwap again the way you did before. With the old steps that is `basicswap-run`, with no `--datadir`. The start lines above are only for the new `coinswaps` folder. Step 1 makes your swap fee match everyone else's: two people can only swap when their apps use the same one. Step 2 stops FierCoin from opening a port on your router.

## Settings used for FierCoin

| Setting | Value |
|---|---|
| Ticker | FIRC |
| Coin ID in BasicSwap | 22 |
| Address start | `F…` (classic) or `firc1…` (bech32) |
| Block time | 2.5 minutes planned. So far blocks have come about every 4.5 to 6 minutes on average |
| Confirmations before a swap moves on | 6 (about 15 minutes at the planned block time, about half an hour at the speed so far) |
| Swap types | Secret-hash (HTLC) and adaptor-signature |
| SegWit and Taproot | On |
| MWEB | Off (never active on FierCoin) |
| Network port | 29333 |
| Opening the port on your router by itself (UPnP) | Off inside BasicSwap. Your home-node kit is not changed. |
| Network fee for swaps | One fixed, small rate: 0.0001 FIRC per 1,000 bytes (the wallet's normal minimum). |
| Price | None yet. No price website lists FIRC, so BasicSwap shows no dollar value for it. |

**Why the fee is fixed.** Before a swap, the two apps check that the other side's network fee looks sensible. Normally each app asks its own FierCoin node to guess a fee. On a quiet network like FierCoin's, some nodes can make a guess and some can't, and then the two apps disagree and refuse the swap ("fee rate too high"). The testing caught exactly this. With one fixed fee, every app uses the same number, so that can't happen. BasicSwap does the same for its own coin, Particl.

## Test results (December 14 and 15, 2026, on Linux, with version 0.21.4.4)

![FierCoin on BasicSwap's Wallets page](basicswap-wallets.png)

*FierCoin on BasicSwap's Wallets page (test network, December 12, version 0.21.4.3).*

Every automatic check BasicSwap runs on a change like this one was run here first, plus the big FierCoin test.

| What was checked | Result |
|---|---|
| Code style (BasicSwap's 3 style tools) | Clean |
| BasicSwap's quick tests | 361 of 361 pass, and 69 of 69 messaging tests |
| BasicSwap's setup test | 3 of 3 pass |
| BasicSwap's Bitcoin and Monero swap tests (the 3 groups that run on every change) | 4 of 4, 3 of 3 and 1 of 1 pass. The middle group failed once in four runs, on a timing problem in BasicSwap's own code (see below) |
| BasicSwap's browser tests (the Settings, Offers and Wallets pages, in Firefox) | All 3 pass |
| FierCoin ↔ Bitcoin swaps, the exact test BasicSwap runs for a new coin | 5 pass, 2 skipped (those two need an Ethereum-type coin). Run four times: FierCoin → Bitcoin three times and Bitcoin → FierCoin once |
| The big FierCoin test (72 tests: swaps with Monero, Particl and Bitcoin in both directions, refunds when one side stops, cheating attempts, wallet features) | 69 pass, 3 skipped on purpose (the test file says why for each). One part was run twice: the first time, two tests in it failed on a timing problem in BasicSwap's own code (see below) |
| Download and signature check | Pass. BasicSwap downloaded version 0.21.4.4 from this repository's main branch, found its checksum in your signed list, and confirmed the signature is from the FierCoin Releases key |
| Setting up FierCoin on the real network (the `basicswap-prepare` line from "Try it yourself") | Pass. It downloaded FierCoin, checked your signature, created the FierCoin wallet, and FierCoin's settings file has the router setting off. The install lines before it were not run as written, and BasicSwap was not started on the real network |

The quiet-network fix (below) came last. After it, the code style check, the quick tests, the FierCoin → Bitcoin test (with the download and signature check) and the real-network setup were run again, and they passed. The setup test, the Bitcoin and Monero swap tests and the browser tests don't use FierCoin. The big FierCoin test and the Bitcoin → FierCoin run use a private test network, where the fix changes nothing.

Not tested: Windows and Mac (there are no FierCoin files for them in this kit yet), and the Raspberry Pi files inside BasicSwap. The Raspberry Pi programs were only started in an emulator.

**What the testing and the review caught, and what was done about it:**

- *Two apps could refuse to swap with each other* ("fee rate too high"). Fixed with the one fixed fee described above.
- *FierCoin offers could have failed on a quiet network.* Before every offer or bid, BasicSwap asks the FierCoin program whether it is up to date. The program guesses from how long ago the newest block came, and FierCoin's chain is still small, so after about a quarter of an hour without a block it would say it was still catching up. BasicSwap would then refuse to make offers or bids until the next block. Now BasicSwap counts FierCoin as up to date while the FierCoin program knows of no block it is still missing (apart from one that is on its way) and most of its last 11 blocks came in the last 6 hours. After more than 6 hours without any block, that only holds again once 6 new blocks have come; until then it works as before. A FierCoin program that has lost all its connections can't know it is missing blocks, so it still counts as up to date until roughly five and a half hours after its newest block. This was found by reading the code, not in a test run, and a new automatic test checks the fix.
- *One of BasicSwap's shared tests failed by chance, about 1 run in 4.* The test gives a swap only a short time, and waiting for 6 confirmations used almost all of it. In the tests FierCoin now waits for 1 confirmation. For real swaps it stays at 6.
- *FierCoin's private test network used Litecoin's port numbers.* Fixed in version 0.21.4.4 (see above).
- *FierCoin would have asked your router to open a port.* The FierCoin programs do that by themselves, which is right for a home node. People who install a swap app don't expect it, so inside BasicSwap it is now switched off. Your home-node kit still does it.
- *Two tests failed because of how the big test was split up, not because of FierCoin.* The big test takes over two hours in one go, so it runs in six parts. One test checks that a swap is refused when a test wallet doesn't have enough Monero. When its part started with the test just before it, that test paid the wallet 9 Monero, so the swap went through and the test failed. A later test in the same part failed too. With the parts cut in a different place, both pass.
- *Two timing problems in BasicSwap's own code made some test runs fail.* Neither is in the FierCoin part. In one, BasicSwap asked the Bitcoin node whether it was up to date at the very moment the node was adding a block, so it refused to make the offer and no swap started. In the other, one step of a swap happened so fast that a test, which wants to see every step, missed it. That swap still finished fine. The tests passed when run again, and the request explains both to the BasicSwap team.

## How to sign a new release (on your own computer, with Kleopatra)

The checksum list is signed as text ("clear-signed"), the same way Bitcoin Cash does it.

1. In Kleopatra, click **Notepad** (top toolbar).
2. Paste the lines from the new release's `SHA256SUMS` into it.
3. Click the **Recipients** tab. Tick **Sign as** and pick **FierCoin Releases** in the list next to it. Untick every **Encrypt** box.
4. Go back to **Notepad** and click **Sign Notepad**. Type your passphrase.
5. The text now starts with `-----BEGIN PGP SIGNED MESSAGE-----` and shows the checksum lines. Copy all of it.
6. Paste it to Claude. Claude saves it in the release folder as `SHA256SUMS.asc`, checks the signature, and puts it on GitHub.

The public key is `fiercoin-releases.asc`. Never share the **secret** key or its backup, and never type your passphrase anywhere except Kleopatra.
