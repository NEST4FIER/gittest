# Pull request text for BasicSwap

Use this as the title and body of the pull request on
https://github.com/basicswap/basicswap (from the `add-fiercoin` branch, or `basicswap-fiercoin.patch`).

**Before sending:** done. The signed file `release/v0.21.4.4/SHA256SUMS.asc` is on this repository's main branch, where BasicSwap's automatic checks download it from, and the download check from there passed on December 15, 2026.

Only the part below the line goes to BasicSwap: the words after **Title:** are the title, and everything under **Body:** is the text.

---

**Title:** Add FierCoin (FIRC)

**Body:**

Adds FierCoin (FIRC) as a new coin.

FierCoin is a fork of Litecoin Core v0.21.4 with its own chain: Scrypt proof of work, 2.5 minute blocks and an 84,000,000 FIRC maximum supply. SegWit and Taproot are active from the first block. MWEB is never active, so it uses the plain `BTCInterface`, with no MWEB wallet. Addresses start with `F` (P2PKH), `f` (P2SH) or `firc1` (bech32).

Changes:
- `basicswap/interface/firc/`: chain params, interface and prepare module.
- Coin id `FIRC = 22`, wired into `chainparams.py`, `basicswap.py` and `bin/prepare.py`.
- `basicswap/pgp/keys/fiercoin_nest4fier.pgp`: the release signing key, fingerprint `A788 AC66 A0EB A187 FF95 0AD7 9AA6 9F24 0069 FD32`.
- `FIRCInterface.getBlockchainInfo` reports `verificationprogress` as 1.0 while the node is out of initial block download, at most one header ahead and the median time of its last 11 blocks is under 6 hours old. See "Sync check" below.
- Prices: no price source lists FierCoin yet, so its `rate_ids` is empty. `_fetchPricesAndVolumeBackground` now leaves coins without rate ids out of `wanted_coins`. Without that such a coin is never fetched, so every fallback source is tried for it on each fetch, and the fetch raises `No rate for FIRC, retrying …` whenever one of them is rate limited or fails with something other than an HTTP error status, such as a timeout.
- UI: coin icons, and FIRC in `coin-manager.js` (marked `hasPriceSource: false`), `notification-manager.js` and the README coin table. The price chart refresh in `offers-pricechart.js` skips coins marked that way, so it doesn't report FIRC as a failed update. There is no FIRC chart tile.
- Tests: FierCoin in the `test_coins.py` harness (`util/harness.py`, `test_persistent.py`), `extended/test_firc.py`, `test_firc_addresses`, `test_firc_quiet_chain_counts_as_synced` and `test_price_fetch_skips_coins_without_rate_ids` in `test_other.py` and `FIRCInterface` in its existing `test_lock_spend_pays_every_swap_dest_a_coin_accepts`, FierCoin in the coin list of `extended/test_wallet_encryption.py`, and `firc` entries in `ci.yml` and `test_coins.yml`.

Releases: `basicswap-prepare` downloads `fiercoin-<version>-<arch>-linux-gnu.tar.gz` and a clear-signed `SHA256SUMS.asc` from `https://raw.githubusercontent.com/NEST4FIER/gittest/HEAD/fiercoin-release/swap/release/v<version>/`, which is the default branch of https://github.com/NEST4FIER/gittest (`FIRC_RELEASE_URL` overrides the address). It checks that the archive's hash is in the signed text and that the signature is by the key above, the same way as for Bitcoin Cash.

Platforms: there are builds for Linux x86_64 and aarch64 only (glibc 2.31 or newer). On Windows, macOS and 32-bit ARM Linux, `basicswap-prepare --withcoins=fiercoin` stops with `No FierCoin release for win64, releases are built for x86_64-linux-gnu, aarch64-linux-gnu` (`osx64` or `arm-linux-gnueabihf` in place of `win64`).

