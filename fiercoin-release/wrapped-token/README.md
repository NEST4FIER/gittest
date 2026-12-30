# Wrapped FierCoin (wFIERC)

A custodial 1:1 BEP-20 token on BNB Smart Chain backed by native FierCoin (FIRC).
Similar in design to WBTC: a single custodian (you) holds the locked FIRC and a bridge service mints and burns the token on demand.

| Item | Value |
|------|-------|
| Contract | `0x80dF93531922dc14e9cb1C8197c112A73D8fb0E0` on BNB Smart Chain (chain ID 56) |
| Custodian FierCoin address | `firc1ql00f5dqvxenlrlelme62q3pglerff2yy3mncyp` |
| Name / symbol / decimals | Wrapped FierCoin / WFIRC / 8 (same as FIRC) |

> **Moving to the new WrappedFierCoin (wFIER) contract.** `bridge/bridge.py` and `fiercoin-site/wrap.html` now work
> with the new contract (`WrappedFierCoin.sol`), not the WFIRC contract described below. What changed:
>
> - **Mint:** the bridge calls `wrap(to, amount, depositId)`, where `depositId = depositIdFor(txid, 0)` (keccak256 of
>   the deposit txid, as shown by fiercoind, and output 0). The contract refuses a second mint of the same id.
> - **Reserves:** the contract mints only while `totalSupply + amount <= reportedReserves`. Someone with
>   `RESERVE_REPORTER_ROLE` has to call `reportReserves` with what the custodian address holds; until then the bridge
>   logs `WAITING FOR A RESERVES REPORT` and mints nothing. Keep that role in a separate wallet, off the server: the
>   bridge warns if its own key holds it (or the admin role).
> - **Unwrap:** users call `redeem(amount, fierAddress)`; the bridge reads `RedemptionRequested` events. Payouts are
>   still listed for you to pay by hand, as before.
> - **State file:** a state file now records which token contract it belongs to. The bridge refuses an old WFIRC state
>   file. Keep the old one with the old bridge, and make a new one for the new token: set `STATE_FILE` and
>   `PENDING_FILE` to new paths and run `--init-state`.
> - **Custodian address:** if the old WFIRC and the new token share the custodian address, the FIRC behind the old
>   tokens looks spare to the new bridge. Use a new custodian address for the new token, or unwrap all old WFIRC
>   through the old bridge first. `--init-state` warns when the address already holds FIRC.
> - **Website:** `wrap.html` sends nothing until `WFIRC_CONTRACT` (and `contractAddress`) are set to the new
>   contract's address after it is deployed.
>
> The sections below still describe the old WFIRC contract's functions and events.

---

## Architecture

```
WRAP  (FIRC → WFIRC)
  On the website's wrap page the user gives their BSC address first
  and is given an exact amount to send (a tag in the last six decimals)
        │
  User sends exactly that amount of FIRC to the custodian address
        │
  The explorer matches the payment to the request by its amount and adds
  "<deposit txid>": "<that BSC address>" to wrap-pending.json
        │
  Bridge reads the deposit from fiercoind (gettransaction), ≥6 confirmations
        │
  Bridge saves the signed mint in its state file, then broadcasts it
        │
  WFIRC.mint(evmAddr, depositAmount, depositTxid) on BNB Smart Chain
        │
  WFIRC arrives in MetaMask

UNWRAP (WFIRC → FIRC)
  User calls WFIRC.burn(amount, fiercoinAddr)
        │
  Unwrapped event, final on BSC
        │
  Bridge scans logs in chunks and lists the burn as a payout due
        │
  You send the FIRC from the wallet that holds the custodian key
  (change back to the custodian address), then run --mark-paid
        │
  FIRC arrives in the native wallet
```

The custodian key never has to be on the bridge server.

---

## Repository Layout

```
wrapped-token/
  contracts/
    WFIRC.sol             # BEP-20 + AccessControl (OpenZeppelin 5.x)
  scripts/
    deploy.js             # Hardhat deploy script
  test/
    wfirc.test.js         # contract unit tests
  bridge/
    bridge.py             # bridge service
    fix_double_mint.py    # one-time repair after the December 2026 double mint
    test_bridge.py        # bridge tests (a fake chain, no server needed)
    requirements.txt
  hardhat.config.js
  package.json
  README.md               # this file
```

---

## Smart Contract

### Roles

| Role | Holder | Purpose |
|------|--------|---------|
| `DEFAULT_ADMIN_ROLE` | owner account (kept in MetaMask, never on the server) | Grant and revoke roles, change the custodian address |
| `MINTER_ROLE` | bridge wallet (its key is on the server) | Call `mint()` |

Keep the two apart: if the server is ever compromised, the owner can still revoke the bridge wallet.

### Key Functions

```solidity
// Bridge only: mint WFIRC after a FIRC deposit is confirmed
function mint(address to, uint256 amount, string calldata fromFirc)
    external onlyRole(MINTER_ROLE);

// Anyone: burn their own WFIRC; the bridge then releases FIRC
function burn(uint256 amount, string calldata destFiercoinAddr) external;

// Admin: update the custodian FierCoin address (informational)
function setCustodianAddr(string calldata newAddr)
    external onlyRole(DEFAULT_ADMIN_ROLE);
```

### Events

```solidity
event Wrapped(address indexed evmAddr, string fiercoinAddr, uint256 amount);
event Unwrapped(address indexed evmAddr, string fiercoinAddr, uint256 amount);
```

The bridge puts the FierCoin deposit txid in `Wrapped.fiercoinAddr`, so every mint can be matched to its deposit on-chain. (The first three mints, made by the old bridge, carry the custodian address there instead.)

---

## Bridge

### Safety rules

