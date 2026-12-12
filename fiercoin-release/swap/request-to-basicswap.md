# Pull request text for BasicSwap

Use this as the title and body of the pull request on
https://github.com/basicswap/basicswap (from the `add-fiercoin` branch, or `basicswap-fiercoin.patch`).

---

**Title:** Add FierCoin (FIRC)

**Body:**

Adds FierCoin (FIRC) as a new coin.

FierCoin is Litecoin Core v0.21.4 with its own chain: Scrypt proof of work, 2.5 minute blocks and an 84,000,000 FIRC maximum supply. MWEB is never active, so it uses the plain `BTCInterface` (no MWEB wallet), like Namecoin. Taproot isn't available, so `supportsTaproot()` returns False. Addresses start with `F` (P2PKH) or `firc1` (bech32).

Changes:
- `basicswap/interface/firc/`: chain params, interface and prepare module.
- Coin id `FIRC = 22`, wired into `chainparams.py`, `basicswap.py` and `bin/prepare.py`.
- `basicswap/pgp/keys/fiercoin_nest4fier.pgp`: the release signing key, fingerprint `A788 AC66 A0EB A187 FF95 0AD7 9AA6 9F24 0069 FD32`.
- UI: coin icons, and FIRC in `coin-manager.js`, `notification-manager.js`, `offers.html` and the README coin table.
- Tests: FierCoin in the `test_coins.py` harness (`util/harness.py`, `test_persistent.py`), `extended/test_firc.py` (regtest secret-hash swaps against PART, adaptor-sig swaps against PART and BTC), `test_firc_addresses` in `test_other.py`, and `firc` entries in `ci.yml` and `test_coins.yml`.

Releases: `basicswap-prepare` downloads `fiercoin-<version>-<arch>-linux-gnu.tar.gz` and a clear-signed `SHA256SUMS.asc` from https://github.com/NEST4FIER/gittest/tree/HEAD/fiercoin-release/swap/release. It checks that the archive's hash is in the signed text and that the signature is by the key above, the same way as for Bitcoin Cash. Builds are Linux x86_64 and aarch64 for now.

Source: Litecoin Core v0.21.4 plus the patches in https://github.com/NEST4FIER/gittest/tree/HEAD/fiercoin-release (see `BUILD-NOTES.md`).

Regtest: blocks can't be mined past MWEB's regtest activation height (432) without a peg-in, so the prepare module writes `vbparams=mweb:-2:0` for regtest only, matching mainnet where MWEB is never active.

Testing, on Linux x86_64:
- `test_coins.py` the way the CI job runs it (`TEST_COINS_LIST=fiercoin,bitcoin`, `TEST_COIN_A=fiercoin`): 5 passed, 2 skipped (`test_07` and `test_08` need an EVM coin).
- The same with the coins the other way round (`TEST_COIN_A=bitcoin`, `TEST_COIN_B=fiercoin`): 5 passed, 2 skipped (the same two).
- `extended/test_firc.py`, secret-hash swaps with PART (success, bad PTX, ITX refund) and adaptor-sig swaps with PART and BTC: 10 passed.
- `test_other.py`: 126 passed.
- `basicswap-prepare --withcoins=fiercoin --preparebinonly` downloads the release, finds its hash in the signed text and verifies the signature with the bundled key.
- black, flake8 and codespell are clean.
- The web UI shows FierCoin with its icon on the Wallets, wallet and Order Book pages.

Notes:
- FierCoin is a young network with few nodes and little hashrate, so `blocks_confirmed` is 6. Happy to wait, or to keep it as an optional coin, until you're comfortable with it.
- Prepared with the help of an AI coding assistant (Claude Code).