Source: Litecoin Core v0.21.4 plus the eight patches in https://github.com/NEST4FIER/gittest/tree/HEAD/fiercoin-release. `BUILD-NOTES.md` there has the build steps and the `git write-tree` hash of the patched source.

Ports: the daemon's defaults are P2P 29333 and RPC 29332 on mainnet, 29444 and 29443 on regtest. BasicSwap's default `rpcport` for it is 19820. No other coin in BasicSwap uses any of these. The config segment sets `port`, as for Namecoin and Bitcoin Cash.

Regtest: blocks can't be mined past MWEB's regtest activation height (432) without a peg-in, so the prepare module writes `vbparams=mweb:-2:0` for regtest only, matching mainnet where MWEB is never active.

UPnP: the release binaries are the project's portable node builds, which are configured with `--enable-upnp-default`, so the prepare module writes `upnp=0` to `fiercoin.conf`.

Fees: the config segment sets `override_feerate` to 0.0001, the wallet's default `mintxfee`, the way Particl's sets 0.002. FierCoin has little traffic, so `estimatesmartfee` only has an answer on the nodes that happened to see enough transactions. Nodes with an estimate and nodes without one then refuse each other's rates in `validateFeeRate` ("Fee rate too low" or "Fee rate too high"). I hit this in `test_firc.py`: after the wallet tests, node 0's `estimatesmartfee` briefly returned 0.01, from wallet transactions that had paid the test nodes' `fallbackfee`, and the other nodes refused to bid on its offers.

Sync check: `checkCoinsReady` refuses offers, bids and bid accepts while `round(verificationprogress, 3)` is below 1.0. The FierCoin node estimates that value from the time since its newest block and the chain's average transaction rate, and the chain is small: mainnet `chainTxData` has 5,538 transactions at 0.0037 a second. So the value rounds below 1.000 once the newest block is older than about 0.14 seconds per transaction in the chain, which is about 12.5 minutes at 5,538 transactions and grows with the chain. Mainnet blocks have come about 6 minutes apart on average, so FIRC offers and bids would fail with "chain is still syncing" whenever the network had been quiet for a while, until the next block. `FIRCInterface.getBlockchainInfo` therefore reports 1.0 while `initialblockdownload` is false, `headers` is at most one more than `blocks` and `mediantime` is less than 6 hours old. Otherwise it passes the node's own value through, so a node in initial block download, a node with headers for two or more blocks it hasn't connected, or a node whose `mediantime` is 6 or more hours old is refused as soon as that value rounds below 1.000. The override only sees that a node is behind through `headers` and `initialblockdownload`, so a node with no peers, or one that has just restarted and not yet heard of newer blocks, counts as synced until its `mediantime` is 6 hours old: about 5.5 hours after its newest block when blocks come 6 minutes apart. Litecoin's own estimate has the same blind spot for longer: with its `chainTxData` (283,070,164 transactions at 2.14 a second) it rounds to 1.000 for over 18 hours after the newest block. On regtest FierCoin's `chainTxData` is empty and the value is always 1.0, so the tests here can't show the problem. It is worked out from the node's source (`GuessVerificationProgress` and `chainparams.cpp`), and `test_firc_quiet_chain_counts_as_synced` checks the override. If you'd rather handle this in `checkCoinsReady` for all coins, I'll drop the override.

Testing, on Linux x86_64, with the 0.21.4.4 release and Python 3.14.

The jobs `ci.yml` runs for this change:
- `lint`: `flake8`, `codespell` and `black --check` are clean.
- `test_other`: 361 passed. `test_nostr`: 69 passed.
- `test_prepare`: 3 passed.
- `test_xmr`: 4 passed. `test_batched_bids`: 3 passed (one run of four failed on the first race in the notes; all four ran earlier versions of this change, which are the same code for this job, and one used Python 3.13). `test_encrypted_xmr_reload`: 1 passed.
- `selenium`: `test_settings.py`, `test_swap_direction.py` and `test_wallets.py` pass with headless Firefox. `test_settings.py` skipped its Monero settings part ("Monero settings not accessible"), which it treats as optional.
- `test_coins (test_firc)`: 5 passed and 2 skipped (`test_07` and `test_08` need an EVM coin). The job's `basicswap-prepare --preparebinonly --withcoins=fiercoin` step downloaded the release, found the archive's hash in the signed text and verified the signature, and the tests ran on the files from that step, without `SKIP_GPG_VALIDATION`. With Bitcoin as coin A, which `ci.yml` doesn't run, 5 passed and 2 skipped too, before the override. That run downloaded the same signed files from another branch of NEST4FIER/gittest, set with `FIRC_RELEASE_URL`.

