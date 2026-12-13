# Pull request text for BasicSwap

Use this as the title and body of the pull request on
https://github.com/basicswap/basicswap (from the `add-fiercoin` branch, or `basicswap-fiercoin.patch`).

**Before sending:** the signed file `release/v0.21.4.4/SHA256SUMS.asc` has to be on this repository's main branch, because BasicSwap's automatic checks download it from there. Ask Claude to run the final download check first.

---

**Title:** Add FierCoin (FIRC)

**Body:**

Adds FierCoin (FIRC) as a new coin.

FierCoin is a fork of Litecoin Core v0.21.4 with its own chain: Scrypt proof of work, 2.5 minute blocks and an 84,000,000 FIRC maximum supply. SegWit and Taproot are active from the first block. MWEB is never active, so it uses the plain `BTCInterface`, with no MWEB wallet. Addresses start with `F` (P2PKH), `f` (P2SH) or `firc1` (bech32).

Changes:
- `basicswap/interface/firc/`: chain params, interface and prepare module.
- Coin id `FIRC = 22`, wired into `chainparams.py`, `basicswap.py` and `bin/prepare.py`.
- `basicswap/pgp/keys/fiercoin_nest4fier.pgp`: the release signing key, fingerprint `A788 AC66 A0EB A187 FF95 0AD7 9AA6 9F24 0069 FD32`.
- Prices: no price source lists FierCoin yet, so its `rate_ids` is empty. `_fetchPricesAndVolumeBackground` now leaves coins without rate ids out of `wanted_coins`. Without that such a coin is never fetched, so every fallback source is tried for it on each fetch, and the fetch raises `No rate for FIRC, retrying …` whenever one of them is rate limited or fails.
- UI: coin icons, and FIRC in `coin-manager.js` (marked `hasPriceSource: false`), `notification-manager.js` and the README coin table. The price chart refresh in `offers-pricechart.js` skips coins marked that way, so it doesn't report FIRC as a failed update. There is no FIRC chart tile.
- Tests: FierCoin in the `test_coins.py` harness (`util/harness.py`, `test_persistent.py`), `extended/test_firc.py`, `test_firc_addresses` and `test_price_fetch_skips_coins_without_rate_ids` in `test_other.py`, FierCoin in the coin list of `extended/test_wallet_encryption.py`, and `firc` entries in `ci.yml` and `test_coins.yml`.

Releases: `basicswap-prepare` downloads `fiercoin-<version>-<arch>-linux-gnu.tar.gz` and a clear-signed `SHA256SUMS.asc` from https://github.com/NEST4FIER/gittest/tree/HEAD/fiercoin-release/swap/release. It checks that the archive's hash is in the signed text and that the signature is by the key above, the same way as for Bitcoin Cash.

Platforms: there are builds for Linux x86_64 and aarch64 only (glibc 2.31 or newer). On Windows and macOS `basicswap-prepare --withcoins=fiercoin` stops with "No FierCoin release for <arch>".

Source: Litecoin Core v0.21.4 plus the eight patches in https://github.com/NEST4FIER/gittest/tree/HEAD/fiercoin-release. `BUILD-NOTES.md` there has the build steps and the `git write-tree` hash of the patched source.

Ports: P2P 29333 and RPC 29332 on mainnet, 29444 and 29443 on regtest. No other coin in BasicSwap uses them. The config segment sets `port`, as for Namecoin and Bitcoin Cash.

Regtest: blocks can't be mined past MWEB's regtest activation height (432) without a peg-in, so the prepare module writes `vbparams=mweb:-2:0` for regtest only, matching mainnet where MWEB is never active.

Fees: the config segment sets `override_feerate` to 0.0001, the wallet's default `mintxfee`, the way Particl's sets 0.002. FierCoin has little traffic, so `estimatesmartfee` only has an answer on the nodes that happened to see enough transactions. Those nodes and the rest then refuse each other's rates in `validateFeeRate` ("Fee rate too high"). I hit this in `test_firc.py`: after the wallet tests `estimatesmartfee` briefly returned the test nodes' `fallbackfee` on node 0 only, and the other nodes refused its offers.

Testing, on Linux x86_64, with the 0.21.4.4 release.

The jobs `ci.yml` runs for this change, with Python 3.14:
- `lint`: `flake8`, `codespell` and `black --check` are clean.
- `test_other`: 360 passed. `test_nostr`: 69 passed.
- `test_prepare`: [pending] passed.
- `test_xmr`: [pending] passed. `test_batched_bids`: [pending] passed. `test_encrypted_xmr_reload`: [pending] passed.
- `selenium`: [pending]. I ran the three scripts with headless Chrome instead of Firefox.
- `test_coins (test_firc)`: [pending]. On Python 3.13: 5 passed and 2 skipped (`test_07` and `test_08` need an EVM coin) in two runs, and the same in one run with Bitcoin as coin A.
- The `basicswap-prepare --preparebinonly --withcoins=fiercoin` step of that job downloads the release, finds its hash in the signed text and verifies the signature. [pending: one `test_coins.py` run on the files from that step, without `SKIP_GPG_VALIDATION`. The runs above used a local copy of the release files, with `SKIP_GPG_VALIDATION=1`.]

With Python 3.13:
- `extended/test_firc.py`: [pending] of 72. The skipped tests are `test_001_nested_segwit`, `test_013_descriptor_wallet` and `test_11_fee_validation`, and the file says why. I ran it in six `-k` parts, each in a fresh session, because one session takes over two hours and Particl's regtest blocks slow down after about 40 minutes.
- `extended/test_wallet_encryption.py::Test::test_coins_list`: passed.

Not run: Windows and macOS.

Notes:
- FierCoin is a young network with few nodes and little hashrate, so `blocks_confirmed` is 6. Happy to wait, or to keep it as an optional coin, until you're comfortable with it.
- The `test_coins.py` harness sets FierCoin's `blocks_confirmed` to 1. With 6, the follower in `test_03_follower_recover_a_lock_tx` sends the coin B lock about when the 12 block coin A lock runs out. It failed that way in one of four runs here, and the passing runs I checked had 5 seconds to spare.
- Prepared with the help of an AI coding assistant (Claude Code).