- **A deposit is minted at most once.** Each mint is saved to the state file, signed transaction included, before it is broadcast. After a crash or restart the bridge re-sends that same transaction (same nonce, so it can land only once) instead of minting again. If it is still not mined after 10 minutes, or BSC calls its gas price too low, the bridge signs the same mint again with the same nonce and a higher gas price (up to `MAX_GAS_PRICE`); only one of them can be mined. If the nonce was used and neither a receipt nor a `Wrapped` event sent with the bridge's key shows the mint, the bridge stops minting and logs `CHECK BY HAND`.
- **The exact deposit is minted.** The amount comes from that transaction's outputs to the custodian address, not from the address's running total.
- **Every mint is checked, before the bridge mints.** Each poll the bridge first reads every `Wrapped` event on the contract up to the newest final block and compares it with the mints it sent itself; it sends a mint only while that check is up to date. A mint from anywhere else means someone else can mint: it logs `WFIRC MINTED OUTSIDE THIS BRIDGE`, sends no more mints, and holds the payouts and refunds of burns after it until you deal with it (see *When something goes wrong*). Holds follow the order of the chain, whatever order the bridge or `--scan-tx` read the burns and mints in. A mint sent with the bridge's own key that is exactly the mint of a registered, confirmed deposit the state file has not recorded (an older backup of the state file was put back, or a second copy of the bridge ran) is recorded as the bridge's own, with a warning. A mint from any other key that is exactly the mint of a registered deposit, to the address it is registered to, records that deposit as minted, so it is never minted twice, and is reported as `MINT OUTSIDE THIS BRIDGE` (no WFIRC is left without FIRC, but that key can mint). One that names a deposit and its amount but goes to another address is treated as WFIRC without FIRC behind it, whoever sent it; the deposit is still minted to its registered address (unless you confirm with `--mint-is-deposit` that the address really is the depositor's). If fiercoind or BSC cannot answer while a mint is checked, the bridge reads it again next poll rather than guess.
- **Never more WFIRC than FIRC.** The FIRC held for WFIRC is the custodian address's balance less deposits not yet minted. WFIRC supply plus everything owed for burns (every payout listed, whether due, being checked or on hold, and the refunds of burns that could not be paid out) must never be more than that. Payouts are released oldest burn first, and only while the FIRC held covers them; from the first one it does not cover, all later ones wait on hold with `DO NOT PAY`, so a later burn never jumps ahead of an earlier one. While the peg is short the bridge also logs `REFUSING to mint` / `PEG BROKEN` and sends no mints. Holds for this reason lift by themselves, oldest first, once the numbers add up again; so do holds because a payment may already have paid the burn, once that payment is recorded for another burn. Holds for any other reason wait for you, and their FIRC stays set aside.
- **A payout is announced only once it is saved and checked.** Burns are recorded first, then checked against the peg and against the custodian address's payments when the scan has caught up, and only then logged as `PAYOUT DUE`. The payments are trusted only from a fiercoind that has caught up with the network: not syncing or rescanning, connected to at least one other FierCoin node, its newest block less than 6 hours old (with an older one, FierCoin Core asks only one of its peers for new blocks, and that peer may itself be behind), no connected node that said it had more blocks than fiercoind has until fiercoind has had that node's headers, and fiercoind started at least 10 minutes ago (`FIERCOIN_SETTLE_SECONDS`), because a server put back from a snapshot starts behind and would not see a payment made since. Until then nothing new is announced, and `--dry-run` says `fiercoind is not up to date` and marks payouts already due `NOT CHECKED … DO NOT PAY YET`. The mint check waits the same way before it calls a mint that names a deposit fiercoind does not know an outside mint. Once the payments can be checked again, the log says so.
- **One bridge at a time.** The bridge holds a lock beside its state file; a second copy, or a state command while the bridge runs, stops with "Another bridge process is using …". If the state file cannot be saved, the bridge stops at once. A second copy with the same key but its own state file still does not mint a deposit twice: before each mint the bridge looks on BSC for a mint of that deposit, and while the bridge wallet has used nonces this bridge did not use itself, it sends no mint until its mint check has read every block those transactions can be in (the other copy's mint is then recorded as its own). It logs that the wallet sent transactions it did not send; if you did not send them and no second copy runs, the key is in someone else's hands.
- **No state file, no start.** Without its state file the bridge would mint every past deposit again, so it refuses to run until you create one with `--init-state`, which records every deposit already confirmed as minted. `--init-state` refuses if a state file already exists, while fiercoind is syncing or rescanning, if its wallet does not watch the custodian address, if WFIRC exists but no deposits are found, or if WFIRC supply is more than the custodian address holds. Mints are checked from the block after the one where the state file was created.
- **Burns are listed, not paid automatically.** Each final burn becomes a `PAYOUT DUE` line. Burns below `MIN_UNWRAP_SATS`, to invalid addresses, or with an unreadable address are recorded under `rejected_unwraps` and never retried; their FIRC stays set aside for a refund by hand until you record one (`--mark-refunded`) or decide against it (`--reject-payout`). Such a refund is held (`DO NOT REFUND`) when the burn comes after WFIRC minted outside the bridge. Burns under 0.001 FIRC are only counted. A burn naming the custodian address only destroys WFIRC; it is recorded too.

### Install

```bash
cd bridge
python3 -m venv /opt/bridge-venv
/opt/bridge-venv/bin/pip install -r requirements.txt
```

To run the bridge's tests (on any computer; they use a fake chain and change nothing):

```bash
/opt/bridge-venv/bin/pip install pytest
/opt/bridge-venv/bin/python3 -m pytest -q test_bridge.py
```

The FierCoin node needs a wallet watching the custodian address:

```bash
fiercoin-cli createwallet "bridge"
fiercoin-cli importaddress firc1ql00f5dqvxenlrlelme62q3pglerff2yy3mncyp "" true
echo 'wallet=bridge' >> ~/.fiercoin/fiercoin.conf
```

The bridge only watches that address. Keep the custodian key in your own wallet and pay burns from there.

### Configure

Put the settings in `/etc/fiercoin-bridge.env` (mode 600):

| Variable | Required | Default | Description |
|----------|----------|---------|-------------|
| `CUSTODIAN_FIRC_ADDR` | Yes | — | FierCoin address users send FIRC to |
| `WFIRC_CONTRACT_ADDRESS` | Yes | — | WFIRC contract on BNB Smart Chain |
| `BRIDGE_EVM_KEY` | Yes | — | Private key of the bridge wallet (holds `MINTER_ROLE`) |
| `BSC_RPC_URL` | No | `https://bsc-rpc.publicnode.com` | BSC JSON-RPC endpoint. It must answer `eth_getLogs`; the `bsc-dataseed` nodes do not |
| `BSC_CHAIN_ID` | No | `56` | The bridge stops if the RPC is on another chain |
| `FIERCOIN_RPC_URL` | No | `http://127.0.0.1:29332` | fiercoind RPC URL |
| `FIERCOIN_WALLET` | No | — | fiercoind wallet that watches the custodian address (for example `bridge`). Needed when more than one wallet is loaded |
| `FIERCOIN_RPC_USER` | No | `fiercoin` | fiercoind RPC user |
| `FIERCOIN_RPC_PASS` | No | — | fiercoind RPC password |
| `CONFIRM_MIN` | No | `6` | FierCoin confirmations before minting |
| `POLL_INTERVAL` | No | `30` | Seconds between polls |
| `STATE_FILE` | No | `bridge-state.json` next to `bridge.py` | Bridge state |
| `PENDING_FILE` | No | `wrap-pending.json` next to `bridge.py` | Deposit txid → EVM address map. The explorer adds website wraps to it: use the same full path for both (see *Explorer*) |
| `MAX_LOG_RANGE` | No | `2000` | Most BSC blocks per `eth_getLogs` call (on Base: `10000` with Infura, `100` with Base's own public server; see *On Base*) |
| `UNWRAP_CONFIRMATIONS` | No | `15` | BSC blocks behind the head treated as final when the RPC has no `finalized` tag |
| `MIN_UNWRAP_SATS` | No | `10000000` | Smallest burn listed for payout (0.1 FIRC) |
| `MAX_GAS_PRICE` | No | `5000000000` | Highest gas price, in wei (5 gwei), a stuck mint is signed again with |
| `FIERCOIN_SETTLE_SECONDS` | No | `600` | Seconds since fiercoind started before the bridge trusts its list of the custodian address's payments |
| `FIERCOIN_MIN_PEERS` | No | `1` | Other FierCoin nodes fiercoind must be connected to before the bridge trusts that list. Leave it at 1 on the real server (your own FierCoin wallet, on a PC or phone, counts as one); `0` is only for a private test network |

#### On Base

The variable names still say BSC, but the bridge works on any EVM chain. For the token on Base (chain 8453):

```
BSC_RPC_URL=https://base-mainnet.infura.io/v3/<your Infura key>
BSC_CHAIN_ID=8453
MAX_LOG_RANGE=10000
```

- `BSC_RPC_URL`: Infura is what the real bridge uses. Without an Infura key, use `https://mainnet.base.org` (Base's own public server) with `MAX_LOG_RANGE=100`, not `https://base-rpc.publicnode.com`. PublicNode passes each question to one of several copies of the chain, and on 22 December 2026 they disagreed about the newest final block: some answers were about 5,000 blocks behind the newest block, others about 262,000 blocks (days) behind. The bridge skips a poll whenever an answer goes back like that (see `The BSC server answered from a copy that is behind` below), so it still works, but it waits more. `mainnet.base.org` gave the same final block every time it was asked. It answers `request limit reached` when asked too often; the bridge just tries again on the next poll.
- `MAX_LOG_RANGE=10000` with Infura: fewer, bigger reads. Infura's free plan allows 500 credits a second and one `eth_getLogs` costs 255, so about two reads a second; above that it answers `429 Too Many Requests` and the bridge tries again on the next poll. Before each mint the bridge reads every block since the last final one, and Base made a block every 0.2 seconds in December 2026, so that was about 5,500 blocks for 18 minutes: 2 reads at `10000`, 7 at `1000` and 57 at `100` (counted with a pretend server that has Infura's limits). Infura has no limit on the number of blocks in a read, only on the events in the answer (10,000) and the time it takes (10 seconds). On 24 December 2026 it answered a 10,000-block read for the wFIER contract from the real server.
- `MAX_LOG_RANGE=100` with `https://mainnet.base.org`: it refuses bigger reads (HTTP 413, "Payload Too Large"). The bridge also splits a read in half when it gets that answer, but a small setting avoids the extra calls.
- Base marks blocks final well behind the newest one, and how far behind varies (on Base Sepolia it was up to about 2.5 hours during the test). The bridge only reads final blocks, so mints and burn listings wait for that. `--init-state` starts the burn scan at the newest final block, not the newest block, so it doesn't sit "ahead" and stall.
- On the real server these settings are in `/etc/fiercoin-bridge-base.env`. `/etc/fiercoin-bridge.env` still has the old BNB ones, so use the first with `--env-file` there.
- Raise `MAX_GAS_PRICE` only if mints get stuck: Base gas is far below 5 gwei.

`https://mainnet.base.org` with `MAX_LOG_RANGE=100` was tried on Base Sepolia (chain 84532) on 20 December 2026: a 1 FIRC wrap, mint, redeem and payout all went through.

### Run

```bash
B=/opt/fiercoin-bridge/bridge.py
PY=/opt/bridge-venv/bin/python3

# once: create the state file. Every deposit already confirmed is recorded as minted,
# and the burn scan starts at the newest final block.
$PY $B --env-file /etc/fiercoin-bridge.env --init-state

# check everything without sending: supply, custody, peg, deposits waiting, payouts due
$PY $B --env-file /etc/fiercoin-bridge.env --dry-run
```

State commands (stop the bridge first; they refuse while it runs):

| Command | Use |
|---------|-----|
| `--mark-processed <firc_txid>` | Record a deposit as already minted (for example after `CHECK BY HAND`, when BscScan shows the mint succeeded) |
| `--mint-is-deposit <bsc_tx>` | When a `WFIRC MINTED OUTSIDE THIS BRIDGE` alert says that mint names a deposit but went to another address, and that address really is the depositor's (you changed the registration, or put back an older state file): record that one mint as the deposit's. Refused if the deposit is already recorded as minted, or while the bridge's own mint of it is on its way |
| `--unmark <firc_txid>` | Let the bridge mint a deposit that `--init-state` recorded as minted but never was. Refused if the bridge itself minted it, if it was minted outside the bridge, or if a mint of it (to any address) is in the BSC logs of the last day and a half. Also undoes `--record-topup` of a transaction that turns out to be a user's deposit, once it is registered |
| `--drop-inflight <firc_txid>` | After `CHECK BY HAND`, when BscScan shows the mint never happened or failed. Refused while the mint can still be mined, if it was mined successfully, or if its `Wrapped` event is found. When the BSC node will not say what happened (PublicNode's 403), add `--checked-bscscan` once you have looked up every transaction the message names on BscScan and none of them is there, or all show Fail |
| `--record-topup <firc_txid>` | Record FIRC you sent to the custodian address yourself (to cover a shortfall), so it backs WFIRC and payouts and is never taken for a deposit. Refused for a registered user deposit; if a recorded top-up is registered later, the bridge says so every hour |
| `--scan-tx <bsc_tx>` | Read the WFIRC burns and mints in BSC transactions, as the burn scan would. Give several in one command (`--scan-tx H1 --scan-tx H2 …`); they are read in chain order. For a burn scan gap (see below); the bridge recognises its own mints |
| `--mark-paid <burn> <firc_txid>` | Record the payout you made for a burn listed as `PAYOUT DUE`. The FierCoin transaction must be in a block and send that burn's amount (up to 0.01 FIRC less, for the fee) to its address. If one payment covers several burns to the same address, name them all in one command: `--mark-paid B1 TX --mark-paid B2 TX`. Refused for a payment that reached the custodian address's wallet before the burn was made, and while BSC does not say when the burn was made (wait a minute and run it again). If fiercoind does not know the payment yet, it says `Do NOT pay again`: wait until fiercoind has caught up and run it again. If the payment took more from the custodian address than the burns (fee added on top), or sent change somewhere other than the custodian address, it says how much FIRC to put back. If another payment to that address with nothing recorded may already have paid the burn, it says `may now be paid twice` |
| `--mark-refunded <burn> <firc_txid>` | Record the refund you paid, from the custodian address to one address, for a burn that could not be paid out. Refused while that refund is on hold, and for a payment that matches a listed payout (use `--mark-paid` for that) |
| `--reject-payout <burn>` | Record that a listed payout will not be paid (for example a burn of WFIRC minted outside the bridge); it moves to `rejected_unwraps`. For a burn that could not be paid out: you will not refund it, so its FIRC is no longer set aside |
| `--release-hold <burn>` | List a payout that is on hold as due. Refused unless the FIRC held covers it with every other listed payout set aside, and while the custodian address's payments cannot be listed (it is checked against them before it is announced; if a payment already paid it, it is held again with `may already have paid this burn`). For a payout held because a payment may already have paid it: you say none of the payments it names did, and they are not counted as its payment again. For a payout held because of WFIRC minted outside the bridge: it is held again only for an outside mint found after your release. For a refund on hold: lets you record it with `--mark-refunded` |
| `--ack-unbacked <bsc_tx>` | Close a `WFIRC MINTED OUTSIDE THIS BRIDGE` alert. Refused while that mint's sender still has the minter role (a mint through a contract also needs `--checked-bscscan`), while the WFIRC supply plus everything owed is more than the FIRC held, and while the WFIRC it minted is still out there with nothing done about it since (see step 4 below). Mints resume; payouts held because of it still wait for your `--release-hold` or `--reject-payout` |
| `--use-spare` | With `--ack-unbacked`: let FIRC that was already spare back WFIRC minted outside the bridge that is still out there |
| `--nonces-checked` | With `--checked-bscscan`, after the bridge says the bridge wallet used nonces it did not use while the burn scan skipped blocks: you checked those transactions on BscScan and `--scan-tx`'d every mint among them |
| `--move-burn-scan oldest` | After a long stop (*Burn scan gap*): move the burn scan to the oldest block BSC nodes still keep, so the bridge reads everything from there itself. Needs `--checked-bscscan`. `--move-burn-scan <block>` moves it back; it never moves it forward past `oldest` |
| `--unwrap-start-block <block>` | For a state file that has no burn-scan position yet: where to start |
| `--checked-bscscan` | With `--drop-inflight`, `--ack-unbacked` or `--move-burn-scan`: you checked on BscScan what the message asked |

Each state command validates everything first and saves before it prints what it did; if one part fails (fiercoind or BSC not answering included), it prints why and nothing is changed.

### Paying a burn

1. The log says `PAYOUT DUE: send X FIRC to <address> for burn <burn> ...`.
2. From the wallet that holds the custodian key, send X FIRC to that address with **"Subtract fee from amount"** ticked, so the custodian address goes down by exactly X. Change must go back to the custodian address.
3. Wait until the payment has one confirmation, then stop the bridge and run `--mark-paid <burn> <firc_txid>`, and start the bridge again. If it says fiercoind does not know the payment, do **not** pay again: the bridge's fiercoind has not seen it yet. Wait a few minutes and run it again.

Between the payment and `--mark-paid` the custodian address is X lower while the payout is still listed, so the bridge pauses mints and holds new payouts for those few minutes, and it holds that payout (and any other listed for the same address that the payment could cover) with `DO NOT PAY … may already have paid this burn`, naming your payment and the command that records it. Those holds lift by themselves once `--mark-paid` records it. If the fee was added on top instead, the custodian address is short by the fee for good: `--mark-paid` says so, and the fix is to send that much FIRC to the custodian address from another wallet and record it with `--record-topup <firc_txid>` once it has 6 confirmations.

#### With the `payout` tool (Base)

`bridge/payout` does steps 1 to 3 for one burn at a time, on the server that runs the Base bridge:

```
payout                  # check, show, ask you to type PAY, send, wait for a block, record it
payout --look           # only check and show; sends and changes nothing
payout --record TXID    # record a payment you made from the custodian wallet on another computer
```

Run it as root. It reads `/etc/fiercoin-bridge-base.env`, stops on anything the bridge's `--dry-run` complains about, and compares the address and amount with the burn on Base itself. Each payment is written to `/root/fiercoin-payouts` before it is sent, so if it is cut off, run it again: it finishes that same payment and never makes a second one. If the server's wallet only watches the custodian address, it shows what to pay from the computer that holds the key, and `--record` does the rest.

`bridge/test_payout.py` tests it with the real `bridge.py` and `fiercoind` on private chains.

Refunds work the same way for a burn that could not be paid out (wrong address, below the minimum): pay it from the custodian address to the address the user gives you, fee taken from the amount, then `--mark-refunded <burn> <firc_txid>`.

### When something goes wrong

| Message | Meaning | What to do |
|---------|---------|------------|
| `WFIRC MINTED OUTSIDE THIS BRIDGE` | Someone other than this bridge minted WFIRC: another key has the minter role. No mints are sent, and payouts and refunds of burns after it are held | See *An outside mint, step by step* below |
| `MINT OUTSIDE THIS BRIDGE: … minted deposit … exactly` | Another key (or an earlier or copied bridge key) minted a registered deposit. That deposit is recorded as minted, so no WFIRC is left without FIRC, but that key can mint. No mints are sent | Steps 2 and 4 of *An outside mint, step by step* |
| `DO NOT PAY` / `DO NOT REFUND` | That payout or refund is on hold. Each line shows who burned it | Do not pay it. Holds for the peg lift by themselves, and so do holds because a payment may already have paid it, once that payment is recorded for another burn; others need your `--release-hold` or `--reject-payout` (each line says which) |
| `PEG BROKEN` / `REFUSING to mint` | WFIRC supply plus everything owed for burns is more than the FIRC held | If you just paid a burn, run `--mark-paid`. If a payout or refund was paid with the fee on top, or its change went to another address, put that much FIRC back and `--record-topup`. Otherwise stop and find out why before paying anything |
| `CHECK BY HAND` | A mint's nonce was used but the mint cannot be confirmed | Follow the message: look up every transaction it names on BscScan, then `--mark-processed` (any of them shows Success) or `--drop-inflight` (none is there, or all show Fail) |
| `The BSC server answered from a copy that is behind … skipping this check` (WARNING, at most once an hour) | The server at `BSC_RPC_URL` gave a final block older than one it gave before. Public servers are several copies of the chain behind one address, and one copy can lag. The bridge skips that poll (no burns read, no mints sent) and asks again on the next one | Nothing. If it comes back every hour, change `BSC_RPC_URL` in `/etc/fiercoin-bridge.env` to a server that answers the same each time (on Base: `https://mainnet.base.org`, see *On Base*), then `systemctl restart fiercoin-bridge` |
| `The burn-scan position … is past the newest final BSC block the server has named so far` (WARNING) | Usually the same thing just after a start: the first answers came from a copy that is behind | Nothing, unless the ERROR below follows within about half an hour |
| `The burn-scan position … is past every final BSC block the server has named` (ERROR) | For half an hour, no answer has named a final block anywhere near the burn-scan position: the position was most likely mistyped (`--unwrap-start-block` or `--move-burn-scan`). Nothing is checked and no mints are sent | Stop the bridge and run `--move-burn-scan` with the block the message names (or earlier). Ask for help if you are not sure which block |
| `Burn scanning is paused` | The bridge was stopped longer than BSC keeps logs; no mints are sent and no payouts listed | See *Burn scan gap* below |
| `Found a mint of deposit … by this bridge's key that the state file did not record` | An older backup of the state file was put back, or a second copy of the bridge ran | Nothing to undo: that deposit is recorded as minted. Make sure only one bridge runs |
| `The bridge wallet … sent … transaction(s) that this bridge did not send` | Something else used the bridge key: you (moving BNB), a second copy of the bridge, or someone who has the key. Mints waited until the mint check had read those blocks | If it was not you and no second copy runs, treat the key as stolen: step 2 of *An outside mint, step by step* |
| `The bridge wallet … has used nonces … and the burn scan skipped BSC blocks …` | Something sent with the bridge key while blocks were skipped (an older state file was put back, then *Burn scan gap*), so a mint among those transactions might never be read. No mints are sent | On BscScan, open the bridge wallet and look at the transactions with those nonces. Any you did not send, from a copy of the bridge or an older state file, mean the key is stolen: ask for help. `--scan-tx` every mint among them; if BSC no longer gives one's details, `--mark-processed` its deposit only if it minted that deposit's exact amount to its registered address, otherwise ask for help. Then `--nonces-checked --checked-bscscan` |
| `DO NOT PAY … may already have paid this burn` | A payment from the custodian address to that address, made around or after the burn, has no payout or refund recorded with it, and its amount is this burn's (or this burn's and other listed burns' to the same address together): you have just paid it and not run `--mark-paid` yet, or an older state file was put back. Payouts already announced as due are held too | Run the `--mark-paid` command the line gives for the payment that paid this burn (a payment that paid several burns names them all). The hold lifts by itself once the payments it names are recorded for other burns. Only if none of them paid it: `--release-hold <burn>` |
| `fiercoind is not up to date: …` / `Payout due, but NOT CHECKED … DO NOT PAY YET` | fiercoind may not have seen every payment from the custodian address yet, so a burn already paid could look unpaid. The line says why: still syncing or rescanning; not connected to another FierCoin node; its newest block is hours old; a connected node had more blocks; or it started less than 10 minutes ago (after a restart, or a server put back from a snapshot). Nothing new is announced until it has caught up | Do not pay anything yet; the bridge goes on by itself once fiercoind has caught up, checks the payouts again (any already paid are held with `may already have paid this burn`) and logs that the payments can be checked again. Not connected: open your FierCoin wallet on your PC or phone, which connects to this server. Newest block hours old: someone has to mine; check that `fiercoin-keeper` runs (`rm /var/lib/fiercoin/keeper.off`). A connected node had more blocks: wait a few minutes; if it stays for hours, that node may be on another chain: `fiercoin-cli disconnectnode <its address>` |
| `Could not list the custodian address's payments` | fiercoind's wallet did not answer `listtransactions` (it is busy or restarting, or its RPC settings do not allow that call), or it is not up to date (the line says why). No new payout is announced until it answers, because a payout might already have been paid, and payouts already due must not be paid until then either | Check that fiercoind is running and synced, and that `fiercoin-cli -rpcwallet=bridge listtransactions "*" 10 0 true` works with the bridge's RPC user; the bridge goes on by itself once it does |
| `fiercoind's wallet does not know FierCoin tx … Do NOT pay again` (from `--mark-paid`) | The txid was mistyped, or the bridge's fiercoind has not seen that payment yet (it is behind, or the payment has not reached it) | Do not pay again. Check that you copied the txid your wallet shows. Then wait until your wallet shows the payment with a confirmation and fiercoind has caught up, and run the same command again. If the payment was not sent from the custodian address, ask for help |
| `BSC did not say when burn … was made` (from `--mark-paid`) | BSC did not answer for the burn's block, and the payment is older than the moment the bridge recorded the burn, so the bridge cannot check that it came after the burn (a payment made after that moment is accepted without BSC's answer) | Wait a minute and run the same command again |
| `may now be paid twice` (from `--mark-paid`) | Another payment to that address, with nothing recorded, could also have paid the burn you just recorded | If it did, ask the owner of that address to send the extra back; if it paid another burn, record it for that one |
| `… registered for minting …, but you recorded it as FIRC you added` | A user's deposit was recorded with `--record-topup` by mistake | Stop the bridge and `--unmark` it; the bridge then mints it |

#### An outside mint, step by step

1. Do not pay or refund anything. Run `--dry-run`: it lists the outside mint (its sender, the address the WFIRC went to, and its FierCoin text) and every held payout and refund with the address that burned it. Burns after the mint are held; burns by the address the WFIRC went to, or by its sender, are marked and always stay on hold for you.
2. In MetaMask, from the owner account, revoke `MINTER_ROLE` from the sender named in the message. If the mint went through a contract, the bridge cannot tell which contract holds the role: on BscScan, open the WFIRC contract's *Events* and check that the minter role was taken back (`RoleRevoked`) from every account it was given to (`RoleGranted`), except the bridge wallet; the ack then needs `--checked-bscscan`. If the sender is the bridge wallet itself, treat its key as stolen: make a new bridge key, give it the minter role, revoke the old one and put the new key in the settings first. (Only when the message says the mint was exactly the mint of a deposit, and you are sure it came from an older copy of the state file or a second copy of the bridge, you may instead add `--checked-bscscan` to the ack.)
3. Decide each held payout and refund. `--reject-payout` the burns of the WFIRC that was minted outside the bridge (for a refund, that declines it); `--release-hold` the ones you will pay (refused while the FIRC held does not cover them with everything else set aside).
4. `--ack-unbacked <bsc_tx>` closes the alert. It is refused while the WFIRC supply plus everything owed is more than the FIRC held, and while the WFIRC minted outside the bridge has not been made up for since: by burns after it that you rejected or declined, burns that destroyed WFIRC, or FIRC you added after it was found (`--record-topup`). Each of these counts once, shared out between the outside mints so that as much as possible is made up for. If the custodian address already holds enough spare FIRC, `--use-spare` lets that spare back it instead. Either way, whoever holds that WFIRC can then redeem it for FIRC.

A mint outside the bridge that minted a registered deposit exactly needs only steps 2 and 4: the deposit is already recorded as minted, and nothing has to be made up for.

#### Burn scan gap

Public BSC nodes keep event logs for about two and a half days and receipts about as long. If the bridge was stopped for more than about a day and a half, the burn scan pauses (no mints, no new payouts) because it cannot read the blocks it missed. That limit is 300,000 blocks, so on Base, at 0.2 seconds a block, it is reached after about 16 hours: don't leave the bridge stopped longer than that. Within the next day:

1. Stop the bridge. On BscScan, open the WFIRC token page, tab *Transfers*. Every transfer from `0x0000…0000` is a mint (the bridge's own mints included) and every transfer to `0x0000…0000` is a burn. Copy the transaction hash of each one since the block named in the message (the burn scan's position; after an older state file was put back, that can be well before the bridge last stopped) until now, and run `--scan-tx` once with all of them: `--scan-tx <hash 1> --scan-tx <hash 2> …`. The order does not matter; they are read in chain order, and the bridge recognises its own mints.
2. Run `--move-burn-scan oldest --checked-bscscan`. The burn scan moves to the oldest block BSC nodes still keep (about 35 hours back, or about 15 on Base), so the bridge itself reads everything from there on, including anything that happened after your BscScan list.
3. Start the bridge within about two hours (on Base, within about an hour). The payouts found are checked against the peg like any other.

If BSC no longer gives the details of a transaction (`--scan-tx` says so), ask for help.

Then run it under systemd:

```ini
[Unit]
Description=WFIRC Bridge (FierCoin ↔ BSC)
After=network-online.target

[Service]
EnvironmentFile=/etc/fiercoin-bridge.env
ExecStart=/opt/bridge-venv/bin/python3 /opt/fiercoin-bridge/bridge.py
Restart=on-failure
RestartSec=10

[Install]
WantedBy=multi-user.target
```

At start-up the log shows the state file path, the bridge address, the WFIRC supply, the custodian balance and `Peg OK` (or `PEG BROKEN`).

### State file

`bridge-state.json` holds:

| Key | Meaning |
|-----|---------|
| `processed_txids` | Deposits already minted (and FIRC you added, which is never minted) |
| `inflight_mints` | Mints broadcast but not yet confirmed, with their signed transactions (`old_txs`: earlier signings of the same mint, same nonce) |
| `bridge_mint_txs` | BSC transactions of the mints this bridge made (the mint check compares every `Wrapped` event with these) |
| `mint_tx_of` | For each deposit, the BSC transaction of this bridge's mint of it |
| `mint_watch_from` | First BSC block whose mints are checked (the block after the one where the state file was created) |
| `unbacked_mints` | Mints this bridge did not make, with their sender, the contract they went through (`via`), their FierCoin text, `deposit` when one was exactly the mint of a registered deposit, and `claims` when one names a deposit but went to another address (until `--mint-is-deposit`); `acked` once you have dealt with them |
| `recent_mints` | Block and amount of recent mints, for the peg check |
| `last_unwrap_block` | Next BSC block to scan for burns |
| `payouts_due` | Burns waiting to be paid (`<bsc tx>:<log index>` → address, amount, who burned it and `status`: `new` while being checked, `due` once announced, `hold` = do not pay, with the reason; `paid_by` lists the payments that may already have paid it, `sends_checked` those you said did not, `burn_time` when the burn was made, `released_with` the outside mints already known when you released it from a hold) |
| `paid_unwraps` | Burns you have paid, with the FierCoin txid |
| `rejected_unwraps` | Burns of real WFIRC that will not be paid out (too small, invalid or unreadable address, rejected by you, or naming the custodian address: `destroyed`); `refund_owed` while their FIRC is set aside for a refund, `hold` while that refund is on hold |
| `topups` | FIRC you added to the custodian address (`--record-topup`). Here and in `rejected_unwraps`, `made_up_sats` is how much of it an `--ack-unbacked` has used to make up for a mint outside the bridge |
| `small_burns` | Count and total of zero and tiny burns, which are not recorded one by one |
| `nonce_floors` | For each bridge-wallet address, the next nonce this bridge expects it to use (`--init-state` records it), and in `nonce_floor_blocks` the BSC block when that was last known to be right. A node behind it is waited out; a wallet ahead of it sent transactions this bridge did not send |
| `scan_jumps` | Every forward `--move-burn-scan`: blocks the burn scan never read |
| `burn_keys` | How burns are keyed (`tx:logIndex`). State files from earlier versions with burn records are refused |

Back it up. If it is ever lost, `--init-state` recreates it and records every confirmed deposit as minted, but payouts still owed are lost with it. If an older backup is put back (or the whole server is put back from a snapshot, which also puts fiercoind behind the network), the bridge waits until fiercoind has caught up before it checks or announces any payout or judges a mint, and then it recognises the mints it made since then by their deposit txid before it mints anything, and it holds every listed payout, even one already due, that payments from the custodian address made around or after its burn, with nothing recorded, already seem to cover: record the payment that paid it with `--mark-paid` (only payments that really paid that burn; see `DO NOT PAY … may already have paid this burn`). After a whole server is put back, also look, before you pay any payout it lists, in the history of the wallet you pay from for a payment to that address made after the snapshot: if there is one, record it with `--mark-paid` instead of paying again. If the bridge is stopped longer than about a day and a half, see *Burn scan gap*.

**PublicNode note.** `bsc-rpc.publicnode.com` answers HTTP 403 when asked about a transaction it does not have (not mined yet, never sent, or older than about two days). The bridge treats that as "no answer": it waits, and `--drop-inflight` asks you to check BscScan instead of guessing.

---

## Explorer

The explorer (`fiercoin-release/explorer`, `wrap.go`) is how a wrap started on the website reaches the bridge: it adds each website deposit to the bridge's pending file, to the Base address its depositor gave, and to no one else's.

### A wrap from the website

1. On the wrap page the user enters their Base address and how much FIRC to wrap (1 FIRC or more). The explorer answers with the exact amount to send: the amount asked for, to 0.01 FIRC, plus a random tag in the last six decimals (12.5 FIRC → `12.50731942`). No payment the custodian address has had (in a block or in the mempool) has that amount, no request the explorer keeps has it, and no other request waiting for its payment has an amount within 0.001 FIRC of it, so a payment that misses its amount by a little (a wallet that took the fee out of it, a wrong digit among the last five) is not someone else's. When the amount asked for has no room left, the next 0.01 FIRC up is used (at most 0.09 FIRC more); if none has room, the user is asked to pick a slightly different amount. The request is saved before the answer goes out.
2. The user sends exactly that amount to the custodian address, in one transaction, within 24 hours. The page shows a QR code and a link to the web wallet with the amount filled in.
3. Once the payment is in a block, the explorer finds it by its amount and adds `"<txid>": "<the address from step 1>"` to the pending file. It looks every 15 seconds by itself; the page can also post the txid to register it at once.
4. The bridge mints as before: after `CONFIRM_MIN` confirmations, once, for what the transaction paid to the custodian address, and only while the peg allows it. The page shows the confirmations and links to the user's wFIER on BaseScan. It no longer shows the deposit details, so nobody pays the same request twice.

**Why nobody can claim someone else's deposit.** The depositor names the Base address before paying, and the amount says which request a payment is for. A payment can only be registered to the address of the request whose amount it paid: posting it with any other address is refused (403), and a txid already in the pending file, put there by the explorer or by hand, is never given another address (409). Signatures can't do this on their own: an EIP-191 signature only proves who controls a Base address (a thief signs for their own), and `signmessage` doesn't work for the bech32 (`firc1q…`) addresses wallets pay from.

A payment is registered only when all of this holds:

- it pays the custodian address and is in a block;
- what it pays the custodian address is exactly the amount of a request the explorer still has (requests are kept 30 days);
- that request's payment isn't already another transaction in the block chain;
- its block is no more than 2 hours older than the request (block times can be off by that much);
- it is not a block reward, and does not spend the custodian address's own coins (a payout and its change).

A payment made after the 24 hours is still registered: the page then says that the request has expired, and that a late payment is still registered by itself. If the block of a registered payment is replaced (a chain reorganization) and the payment doesn't come back, the next payment of the same amount is registered to the same address, but only once the explorer has caught up with fiercoind; the log then says `… in place of <txid>, which isn't in the block chain any more`. The old txid stays in the pending file, where it does nothing: the bridge mints only deposits that are in the block chain with `CONFIRM_MIN` confirmations.

Everything else is left for you (see *Deposits the explorer leaves alone*).

The explorer hands out the deposit details of a new request only while it can register the payment: the pending file's folder is writable, its lock can be taken and the file reads as a JSON object, its list of requests could be read, fiercoind is in step with the network (done with its initial download, has every block it has a header for, and has at least one peer), and the explorer has caught up with fiercoind. Otherwise it answers 503 and the page asks the user to try later, so nobody pays into a wrap that would sit unminted. A request handed out earlier still shows its details meanwhile; a payment made for it then is registered once the explorer can again.

The wrap page has the custodian address written in it (`CUSTODIAN`) and shows no other: if a server gives another one, the page shows nothing to pay and says so. If the custodian address is ever moved, change `CUSTODIAN` in the page. The page loads its QR code library from cdnjs with an integrity hash, so a changed copy is refused (the page then shows the amount and the address without a QR code). Unless `/api/wrap/custodian` says `"website_wraps": true`, the page says wrapping is paused; a wrap asked for earlier then shows as paused, without its deposit details, until wraps are on again. Whenever the page can't learn a wrap's state (the server can't be reached, answers 503, or answers something the page doesn't expect), it keeps the wrap but hides its deposit details, asks again every 20 seconds, and asks the user before it starts another wrap.

| Endpoint | Description |
|----------|-------------|
| `POST /api/wrap/request` | `{evm_address, amount}` starts a wrap. Answers with the request: `id`, the exact `amount` to send, `fiercoin_address`, a `fiercoin:` `payment_uri`, `expires` and `status`. 400: a Base address with a typing mistake (EIP-55 checksum) or the contract's own address, or less than 1 FIRC. 403: sent from a page on another website. 429: more than 10 requests in a day from one connection. 503: see above, too many requests waiting (`WRAP_MAX_WAITING`), or no free amount near the one asked for |
| `GET /api/wrap/request?id=` | A request: `waiting`; `paused` (wraps from the website are off, so nothing registers a payment now: don't pay); `registered`, with `txid`, and `confirmations` while the payment is in a block the explorer has (not for a few minutes after the explorer restarts, nor after a reorganization took the payment's block); `stopped`, with `txid` (you stopped or changed its registration by hand: the depositor is asked to contact you); or `expired` (24 hours without a payment). 404: no such request (they are kept 30 days). 503: the requests file can't be read right now |
| `POST /api/wrap/pending` | `{txid, evm_address}` registers a payment at once. 403: the payment is for another address's request, or the post came from another website's page. 409: already registered, stopped or changed by you, not in a block yet, a second payment for a request, or older than its request. 400 or 404: not a deposit to the custodian address, or no request asked for that amount. 429: more than 60 posts in an hour from one connection |
| `GET /api/wrap/custodian` | Custodian FIRC address, contract address, `bsc_chain_id` (`"8453"`, Base's chain: the field keeps its name from when the coin was on BSC), `min_firc`, and `website_wraps` (whether wraps can be started on the website) |
| `GET /api/wrap/supply` | wFIER total supply on Base, as `firc` (and `wfirc`, its old name) and `sats` (cached 60 s) |

Browsers may use the two `POST` endpoints only from the website (`WRAP_ORIGINS`) and the explorer's own pages: a page on any other website gets 403, its CORS preflight too. Programs that send no `Origin` header, such as `curl`, are not affected. The `GET` endpoints are open to every website.

The wrap page is `fiercoin-site/wrap.html`, published at `https://nest4fier.github.io/gittest/fiercoin/wrap.html`. The explorer's own `/wrap.html` (`explorer/web/wrap.html`, on the server and in Explorer for PC) is only a short page with a link to it, so there is one wrap page to keep right. If the website ever moves, change the link there, and `WRAP_ORIGINS`.

**Unwrapping on the page.** The *Unwrap* tab connects MetaMask, switches it to BNB Smart Chain (adding the network, with BNB as its coin, if MetaMask doesn't have it), and shows the wallet's WFIRC. *Burn* calls `burn(amount, fiercoinAddr)` on the WFIRC contract written in the page (`WFIRC_CONTRACT`), never on one a server names: if `/api/wrap/custodian` names another contract, the tab refuses to burn and asks the user to tell you. Before MetaMask is asked, the page checks, and refuses with a reason:

- the FierCoin address as the node does (bech32 or bech32m `firc1…` with its checksum and program length, or a Base58Check `F…`, `f…` or `3…` address), and sends it as the node writes it (lower case for `firc1…`). The custodian address is refused (a burn naming it only destroys WFIRC), and so are MWEB (`fircmweb1…`) addresses, whose payments the bridge can't check;
- the amount: digits with at most 8 decimals, at least 0.1 (the bridge's default `MIN_UNWRAP_SATS`; if you change that setting, change `MIN_UNWRAP_SATS` in the page too), and no more than the wallet holds;
- that MetaMask is on BNB Smart Chain, whatever it said when it connected.

It then shows the amount and the address and asks the user to confirm, checks the network (and that the account is the same) once more, and sends the burn with `chainId` 0x38, so MetaMask refuses to send it on any other network. It sends one burn at a time and waits for the transaction's receipt: only a receipt with the contract's `Unwrapped` event counts as a burn. Otherwise it says the burn failed and nothing was burned; if it burned, it says that you send the FIRC, less the network fee, by hand once the burn is final, which can take hours. If the server names another contract, the page also keeps showing the one it knows.

### Setting it up

The explorer and the bridge must use the same pending file, and only one explorer may have these settings: a second one (a test copy on another port, say) would pick amounts without seeing the first one's requests, so a payment could be matched to the wrong request, and with the same data folder it would overwrite the first one's requests. The explorer runs as the user `fiercoin` and the bridge as root, so keep the file in a folder that belongs to `fiercoin` rather than give `fiercoin` write access to `/opt/fiercoin-bridge`:

```bash
install -d -o fiercoin -g fiercoin -m 700 /var/lib/fiercoin-wrap
```

If the bridge already has a pending file, stop the bridge and move the file there:

```bash
install -o fiercoin -g fiercoin -m 600 /opt/fiercoin-bridge/wrap-pending.json /var/lib/fiercoin-wrap/wrap-pending.json
mv /opt/fiercoin-bridge/wrap-pending.json /opt/fiercoin-bridge/wrap-pending.json.moved
```

Add to `/etc/fiercoin-bridge.env`:

```
PENDING_FILE=/var/lib/fiercoin-wrap/wrap-pending.json
```

Give the explorer its settings, then restart it and start the bridge again:

```bash
mkdir -p /etc/systemd/system/fiercoin-explorer.service.d
cat > /etc/systemd/system/fiercoin-explorer.service.d/wrap.conf <<'EOF'
[Service]
Environment=WFIRC_CONTRACT_ADDRESS=0xBd450459D86bACC61D590EAbfa025A592E7a29c8
Environment=CUSTODIAN_FIRC_ADDR=firc1qr59zyxgxd3kujd3k4qcrxyfayvwjc99k46f8u5
Environment=PENDING_FILE=/var/lib/fiercoin-wrap/wrap-pending.json
EOF
systemctl daemon-reload
systemctl restart fiercoin-explorer
```

`PENDING_FILE` must be a full path, the same for both. At start-up the explorer's log (`journalctl -u fiercoin-explorer`) says `Wraps from the website: deposits to firc1q… are registered in /var/lib/fiercoin-wrap/wrap-pending.json`, and which websites may start them; otherwise it says what is missing.

Optional settings, as more `Environment=` lines in the same file:

| Variable | Default | Description |
|----------|---------|-------------|
| `WRAP_ORIGINS` | `https://nest4fier.github.io` | Websites whose pages may start and register wraps, comma separated, each as `https://host` (no path). The explorer's own pages always may |
| `WRAP_MAX_WAITING` | `1000` | Most requests waiting for their payment at one time |
| `BSC_RPC_URL` | `https://mainnet.base.org` | The Base server the wFIER supply (`/api/wrap/supply`) is read from, and nothing else. The name is from when the coin was on BSC |

The explorer keeps its requests in `wrap-requests.json` in its data folder (`/var/lib/fiercoin/wrap-requests.json` on the server), mode 600. Back it up, and the pending file, with the bridge's state file. A request is kept 30 days, paid or not, so its amount is not handed out again. If the pending file is lost, or put back from an older copy, the explorer writes again every registration of its own from those 30 days that the file doesn't have (its log says `… is back in the pending file …`; the bridge never mints a deposit twice). It can't do that for registrations made by hand: put those back yourself (from your copy, or with `-wrap-register` again). An older copy also undoes the stops you made after it (see the end of *Deposits the explorer leaves alone*): put one back only while the bridge is stopped, and stop those registrations again before you start the bridge. Keep a note of each stop you make, off the server: that note is what tells you which to redo. If only the pending file was put back, the explorer's log also says `… is registered again …` for each stop it undid; if `wrap-requests.json` came from the same older backup, it can't tell, and says nothing. `journalctl -u fiercoin-explorer | grep 'stopped or changed by hand'` lists the stops of website wraps it saw. If the requests file cannot be read, website wraps pause and the log says why: fix the file by hand, then restart the explorer. Don't delete it: the payments of requests still waiting could then not be matched.

Limits: at least 1 FIRC a wrap; 10 requests a day and 60 registrations by txid an hour from one connection; at most `WRAP_MAX_WAITING` requests waiting at one time (then new ones get 503 until some are paid or expire, and the log says `Wrap requests refused: … are waiting for their payments`). A connection is an IPv4 address or an IPv6 /64; behind Caddy, it is told apart by the last address in `X-Forwarded-For`. A request the explorer turns down because of its own state (fiercoind out of step, say) does not count against the 10. Requests turned down for other reasons are logged at most once a minute: `Wrap request refused: <reason>`, with how many more were refused since.

Someone with many connections can fill the waiting list with requests they never pay, or take every amount near a popular one (the log then says `Wrap request refused: no free amount near …`). That steals nothing, and requests already handed out are still registered, but new website wraps are refused (or must use another amount) until those requests are a day old. If the waiting list fills up, raise `WRAP_MAX_WAITING` (to `5000`, say) with one more line in the explorer's settings above, `Environment=WRAP_MAX_WAITING=5000`, then `systemctl daemon-reload` and `systemctl restart fiercoin-explorer`. Each request is small, but each new one rewrites the whole requests file, so don't raise it much further than you need.

### Deposits the explorer leaves alone

A deposit that does not match a request exactly is not registered, so nothing is minted for it: a different amount (a wallet that took the fee out of it, or paid it in two transactions), a second payment for one request, a payment more than 30 days after its request, a deposit made without a request. Deposits made with the old wrap page, before this version, were never registered either. As the amounts of requests waiting at the same time are at least 0.001 FIRC apart, an amount that is off by less than that doesn't match another waiting request. A wrong amount could still, by a small chance, be the exact amount of another request the explorer keeps (an older one, or one far away, such as when one half of a payment split in two matches it), and would then be registered to that request; that is why the page asks for the exact amount in one payment. After each start, the explorer logs each deposit it doesn't register once, with the reason:

```
Wrap: deposit <txid> (12.50731942 FIRC, block 51234) is not registered: <reason>. If you know whose it is, register it by hand (see the wrapped-token README).
```

List them with `journalctl -u fiercoin-explorer | grep 'is not registered'`. The list also has the custodian address's deposits from before the pending file that the bridge has dealt with: the deposits it minted and the FIRC you added (all in `processed_txids` in the bridge's state file). Leave those alone; registering one would change nothing, as the bridge never mints a txid twice. `bridge.py --dry-run` lists only registered deposits, so it doesn't show these.

Before you register one by hand, make sure it is the depositor's (anyone can see the deposit on the explorer), for example by asking for a small payment of an amount you pick, from the address the deposit came from. Or send the FIRC back. Register it with the explorer's own program, as `fiercoin`:

```bash
sudo -u fiercoin env PENDING_FILE=/var/lib/fiercoin-wrap/wrap-pending.json WFIRC_CONTRACT_ADDRESS=0xBd450459D86bACC61D590EAbfa025A592E7a29c8 /opt/fiercoin/fiercoin-explorer -wrap-register <txid> <0x address>
```

It checks the txid (64 hex digits) and the address (its EIP-55 checksum, as MetaMask and BaseScan show it, and not the contract's own), takes the pending file's lock, and adds the line. It puts the address in place of a stop (see below), but never in place of another address. It answers `Registered: …` (exit status 0; `… in place of "stopped", the stop the pending file had for it` when it replaced one); `Not changed: deposit … is already registered, to 0x…. An address is never changed.` (1); or what is wrong with what you typed, or whom to run it as (2). It does not look at the deposit itself: the bridge mints only deposits to the custodian address with `CONFIRM_MIN` confirmations, and only what they paid it.

Run it as `fiercoin`, as above. Run as root, it writes only a file it reaches plainly: a full path without `.`, `..` or `//` in it, no link on the way, every folder on the way belonging to root, no one else able to write in the file's folder, and, in the folders above, others able at most to change what is theirs (as in `/tmp`). Otherwise someone else could put a link on the way for root to follow, so it writes nothing and prints the command to run instead: as the folder's owner when another user owns it (`sudo -u fiercoin …` for `/var/lib/fiercoin-wrap`, or `setpriv --reuid=… --regid=… --clear-groups …` for an owner known only by a number), otherwise as the user the explorer runs as.

The explorer and `-wrap-register` take the lock (`wrap-pending.json.lock`) for each change, and give up after 5 seconds if someone else holds it; the explorer tries again in its next round. Don't edit the file by hand, except to stop a registration (below). Then hold the lock while you do, so the explorer doesn't write it at the same moment (the website can't start wraps meanwhile):

```bash
sudo -u fiercoin flock /var/lib/fiercoin-wrap/wrap-pending.json.lock nano /var/lib/fiercoin-wrap/wrap-pending.json
```

Keep each txid once (the explorer refuses a file that has one twice, in small and in capital letters, and website wraps pause until you fix it). Never give a txid another address, and don't take lines out: the explorer writes again each registration of its own that the file doesn't have (that is how a lost file is rebuilt).

To stop a registration before the bridge mints it (the depositor tells you the address is wrong, say), put `"stopped"` in place of its address: `"<txid>": "stopped"`. Any other text in quotes that isn't an address stops it the same way, and so do `""` and `null`, but `"stopped"` tells the next person what you meant. Don't write a bare `false`, `0` or `true`: the bridge skips those too, but the explorer can't read the file then, and website wraps pause until you put the value in quotes. The bridge then skips that deposit (its log says `Deposit <txid> maps to an invalid EVM address 'stopped' — skipping`); the explorer leaves the line as it is, keeps the stop even if the line is lost, and registers no other payment for that request (its log says `Wrap: deposit <txid> (… FIRC) was stopped or changed by hand …`); and the wrap page tells the depositor to contact you. To have it minted to the right address, once you are sure whose it is (as above), run `-wrap-register <txid> <right address>`: it puts that address in place of the stop, and the bridge mints it there (the wrap page still asks the depositor to contact you, as the address isn't the one they gave). To start it again as it was, put the request's own address back, or `-wrap-register` that one (the explorer's log then says `… is registered again …`). Once the bridge has minted a deposit, stopping it changes nothing.

---

## Deploying the contract

```bash
cd fiercoin-release/wrapped-token
npm install
npx hardhat test

export DEPLOY_PRIVATE_KEY=0x<owner_key>
export BRIDGE_EVM_ADDRESS=0x<bridge_wallet>
export CUSTODIAN_FIRC_ADDR=<fiercoin_custodian_address>
npx hardhat run scripts/deploy.js --network bsc
```

---

## Security Notes

- Never commit `BRIDGE_EVM_KEY`, and never show it on screen. If it is ever seen, rotate it: grant `MINTER_ROLE` to a new wallet from the owner account, then revoke the old one.
- The bridge wallet holds only `MINTER_ROLE` and a little BNB for gas. The owner account holds `DEFAULT_ADMIN_ROLE` and stays in MetaMask.
- The custodian FierCoin wallet holds all locked FIRC. Back it up and keep it offline when not in use.
- This is a **centralised, custodial** bridge. Users trust the operator not to abscond with locked FIRC.

---

## December 2026 double mint

The first bridge saved its state only at the end of each poll, after an `eth_getLogs` call from block 1 that public BSC nodes always refuse. Its state never reached disk, so every restart minted deposit `64083ac4…dae0cb1` (776 FIRC) again: three mints, 2,328 WFIRC for 776 FIRC. It would also have minted the custodian address's running total for each later deposit.

`bridge.py` now has the safety rules above, and `fix_double_mint.py` burns the 1,552 unbacked WFIRC, moves the real 776 to the owner account, and removes every role from the old bridge account, whose key had been shown in console screenshots. The script first sends 0.0001 BNB to the new owner address so you can confirm in MetaMask that it is yours, saves its progress beside itself so a re-run continues with the same owner, and stops if anyone else uses the old key — at start-up, after you type `yes`, before and while each of its transactions is sent, and in its final check. It counts one of its own transactions as done only once BSC has marked its block final, checked by following block hashes back from the newest block BSC calls final (never by asking a node what block is at a given height, so a node that cannot answer, or that is still on a losing fork, never counts), and its final check counts only transactions shown final that way. It counts the old account's transactions as of a block BSC made final a few seconds after the final check began, asked for by its hash, so a node that is behind cannot hide a transaction sent right after the script's last one; it prints `ALL CHECKS PASSED` only then. If BSC is slow to mark a block final, it stops with `… is in a block …, but BSC has not marked that block final` or `NOT FINISHED`: wait a few minutes and run it again, within two hours. If a transaction of an earlier run was never shown final and is now more than about 2.5 hours back, it says `NOT FINISHED: … too far back`: do not start the bridge; ask for help. (For the helper: open each listed transaction on BscScan. If each shows Success, sent from the old account with the nonce the progress file gives for it, and the old account has no other transaction from nonce 6 on, add those hashes to `seen_mined` in the progress file and run the script again.) If you paste a private key at any of its questions other than the hidden key prompt, it clears the screen and the scrollback and stops.

The three December mints are older than the state file, so the mint check does not report them.
