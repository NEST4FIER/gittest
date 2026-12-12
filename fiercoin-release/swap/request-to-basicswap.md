# Pull request text for BasicSwap

Use this as the title and body when opening a pull request on
https://github.com/basicswap/basicswap with `basicswap-fiercoin.patch`.

---

**Title:** Add FierCoin (FIRC)

**Body:**

This adds FierCoin (FIRC) as a coin.

FierCoin is a Litecoin Core 0.21.4 fork with its own chain: Scrypt proof of work, 2.5 minute blocks, 84M max supply. MWEB is never active, so it uses the plain `BTCInterface` (no MWEB wallet), the same way Namecoin does.

What's included:
- `basicswap/interface/firc/` – chainparams, interface and prepare module
- Coin id `FIRC = 22`, wired into `chainparams.py`, `basicswap.py` and `bin/prepare.py`
- Coin icon and entries in `coin-manager.js` and `offers.html`
- `tests/basicswap/extended/test_firc.py` – regtest swaps against PART and BTC (secret-hash success, bad PTX, ITX refund; adaptor-signature both directions)

Releases are published at https://github.com/NEST4FIER/gittest/releases with `SHA256SUMS` and a detached signature (`SHA256SUMS.sig`).

Source: https://github.com/NEST4FIER/gittest/tree/claude/salon-work-website-95l1m7/fiercoin-release

Honest note: FierCoin is a young network with few nodes. Happy to wait, or to keep this as an optional coin, until you're comfortable with its size.
