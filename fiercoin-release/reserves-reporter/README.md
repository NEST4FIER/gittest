# wFIER reserves reporter

Counts the FierCoin at the custody address on this computer's own FierCoin node and calls `reportReserves` on the wFIER token on Base when the number changes. `reporter.py` starts with the rules it keeps.

- **Where it runs:** a home computer with the FierCoin home node (`fiercoin-release/home-node`), for example a Raspberry Pi with a 64-bit system. Never the bridge server: that one holds the minting key.
- **Install or update:** `curl -fsSL https://raw.githubusercontent.com/NEST4FIER/gittest/claude/salon-work-website-95l1m7/fiercoin-release/reserves-reporter/install.sh | sudo bash`, or `sudo bash install.sh` in a copy of this folder. After changing one of the installed files, run `sha256sum reporter.py requirements.lock rpc-allowed.txt > SHA256SUMS`.
- **Look, send nothing:** `wfier-report` · **Diary:** `journalctl -u wfier-reporter -n 30` · **Remove:** `sudo bash install.sh --uninstall`
- **Give it the job:** from the admin wallet, `grantRole(RESERVE_REPORTER_ROLE, <the computer's address>)`, plus a little ETH on Base. **Take it away:** `revokeRole` with the same two values.
- **Daily limit:** 1,000 FIRC in 24 hours, kept low on purpose while FierCoin is young. It is `MAX_RISE_PER_DAY` in `/etc/wfier-reporter/settings`; restart with `sudo systemctl restart wfier-reporter`. A bigger rise waits for a report by hand, and smaller deposits wait with it. Installing again keeps the settings already there.
- **What the contract does not do:** it has no limit on how high a report can be and no expiry date for old reports. The daily limit is in this program only, so it doesn't bind someone who steals the key. That person still can't make wFIER without the minting key as well.

## Tests

- `pytest test_reporter.py`: the rules, no network.
- `integration_test.py GITTEST_CHECKOUT HARDHAT_DIR TOKEN_JSON EXPLORER_BINARY`: two real FierCoin nodes, the real explorer, the real bridge and the real wFIER contract, all on a private copy. `HARDHAT_DIR` is a folder with `test-setup/hardhat.config.js` where you ran `npm i hardhat@2 solc@0.8.28`; `TOKEN_JSON` is what `node compile.js STANDARD_INPUT.json TOKEN_JSON` writes there from the standard input the contract was verified with on BaseScan; `EXPLORER_BINARY` is `go build` of `fiercoin-release/explorer`.