The `getBlockchainInfo` override came last. `lint`, `test_other`, `test_nostr` and `test_coins (test_firc)` ran again after it, and so did the last two items below. The other jobs don't load FierCoin.

Not part of CI:
- `extended/test_firc.py`: 69 passed and 3 skipped, of 72, before the override, which changes nothing on regtest. The skipped tests are `test_001_nested_segwit`, `test_013_descriptor_wallet` and `test_11_fee_validation`, and the file says why. I ran it in six `-k` parts, each in a fresh session, because one session takes over two hours and Particl's regtest blocks slow down after about 40 minutes. One part ends with `test_08_insufficient_funds` and the next starts with `test_08_insufficient_funds_rev`: in a session that starts with the first, its swap pays node 2 the 9 XMR that the second expects it not to have. The part with `test_02_sh_part_coin` and `test_03_sh_coin_part` ran twice: the first time both failed on the second race in the notes.
- `extended/test_wallet_encryption.py::Test::test_coins_list`: passed.
- `basicswap-prepare --datadir=<new dir> --withcoins=fiercoin` on mainnet: downloads and verifies the release, writes `fiercoin.conf` and creates the wallet.

Not run: the aarch64 build under BasicSwap (its programs were only started under qemu), Windows, macOS, and BasicSwap on mainnet past `basicswap-prepare`.

Notes:
- FierCoin is a young network with few nodes and little hashrate, so `blocks_confirmed` is 6. Happy to wait, or to keep it as an optional coin, until you're comfortable with it.
- The `test_coins.py` harness sets FierCoin's `blocks_confirmed` to 1. With 6, the follower in `test_03_follower_recover_a_lock_tx` sends the coin B lock about when the 12 block coin A lock runs out. It failed that way in one of four runs here, and the two passing runs I checked had 5 seconds to spare. The test is tight the other way round too: with Bitcoin as coin A it failed once when the 12 blocks came in 20 seconds, before the follower had sent the coin B lock.
- Two races in existing code failed tests here. Neither involves FierCoin code, so this change leaves them alone:
  - `checkCoinsReady` raises unless `round(verificationprogress, 3)` is 1.0. With Bitcoin Core 31.3 on regtest, a node that has accepted a block's header but not yet connected the block reports less than that while the chain is small: with the tip at 503 and 509 transactions it rounds to 0.999. In the failed run of `test_20_multi_offer_batched_btc`, node 0's `postOffer` queried the mining node while it was generating block 504 and got "Bitcoin chain is still syncing, currently at 0.999".
  - `run_test_success_path` in `test_dcr.py` compares the bidder's states exactly. The bidder records "PTX Confirmed" and "Bid Participating" only from a check that finds the participate output confirmed, and `gettxout` returns nothing for it once the offerer's redeem has spent it, even from the mempool. When the redeem lands between two of the bidder's checks, the history skips both states, though the swap completes. This failed `test_02_sh_part_coin` in 2 of 8 runs and `test_03_sh_coin_part` in 2 of 7, all on earlier versions of this change. Two of those runs were of the version just before the override, with Python 3.14, and both tests failed in one of them; the others used Python 3.13, four of them with the 0.21.4.3 release. In `test_03` the participate tx is on Particl, and `test_nmc.py` makes the same check.
- Prepared with the help of an AI coding assistant (Claude Code).
