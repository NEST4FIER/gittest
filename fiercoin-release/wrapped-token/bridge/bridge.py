#!/usr/bin/env python3
"""
wFIERC Bridge — custodial bridge between FierCoin (FIRC) and BNB Smart Chain (WFIRC).

This version works with the WrappedFierCoin contract (WrappedFierCoin.sol: wrap, redeem, reportReserves).
The first token contract (WFIRC.sol: mint, burn) needs the bridge version before this one.

Wrap:   a user sends FIRC to CUSTODIAN_FIRC_ADDR and the deposit's txid is mapped to
        an EVM address in PENDING_FILE. Once the deposit has CONFIRM_MIN confirmations
        the bridge calls wrap() for that deposit's amount to the EVM address. The mint's
        Wrapped event carries the deposit id, depositIdFor(deposit txid, 0), and the
        contract never mints the same deposit id twice.
        The contract only mints while its supply stays within the reserves last reported
        with reportReserves(). Give that job (RESERVE_REPORTER_ROLE) to a wallet that is
        not on this server: then even someone with the bridge key can mint no more than
        you last reported. Until enough is reported, the bridge says so and waits.
Unwrap: a user calls redeem(amount, firc_addr) on the contract. Once the redemption is
        final on BSC the bridge lists it as a payout due. You pay it from the custodian address (network
        fee taken from the amount, change back to the custodian address), then record it
        with --mark-paid. The custodian key never has to be on this server. A burn naming
        the custodian address itself only destroys WFIRC.

Safety rules
  * A mint is saved to the state file, signed transaction included, before it is
    broadcast. While its nonce is unused, the bridge re-sends that same transaction; if
    it stays stuck, it signs the same mint again with the same nonce and a higher gas
    price, so only one of them can land. If the nonce was used and neither a receipt nor
    a Wrapped event sent with this bridge's key shows the mint, the bridge stops minting
    and asks you to check.
  * Every mint on the contract is checked against the mints this bridge sent, and new
    mints are sent only while that check is up to date. A mint from anywhere else means
    someone else holds a minter key: the bridge stops minting and holds the payouts of
    burns after it until you deal with it (--ack-unbacked). Holds follow the order of
    the chain, whatever order the burns and mints were read in. A mint from anywhere
    that is exactly the mint of a registered deposit records that deposit as minted.
  * Before each mint the bridge looks on BSC for a mint of that deposit, and it does not
    mint while the bridge wallet has used nonces it did not use itself (a second copy of
    the bridge, or someone else with the key) until the mint check has read every block
    those transactions can be in.
  * The peg: WFIRC supply plus every payout listed (due, being checked, or on hold) must
    never be more than the FIRC held for them (the custodian address's balance, less
    deposits not yet minted). Payouts are released oldest burn first, and only while the
    FIRC held covers them; from the first one it does not cover, all wait on hold, and no
    mints are sent. Holds for this reason lift by themselves once the peg is whole again.
  * A payout is announced (PAYOUT DUE) only after it is saved and the peg is checked.
  * Only one process can use a state file at a time, and the bridge stops at once if
    it cannot save its state.
  * The bridge will not run without a state file. --init-state creates one and records
    every deposit that already has CONFIRM_MIN confirmations as minted.

Configuration (environment variables, or KEY=VALUE lines in a file given with --env-file):
  CUSTODIAN_FIRC_ADDR     FierCoin address that receives FIRC for wrapping
  WFIRC_CONTRACT_ADDRESS  the WrappedFierCoin contract on BSC
  BRIDGE_EVM_KEY          private key of the bridge wallet (holds MINTER_ROLE)
  BSC_RPC_URL             BSC JSON-RPC endpoint; it must answer eth_getLogs
                          (default https://bsc-rpc.publicnode.com; on Base use https://mainnet.base.org,
                          which names the same final block each time it is asked)
  BSC_CHAIN_ID            expected chain id (default 56)
  FIERCOIN_RPC_URL        fiercoind JSON-RPC URL (default http://127.0.0.1:29332)
  FIERCOIN_WALLET         fiercoind wallet watching the custodian address, needed when
                          more than one wallet is loaded (for example "bridge")
  FIERCOIN_RPC_USER       fiercoind RPC user (default fiercoin)
  FIERCOIN_RPC_PASS       fiercoind RPC password
  CONFIRM_MIN             FierCoin confirmations before minting (default 6)
  POLL_INTERVAL           seconds between polls (default 30)
  STATE_FILE              bridge state (default bridge-state.json next to this file)
  PENDING_FILE            txid -> EVM address map (default wrap-pending.json next to this file)
  MAX_LOG_RANGE           most BSC blocks per eth_getLogs call (default 2000; on Base
                          use 10000 with Infura, or 100 with mainnet.base.org, which
                          refuses bigger reads)
  UNWRAP_CONFIRMATIONS    BSC blocks behind the head treated as final when the RPC
                          has no "finalized" tag (default 15)
  MIN_UNWRAP_SATS         smallest burn listed for payout (default 10000000 = 0.1 FIRC)
  MAX_GAS_PRICE           highest gas price, in wei, a stuck mint is signed again with
                          (default 5000000000 = 5 gwei)
  FIERCOIN_SETTLE_SECONDS seconds since fiercoind started before its list of the custodian
                          address's payments counts (default 600)
  FIERCOIN_MIN_PEERS      other FierCoin nodes fiercoind must be connected to before that
                          list counts (default 1; 0 only on a private test network)
"""

import os, re, sys, copy, json, time, fcntl, logging, argparse, itertools
from datetime import datetime, timezone
from decimal import Decimal

import requests
import rlp
from web3 import Web3
from web3.exceptions import TransactionNotFound
from web3.middleware import ExtraDataToPOAMiddleware

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%Y-%m-%dT%H:%M:%S"
)
log = logging.getLogger("bridge")

HERE = os.path.dirname(os.path.abspath(__file__))
SATS_PER_FIRC = Decimal(100_000_000)
TXID_RE = re.compile(r"^[0-9a-f]{64}$")
TXID_IN_TEXT = re.compile(r"\b[0-9a-f]{64}\b")
BSC_TX_RE = re.compile(r"^0x[0-9a-f]{64}$")
MINTER_ROLE = Web3.keccak(text="MINTER_ROLE")
DEFAULT_ADMIN_ROLE = b"\x00" * 32
RESERVE_REPORTER_ROLE = Web3.keccak(text="RESERVE_REPORTER_ROLE")
WRAPPED_TOPIC = Web3.to_hex(Web3.keccak(text="Wrapped(address,uint256,bytes32,uint256)"))
REDEEMED_TOPIC = Web3.to_hex(Web3.keccak(text="RedemptionRequested(uint256,address,uint256,string)"))
# Deposit ids: the bridge mints a whole deposit transaction at once, so every id it makes uses output number 0,
# with the txid's bytes in the order FierCoin shows them: depositIdFor(0x<txid as shown>, 0).
DEPOSIT_VOUT = 0
REMINDER_SECONDS = 3600
# PublicNode returned event logs about 57-60 hours back when measured in December 2026; past
# that a search comes back empty even though events happened. 300,000 blocks is about 37 hours
# at 0.45 s per block, which leaves a margin.
LOG_RETENTION_BLOCKS = 300_000
RECENT_MINT_BLOCKS = 2 * LOG_RETENTION_BLOCKS  # how long a mint is remembered for the peg check
PAYOUT_FEE_ALLOWANCE = 1_000_000  # a payout may be up to 0.01 FIRC short when the fee is taken from it
DUST_SATS = 100_000               # burns that cannot be paid and are smaller than this are only counted
REJECTED_SHOWN = 20               # rejected burns listed by --dry-run (all of them are in the state file)
STUCK_SECONDS = 600               # a mint not mined after this long is signed again at a higher gas price
AHEAD_MARGIN = 1_000              # a burn-scan position this far past every final block seen is a mistake
AHEAD_GRACE = 1_800               # ... once it has stayed so for this many seconds (a lagging server's answers come first)
LAG_WARN_SECONDS = 3_600          # how often the "server answered from a copy that is behind" warning is repeated
OLDEST_MARGIN = 20_000            # --move-burn-scan oldest: this many blocks (2.5 hours) inside what BSC nodes keep
LOOKUP_TRIES = 10                 # polls a mint's sender lookup may fail before the mint is recorded without it
PAID_TIME_MARGIN = 7_200          # a payment counts as possibly a burn's own from 2 hours before the burn on (clocks)
SENDS_PAGE = 500                  # fewest fiercoind wallet entries read per call when listing the custodian's payments
FIRC_SETTLE_SECONDS = 600         # fiercoind must run this long, connected and synced, before its payment list counts
FIRC_MAX_TIP_AGE = 6 * 3600       # ... and its newest block must be younger than this (FierCoin blocks come every ~10 min)
SHORT_HINT = ("If you have just paid a payout, run --mark-paid. If a payout or refund was paid with the network fee "
              "added on top, add that much FIRC to the custodian address and record it with --record-topup. Otherwise "
              "WFIRC may have been minted without a deposit: do not pay anything until this is explained (--dry-run).")

# ── ABI (only the functions and events we use) ───────────────────────────────
WFIRC_ABI = [
    {
        "name": "wrap", "type": "function", "stateMutability": "nonpayable",
        "inputs": [
            {"name": "to",            "type": "address"},
            {"name": "amount",        "type": "uint256"},
            {"name": "fierDepositId", "type": "bytes32"}
        ],
        "outputs": []
    },
    {
        "name": "depositIdFor", "type": "function", "stateMutability": "pure",
        "inputs": [
            {"name": "fierTxId", "type": "bytes32"},
            {"name": "vout",     "type": "uint32"}
        ],
        "outputs": [{"name": "", "type": "bytes32"}]
    },
    {
        "name": "totalSupply", "type": "function", "stateMutability": "view",
        "inputs": [], "outputs": [{"name": "", "type": "uint256"}]
    },
    {
        "name": "reportedReserves", "type": "function", "stateMutability": "view",
        "inputs": [], "outputs": [{"name": "", "type": "uint256"}]
    },
    {
        "name": "paused", "type": "function", "stateMutability": "view",
        "inputs": [], "outputs": [{"name": "", "type": "bool"}]
    },
    {
        "name": "custodyAddress", "type": "function", "stateMutability": "view",
        "inputs": [], "outputs": [{"name": "", "type": "string"}]
    },
    {
        "name": "hasRole", "type": "function", "stateMutability": "view",
        "inputs": [
            {"name": "role",    "type": "bytes32"},
            {"name": "account", "type": "address"}
        ],
        "outputs": [{"name": "", "type": "bool"}]
    },
    {
        "name": "Wrapped", "type": "event", "anonymous": False,
        "inputs": [
            {"name": "to",            "type": "address", "indexed": True},
            {"name": "amount",        "type": "uint256", "indexed": False},
            {"name": "fierDepositId", "type": "bytes32", "indexed": True},
            {"name": "supplyAfter",   "type": "uint256", "indexed": False}
        ]
    },
    {
        "name": "RedemptionRequested", "type": "event", "anonymous": False,
        "inputs": [
            {"name": "id",          "type": "uint256", "indexed": True},
            {"name": "holder",      "type": "address", "indexed": True},
            {"name": "amount",      "type": "uint256", "indexed": False},
            {"name": "fierAddress", "type": "string",  "indexed": False}
        ]
    }
]


def deposit_id(txid):
    """The id a deposit is minted under: depositIdFor(txid, DEPOSIT_VOUT), worked out here as the contract does."""
    return Web3.keccak(bytes.fromhex(txid) + DEPOSIT_VOUT.to_bytes(32, "big"))


def deposit_id_hex(txid):
    return Web3.to_hex(deposit_id(txid))


class Transient(RuntimeError):
    """A passing problem with the BSC node or fiercoind; the next poll tries again."""


class FircError(RuntimeError):
    """An error answer from fiercoind; `code` is its RPC error code (-5: no such transaction in the wallet)."""
    def __init__(self, method, error):
        self.code = error.get("code") if isinstance(error, dict) else None
        super().__init__(f"fiercoind {method}: {error}")


def log_pos(key, rec):
    """(block, log index) of a recorded burn or mint, for chain order. Keys end in :<log index> or :m<log index>."""
    index = rec.get("log_index")
    if index is None:
        try:
            index = int(key.rsplit(":", 1)[1].lstrip("m"))
        except (IndexError, ValueError):
            index = 0
    return rec.get("block", 0), index


def to_sats(amount):
    sats = Decimal(str(amount)) * SATS_PER_FIRC
    if sats != sats.to_integral_value():
        raise ValueError(f"amount {amount} has more than 8 decimals")
    return int(sats)


def fmt_firc(sats):
    return f"{Decimal(sats) / SATS_PER_FIRC:.8f}"


def utc(seconds):
    return datetime.fromtimestamp(seconds, timezone.utc).strftime("%Y-%m-%d %H:%M UTC")


def gwei(wei):
    return f"{Decimal(wei) / Decimal(10**9):f}"


def resolve_path(path):
    return path if os.path.isabs(path) else os.path.join(HERE, path)


def load_env_file(path):
    """Reads KEY=VALUE lines (the last one wins, as in systemd); values already in the environment win."""
    found = {}
    with open(path) as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            if line.startswith("export "):
                line = line[len("export "):]
            key, value = line.split("=", 1)
            key, value = key.strip(), value.strip()
            if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
                value = value[1:-1]
            found[key] = value
    for key, value in found.items():
        os.environ.setdefault(key, value)


def lock_state(state_file):
    """Holds an exclusive lock for the life of the process, so two bridges cannot share one state file."""
    fd = os.open(state_file + ".lock", os.O_CREAT | os.O_RDWR, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        log.error("Another bridge process is using %s. Stop it first (systemctl stop fiercoin-bridge).", state_file)
        sys.exit(1)
    return fd


def receipt_of(w3, txhash):
    """The receipt, or None while there is none. PublicNode answers HTTP 403 for a transaction it has
    no receipt for (not yet mined, never sent, or too old), so any lookup error counts as none."""
    try:
        return w3.eth.get_transaction_receipt(txhash)
    except Exception as exc:
        log.debug("No receipt for %s (%s)", Web3.to_hex(txhash) if not isinstance(txhash, str) else txhash, exc)
        return None


def wait_receipt(w3, txhash, timeout, interval=2):
    deadline = time.time() + timeout
    while True:
        receipt = receipt_of(w3, txhash)
        if receipt is not None or time.time() >= deadline:
            return receipt
        time.sleep(interval)


def is_rate_limit(exc):
    response = getattr(exc, "response", None)
    if response is not None and getattr(response, "status_code", None) == 429:
        return True
    text = str(exc).lower()
    # "request limit reached" (code -32011) is what https://mainnet.base.org answers when asked too often
    return "too many requests" in text or "rate limit" in text or "request limit" in text


# How servers say they do not have the blocks asked about yet (a copy behind the others, behind a load balancer):
# geth, op-geth and reth "block range extends beyond current head block" (PublicNode and mainnet.base.org run op-geth),
# Nethermind and Alchemy "One of the blocks specified in filter ... cannot be found", and "header not found",
# "unknown block" or "block not found" from others. A smaller range does not help, and the answer is not "no events".
NOT_THERE_YET = ("beyond current head", "cannot be found", "header not found", "unknown block", "block not found")


def is_not_there_yet(exc):
    text = str(exc).lower()
    return any(words in text for words in NOT_THERE_YET)


def is_range_error(exc):
    """True when the node refused eth_getLogs because the range or the answer was too big (never for rate
    limiting, or for a node behind the head, which a smaller range does not help)."""
    if is_rate_limit(exc) or is_not_there_yet(exc):
        return False
    text = str(exc).lower()
    return any(words in text for words in ("max results", "more than", "too many results", "response size",
                                           "block range", "range too", "range is too",
                                           # Base's public server answers a big range with HTTP 413
                                           "413 client error", "payload too large", "entity too large"))


def chain_final_block(w3, confs):
    """The newest final block: the node's "finalized" block, or confs blocks behind the head when it has none."""
    try:
        return w3.eth.get_block("finalized")["number"]
    except Exception:
        return w3.eth.block_number - confs


def supply_at(contract, block):
    """Token supply at a block; 0 at a block before the contract was deployed (no code there, so nothing minted)."""
    try:
        return contract.functions.totalSupply().call(block_identifier=block)
    except Exception:
        if not contract.w3.eth.get_code(contract.address, block_identifier=block):
            return 0
        raise


def get_logs_split(w3, flt, start, end):
    """eth_getLogs over [start, end], halving the range when the node refuses it as too big. A node that says it does
    not have those blocks yet raises Transient, so that answer is never taken as "no events"."""
    try:
        return w3.eth.get_logs(dict(flt, fromBlock=start, toBlock=end))
    except Exception as exc:
        if is_not_there_yet(exc):
            raise Transient(f"the BSC server that answered does not have blocks {start}-{end} yet (a copy behind the "
                            f"others); trying again next poll") from exc
        if is_rate_limit(exc):
            raise Transient(f"the BSC server is limiting how often it answers ({exc}); trying again next poll") from exc
        if not is_range_error(exc):
            raise
        if start == end:
            raise RuntimeError(f"BSC block {start} holds more WFIRC events than the BSC node will return in one "
                               f"answer ({exc}), so they cannot be read. Ask for help.") from exc
        mid = (start + end) // 2
        return get_logs_split(w3, flt, start, mid) + get_logs_split(w3, flt, mid + 1, end)


def raw_event_fields(raw):
    """(address, amount) of a Wrapped or RedemptionRequested log, read without decoding its text: the address is the
    one it minted to (Wrapped, topic 1) or the holder who redeemed (RedemptionRequested, topic 2), and the amount is
    the first data word of both."""
    data = bytes(raw["data"])
    amount = int.from_bytes(data[0:32], "big") if len(data) >= 32 else 0
    topics = raw["topics"]
    at = 2 if topics and Web3.to_hex(topics[0]) == REDEEMED_TOPIC else 1
    who = Web3.to_checksum_address("0x" + bytes(topics[at])[-20:].hex()) if len(topics) > at else "?"
    return who, amount


def raw_deposit_id(raw):
    """The deposit id (topic 2, 0x and 64 hex characters) of a Wrapped log, or None."""
    topics = raw["topics"]
    if len(topics) < 3 or Web3.to_hex(topics[0]) != WRAPPED_TOPIC:
        return None
    return Web3.to_hex(topics[2]).lower()


def lookup_tx(w3, txhash):
    """("mined", tx), ("pending", tx), ("missing", None) when the node says it has no such transaction, or
    ("unknown", error). PublicNode's HTTP 403 counts as unknown: it gives it for old transactions too."""
    try:
        tx = w3.eth.get_transaction(txhash)
    except TransactionNotFound:
        return "missing", None
    except Exception as exc:
        return "unknown", exc
    return ("mined" if tx.get("blockNumber") is not None else "pending"), tx


def legacy_tx_fields(raw):
    """(gas price, gas limit) of a signed legacy transaction, the kind the bridge sends."""
    fields = rlp.decode(Web3.to_bytes(hexstr=raw))
    return int.from_bytes(fields[1], "big"), int.from_bytes(fields[2], "big")


def announce_due(key, rec, how=""):
    log.warning("PAYOUT DUE%s: send %s FIRC to %s for burn %s, from the custodian address with \"Subtract fee from "
                "amount\" ticked (change back to it), then run --mark-paid %s <firc txid>",
                how, fmt_firc(rec["amount"]), rec["firc_addr"], key, key)


def pay_sets(amount, count, others, sats, limit=3):
    """How a payment of `sats` to an address can be what --mark-paid accepts for burns there of `amount` in all
    (`count` of them), together with some of the other burns listed for that address (`others`: [(key, amount)]): it
    sends their total, or up to 0.01 FIRC less per burn for the fee. The other burns of each such set, fewest first,
    at most `limit` sets: [()] means those burns alone. [None]: too many burns to try them all, and the payment is at
    least as large."""
    if len(others) > 12:
        return [None] if sats + count * PAYOUT_FEE_ALLOWANCE >= amount else []
    found = []
    for n in range(len(others) + 1):
        for combo in itertools.combinations(others, n):
            total = amount + sum(a for _, a in combo)
            if total - (count + n) * PAYOUT_FEE_ALLOWANCE <= sats <= total:
                found.append(tuple(k for k, _ in combo))
                if len(found) >= limit:
                    return found
    return found


def paid_hold_text(key, rec, found):
    """Why a payout is held because payments out of the custodian address may already have paid it, with the command
    that records each one. found: [(txid, sats, sets, instead, when)] as paid_check gives them."""
    parts = []
    for txid, sats, sets, instead, when in found:
        first = sets[0]
        what = f"FierCoin tx {txid} ({fmt_firc(sats)} FIRC" + (f", sent {utc(when)})" if when else ")")
        if first is None:
            parts.append(f"{what}: if it paid this burn, record it with --mark-paid {key} {txid}, naming in the same "
                         f"command every other burn it paid")
        elif not first:
            parts.append(f"{what}: if it paid this burn, record it with --mark-paid {key} {txid}")
        else:
            parts.append(f"{what} matches this burn together with burn "
                         f"{', '.join(first)}: if it paid them, record them together with "
                         + " ".join(f"--mark-paid {k} {txid}" for k in (key,) + first)
                         + (" (or it paid this burn with other burns listed for this address)" if len(sets) > 1 else ""))
        if instead:
            parts[-1] += (f"; it would fit burn {', '.join(instead)} just as well, so check in your wallet which burns "
                          f"you paid with it before you record it")
    made = f" (made {utc(rec['burn_time'])})" if rec.get("burn_time") else ""
    return (f"payments from the custodian address to {rec['firc_addr']} that no payout or refund is recorded with may "
            f"already have paid this burn{made}. {'. '.join(parts)}. Once the payments named here are recorded for "
            f"other burns, this hold lifts by itself. If none of them paid this burn, release it: --release-hold {key}")


# ── FierCoin RPC helper ───────────────────────────────────────────────────────
class FierCoinRPC:
    def __init__(self, url, user, password, wallet=""):
        self.url  = url.rstrip("/") + (f"/wallet/{wallet}" if wallet else "")
        self.auth = (user, password)
        self._id  = 0

    def call(self, method, *params):
        self._id += 1
        r = requests.post(self.url, auth=self.auth, json={
            "jsonrpc": "1.0", "id": self._id,
            "method": method, "params": list(params)
        }, timeout=30)
        # fiercoind answers RPC errors with HTTP 500 and a JSON body that says what went wrong
        try:
            body = r.json(parse_float=Decimal)
        except ValueError:
            r.raise_for_status()
            raise
        if body.get("error"):
            raise FircError(method, body["error"])
        r.raise_for_status()
        return body["result"]

    def received_txids(self, custodian, minconf):
        received = self.call("listreceivedbyaddress", minconf, False, True, custodian)
        txids = []
        for entry in received:
            if entry.get("address") == custodian:
                for t in entry.get("txids", []):
                    if t not in txids:
                        txids.append(t)
        return txids


# ── Bridge state ──────────────────────────────────────────────────────────────
def new_state():
    return {
        "processed_txids":   [],
        "inflight_mints":    {},
        "last_unwrap_block": 0,
        "highest_final":     0,    # newest final block any answer from the BSC server has named
        "mint_watch_from":   0,    # mints from this BSC block on are checked against bridge_mint_txs
        "bridge_mint_txs":   [],   # BSC tx hashes of the mints this bridge made
        "mint_tx_of":        {},   # deposit txid -> BSC tx of this bridge's mint of it
        "recent_mints":      {},   # deposit txid -> {block, amount} of recent mints, for the peg check
        "unbacked_mints":    {},   # mints this bridge did not make
        "nonce_floors":      {},   # bridge wallet address -> lowest nonce still unused
        "nonce_floor_blocks": {},  # bridge wallet address -> BSC head when that nonce was last known to be right
        "scan_jumps":        [],   # forward --move-burn-scan moves: {"from", "to", "head"} (blocks never read)
        "nonce_wait":        None, # {"address", "nonce", "head"}: unknown nonces seen; no mint until the scan passes head
        "payouts_due":       {},
        "paid_unwraps":      {},
        "rejected_unwraps":  {},
        "topups":            {},   # FierCoin txid -> FIRC you added to the custodian address (--record-topup)
        "small_burns":       {"count": 0, "sats": 0, "through_block": 0},  # zero and dust burns, only counted
        "burn_keys":         "tx:logIndex",  # burns are keyed <BSC tx>:<block-wide log index>
    }


class StateFileError(Exception):
    pass


def state_shape_problem(state):
    """What is wrong with the shape of a state file, or None."""
    def is_int(v):
        return isinstance(v, int) and not isinstance(v, bool)

    def is_time(v):
        return isinstance(v, (int, float)) and not isinstance(v, bool)

    for key, kind in (("processed_txids", list), ("bridge_mint_txs", list), ("inflight_mints", dict),
                      ("mint_tx_of", dict), ("recent_mints", dict), ("unbacked_mints", dict), ("nonce_floors", dict),
                      ("payouts_due", dict), ("paid_unwraps", dict), ("rejected_unwraps", dict), ("topups", dict),
                      ("small_burns", dict)):
        if not isinstance(state[key], kind):
            return f"{key} is not a {'list' if kind is list else 'JSON object'}"
    if not is_int(state["last_unwrap_block"]) or state["last_unwrap_block"] < 0:
        return "last_unwrap_block is not a block number"
    if not is_int(state["highest_final"]) or state["highest_final"] < 0:
        return "highest_final is not a block number"
    if state["mint_watch_from"] is not None and not is_int(state["mint_watch_from"]):
        return "mint_watch_from is not a block number"
    if not all(isinstance(t, str) for t in state["processed_txids"] + state["bridge_mint_txs"]):
        return "a transaction id is not text"
    for name in ("payouts_due", "paid_unwraps", "rejected_unwraps", "recent_mints", "unbacked_mints", "topups",
                 "inflight_mints"):
        for key, rec in state[name].items():
            if not isinstance(rec, dict) or not is_int(rec.get("amount")):
                return f"{name} entry {key} has no amount"
    for key, rec in state["payouts_due"].items():
        if not isinstance(rec.get("firc_addr"), str) or not is_int(rec.get("block")):
            return f"payouts_due entry {key} is incomplete"
        if not all(isinstance(rec.get(f, []), list) and all(isinstance(t, str) for t in rec.get(f, []))
                   for f in ("paid_by", "sends_checked", "released_with")) or not is_int(rec.get("burn_time", 0)) \
                or not is_time(rec.get("recorded_at", 0)):
            return f"payouts_due entry {key} is damaged"
    for name in ("rejected_unwraps", "topups"):
        for key, rec in state[name].items():
            if not is_int(rec.get("made_up_sats", 0)):
                return f"{name} entry {key} is damaged"
    for name in ("recent_mints", "unbacked_mints"):
        for key, rec in state[name].items():
            if not is_int(rec.get("block")):
                return f"{name} entry {key} has no block"
            if not is_time(rec.get("found_at", 0)):
                return f"{name} entry {key} is damaged"
    for key, rec in state["inflight_mints"].items():
        if not all(isinstance(rec.get(f), str) for f in ("bsc_tx", "raw", "to")) or not is_int(rec.get("nonce")):
            return f"inflight_mints entry {key} is incomplete"
    if not all(is_int(v) for v in state["nonce_floors"].values()):
        return "nonce_floors holds something that is not a number"
    if not isinstance(state["nonce_floor_blocks"], dict) or not all(
            is_int(v) for v in state["nonce_floor_blocks"].values()):
        return "nonce_floor_blocks is not a set of block numbers"
    if not isinstance(state["scan_jumps"], list) or not all(
            isinstance(j, dict) and all(is_int(j.get(k)) for k in ("from", "to", "head")) for j in state["scan_jumps"]):
        return "scan_jumps is not a list of moves"
    wait = state["nonce_wait"]
    if wait is not None and not (isinstance(wait, dict) and isinstance(wait.get("address"), str)
                                 and is_int(wait.get("nonce")) and is_int(wait.get("head"))):
        return "nonce_wait is not a nonce and a block"
    if not all(is_int(state["small_burns"].get(k, 0)) for k in ("count", "sats", "through_block")):
        return "small_burns is not a set of counts"
    return None


def token_problem(state, path, contract_address):
    """Why this state file must not be used with the token contract at contract_address, or None. A state file
    from the old WFIRC token lists that token's deposits and burns; read with the new token it would miss or
    repeat them."""
    made_for = state.get("token_contract")
    if made_for and made_for.lower() == contract_address.lower():
        return None
    if made_for:
        return (f"the state file {path} was made for the token contract {made_for}, not {contract_address}. Use the "
                f"state file that was made for this contract, or set STATE_FILE to a new path and run --init-state.")
    return (f"the state file {path} was made for the old WFIRC token (it names no token contract). Keep it with the "
            f"old bridge. For the new token, set STATE_FILE (and PENDING_FILE) to new paths and run --init-state "
            f"to make a new state file.")


def load_state(path):
    try:
        with open(path) as f:
            state = json.load(f)
    except ValueError as exc:
        raise StateFileError(f"the state file {path} is damaged ({exc}). Do not delete it; ask for help.")
    if not isinstance(state, dict):
        raise StateFileError(f"the state file {path} is damaged (not a JSON object). Do not delete it; ask for help.")
    if "mint_watch_from" not in state:
        state["mint_watch_from"] = None  # a file from an older version: set from the chain when the bridge starts
    if "burn_keys" not in state:
        # Earlier versions keyed burns differently (the first one paid them out itself), so a burn read again would
        # look new and could be paid twice.
        if any(state.get(name) for name in ("payouts_due", "paid_unwraps", "rejected_unwraps", "processed_unwraps")):
            raise StateFileError(f"the state file {path} was written by an earlier version of the bridge, and its burn "
                                 f"records cannot be read safely by this one. Move it away (mv {path} {path}.old), "
                                 f"create a new one with --init-state, and ask for help with the burns listed in the "
                                 f"old one.")
        state["burn_keys"] = "tx:logIndex"
    for key, value in new_state().items():
        state.setdefault(key, value)
    # an earlier hand-made state file used this name for the same list
    legacy = state.pop("processed_deposits", [])
    if not isinstance(legacy, list):
        raise StateFileError(f"the state file {path} is damaged (processed_deposits is not a list). Do not delete "
                             f"it; ask for help.")
    for txid in legacy:
        if isinstance(state["processed_txids"], list) and txid not in state["processed_txids"]:
            state["processed_txids"].append(txid)
    state.pop("nonce_floor", None)  # older single value, not tied to a wallet address
    problem = state_shape_problem(state)
    if problem:
        raise StateFileError(f"the state file {path} is damaged ({problem}). Do not delete it; ask for help.")
    for rec in state["payouts_due"].values():
        rec.setdefault("status", "hold" if rec.get("hold") else "due")
        if rec["status"] == "hold":
            rec.setdefault("hold_kind", "peg")
    for rec in state["inflight_mints"].values():
        rec.setdefault("block", 0)  # unknown: too old to search for
        rec.setdefault("old_txs", [])
    for rec in state["rejected_unwraps"].values():
        rec.setdefault("refund_owed", rec.get("reason") != "rejected by you, not paid")
        rec.setdefault("block", 0)
    state["small_burns"].setdefault("through_block", 0)
    return state


def save_state(path, state):
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        json.dump(state, f, indent=2)
        f.flush()
        os.fsync(f.fileno())
    os.chmod(tmp, 0o600)
    os.replace(tmp, path)
    dir_fd = os.open(os.path.dirname(path), os.O_RDONLY)
    try:
        os.fsync(dir_fd)
    finally:
        os.close(dir_fd)


def owed_sats(state, up_to_block=None):
    """FIRC owed for burns: every listed payout (due, being checked, or on hold), and burns that could not be paid
    out (invalid address, below the minimum) until their refund is recorded or you decide against one. Only burns
    up to up_to_block, when given."""
    return (sum(r["amount"] for r in state["payouts_due"].values()
                if up_to_block is None or r["block"] <= up_to_block)
            + sum(r["amount"] for r in state["rejected_unwraps"].values()
                  if r.get("refund_owed") and (up_to_block is None or r["block"] <= up_to_block)))


def unacked_unbacked(state):
    """Mints outside this bridge not dealt with yet (--ack-unbacked); no mints are sent while there are any."""
    return {k: r for k, r in state["unbacked_mints"].items() if not r.get("acked")}


def not_paid_out(rec):
    """A burn whose FIRC stayed in custody for good: payout rejected, refund declined, or WFIRC destroyed."""
    return not rec.get("refund_owed") and not rec.get("refund_txid")


def open_outside_mints(state):
    return {k: r for k, r in state["unbacked_mints"].items() if not r.get("acked") and not r.get("deposit")}


def cover_left(rec):
    """How much of a rejected burn or of FIRC you added can still make up for a mint outside this bridge."""
    if rec.get("made_up_for") and "made_up_sats" not in rec:
        return 0  # used whole by an --ack-unbacked of an earlier version
    return max(0, rec["amount"] - rec.get("made_up_sats", 0))


def max_flow(cap, source, sink):
    """A maximum flow through the small network `cap` ({(from, to): capacity}): {(from, to): flow} (Edmonds-Karp)."""
    flow, nxt = {}, {}
    for u, v in cap:
        nxt.setdefault(u, []).append(v)
        nxt.setdefault(v, []).append(u)

    def spare(u, v):
        return cap.get((u, v), 0) - flow.get((u, v), 0) + flow.get((v, u), 0)

    while True:
        came, queue = {source: None}, [source]
        for u in queue:
            for v in nxt.get(u, []):
                if v not in came and spare(u, v) > 0:
                    came[v] = u
                    queue.append(v)
        if sink not in came:
            return flow
        path, v = [], sink
        while came[v] is not None:
            path.append((came[v], v))
            v = came[v]
        push = min(spare(u, v) for u, v in path)
        for u, v in path:
            back = min(push, flow.get((v, u), 0))  # undo flow the other way first
            if back:
                flow[(v, u)] -= back
            if push > back:
                flow[(u, v)] = flow.get((u, v), 0) + push - back


def allocate_cover(state, keys):
    """What makes up for the given mints outside this bridge: burns after the mint (in chain order) that were
    rejected, declined or destroyed (so their FIRC stays), and FIRC you added after the mint was found. Each record's
    amount counts once: what one mint uses (or an --ack-unbacked used before) is not counted again for another; spare
    FIRC that was there before does not count. The records are shared out so that as much as possible is made up for
    (a record that several mints could use goes where nothing else can). Returns (WFIRC not made up for,
    {(table, key): sats used})."""
    mints = sorted((log_pos(k, state["unbacked_mints"][k]), k) for k in keys
                   if not state["unbacked_mints"][k].get("deposit"))
    burns = sorted((log_pos(k, r), k) for k, r in state["rejected_unwraps"].items()
                   if not_paid_out(r) and cover_left(r) > 0)
    tops = sorted((r.get("recorded_at", 0), k) for k, r in state["topups"].items() if cover_left(r) > 0)
    # Records the same mints can use are pooled, so the network stays about as small as the number of mints however
    # many records there are: a burn can be used by the mints before it in the chain, a top-up by those found before
    # it was recorded.
    pools = {}
    for pos, k in burns:
        users = frozenset(m for at, m in mints if at < pos)
        if users:
            pools.setdefault(users, []).append(("rejected_unwraps", k, cover_left(state["rejected_unwraps"][k])))
    for when, k in tops:
        users = frozenset(m for _, m in mints if when >= state["unbacked_mints"][m].get("found_at", 0))
        if users:
            pools.setdefault(users, []).append(("topups", k, cover_left(state["topups"][k])))
    cap = {}
    for _, m in mints:
        cap[("src", ("mint", m))] = state["unbacked_mints"][m]["amount"]
    for i, (users, members) in enumerate(pools.items()):
        for m in users:
            cap[(("mint", m), ("pool", i))] = state["unbacked_mints"][m]["amount"]
        cap[(("pool", i), "sink")] = sum(left for _, _, left in members)
    flow = max_flow(cap, "src", "sink")
    used = {}
    for i, (users, members) in enumerate(pools.items()):
        share = flow.get((("pool", i), "sink"), 0)
        for table, k, left in members:  # the records of one pool serve the same mints: taken in order
            if share <= 0:
                break
            used[(table, k)] = min(share, left)
            share -= used[(table, k)]
    need = sum(state["unbacked_mints"][m]["amount"] for _, m in mints)
    return need - sum(used.values()), used


def uncovered_sats(state):
    """WFIRC minted outside this bridge, not dealt with and without a deposit behind it, that is not made up for
    since (allocate_cover)."""
    return allocate_cover(state, list(open_outside_mints(state)))[0]


def replace_paid_hold(key, rec, kind, reason):
    """Puts a payout on another hold. If it was held because payments may already have paid it, the new hold still
    names them, with the command that records one."""
    named = rec.pop("paid_by", None) if rec.get("hold_kind") == "paid" else None
    rec.pop("paid_by", None)
    if named:
        reason += (f"; before that, it was on hold because FierCoin tx {', '.join(named)} from the custodian address "
                   f"may already have paid it: if one did, record it with --mark-paid {key} <that txid>")
    rec.update(status="hold", hold_kind=kind, hold=reason)


def refund_hold_advice(key, rec):
    """What to do about a refund on hold: decline it when it is tied to the outside mint; otherwise wait."""
    if rec.get("hold_kind") == "minter":
        return f"Decline the refund with --reject-payout {key}."
    return (f"Deal with the outside mint first ('An outside mint, step by step' in the README); then, if it is an honest "
            f"user's, release it with --release-hold {key} and refund it, or decline it with --reject-payout {key}.")


# ── Bridge ────────────────────────────────────────────────────────────────────
class Bridge:
    def __init__(self, w3, contract, account, firc, cfg, state=None, own_address=None):
        self.w3            = w3
        self.contract      = contract
        self.account       = account
        self.own_address   = account.address if account is not None else own_address
        self.firc          = firc
        self.custodian     = cfg["custodian"]
        self.confirm_min   = cfg["confirm_min"]
        self.state_file    = cfg["state_file"]
        self.pending_file  = cfg["pending_file"]
        self.max_log_range = cfg["max_log_range"]
        self.unwrap_confs  = cfg["unwrap_confs"]
        self.min_unwrap    = cfg["min_unwrap"]
        self.max_gas_price = cfg.get("max_gas_price", 5 * 10**9)
        self.firc_settle   = cfg.get("firc_settle", FIRC_SETTLE_SECONDS)
        self.firc_min_peers = cfg.get("firc_min_peers", 1)
        self.firc_max_tip_age = cfg.get("firc_max_tip_age", FIRC_MAX_TIP_AGE)
        self.chain_id      = w3.eth.chain_id
        self.state         = state if state is not None else load_state(self.state_file)
        if state is None:
            problem = token_problem(self.state, self.state_file, contract.address)
            if problem:
                raise StateFileError(problem)
        self.processed     = set(self.state["processed_txids"])
        self._warned       = {}
        self._custodian_spk = None
        self._last_reminder = 0
        self._own_spend    = {}   # FierCoin txid -> whether it spends from the custodian address
        self._deposit      = {}   # FierCoin txid -> deposit amount (None: not a deposit)
        self._lookup_misses = {}  # BSC tx -> polls in a row its sender could not be looked up
        self._no_block_time = {}  # BSC block -> when BSC last could not give its time
        self._sends_unchecked = False  # the last poll could not check the payouts against the custodian's payments
        self._id_txid      = {}   # deposit id (0x hex) -> FierCoin txid, for the txids worked out so far
        self._ahead_since  = None # when the burn-scan position was first seen past every final block seen
        if self.state["mint_watch_from"] is None:
            self.state["mint_watch_from"] = self.w3.eth.block_number + 1
            log.warning("The state file comes from an older version of the bridge; mints are checked from BSC block "
                        "%d on.", self.state["mint_watch_from"])
        old = self.state.get("failed_unwraps")
        if old:
            log.warning("The state file lists %d burn(s) under failed_unwraps, from an older version of the bridge. "
                        "They are not handled: ask for help.", len(old))

    def save(self):
        try:
            save_state(self.state_file, self.state)
        except Exception as exc:
            log.critical("Could not save the state file %s (%s). Stopping now so that nothing is "
                         "minted twice; fix the problem, then start the bridge again.", self.state_file, exc)
            raise SystemExit(1)

    def mark_processed(self, txid):
        if txid not in self.processed:
            self.processed.add(txid)
            self.state["processed_txids"].append(txid)

    def record_mint(self, txid, bsc_tx, block, amount, also=()):
        """A mint this bridge made: remembered so the mint check knows it, and for the peg check. `also`: other
        transactions signed for the same mint with the same nonce (only one of them can be mined)."""
        self.mark_processed(txid)
        for h in (bsc_tx, *also):
            if h not in self.state["bridge_mint_txs"]:
                self.state["bridge_mint_txs"].append(h)
        self.state["mint_tx_of"][txid] = bsc_tx
        self.state["recent_mints"][txid] = {"block": block, "amount": amount}

    def raise_nonce_floor(self, address, nonce):
        floors = self.state["nonce_floors"]
        floors[address] = max(floors.get(address, 0), nonce + 1)
        # the floor is known to be the wallet's next nonce right now only when nothing else has been sent since
        if self.w3.eth.get_transaction_count(address, "latest") == floors[address]:
            self.state["nonce_floor_blocks"][address] = self.w3.eth.block_number

    def warn(self, key, level, msg, *args, every=None):
        """Logs once per key, or again after `every` seconds."""
        last = self._warned.get(key)
        if last is None or (every is not None and time.time() - last >= every):
            self._warned[key] = time.time()
            log.log(level, msg, *args)

    # ── FierCoin side ─────────────────────────────────────────────────────────
    def spends_custody(self, txid):
        """True when the transaction spends from the custodian address (a payout or a move you made)."""
        if txid not in self._own_spend:
            tx = self.firc.call("gettransaction", txid, True)
            self._own_spend[txid] = any(d.get("category") == "send" for d in tx.get("details", []))
        return self._own_spend[txid]

    def custody_balance_sats(self):
        """FIRC at the custodian address: outputs with CONFIRM_MIN confirmations, plus change from your own
        payouts before it confirms (only the custodian key can have made those)."""
        utxos = self.firc.call("listunspent", 0, 9999999, [self.custodian])
        return sum(to_sats(u["amount"]) for u in utxos
                   if u.get("address") == self.custodian
                   and (u.get("confirmations", 0) >= self.confirm_min or self.spends_custody(u["txid"])))

    def deposit_sats(self, txid, warn=True, min_conf=None):
        """The FIRC this transaction paid to the custodian address, or None if it is not a plain deposit with
        min_conf confirmations (default CONFIRM_MIN)."""
        if txid in self._deposit:
            return self._deposit[txid]
        tx = self.firc.call("gettransaction", txid, True)
        confirmations = tx.get("confirmations", 0)
        if confirmations < (self.confirm_min if min_conf is None else min_conf):
            return None
        details = tx.get("details", [])
        if any(d.get("category") == "send" for d in details):
            if warn:
                self.warn(("not-deposit", txid), logging.WARNING,
                          "Transaction %s spends from the custodian address; it is not a deposit and will not be "
                          "minted", txid)
            sats = None
        else:
            sats = sum(to_sats(d["amount"]) for d in details
                       if d.get("category") == "receive" and d.get("address") == self.custodian) or None
        if confirmations >= self.confirm_min:
            self._deposit[txid] = sats  # kept only once it counts as confirmed for minting too
        return sats

    def unminted_sats(self):
        """Confirmed deposits not minted yet (registered or not). They are in custody but back no WFIRC."""
        total = 0
        for txid in self.firc.received_txids(self.custodian, self.confirm_min):
            if txid in self.processed or txid in self.state["inflight_mints"]:
                continue
            total += self.deposit_sats(txid, warn=False) or 0
        return total

    def load_pending(self):
        if not os.path.exists(self.pending_file):
            self.warn("no-pending-file", logging.WARNING,
                      "No pending file at %s; no deposit has an EVM address yet", self.pending_file)
            return {}
        try:
            with open(self.pending_file) as f:
                return {k.lower(): v for k, v in json.load(f).items()}
        except (ValueError, AttributeError) as exc:
            raise RuntimeError(f"PENDING_FILE {self.pending_file} is not a valid JSON object ({exc})")

    def waiting_deposits(self):
        """(txid, evm address, sats) for every registered, confirmed deposit not yet minted."""
        pending = self.load_pending()
        out = []
        for txid in self.firc.received_txids(self.custodian, self.confirm_min):
            if txid in self.processed or txid in self.state["inflight_mints"]:
                continue
            evm_addr = pending.get(txid)
            if not evm_addr:
                continue
            if not Web3.is_address(evm_addr):
                self.warn(("bad-evm", txid), logging.WARNING,
                          "Deposit %s maps to an invalid EVM address %r — skipping", txid, evm_addr)
                continue
            sats = self.deposit_sats(txid)
            if sats:
                out.append((txid, Web3.to_checksum_address(evm_addr), sats))
        return out

    # ── BSC helpers ───────────────────────────────────────────────────────────
    def final_block(self):
        return chain_final_block(self.w3, self.unwrap_confs)

    def find_mint_events(self, txid, start, end, to=None, amount=None):
        """(BSC tx hash, block) of every Wrapped event for this deposit between start and end, optionally only
        those to `to` for `amount`. The deposit's id is in the event's topics, so BSC is asked for just those."""
        dep = deposit_id_hex(txid)
        topics = [WRAPPED_TOPIC, ("0x" + "0" * 24 + to[2:].lower()) if to else None, dep]
        flt = {"address": self.contract.address, "topics": topics}
        found = []
        while start <= end:
            stop = min(end, start + self.max_log_range - 1)
            for raw in get_logs_split(self.w3, flt, start, stop):
                if raw_deposit_id(raw) != dep:
                    continue
                if amount is None or raw_event_fields(raw)[1] == amount:
                    found.append((Web3.to_hex(raw["transactionHash"]), raw["blockNumber"]))
            start = stop + 1
        return found

    def payout_room(self, at_block, exclude=()):
        """FIRC left over if every WFIRC in supply at at_block and everything owed for burns (see owed_sats) except
        the payouts in `exclude` were paid: custody, less deposits not yet minted, mints in flight or made after
        at_block, the supply at at_block, and what is owed. at_block is the last block the burn scan has read, so the
        supply there matches the burns in the state file; burns after it (added with --scan-tx) are still WFIRC in
        that supply. Negative means the peg is short."""
        supply = supply_at(self.contract, at_block)
        owed = owed_sats(self.state, at_block) - sum(self.state["payouts_due"][k]["amount"] for k in exclude
                                                    if self.state["payouts_due"][k]["block"] <= at_block)
        inflight = sum(r["amount"] for r in self.state["inflight_mints"].values())
        recent = sum(r["amount"] for r in self.state["recent_mints"].values() if r["block"] > at_block)
        return self.custody_balance_sats() - self.unminted_sats() - inflight - recent - supply - owed

    def mint_room(self):
        """The peg check before a mint, at the block the burn scan has read and also now: a mint made since that block
        (by a second copy of the bridge, or anyone else) shows only in the supply now."""
        now = (self.custody_balance_sats() - self.unminted_sats() - self.contract.functions.totalSupply().call()
               - owed_sats(self.state))
        return min(now, self.payout_room(self.state["last_unwrap_block"] - 1))

    # ── Wrap: FIRC deposit → mint WFIRC ───────────────────────────────────────
    def settle_inflight(self):
        """Finishes mints broadcast earlier. Never sends a second, different mint for the same deposit: only the
        same mint again, with the same nonce."""
        for txid, rec in list(self.state["inflight_mints"].items()):
            sender = rec.get("from") or self.own_address
            hashes = [rec["bsc_tx"]] + rec.get("old_txs", [])
            latest = self.w3.eth.get_transaction_count(sender, "latest")
            if latest <= rec["nonce"]:
                # Not mined, and nothing else can have used the nonce: sending the same mint again is always safe.
                self.resend(txid, rec, sender, latest)
                continue

            self.raise_nonce_floor(sender, rec["nonce"])  # the nonce is used, whatever used it
            mined = [(h, r) for h, r in ((h, receipt_of(self.w3, h)) for h in hashes) if r is not None]
            if mined:
                h, receipt = mined[0]  # only one of them can have used the nonce
                del self.state["inflight_mints"][txid]
                if receipt.status == 1:
                    self.record_mint(txid, h, receipt.blockNumber, rec["amount"], also=hashes)
                    log.info("Mint for deposit %s confirmed — BSC tx %s", txid, h)
                else:
                    log.error("Mint for deposit %s failed on-chain (BSC tx %s); it will be tried again", txid, h)
                self.save()
                continue

            # The nonce is used but this node has no receipt for our transactions: either one was mined
            # and its receipt is out of reach, or another transaction took the nonce.
            final = self.final_block()
            searched = rec.get("searched_to", rec["block"] - 1)
            if rec["block"] and searched < final and final - rec["block"] <= LOG_RETENTION_BLOCKS:
                adopted = None
                for h, block in self.find_mint_events(txid, searched + 1, final, rec["to"], rec["amount"]):
                    if h in hashes:
                        adopted = (h, block, False)
                        break
                    status, tx = lookup_tx(self.w3, h)
                    if status == "unknown":
                        raise Transient(f"BSC would not say who sent BSC tx {h}, a mint of deposit {txid}; "
                                        f"trying again next poll")
                    if status == "mined" and tx["from"] == sender:
                        adopted = (h, block, True)
                        break
                    # sent with another key, so not this bridge's mint: the mint check reports it
                if adopted:
                    h, block, foreign = adopted
                    del self.state["inflight_mints"][txid]
                    self.record_mint(txid, h, block, rec["amount"], also=hashes)
                    self.save()
                    log.info("Mint for deposit %s found on-chain in BSC tx %s", txid, h)
                    if foreign:
                        log.critical("The deposit %s was minted by BSC tx %s, which was sent with this bridge's key "
                                     "(%s) but is not a transaction this bridge signed (%s). Is another copy of the "
                                     "bridge running with the same key? If not, that key is in someone else's hands.",
                                     txid, h, sender, " or ".join(hashes))
                    continue
                rec["searched_to"] = final
            self.save()  # the search position and the nonce floor
            names = ", ".join(hashes)
            each = "this transaction" if len(hashes) == 1 else f"each of these {len(hashes)} transactions"
            looks = [(h, *lookup_tx(self.w3, h)) for h in hashes]
            mined_tx = [(h, tx) for h, status, tx in looks if status == "mined"]
            if mined_tx:
                h, tx = mined_tx[0]
                seen = (f"BscScan should show tx {h} in block {tx['blockNumber']}. If it shows Success, run "
                        f"--mark-processed {txid}; if it shows Fail, run --drop-inflight {txid} --checked-bscscan")
            elif all(status == "missing" for _, status, _ in looks):
                seen = (f"BSC knows none of {names}, so another transaction from the bridge wallet used the nonce; "
                        f"if nobody you know sent it, the bridge key is in someone else's hands. Look up {each} on "
                        f"BscScan: if one of them shows Success, run --mark-processed {txid}; only if BscScan shows "
                        f"none of them either, run --drop-inflight {txid}")
            else:
                seen = (f"Look up {each} on BscScan: {names}. If any of them shows Success, run --mark-processed "
                        f"{txid}. Only if BscScan shows none of them at all, or all of them show Fail, run "
                        f"--drop-inflight {txid} --checked-bscscan")
            self.warn(("inflight-unknown", txid), logging.CRITICAL,
                      "CHECK BY HAND: the mint for deposit %s (%s WFIRC to %s) has no receipt, but its nonce %d has "
                      "been used. %s. No new mints until then.",
                      txid, fmt_firc(rec["amount"]), rec["to"], rec["nonce"], seen, every=REMINDER_SECONDS)

    def resend(self, txid, rec, sender, latest):
        """The mint's nonce is still unused: offers the same signed transaction again, and signs the same mint again
        at a higher gas price (same nonce, so still only one can be mined) once it has waited STUCK_SECONDS or BSC
        calls its price too low."""
        stuck = time.time() - rec.get("sent_at", 0) >= STUCK_SECONDS
        try:
            self.w3.eth.send_raw_transaction(rec["raw"])
            log.info("Re-sent the same mint for deposit %s (BSC tx %s)", txid, rec["bsc_tx"])
        except Exception as exc:
            text = str(exc).lower()
            if "already known" in text or "known transaction" in text:
                log.info("Mint for deposit %s (BSC tx %s) is still waiting to be mined", txid, rec["bsc_tx"])
            elif "underpriced" in text or "fee too low" in text or "gas price too low" in text:
                stuck = time.time() - rec.get("sent_at", 0) >= 60  # at most one price step a minute
            else:
                self.warn(("resend", txid), logging.WARNING,
                          "Re-sending the mint for deposit %s failed: %s. It is sent again every poll; if this keeps "
                          "happening, check that the bridge wallet %s has BNB for gas.", txid, exc, sender, every=600)
                return
        if stuck and latest == rec["nonce"]:
            self.reprice(txid, rec, sender)

    def reprice(self, txid, rec, sender):
        if self.account is None or sender != self.account.address:
            self.warn(("stuck-key", txid), logging.WARNING,
                      "The mint for deposit %s (BSC tx %s) is not being mined, and it was signed with %s, not the "
                      "bridge key in use now, so it cannot be signed again at a higher gas price. It keeps being sent "
                      "as it is.", txid, rec["bsc_tx"], sender, every=REMINDER_SECONDS)
            return
        if "gas_price" in rec and "gas" in rec:
            old_price, gas = rec["gas_price"], rec["gas"]
        else:
            old_price, gas = legacy_tx_fields(rec["raw"])
        price = max(self.w3.eth.gas_price, old_price + old_price // 4 + 1)
        if price > self.max_gas_price:
            self.warn(("stuck-price", txid), logging.WARNING,
                      "The mint for deposit %s (BSC tx %s) is not being mined, and signing it again at a higher gas "
                      "price would need %s gwei, more than MAX_GAS_PRICE (%s gwei). It keeps being sent as it is.",
                      txid, rec["bsc_tx"], gwei(price), gwei(self.max_gas_price), every=REMINDER_SECONDS)
            return
        tx = self.contract.functions.wrap(rec["to"], rec["amount"], deposit_id(txid)).build_transaction({
            "from": sender, "nonce": rec["nonce"], "gas": gas, "gasPrice": price, "chainId": self.chain_id})
        signed = self.account.sign_transaction(tx)
        new_tx = Web3.to_hex(signed.hash)
        rec["old_txs"] = rec.get("old_txs", []) + [rec["bsc_tx"]]
        rec.update(bsc_tx=new_tx, raw=Web3.to_hex(signed.raw_transaction), gas_price=price, gas=gas,
                   sent_at=time.time())
        self.save()  # saved before broadcast, like every mint
        log.warning("The mint for deposit %s was not mined at %s gwei; signed it again at %s gwei with the same nonce "
                    "%d (BSC tx %s, replacing %s). Only one of them can be mined.",
                    txid, gwei(old_price), gwei(price), rec["nonce"], new_tx, rec["old_txs"][-1])
        try:
            self.w3.eth.send_raw_transaction(signed.raw_transaction)
        except Exception as exc:
            log.warning("Broadcast of the mint for deposit %s failed: %s — it is sent again next poll", txid, exc)

    def check_topups_registered(self):
        """A deposit recorded as FIRC you added by mistake is never minted; say so once it is registered."""
        if not self.state["topups"]:
            return
        pending = self.load_pending()
        for txid in self.state["topups"]:
            if txid in pending:
                self.warn(("topup-registered", txid), logging.CRITICAL,
                          "FierCoin tx %s is registered for minting to %s, but you recorded it as FIRC you added "
                          "(--record-topup), so it is never minted. If it is that user's deposit, stop the bridge and "
                          "run --unmark %s.", txid, pending[txid], txid, every=REMINDER_SECONDS)

    def process_deposits(self, scan_ok=True):
        self.settle_inflight()
        self.check_topups_registered()
        if self.state["inflight_mints"]:
            return  # one mint at a time; the rest wait until it is settled
        unbacked = unacked_unbacked(self.state)
        if unbacked:
            self.warn("unbacked-no-mint", logging.CRITICAL,
                      "No mints are sent while WFIRC minted outside this bridge is not dealt with (BSC tx %s). "
                      "See --dry-run, then --ack-unbacked.", ", ".join(sorted({r["bsc_tx"] for r in unbacked.values()})),
                      every=REMINDER_SECONDS)
            return
        if not scan_ok:
            if self.waiting_deposits():
                self.warn("scan-behind", logging.WARNING,
                          "Deposits wait to be minted until the burn scan is up to date (it checks every mint on the "
                          "contract before the bridge mints)", every=REMINDER_SECONDS)
            return
        for txid, evm_addr, sats in self.waiting_deposits():
            if self.mint(txid, evm_addr, sats):
                return  # at most one mint per poll, so the RPC's nonce view can catch up

    def nonces_accounted(self, latest):
        """True when every nonce the bridge wallet has used is one this bridge used. Otherwise something else sent
        with the bridge key (a second copy of the bridge, you, or someone with the key): no mint is sent until the
        mint check has read every block up to the head at which that was seen, so a mint among those transactions
        is recorded (or reported) before this bridge could mint the same deposit again."""
        address = self.account.address
        floor = self.state["nonce_floors"].get(address)
        if floor is None and latest == 0:  # a new wallet that has sent nothing yet
            self.state["nonce_floors"][address] = 0
            self.state["nonce_floor_blocks"][address] = self.w3.eth.block_number
            self.save()
            return True
        if floor is not None and latest <= floor:
            if self.state["nonce_wait"] is not None:
                self.state["nonce_wait"] = None
                self.save()
            return True
        # Those transactions were sent after the floor was last known to be right. If the burn scan skipped blocks
        # since then (--move-burn-scan forward), a mint among them may be in blocks it will never read.
        known_at = self.state["nonce_floor_blocks"].get(address, 0)
        skipped = [j for j in self.state["scan_jumps"] if j["to"] > known_at]
        if skipped:
            self.warn(("nonce-skipped", latest), logging.CRITICAL,
                      "The bridge wallet %s has used nonces %s to %d, which this bridge did not use, and the burn scan "
                      "skipped BSC blocks %d to %d (--move-burn-scan), where a mint among those transactions could be. "
                      "No mint is sent until you check them: on BscScan, open the bridge wallet's transactions with "
                      "those nonces. Any you did not send yourself, from a copy of the bridge or an older state file, "
                      "mean someone else has the bridge key: stop and ask for help. For each mint among them run "
                      "--scan-tx <its hash>; if BSC no longer gives its details, look at it on BscScan: only if it "
                      "minted a deposit's exact amount to the address that deposit is registered to, run "
                      "--mark-processed <that deposit txid>; otherwise ask for help. Then run --nonces-checked "
                      "--checked-bscscan.", address, floor if floor is not None else "0", latest - 1,
                      min(j["from"] for j in skipped), max(j["to"] for j in skipped) - 1, every=REMINDER_SECONDS)
            return False
        wait = self.state["nonce_wait"]
        if not wait or wait["address"] != address or wait["nonce"] != latest:
            # saved, so a restart does not start the wait again
            wait = self.state["nonce_wait"] = {"address": address, "nonce": latest, "head": self.w3.eth.block_number}
            self.save()
        seen_at = wait["head"]
        if self.state["last_unwrap_block"] <= seen_at:
            if floor is not None:
                self.warn(("nonce-wait", latest), logging.WARNING,
                          "The bridge wallet %s has used nonces %d to %d, which this bridge did not use. No mint is sent "
                          "until the mint check has read up to BSC block %d.", address, floor, latest - 1, seen_at)
            return False
        if floor is not None:
            log.warning("The bridge wallet %s sent %d transaction(s) that this bridge did not send (nonce %d to %d); the "
                        "mint check has read the blocks they are in. If you sent them yourself (for example to move "
                        "BNB), nothing is wrong. If not, and no second copy of the bridge is running, the bridge key is "
                        "in someone else's hands.", address, latest - floor, floor, latest - 1)
        else:
            log.info("Bridge wallet %s: nonce %d recorded as the next one to use", address, latest)
        self.state["nonce_floors"][address] = latest
        self.state["nonce_floor_blocks"][address] = seen_at
        self.state["nonce_wait"] = None
        self.save()
        return True

    def mint(self, txid, evm_addr, amount_sats):
        room = self.mint_room()
        if room < 0:
            self.warn(("refuse", txid, room), logging.CRITICAL,
                      "REFUSING to mint %s WFIRC for deposit %s: WFIRC supply plus what is owed for burns is %s FIRC "
                      "more than the FIRC held for them. %s", fmt_firc(amount_sats), txid, fmt_firc(-room), SHORT_HINT)
            return

        latest  = self.w3.eth.get_transaction_count(self.account.address, "latest")
        pending = self.w3.eth.get_transaction_count(self.account.address, "pending")
        if pending != latest:
            self.warn(("bridge-pending", latest, pending), logging.WARNING,
                      "The bridge wallet seems to have a transaction waiting to be mined (or the BSC node's answer is "
                      "a moment old); new mints wait for it")
            return
        floor = self.state["nonce_floors"].get(self.account.address, 0)
        if latest < floor:
            self.warn(("nonce-behind", latest), logging.WARNING,
                      "The BSC node is behind (bridge nonce %d, already used up to %d); waiting for it to catch up",
                      latest, floor - 1)
            return
        if not self.nonces_accounted(latest):
            return
        # A mint of this deposit made since the last block the mint check read (a second copy of the bridge) is not in
        # this state file yet: never mint it again. The mint check records it once it reads that block.
        found = self.find_mint_events(txid, max(1, self.state["last_unwrap_block"] - 1), self.w3.eth.block_number)
        if found:
            self.warn(("minted-meanwhile", txid), logging.WARNING,
                      "Deposit %s already has a mint on BSC (tx %s) that the mint check has not read yet, so it is not "
                      "minted again", txid, found[0][0], every=REMINDER_SECONDS)
            return

        if self.waiting_for_contract(txid, amount_sats):
            return
        fn = self.contract.functions.wrap(evm_addr, amount_sats, deposit_id(txid))
        try:
            gas = fn.estimate_gas({"from": self.account.address})
        except Exception as exc:
            self.warn(("estimate", txid, str(exc)), logging.ERROR,
                      "Mint for deposit %s would fail, so it was not sent: %s", txid, exc)
            return

        gas_price = self.w3.eth.gas_price
        gas_limit = int(gas * 1.25) + 10_000
        tx = fn.build_transaction({
            "from":     self.account.address,
            "nonce":    latest,
            "gas":      gas_limit,
            "gasPrice": gas_price,
            "chainId":  self.chain_id,
        })
        signed = self.account.sign_transaction(tx)
        bsc_tx = Web3.to_hex(signed.hash)

        # Saved before broadcast: from here on a restart re-sends this exact
        # transaction rather than minting the deposit a second time.
        self.state["inflight_mints"][txid] = {
            "bsc_tx":    bsc_tx,
            "raw":       Web3.to_hex(signed.raw_transaction),
            "from":      self.account.address,
            "nonce":     latest,
            "block":     self.w3.eth.block_number,
            "to":        evm_addr,
            "amount":    amount_sats,
            "gas_price": gas_price,
            "gas":       gas_limit,
            "old_txs":   [],
            "sent_at":   time.time(),
        }
        self.save()

        log.info("Minting %s WFIRC to %s for deposit %s — BSC tx %s", fmt_firc(amount_sats), evm_addr, txid, bsc_tx)
        try:
            self.w3.eth.send_raw_transaction(signed.raw_transaction)
        except Exception as exc:
            log.error("Broadcast of the mint for deposit %s failed: %s — the same transaction "
                      "will be sent again next poll", txid, exc)
            return True
        receipt = wait_receipt(self.w3, signed.hash, timeout=60)
        if receipt is None:
            log.warning("Mint for deposit %s not confirmed yet; checking again next poll", txid)
            return True

        del self.state["inflight_mints"][txid]
        self.raise_nonce_floor(self.account.address, latest)
        if receipt.status == 1:
            self.record_mint(txid, bsc_tx, receipt.blockNumber, amount_sats)
            log.info("Minted — BSC tx %s", bsc_tx)
        else:
            log.error("Mint for deposit %s failed on-chain (BSC tx %s)", txid, bsc_tx)
        self.save()
        return True

    def waiting_for_contract(self, txid, amount_sats):
        """True, with a clear message, while the contract would refuse this mint for a reason that is not a fault:
        it is paused, or the reserves last reported do not cover the supply after it."""
        if self.contract.functions.paused().call():
            self.warn("paused", logging.WARNING,
                      "The token contract is paused, so deposit %s (%s WFIRC) waits to be minted until it is unpaused.",
                      txid, fmt_firc(amount_sats), every=REMINDER_SECONDS)
            return True
        reserves = self.contract.functions.reportedReserves().call()
        supply = self.contract.functions.totalSupply().call()
        if supply + amount_sats > reserves:
            try:
                held = f"{fmt_firc(self.custody_balance_sats())} FIRC"
            except Exception:
                held = "an amount fiercoind could not say just now"
            self.warn(("reserves", txid, reserves), logging.WARNING,
                      "WAITING FOR A RESERVES REPORT: deposit %s (%s WFIRC) is not minted yet. The contract mints only "
                      "while its supply stays within the reserves last reported (%s FIRC), and after this mint the "
                      "supply would be %s. The custodian address holds %s. From the wallet with the reserve-reporter "
                      "job, call reportReserves with what the custodian address really holds (in sats: %s FIRC is %d); "
                      "the bridge mints on its own once that is done.",
                      txid, fmt_firc(amount_sats), fmt_firc(reserves), fmt_firc(supply + amount_sats), held,
                      fmt_firc(supply + amount_sats), supply + amount_sats, every=REMINDER_SECONDS)
            return True
        return False

    # ── Unwrap: RedemptionRequested event → payout due ────────────────────────
    def custodian_script(self):
        if self._custodian_spk is None:
            self._custodian_spk = self.firc.call("validateaddress", self.custodian)["scriptPubKey"]
        return self._custodian_spk

    def classify_burn(self, firc_addr, amount):
        """("destroy" | "reject", reason) or ("pay", the address as fiercoind writes it)."""
        if amount < self.min_unwrap:
            return "reject", f"below the {fmt_firc(self.min_unwrap)} FIRC minimum"
        info = self.firc.call("validateaddress", firc_addr.strip())
        if not info.get("isvalid"):
            return "reject", "not a valid FierCoin address"
        if info.get("scriptPubKey") == self.custodian_script():
            return "destroy", "names the custodian address"
        return "pay", info.get("address") or firc_addr.strip()

    def our_mint_txs(self):
        ours = set(self.state["bridge_mint_txs"])
        for rec in self.state["inflight_mints"].values():
            ours.add(rec["bsc_tx"])
            ours.update(rec.get("old_txs", []))
        return ours

    def minter_link(self, addr, pos, known=()):
        """How an address is tied to WFIRC minted outside this bridge before `pos` (block, log index) in the chain,
        or None. Mints with a deposit behind them do not count, nor the mints in `known`."""
        for key, rec in self.state["unbacked_mints"].items():
            if rec.get("deposit") or log_pos(key, rec) >= pos or key in known:
                continue
            if addr == rec.get("to"):
                return f"received WFIRC minted outside this bridge (BSC tx {rec['bsc_tx']})"
            if addr in (rec.get("sender"), rec.get("via")):
                return f"minted WFIRC outside this bridge (BSC tx {rec['bsc_tx']})"
        return None

    def hold_for(self, burner, pos, known=()):
        """(kind, reason) of the hold a burn at `pos` needs because of WFIRC minted outside this bridge, or
        (None, None). Only mints before the burn in the chain count, whatever order they were read in. known: the
        mints already recorded when you released the payout from such a hold (--release-hold); they do not count."""
        link = self.minter_link(burner, pos, known)
        if link:
            return "minter", f"burned by {burner}, which {link}"
        before = [(log_pos(k, r), r) for k, r in self.state["unbacked_mints"].items()
                  if not r.get("acked") and not r.get("deposit") and log_pos(k, r) < pos and k not in known]
        if before:
            first = min(before, key=lambda pr: pr[0])[1]
            return "unbacked", (f"WFIRC was minted outside this bridge before it (BSC tx {first['bsc_tx']}), so it may "
                                f"be a burn of those tokens")
        return None, None

    def bridge_keys(self):
        """Every address this bridge has minted with: the key in use and earlier ones."""
        keys = set(self.state["nonce_floors"]) | {r.get("from") for r in self.state["inflight_mints"].values()}
        keys.add(self.own_address)
        keys.discard(None)
        return keys

    def payments_complete(self):
        """Why fiercoind may not have seen every FierCoin transaction yet, or None. Its list of the custodian address's
        payments, and what it says about a deposit, count only once it has caught up: not syncing or rescanning;
        connected to another FierCoin node; its newest block less than 6 hours old (with an older one, FierCoin Core
        asks only one of its peers for new blocks, and that peer may itself be behind); no connected node that said it
        had more blocks than fiercoind has, unless fiercoind has had that node's headers since; and running for 10
        minutes (a restart, or a whole server put back from a snapshot, starts behind the network). A payment it has
        not seen would make a burn that payment paid look unpaid."""
        problem = check_wallet_ready(self.firc, self.custodian)
        if problem:
            return problem
        if self.firc_min_peers and self.firc.call("getconnectioncount") < self.firc_min_peers:
            return ("fiercoind is not connected to any other FierCoin node (opening your FierCoin wallet, on your PC or "
                    "phone, usually gives it one)" if self.firc_min_peers == 1 else
                    f"fiercoind is connected to fewer than {self.firc_min_peers} other FierCoin nodes")
        tip = self.firc.call("getblockheader", self.firc.call("getbestblockhash"))
        age = time.time() - int(tip["time"])
        if age > self.firc_max_tip_age:
            return (f"fiercoind's newest block is {age / 3600:.0f} hours old, so it may not have caught up with the "
                    f"network (if nobody is mining, check fiercoin-keeper)")
        height = int(tip.get("height", 0))
        for peer in self.firc.call("getpeerinfo"):
            start, known = int(peer.get("startingheight", -1)), int(peer.get("synced_headers", -1))
            if start > height and known < start:
                return (f"the FierCoin node {peer.get('addr', '?')} had {start} blocks when it connected, and fiercoind "
                        f"has {height} and has not had that node's headers yet")
        up = self.firc.call("uptime")
        if up < self.firc_settle:
            return (f"fiercoind started {up // 60} minute(s) ago and may not have caught up with the network yet (it "
                    f"counts after {self.firc_settle // 60} minutes)")
        return None

    def deposit_match(self, text, to, amount):
        """What a mint's FierCoin text says about deposits: ("inflight", txid) for a deposit this bridge is minting;
        ("deposit", txid, registered to `to`, has CONFIRM_MIN confirmations) for a deposit in a block, not minted yet,
        that paid exactly `amount`; or None. A passing fiercoind problem raises Transient, so the mint is read again
        next poll."""
        if not text or not TXID_RE.match(text) or text in self.processed:
            return None
        if text in self.state["inflight_mints"]:
            return "inflight", text
        try:
            # one confirmation is enough to know the mint has FIRC behind it (this fiercoind may be a block behind)
            sats = self.deposit_sats(text, warn=False, min_conf=1)
            confirmed = sats is not None and self.deposit_sats(text, warn=False) is not None
            registered = self.load_pending().get(text)
        except FircError as exc:
            if exc.code != -5:  # -5: the wallet has no such transaction
                raise Transient(f"fiercoind could not say whether {text} is a deposit ({exc}); trying again next poll")
            sats, confirmed, registered = None, False, None
        except Exception as exc:
            raise Transient(f"could not check whether {text} is a deposit ({exc}); trying again next poll")
        if sats is None:
            # The wallet does not know it: that counts only once fiercoind has caught up (after a whole server is put
            # back from a snapshot, the bridge's own mints since then name deposits it has not seen yet).
            try:
                behind = self.payments_complete()
            except Exception as exc:
                behind = f"fiercoind did not answer ({exc})"
            if behind:
                raise Transient(f"{behind}, so it cannot say yet whether {text} is a deposit; trying again next poll")
        if sats != amount:
            return None
        return "deposit", text, (registered or "").lower() == to.lower(), confirmed

    def txid_of_deposit_id(self, dep):
        """The FierCoin txid whose deposit id is `dep`, among the txids the bridge knows (minted, being minted,
        registered, or paid to the custodian address), or None. A passing fiercoind problem raises Transient."""
        if not dep:
            return None
        dep = dep.lower()
        if dep not in self._id_txid:
            try:
                known = set(self.processed) | set(self.state["inflight_mints"]) | set(self.state["topups"])
                known |= set(self.load_pending())
                known |= set(self.firc.received_txids(self.custodian, 0))
            except Exception as exc:
                raise Transient(f"could not list the deposits to match a mint's deposit id ({exc}); trying again "
                                f"next poll")
            for txid in known:
                if TXID_RE.match(txid):
                    self._id_txid.setdefault(deposit_id_hex(txid), txid)
        return self._id_txid.get(dep)

    def wrapped_text(self, raw):
        """The txid of the deposit a Wrapped event names, when the bridge knows it. A deposit id that matches no
        known txid counts only once fiercoind has caught up (it may not have seen that deposit yet)."""
        txid = self.txid_of_deposit_id(raw_deposit_id(raw))
        if txid is None:
            try:
                behind = self.payments_complete()
            except Exception as exc:
                behind = f"fiercoind did not answer ({exc})"
            if behind:
                raise Transient(f"{behind}, so it cannot say yet which deposit mint {Web3.to_hex(raw['transactionHash'])}"
                                f" names; trying again next poll")
        return txid

    def check_mint(self, key, bsc_tx, raw, ours, out):
        """A Wrapped event: fine when this bridge sent it (recorded, if the state file did not know it yet), otherwise
        recorded and reported."""
        if raw["blockNumber"] < self.state["mint_watch_from"] or bsc_tx in ours or key in self.state["unbacked_mints"]:
            return
        to, amount = raw_event_fields(raw)
        block = raw["blockNumber"]
        status, tx = lookup_tx(self.w3, bsc_tx)
        if status in ("mined", "pending"):
            sender = tx["from"]
            via = tx["to"] if tx.get("to") and tx["to"] != self.contract.address else None
            self._lookup_misses.pop(bsc_tx, None)
        else:
            # BSC answers for mined transactions this recent, so this is passing: the blocks are read again next poll
            self._lookup_misses[bsc_tx] = self._lookup_misses.get(bsc_tx, 0) + 1
            if self._lookup_misses[bsc_tx] < LOOKUP_TRIES:
                raise Transient(f"BSC would not say who sent BSC tx {bsc_tx}, a WFIRC mint; trying again next poll")
            sender = via = None
        text = self.wrapped_text(raw)
        match = self.deposit_match(text, to, amount)
        own_keys = self.bridge_keys()

        if match and match[0] == "inflight":
            txid = match[1]
            rec = self.state["inflight_mints"][txid]
            rec_sender = rec.get("from") or self.own_address
            if (sender is not None and sender == rec_sender and rec["to"] == to and rec["amount"] == amount
                    and tx.get("nonce") == rec["nonce"]):
                # It used the in-flight mint's own nonce, so the transactions this bridge signed for it can never be
                # mined: this is that mint, signed again by an older state file or a second copy of the bridge. (Any
                # other nonce proves nothing: this bridge's own transaction may have been mined too.)
                hashes = [rec["bsc_tx"]] + rec.get("old_txs", [])
                del self.state["inflight_mints"][txid]
                self.raise_nonce_floor(rec_sender, rec["nonce"])
                self.record_mint(txid, bsc_tx, block, amount, also=hashes)
                out["alerts"].append((logging.WARNING, "Mint for deposit %s found on-chain in BSC tx %s, signed with this "
                                      "bridge's key but not by this state file (an older copy of the state file was put "
                                      "back, or a second copy of the bridge ran). Recorded as minted.", (txid, bsc_tx)))
                return
            match = None
        backed = None
        if match:
            txid, to_registered, confirmed = match[1], match[2], match[3]
            if sender is not None and sender == self.own_address and to_registered and confirmed:
                self.record_mint(txid, bsc_tx, block, amount)
                out["alerts"].append((logging.WARNING, "Found a mint of deposit %s by this bridge's key that the state "
                                      "file did not record (BSC tx %s). It is now recorded as minted, so it will not be "
                                      "minted again. This happens when an older copy of the state file was put back, or "
                                      "a second copy of the bridge ran with the same key; if neither happened, ask for "
                                      "help.", (txid, bsc_tx)))
                return
            if to_registered:
                backed = txid  # the depositor got their WFIRC, and the deposit's FIRC is held for it
        rec = {"bsc_tx": bsc_tx, "to": to, "amount": amount, "block": block, "log_index": raw["logIndex"],
               "sender": sender, "via": via, "text": (text or "")[:120], "deposit_id": raw_deposit_id(raw),
               "acked": False, "found_at": time.time()}
        if match and not backed:
            rec["claims"] = match[1]  # names a deposit, with its amount, but went to an address it is not registered to
        whose = (" — this bridge's own key" if sender == self.own_address
                 else " — an earlier key of this bridge" if sender in own_keys
                 else f", through contract {via}" if via else "")
        if backed:
            rec["deposit"] = backed
            self.mark_processed(backed)
            self.state["unbacked_mints"][key] = rec
            registered = ""
            if not match[3]:
                registered = (f" It was minted before the deposit had {self.confirm_min} confirmations, which this "
                              f"bridge never does.")
            out["alerts"].append((logging.CRITICAL, "MINT OUTSIDE THIS BRIDGE: BSC tx %s (block %d, sent by %s%s) minted "
                                  "deposit %s exactly (%s WFIRC to %s). That deposit's FIRC is held, so no WFIRC is left "
                                  "without FIRC behind it, and the deposit is now recorded as minted so it is not "
                                  "minted again.%s But whoever sent it can mint: no more mints are sent until you deal "
                                  "with it; see 'An outside mint, step by step' in the README.",
                                  (bsc_tx, block, sender or "an unknown address", whose, backed, fmt_firc(amount), to,
                                   registered)))
            return
        self.state["unbacked_mints"][key] = rec
        claim = ""
        if rec.get("claims"):
            claim = (f" It names deposit {rec['claims']} with that deposit's amount, but went to {to}, which is not the "
                     f"address the deposit is registered to, so it is treated as WFIRC without FIRC behind it and the "
                     f"deposit is still minted to its registered address once you have dealt with this. Only if {to} "
                     f"really is the depositor's (you changed the registration, or put back an older state file) run "
                     f"--mint-is-deposit {bsc_tx}.")
        out["alerts"].append((logging.CRITICAL, "WFIRC MINTED OUTSIDE THIS BRIDGE: %s WFIRC to %s in BSC tx %s (block %d, "
                              "sent by %s%s%s). Someone else can mint, so no more mints are sent and the payouts of "
                              "burns after it are put on hold. Do not pay anything; see 'When something goes wrong' in "
                              "the README.%s",
                              (fmt_firc(amount), to, bsc_tx, block, sender or "an unknown address", whose,
                               ", so that key is in someone else's hands" if sender == self.own_address else "", claim)))
        self.hold_later_burns(key, rec, out)

    def hold_later_burns(self, mint_key, mint, out):
        """Burns already recorded that come after a mint outside this bridge in the chain (read earlier with --scan-tx,
        or out of order) get the hold they would have had if the mint had been read first."""
        mint_at = log_pos(mint_key, mint)
        relisted, paid = [], []
        for k, r in self.state["payouts_due"].items():
            pos = log_pos(k, r)
            if pos <= mint_at or not (r["status"] in ("new", "due") or r.get("hold_kind") in ("peg", "paid")):
                continue
            kind, reason = self.hold_for(r["evm_addr"], pos, known=set(r.get("released_with", ())))
            if kind:
                if r["status"] == "due":
                    relisted.append(k)
                replace_paid_hold(k, r, kind, reason)  # once released, the payment check runs again
                out["held"].append(k)
        for k, r in self.state["rejected_unwraps"].items():
            if r.get("refund_owed") and not r.get("hold_kind") and log_pos(k, r) > mint_at:
                kind, reason = self.hold_for(r["evm_addr"], log_pos(k, r))
                if kind:
                    r.update(hold_kind=kind, hold=reason)
                    out["held_refunds"].append(k)
        for k, r in self.state["paid_unwraps"].items():
            if log_pos(k, r) > mint_at:
                paid.append(k)
        if relisted:
            out["alerts"].append((logging.CRITICAL, "These payouts were listed as PAYOUT DUE, but WFIRC minted outside "
                                  "this bridge comes before them in the chain, so they are now ON HOLD: %s. Do not pay "
                                  "them. If you already paid one, record it with --mark-paid as usual.",
                                  (", ".join(relisted),)))
        if paid:
            out["alerts"].append((logging.CRITICAL, "%d payout(s) already paid were for burns after that mint: %s. "
                                  "Check who burned them (--dry-run, BscScan).",
                                  (len(paid), ", ".join(paid[:10]) + (" ..." if len(paid) > 10 else ""))))

    def reject_burn(self, key, burner, amount, reason, raw, index, out, firc_addr=None, refund=True):
        """Burns that cannot be paid are recorded, and their FIRC is set aside for a refund by hand until you record
        it (--mark-refunded) or decide against one (--reject-payout). A refund is held like a payout when the burn
        comes after WFIRC minted outside this bridge. Zero and dust burns are only counted, so nobody can fill the
        state file cheaply. refund=False: a burn that only destroys WFIRC (it names the custodian address)."""
        if amount < DUST_SATS:
            out["small"].append((raw["blockNumber"], amount))
            return
        rec = {"evm_addr": burner, "amount": amount, "reason": reason, "block": raw["blockNumber"], "log_index": index,
               "firc_addr": (firc_addr or "")[:120], "refund_owed": refund}
        if refund:
            kind, why = self.hold_for(burner, (raw["blockNumber"], index))
            if kind:
                rec.update(hold_kind=kind, hold=why)
                out["held_refunds"].append(key)
            out["recorded"] += 1
        else:
            rec["destroyed"] = True
            out["destroyed"].append((key, amount))
        self.state["rejected_unwraps"][key] = rec

    def handle_logs(self, raw_logs):
        """Checks the mints and records the burns among WFIRC event logs, in chain order. Changes the state in memory
        only, and returns what to announce once it is saved."""
        out = {"alerts": [], "held": [], "new": [], "destroyed": [], "recorded": 0, "small": [], "held_refunds": []}
        ours = self.our_mint_txs()
        unique = {}
        for raw in raw_logs:  # a node may repeat a log; the block-wide log index tells copies apart
            unique.setdefault((Web3.to_hex(raw["transactionHash"]), raw["logIndex"]), raw)
        for (bsc_tx, index), raw in sorted(unique.items(), key=lambda kv: (kv[1]["blockNumber"], kv[0][1])):
            if Web3.to_hex(raw["topics"][0]) == WRAPPED_TOPIC:
                self.check_mint(f"{bsc_tx}:m{index}", bsc_tx, raw, ours, out)
                continue
            key = f"{bsc_tx}:{index}"  # only final blocks are read, so the log index never changes
            if key in self.state["payouts_due"] or key in self.state["paid_unwraps"] \
                    or key in self.state["rejected_unwraps"]:
                continue
            try:
                args = self.contract.events.RedemptionRequested().process_log(raw)["args"]
            except Exception:
                burner, amount = raw_event_fields(raw)
                self.reject_burn(key, burner, amount, "its FierCoin address is not readable text", raw, index, out)
                continue
            burner, amount, firc_text = args["holder"], args["amount"], args["fierAddress"]
            kind, detail = self.classify_burn(firc_text, amount)
            if kind == "destroy":
                self.reject_burn(key, burner, amount, "it names the custodian address, so it only destroyed WFIRC",
                                 raw, index, out, firc_text, refund=False)
                continue
            if kind == "reject":
                self.reject_burn(key, burner, amount, detail, raw, index, out, firc_text)
                continue
            rec = {"firc_addr": detail, "amount": amount, "evm_addr": burner, "block": raw["blockNumber"],
                   "log_index": index, "status": "new", "recorded_at": int(time.time()),
                   "redemption_id": args["id"]}  # the contract's number for it (settleRedemption takes it)
            self.burn_time(rec)  # now, while BSC nodes still keep its block; tried again later if it cannot say
            if detail != firc_text.strip():
                rec["firc_addr_as_given"] = firc_text.strip()[:120]
            hold_kind, why = self.hold_for(burner, (raw["blockNumber"], index))
            if hold_kind:
                rec.update(status="hold", hold_kind=hold_kind, hold=why)
            self.state["payouts_due"][key] = rec
            out["held" if rec["status"] == "hold" else "new"].append(key)
        return out

    def announce(self, out, where):
        for level, msg, args in out["alerts"]:
            log.log(level, msg, *args)
        for key, amount in out["destroyed"]:
            log.info("Burn %s names the custodian address — %s WFIRC destroyed, nothing to pay", key, fmt_firc(amount))
        for key in out["held"]:
            rec = self.state["payouts_due"][key]
            log.critical("DO NOT PAY burn %s (%s FIRC to %s, burned by %s): %s",
                         key, fmt_firc(rec["amount"]), rec["firc_addr"], rec["evm_addr"], rec["hold"])
        for key in out["held_refunds"]:
            rec = self.state["rejected_unwraps"][key]
            log.critical("DO NOT REFUND burn %s (%s WFIRC burned by %s, %s): %s. %s", key, fmt_firc(rec["amount"]),
                         rec["evm_addr"], rec["reason"], rec["hold"], refund_hold_advice(key, rec))
        if out["recorded"] or out["small"]:
            log.warning("%d burn(s) in %s cannot be paid out (below the minimum, unreadable, or to an invalid address): "
                        "%d recorded for a refund by hand if one was a mistake (--dry-run lists them), %d zero or too "
                        "small to record", out["recorded"] + len(out["small"]), where, out["recorded"],
                        len(out["small"]))

    def count_small(self, small, through):
        """Adds zero and dust burns to the totals, once per block even when a range is read again."""
        totals = self.state["small_burns"]
        for block, amount in small:
            if block > totals["through_block"]:
                totals["count"] += 1
                totals["sats"] += amount
        totals["through_block"] = max(totals["through_block"], through)

    def process_unwraps(self):
        """Reads mints and burns up to the newest final block, then decides payouts. True once the scan is up to
        date; mints are sent only then."""
        start = self.state["last_unwrap_block"]
        if not start:
            self.warn("no-scan-position", logging.ERROR,
                      "The state file has no burn-scan position, so burns and mints are not being checked and no mints "
                      "are sent. Stop the bridge and run: bridge.py --env-file /etc/fiercoin-bridge.env "
                      "--unwrap-start-block <the BSC block to check burns from>", every=REMINDER_SECONDS)
            return False
        final = self.final_block()
        # A public server can be several copies of the chain behind a load balancer, and a copy can name a final block
        # far behind the others (PublicNode on Base, December 2026: days behind, for some answers only). Final blocks
        # never go back, so an answer below the newest one seen came from such a copy: this poll is skipped.
        seen = self.state["highest_final"]
        if final > seen:
            self.state["highest_final"] = seen = final  # saved with the next save
        if start > seen + AHEAD_MARGIN:
            # Past every final block any answer has named. That is a mistyped position, unless only lagging copies
            # have answered since the bridge started: the ERROR waits until a fresh one had time to answer.
            if self._ahead_since is None:
                self._ahead_since = time.time()
            if time.time() - self._ahead_since >= AHEAD_GRACE:
                self.warn(("scan-ahead", start), logging.ERROR,
                          "The burn-scan position (BSC block %d) is past every final BSC block the server has named "
                          "(the newest is %d), so nothing is being checked and no mints are sent. Stop the bridge and "
                          "run --move-burn-scan with a block at or before %d (and before the token was deployed, if it "
                          "is new).", start, seen, seen, every=REMINDER_SECONDS)
            else:
                self.warn("scan-ahead-wait", logging.WARNING,
                          "The burn-scan position (BSC block %d) is past the newest final BSC block the server has "
                          "named so far (%d). That happens when the server answers from a copy that is behind; the "
                          "bridge asks again each poll. Nothing to do unless an ERROR about it follows.", start, seen,
                          every=LAG_WARN_SECONDS)
            return False
        self._ahead_since = None
        if final < seen:
            if seen - final > AHEAD_MARGIN:
                self.warn("lagging-server", logging.WARNING,
                          "The BSC server answered from a copy that is behind (final block %d, but it already named "
                          "%d); skipping this check, trying again next poll. Nothing to do; if this comes back every "
                          "hour, use a server that answers the same each time (see 'On Base' in the README).",
                          final, seen, every=LAG_WARN_SECONDS)
            else:
                log.debug("The BSC server named final block %d, below %d named before; skipping this poll", final, seen)
            return False
        if final - start > LOG_RETENTION_BLOCKS:
            self.warn(("retention", start), logging.CRITICAL,
                      "Burn scanning is paused: it is %d blocks behind (at block %d), further back than public BSC "
                      "nodes keep event logs, so burns and mints there could be missed. No mints are sent and no new "
                      "payouts are listed until you deal with it: see 'Burn scan gap' in the README.",
                      final - start, start, every=REMINDER_SECONDS)
            return False
        flt = {"address": self.contract.address, "topics": [[WRAPPED_TOPIC, REDEEMED_TOPIC]]}
        while start <= final:
            end = min(final, start + self.max_log_range - 1)
            raw_logs = get_logs_split(self.w3, flt, start, end)
            before = copy.deepcopy(self.state)
            try:
                out = self.handle_logs(raw_logs)
            except Exception:
                # nothing from a half-read range is kept; it is read again next poll
                self.state.clear()
                self.state.update(before)
                self.processed = set(self.state["processed_txids"])
                raise
            self.state["last_unwrap_block"] = end + 1
            self.count_small(out["small"], end)
            self.save()  # saved before anything about these burns and mints is announced
            self.announce(out, f"blocks {start}-{end}")
            start = end + 1
        self.decide_payouts()
        self.remind_payouts()
        return True

    def decide_payouts(self):
        """Goes through new payouts and those held for the peg, oldest burn first, and lists each as due while the
        FIRC held covers it with every other listed payout set aside. From the first one it does not cover on, all
        of them are held, so a later burn never jumps ahead of an earlier one. Before that, every payout that a
        payment out of the custodian address may already have paid is held, even one already due (an older state
        file was put back, or you paid it and have not run --mark-paid yet); that hold lifts by itself once those
        payments are recorded for other burns. Payouts held for another reason wait for you, and their FIRC stays set
        aside."""
        payouts = self.state["payouts_due"]
        at_block = self.state["last_unwrap_block"] - 1
        for txid, r in list(self.state["recent_mints"].items()):
            if r["block"] < at_block - RECENT_MINT_BLOCKS:
                del self.state["recent_mints"][txid]
        # A safety net: whatever order burns and mints were recorded in, a burn after WFIRC minted outside this bridge
        # is never released by the peg alone.
        linked = []
        for k, r in payouts.items():
            if r["status"] == "new" or (r["status"] == "hold" and r.get("hold_kind") in ("peg", "paid")):
                # a payout you released from such a hold is held again only for an outside mint found since
                kind, why = self.hold_for(r["evm_addr"], log_pos(k, r), known=set(r.get("released_with", ())))
                if kind:
                    replace_paid_hold(k, r, kind, why)
                    linked.append(k)
        if linked:
            self.save()
            for k in linked:
                log.critical("DO NOT PAY burn %s (%s FIRC to %s, burned by %s): %s", k, fmt_firc(payouts[k]["amount"]),
                             payouts[k]["firc_addr"], payouts[k]["evm_addr"], payouts[k]["hold"])
        checked = self.paid_checked()
        was_unchecked, self._sends_unchecked = self._sends_unchecked, False
        if not checked:
            return
        try:
            newly_paid, lifted = self.apply_paid_check(checked)
        except Exception as exc:
            self._sends_unchecked = True
            self.warn("sends-check-failed", logging.ERROR, "Could not list the custodian address's payments (%s), so "
                      "no new payout is announced until they can be checked, and payouts already due must not be paid "
                      "until then either; see 'When something goes wrong' in the README", exc, every=600)
            return
        if newly_paid or lifted:
            self.save()
            for k in newly_paid:
                log.critical("DO NOT PAY burn %s (%s FIRC to %s, burned by %s): %s", k, fmt_firc(payouts[k]["amount"]),
                             payouts[k]["firc_addr"], payouts[k]["evm_addr"], payouts[k]["hold"])
            for k in lifted:
                log.info("Burn %s: the payments its hold named are recorded for other burns now, so it is checked "
                         "again like a new payout", k)
        if was_unchecked:
            log.warning("The custodian address's payments can be checked again: every payout still listed as due has "
                        "been checked against them and may be paid (--dry-run lists them)")
        queue = sorted((k for k in checked if payouts[k]["status"] == "new"
                        or (payouts[k]["status"] == "hold" and payouts[k].get("hold_kind") == "peg")),
                       key=lambda k: (*log_pos(k, payouts[k]), k))
        if not queue:
            return
        try:
            room = self.payout_room(at_block, exclude=set(queue))
        except Exception as exc:
            self.warn("peg-check-failed", logging.ERROR, "Could not check the peg (%s); %d payout(s) wait until it can "
                      "be checked", exc, len(queue), every=600)
            return
        short = sum(payouts[k]["amount"] for k in queue) - room
        released, listed, held = [], [], []
        for k in queue:
            if not held and payouts[k]["amount"] <= room:
                room -= payouts[k]["amount"]
                (released if payouts[k]["status"] == "hold" else listed).append(k)
            else:
                held.append(k)
        newly_held = [k for k in held if payouts[k]["status"] == "new"]
        if not (released or listed or newly_held):
            return
        for k in released + listed:
            payouts[k]["status"] = "due"
            payouts[k].pop("hold", None)
            payouts[k].pop("hold_kind", None)
        for k in newly_held:
            payouts[k].update(status="hold", hold_kind="peg",
                              hold="the FIRC held did not cover it once the WFIRC supply and the payouts before it "
                                   "were set aside")
        self.save()  # announced only once saved
        for k in released + listed:
            announce_due(k, payouts[k], " (hold lifted, the peg is whole again)" if k in released else "")
        if newly_held:
            log.critical("DO NOT PAY: %d new payout(s), %s FIRC, are on hold: the FIRC held is %s FIRC short of the "
                         "WFIRC supply plus what is owed for burns. They are released oldest first once the peg is "
                         "whole again; --dry-run lists them. %s",
                         len(newly_held), fmt_firc(sum(payouts[k]["amount"] for k in newly_held)),
                         fmt_firc(max(0, short)), SHORT_HINT)

    def paid_checked(self):
        """The payouts the payment check looks at: new and due ones and those held for the peg or for a payment."""
        at_block = self.state["last_unwrap_block"] - 1
        return [k for k, r in self.state["payouts_due"].items() if r["block"] <= at_block and
                (r["status"] in ("new", "due") or (r["status"] == "hold" and r.get("hold_kind") in ("peg", "paid")))]

    def apply_paid_check(self, keys, sends=None):
        """Holds the payouts among keys that a payment out of the custodian address may already have paid (even ones
        already due), and lifts such holds once the payments they named are recorded for other burns (they are then
        checked again like new payouts). In memory only. Returns (keys newly held or with a new reason, keys lifted);
        raises when fiercoind cannot list the payments."""
        payouts = self.state["payouts_due"]
        found = self.paid_check(keys, sends)
        newly_paid, lifted = [], []
        for k in keys:
            r = payouts[k]
            if k in found:
                names = [hit[0] for hit in found[k]]
                text = paid_hold_text(k, r, found[k])
                if r.get("hold_kind") != "paid" or r.get("paid_by") != names or r.get("hold") != text:
                    r.update(status="hold", hold_kind="paid", paid_by=names, hold=text)
                    newly_paid.append(k)
            elif r.get("hold_kind") == "paid":
                r["status"] = "new"
                for f in ("hold", "hold_kind", "paid_by"):
                    r.pop(f, None)
                lifted.append(k)
        return newly_paid, lifted

    def custody_sends(self):
        """Payments out of the custodian address that fiercoind's wallet lists: {address: [(txid, sats, time)]}. Left
        out: change back to the custodian address, and transactions that lost to another one (negative confirmations)
        or were abandoned, since those paid nothing. Raises Transient while the list may be missing payments
        (payments_complete). The wallet's whole history is read in one call sized from its transaction count (each
        call makes fiercoind go through every entry up to the ones it returns, so small pages would cost the square of
        the history); more calls follow only if it had more entries than that."""
        problem = self.payments_complete()
        if problem:
            raise Transient(f"{problem}, so its list of the custodian address's payments may be incomplete")
        size = max(SENDS_PAGE, 4 * int(self.firc.call("getwalletinfo").get("txcount", 0)) + SENDS_PAGE)
        out, seen, skip = {}, set(), 0
        while True:
            page = self.firc.call("listtransactions", "*", size, skip, True)
            for t in page:
                if t.get("category") != "send" or t.get("confirmations", 0) < 0 or t.get("abandoned"):
                    continue
                addr, ref = t.get("address"), (t.get("txid"), t.get("vout"), t.get("address"))
                if addr and addr != self.custodian and ref not in seen:  # pages overlap when new entries arrive
                    seen.add(ref)
                    when = t.get("time")  # None: unknown, so it can be any burn's payment
                    out.setdefault(addr, []).append((t["txid"], -to_sats(t["amount"]), None if when is None else int(when)))
            if len(page) < size:
                return out
            skip += size

    def burn_time(self, rec):
        """When the burn was made (its BSC block's time), kept in the record; None while BSC cannot say (asked again
        after 10 minutes)."""
        if "burn_time" not in rec:
            if time.time() - self._no_block_time.get(rec["block"], -600) < 600:
                return None
            try:
                rec["burn_time"] = int(self.w3.eth.get_block(rec["block"])["timestamp"])
            except Exception:
                self._no_block_time[rec["block"]] = time.time()
                return None
        return rec["burn_time"]

    def open_sends(self, rec, sends, exclude=()):
        """The payments out of the custodian address that may have paid this burn: sent to its address no earlier
        than PAID_TIME_MARGIN before the burn, with no payout or refund to that address recorded with them, and not
        ones you said did not pay it (--release-hold). [(txid, sats, time)]"""
        addr = rec["firc_addr"]
        known = {(r.get("firc_txid"), r.get("firc_addr")) for r in self.state["paid_unwraps"].values()}
        known |= {(r.get("refund_txid"), r.get("refunded_to", addr)) for r in self.state["rejected_unwraps"].values()}
        skip = set(rec.get("sends_checked", [])) | set(exclude)
        mine = [s for s in sends.get(addr, []) if (s[0], addr) not in known and s[0] not in skip]
        since = self.burn_time(rec) if mine else None
        return [s for s in mine if since is None or s[2] is None or s[2] >= since - PAID_TIME_MARGIN]

    def paid_check(self, keys, sends=None):
        """{key: [(txid, sats, sets, instead, when)]} for the payouts among keys that a payment out of the custodian address
        may already have paid: one of open_sends whose amount is what --mark-paid would accept for this burn alone, or
        for this burn together with other listed burns to the same address (one payment for several burns; sets as
        pay_sets gives them). instead: other burns to that address the same payment would fit without this one, or
        None. Raises when fiercoind cannot list the payments."""
        if sends is None:
            sends = self.custody_sends()
        payouts = self.state["payouts_due"]
        by_addr = {}
        for k, r in payouts.items():
            by_addr.setdefault(r["firc_addr"], []).append(k)
        found = {}
        for k in keys:
            rec = payouts[k]
            hits = []
            for txid, sats, when in self.open_sends(rec, sends):
                others = [(o, payouts[o]["amount"]) for o in by_addr[rec["firc_addr"]]
                          if o != k and txid not in payouts[o].get("sends_checked", [])
                          and (when is None or self.burn_time(payouts[o]) is None
                               or when >= self.burn_time(payouts[o]) - PAID_TIME_MARGIN)]
                sets = pay_sets(rec["amount"], 1, others, sats)
                if sets:
                    # the same payment may fit other burns to that address just as well (amounts can coincide)
                    instead = [x for x in pay_sets(0, 0, others, sats, limit=1) if x]
                    hits.append((txid, sats, sets, instead[0] if instead else None, when))
            if hits:
                found[k] = hits
        return found

    def remind_payouts(self):
        payouts = self.state["payouts_due"]
        if payouts and time.time() - self._last_reminder >= REMINDER_SECONDS:
            self._last_reminder = time.time()
            count = {s: sum(1 for r in payouts.values() if r["status"] == s) for s in ("due", "hold", "new")}
            log.warning("%d payout(s) due (%s FIRC), %d on hold, %d being checked; --dry-run lists them%s",
                        count["due"], fmt_firc(sum(r["amount"] for r in payouts.values() if r["status"] == "due")),
                        count["hold"], count["new"],
                        ". The custodian address's payments cannot be checked right now: DO NOT PAY any of them until "
                        "they can (see the ERROR)" if self._sends_unchecked else "")

    # ── Reporting ─────────────────────────────────────────────────────────────
    def inflight_unmined_sats(self):
        """Mints in flight whose nonce is still unused: their deposits are in custody but not yet in the supply."""
        total = 0
        for rec in self.state["inflight_mints"].values():
            sender = rec.get("from") or self.own_address
            if sender is None or self.w3.eth.get_transaction_count(sender, "latest") <= rec["nonce"]:
                total += rec["amount"]
        return total

    def report(self):
        s = self.state
        supply = self.contract.functions.totalSupply().call()
        owed = owed_sats(s)
        log.info("WFIRC supply: %s", fmt_firc(supply))
        try:
            behind = self.payments_complete()
        except Exception as exc:
            behind = f"fiercoind did not answer ({exc})"
        if behind:
            log.error("fiercoind is not up to date: %s. Until it is, the custodian balance, the peg and the payouts "
                      "below can be out of date (a payment or deposit it has not seen yet), so do not pay anything "
                      "yet: the bridge announces nothing new until then. See 'When something goes wrong' in the "
                      "README.", behind)
        try:
            custody = self.custody_balance_sats()
            unminted = self.unminted_sats()
            inflight = self.inflight_unmined_sats()
            log.info("Custodian balance: %s FIRC (%d+ confirmations, plus change from your own payouts)",
                     fmt_firc(custody), self.confirm_min)
            if unminted:
                log.info("Deposits not minted yet: %s FIRC (held, but backing no WFIRC yet)", fmt_firc(unminted))
            if inflight:
                log.info("Mints in flight, not mined yet: %s FIRC", fmt_firc(inflight))
            room = custody - unminted - inflight - supply - owed
            if behind:
                log.warning("Peg: not checked until fiercoind is up to date")
            elif room < 0:
                log.critical("PEG BROKEN: %s WFIRC plus %s FIRC owed for burns, but only %s FIRC held for them; no "
                             "mints will be sent, and new payouts are held. %s", fmt_firc(supply), fmt_firc(owed),
                             fmt_firc(custody - unminted - inflight), SHORT_HINT)
            else:
                log.info("Peg OK: every WFIRC and everything owed for burns is backed (%s FIRC to spare)",
                         fmt_firc(room))
            behind = self.final_block() - s["last_unwrap_block"] + 1 if s["last_unwrap_block"] else 0
            if behind > 0:
                log.info("The burn scan is %d block(s) behind (at block %d): burns since then are not listed yet, so "
                         "the FIRC they will need still shows as spare", behind, s["last_unwrap_block"])
            waiting = self.waiting_deposits()
            if waiting:
                for txid, evm_addr, sats in waiting:
                    log.warning("Deposit waiting to be minted: %s — %s WFIRC to %s", txid, fmt_firc(sats), evm_addr)
            else:
                log.info("No deposits waiting to be minted")
        except Exception as exc:
            log.error("Could not read the deposits or the custodian balance: %s", exc)
        for key, rec in s["unbacked_mints"].items():
            what = (f"minted deposit {rec['deposit']} exactly, so FIRC is held for it" if rec.get("deposit")
                    else f"it names deposit {rec['text']}" if rec.get("text")
                    else f"its deposit id: {rec['deposit_id']}" if rec.get("deposit_id") else "")
            if rec.get("acked"):
                log.info("Mint outside this bridge, dealt with: %s WFIRC to %s in BSC tx %s (sent by %s)%s",
                         fmt_firc(rec["amount"]), rec["to"], rec["bsc_tx"], rec.get("sender") or "an unknown address",
                         f"; {what}" if what else "")
                continue
            log.critical("%s, not dealt with yet: %s WFIRC to %s in BSC tx %s (block %d, sent by %s%s)%s. See 'An "
                         "outside mint, step by step' in the README.",
                         "MINT OUTSIDE THIS BRIDGE" if rec.get("deposit") else "WFIRC MINTED OUTSIDE THIS BRIDGE",
                         fmt_firc(rec["amount"]), rec["to"], rec["bsc_tx"], rec["block"],
                         rec.get("sender") or "an unknown address",
                         f", through contract {rec['via']}" if rec.get("via") else "", f"; {what}" if what else "")
        missing = uncovered_sats(s)
        if missing:
            log.critical("%s WFIRC minted outside this bridge is still out there and not made up for (by burns after "
                         "it that were rejected, declined or destroyed, or by FIRC added since): see --ack-unbacked in "
                         "the README", fmt_firc(missing))
        try:
            registered = self.load_pending()
        except Exception:
            registered = {}
        for txid, rec in s["topups"].items():
            log.info("FIRC you added to the custodian address: %s FIRC in FierCoin tx %s", fmt_firc(rec["amount"]), txid)
            if txid in registered:
                log.critical("FierCoin tx %s is registered for minting to %s, but you recorded it as FIRC you added, so "
                             "it is never minted. If it is that user's deposit, run --unmark %s.",
                             txid, registered[txid], txid)
        rejected = list(s["rejected_unwraps"].items())
        for key, rec in rejected[-REJECTED_SHOWN:]:
            if rec.get("destroyed"):
                log.info("Burn %s by %s destroyed %s WFIRC (it names the custodian address)",
                         key, rec["evm_addr"], fmt_firc(rec["amount"]))
            elif rec.get("refund_owed") and rec.get("hold_kind"):
                log.critical("Burn %s by %s of %s WFIRC could not be paid out (%s). REFUND ON HOLD, DO NOT REFUND: %s. "
                             "%s", key, rec["evm_addr"], fmt_firc(rec["amount"]), rec["reason"], rec["hold"],
                             refund_hold_advice(key, rec))
            else:
                log.warning("Burn %s by %s of %s WFIRC could not be paid out (%s)%s",
                            key, rec["evm_addr"], fmt_firc(rec["amount"]), rec["reason"],
                            "; its FIRC is set aside for a refund (--mark-refunded once you pay one)"
                            if rec.get("refund_owed") else "")
        if len(rejected) > REJECTED_SHOWN:
            log.warning("... and %d older burn(s) that could not be paid out (all are listed in the state file)",
                        len(rejected) - REJECTED_SHOWN)
            held_refunds = [k for k, r in rejected[:-REJECTED_SHOWN] if r.get("refund_owed") and r.get("hold_kind")]
            if held_refunds:
                log.critical("Refunds ON HOLD among them, DO NOT REFUND: %s", ", ".join(held_refunds))
        refunds = [r for r in s["rejected_unwraps"].values() if r.get("refund_owed")]
        if refunds:
            log.info("FIRC set aside for refunds of burns that could not be paid out: %s FIRC (%d burn(s))",
                     fmt_firc(sum(r["amount"] for r in refunds)), len(refunds))
        if s["small_burns"]["count"]:
            log.info("%d zero or very small burn(s), %s WFIRC in all, were only counted",
                     s["small_burns"]["count"], fmt_firc(s["small_burns"]["sats"]))
        # A payout listed as due that a payment out of the custodian address may already have paid (an older state file
        # was put back) is shown as on hold here already; the bridge holds it at its next poll.
        due = [k for k, r in s["payouts_due"].items() if r["status"] == "due"]
        looks_paid, unchecked = {}, False
        if due:
            try:
                looks_paid = self.paid_check(due)
            except Exception as exc:
                unchecked = True
                log.error("Could not list the custodian address's payments (%s), so the payouts listed as due below "
                          "could not be checked against them: if an older copy of the state file was put back, one "
                          "of them may already be paid. Do not pay them until the bridge can check them.", exc)
        for key, rec in sorted(s["payouts_due"].items(), key=lambda kv: (kv[1]["block"], kv[1].get("log_index", 0))):
            if key in looks_paid:
                log.critical("Payout ON HOLD, DO NOT PAY: %s FIRC to %s for burn %s (burned by %s): %s",
                             fmt_firc(rec["amount"]), rec["firc_addr"], key, rec.get("evm_addr"),
                             paid_hold_text(key, rec, looks_paid[key]))
            elif rec["status"] == "due" and unchecked:
                log.critical("Payout due, but NOT CHECKED against the custodian address's payments yet, DO NOT PAY "
                             "YET: %s FIRC to %s for burn %s (burned by %s)",
                             fmt_firc(rec["amount"]), rec["firc_addr"], key, rec.get("evm_addr"))
            elif rec["status"] == "due":
                log.warning("Payout due: %s FIRC to %s for burn %s (burned by %s)",
                            fmt_firc(rec["amount"]), rec["firc_addr"], key, rec.get("evm_addr"))
            elif rec["status"] == "new":
                log.warning("Payout being checked, not announced yet (do not pay it yet): %s FIRC to %s for burn %s "
                            "(burned by %s)", fmt_firc(rec["amount"]), rec["firc_addr"], key, rec.get("evm_addr"))
            else:
                log.warning("Payout ON HOLD, DO NOT PAY: %s FIRC to %s for burn %s (burned by %s): %s",
                            fmt_firc(rec["amount"]), rec["firc_addr"], key, rec.get("evm_addr"),
                            rec.get("hold", "on hold"))
        log.info("State: %d deposits minted, %d mints in flight, burn scan at block %s, %d payouts listed, %d paid",
                 len(s["processed_txids"]), len(s["inflight_mints"]), s["last_unwrap_block"],
                 len(s["payouts_due"]), len(s["paid_unwraps"]))


# ── State commands ────────────────────────────────────────────────────────────
def check_wallet_ready(firc, custodian):
    """Why fiercoind's view of the custodian address could be incomplete right now (it does not watch the address, is
    still syncing, or is rescanning), or None."""
    info = firc.call("getaddressinfo", custodian)
    if not (info.get("iswatchonly") or info.get("ismine")):
        return f"the fiercoind wallet does not watch {custodian} (set FIERCOIN_WALLET, or import the address)"
    chain = firc.call("getblockchaininfo")
    if chain.get("initialblockdownload") or chain.get("headers", 0) > chain.get("blocks", 0):
        return f"fiercoind is still syncing (it has {chain.get('blocks')} of {chain.get('headers')} blocks)"
    if firc.call("getwalletinfo").get("scanning"):
        return "the fiercoind wallet is still rescanning"
    return None


def manage_state(args, cfg, w3, contract, firc):
    path = cfg["state_file"]
    lock_state(path)
    notes = []  # (level, message), logged only once the state file is saved

    def fail(msg, *margs):
        log.error(msg + " Nothing was changed.", *margs)
        sys.exit(1)

    def note(level, msg):
        notes.append((level, msg))

    try:
        state = change_state(args, cfg, w3, contract, firc, path, fail, note, notes)
    except Exception as exc:  # fail() ends with SystemExit, which is not caught here
        fail("Could not finish (%s). Wait a minute, then run this again.", exc)
    payouts = state["payouts_due"]
    log.info("Burn scan position: BSC block %d", state["last_unwrap_block"])
    try:
        save_state(path, state)
    except Exception as exc:
        fail("Could not save the state file %s (%s).", path, exc)
    for level, msg in notes:
        if level == "due":
            if msg in payouts and payouts[msg]["status"] == "due":
                announce_due(msg, payouts[msg], " (hold released by you)")
        else:
            log.log(level, "%s", msg)
    log.info("Saved. %d deposits recorded as minted.", len(state["processed_txids"]))


def change_state(args, cfg, w3, contract, firc, path, fail, note, notes):
    """The changes the state commands make, in memory only. Nothing is saved until all of them have gone through."""
    head = w3.eth.block_number
    own_address = None
    if os.environ.get("BRIDGE_EVM_KEY"):
        try:
            own_address = w3.eth.account.from_key(os.environ["BRIDGE_EVM_KEY"]).address
        except Exception:
            pass

    is_new = not os.path.exists(path)
    if args.init_state and not is_new:
        fail("A state file already exists at %s. To start over, move it away first (mv %s %s.old), then run "
             "--init-state again.", path, path, path)
    if is_new and not args.init_state:
        fail("No state file at %s; add --init-state to create one.", path)
    if not is_new:
        try:
            state = load_state(path)
        except StateFileError as exc:
            fail("%s", exc)
        problem = token_problem(state, path, contract.address)
        if problem:
            fail("%s", problem)
        log.info("Updating the existing state file %s", path)
        if args.unwrap_start_block is not None and state["last_unwrap_block"]:
            fail("--unwrap-start-block only applies while the state file has no burn-scan position; use "
                 "--move-burn-scan to move an existing scan position.")
    else:
        supply = contract.functions.totalSupply().call(block_identifier=head)
        try:
            problem = check_wallet_ready(firc, cfg["custodian"])
            existing = [] if problem else firc.received_txids(cfg["custodian"], cfg["confirm_min"])
            custody = 0 if problem else sum(
                to_sats(u["amount"]) for u in firc.call("listunspent", cfg["confirm_min"], 9999999, [cfg["custodian"]])
                if u.get("address") == cfg["custodian"])
        except Exception as exc:
            problem = f"cannot ask fiercoind ({exc})"
        if not problem and not existing and supply > 0:
            problem = "WFIRC has been minted, but fiercoind shows no deposits to the custodian address"
        if not problem and supply > custody:
            problem = (f"WFIRC supply ({fmt_firc(supply)}) is more than the {fmt_firc(custody)} FIRC the custodian "
                       f"address holds, so some WFIRC has no FIRC behind it; fix that first")
        if problem:
            fail("Not creating the state file: %s. Without a complete list of past deposits the bridge could mint "
                 "them again.", problem)
        state = new_state()
        state["token_contract"] = contract.address  # this state file belongs to this token contract only
        state["processed_txids"] = existing
        if custody > supply:
            note(logging.WARNING,
                 f"The custodian address already holds {fmt_firc(custody)} FIRC, more than the {fmt_firc(supply)} "
                 f"tokens in circulation. If some of it backs tokens of the old WFIRC contract, this bridge will count "
                 f"it as spare FIRC and could pay unwraps from it. Use a new custodian address for the new token, or "
                 f"unwrap all old WFIRC through the old bridge before starting this one.")
        for txid in existing:
            note(logging.INFO, f"Existing deposit recorded as already minted: {txid}")
        if existing:
            note(logging.INFO, "If any of these was never minted, run --unmark <txid> before starting the bridge")
        if own_address:
            # transactions the bridge wallet sent before now are accounted for (mints up to the head were covered by
            # the supply check above)
            state["nonce_floors"][own_address] = w3.eth.get_transaction_count(own_address, "latest")
            state["nonce_floor_blocks"][own_address] = head
        log.info("Creating the state file %s", path)

    if args.unwrap_start_block is not None and not 1 <= args.unwrap_start_block <= head + 1:
        fail("--unwrap-start-block must be a BSC block number from 1 to %d.", head + 1)
    if not state["last_unwrap_block"]:
        # Start at the newest final block, not the head: the burn scan only reads final blocks, and on chains where
        # "final" runs far behind the head (on Base it can be hours) a start at the head sits past it and stalls.
        # Starting earlier only means a few more blocks are read.
        start = (args.unwrap_start_block if args.unwrap_start_block is not None
                 else max(1, min(head, chain_final_block(w3, cfg["unwrap_confs"]))))
        state["last_unwrap_block"] = start
        # mints up to the head were covered by the supply check when the state file was created
        state["mint_watch_from"] = head + 1
        if not is_new and args.unwrap_start_block is None:
            note(logging.WARNING, f"This state file had no burn-scan position, so burns are checked from the newest "
                                  f"final block {start}. Burns before it are not checked: if anyone may have burned "
                                  f"WFIRC before now, ask for help.")

    helper = Bridge(w3, contract, None, firc, cfg, state=state, own_address=own_address)
    at_block = state["last_unwrap_block"] - 1

    def check_txid(txid):
        txid = txid.strip().lower()
        if not TXID_RE.match(txid):
            fail("%r is not a FierCoin txid (64 hex characters).", txid)
        return txid

    def room_at(exclude=()):
        try:
            return helper.payout_room(at_block, exclude=exclude)
        except Exception as exc:
            fail("Could not check the peg at BSC block %d (%s). If the bridge has been stopped for a while, start it, "
                 "let the burn scan catch up, stop it, then run this again.", at_block, exc)

    try:
        pending_map = helper.load_pending()
    except RuntimeError as exc:
        fail("%s", exc)

    for txid in map(check_txid, args.mark_processed):
        rec = state["inflight_mints"].pop(txid, None)
        if rec:
            hashes = [rec["bsc_tx"]] + rec.get("old_txs", [])
            for h in hashes:
                if h not in state["bridge_mint_txs"]:
                    state["bridge_mint_txs"].append(h)  # so the mint check counts it as this bridge's
            state["mint_tx_of"][txid] = " or ".join(hashes)  # this bridge minted it: --unmark refuses it
            # not yet in the supply the burn scan has read, wherever it was mined
            state["recent_mints"][txid] = {"block": head, "amount": rec["amount"]}
        helper.mark_processed(txid)
        note(logging.INFO, f"Deposit {txid} recorded as already minted")

    for txid in map(check_txid, args.unmark):
        if txid not in state["processed_txids"]:
            note(logging.INFO, f"Deposit {txid} was not recorded as minted")
            continue
        was_topup = txid in state["topups"]
        if was_topup and txid not in pending_map:
            fail("FierCoin tx %s is FIRC you added to the custodian address (--record-topup), not a deposit. If it is "
                 "really a user's deposit, register it in %s first, then run this again.", txid, cfg["pending_file"])
        if state["mint_tx_of"].get(txid):
            fail("Deposit %s was minted by this bridge (BSC tx %s), so it will not be minted again.",
                 txid, state["mint_tx_of"][txid])
        elsewhere = [r["bsc_tx"] for r in state["unbacked_mints"].values() if r.get("deposit") == txid]
        if elsewhere:
            fail("Deposit %s was minted outside this bridge (BSC tx %s), so it will not be minted again.",
                 txid, elsewhere[0])
        try:
            # any mint naming the deposit, whichever address it went to
            found = helper.find_mint_events(txid, max(1, head - LOG_RETENTION_BLOCKS), head)
        except Exception as exc:
            fail("Could not search BSC for a mint of deposit %s (%s). Try again in a minute.", txid, exc)
        if found:
            fail("Deposit %s was minted in BSC tx %s, so it will not be minted again.", txid, found[0][0])
        state["processed_txids"].remove(txid)
        if was_topup:
            del state["topups"][txid]
            note(logging.WARNING, f"FierCoin tx {txid} is no longer recorded as FIRC you added: it is a deposit "
                                  f"registered for {pending_map[txid]}.")
        note(logging.WARNING, f"Deposit {txid} is no longer recorded as minted; the bridge will mint it. No mint of it "
                              f"is in the BSC logs of the last day and a half, but older ones cannot be searched: check "
                              f"on BscScan that it was never minted before you start the bridge.")
    helper.processed = set(state["processed_txids"])

    for txid in map(check_txid, args.drop_inflight):
        rec = state["inflight_mints"].get(txid)
        if rec is None:
            note(logging.INFO, f"No in-flight mint for deposit {txid}")
            continue
        hashes = [rec["bsc_tx"]] + rec.get("old_txs", [])
        sender = rec.get("from") or own_address
        if sender is None:
            fail("The in-flight mint for deposit %s does not say which wallet sent it, and BRIDGE_EVM_KEY is not set. "
                 "Run this with --env-file /etc/fiercoin-bridge.env.", txid)
        if w3.eth.get_transaction_count(sender, "latest") <= rec["nonce"]:
            fail("The mint for deposit %s (BSC tx %s) can still be mined, so it cannot be dropped. Start the bridge; it "
                 "sends the same mint again (at a higher gas price if it stays stuck).", txid, rec["bsc_tx"])
        receipts = [(h, receipt_of(w3, h)) for h in hashes]
        if any(r is not None and r.status == 1 for _, r in receipts):
            fail("The mint for deposit %s was mined (BSC tx %s); use --mark-processed instead.", txid,
                 next(h for h, r in receipts if r is not None and r.status == 1))
        if all(r is None for _, r in receipts):
            looks = [(h, *lookup_tx(w3, h)) for h in hashes]
            if any(status == "pending" for _, status, _ in looks):
                fail("The mint for deposit %s (BSC tx %s) is waiting to be mined, so it cannot be dropped.", txid,
                     " or ".join(hashes))
            mined = [(h, tx) for h, status, tx in looks if status == "mined"]
            if mined and not args.checked_bscscan:
                fail("BSC has the mint for deposit %s (tx %s, block %d) but will not give its result. Look it up on "
                     "BscScan: if it shows Success, run --mark-processed %s; if it shows Fail, run this again with "
                     "--checked-bscscan.", txid, mined[0][0], mined[0][1]["blockNumber"], txid)
            if not mined and any(status == "unknown" for _, status, _ in looks) and not args.checked_bscscan:
                fail("BSC would not say whether the mint for deposit %s exists. Look up %s on BscScan: %s. If any of "
                     "them shows Success, run --mark-processed %s instead. Only if BscScan shows none of them at all, or "
                     "all of them show Fail, run this again with --checked-bscscan.", txid,
                     "this transaction" if len(hashes) == 1 else f"each of these {len(hashes)} transactions",
                     ", ".join(hashes), txid)
            if rec["block"] and head - rec["block"] <= LOG_RETENTION_BLOCKS:
                try:
                    found = helper.find_mint_events(txid, rec["block"], head, rec["to"], rec["amount"])
                except Exception as exc:
                    fail("Could not search BSC for the mint of deposit %s (%s). Try again in a minute.", txid, exc)
                if found:
                    fail("The deposit %s was minted on-chain (BSC tx %s); use --mark-processed instead.",
                         txid, found[0][0])
            elif not args.checked_bscscan:
                fail("The mint for deposit %s is older than the logs BSC keeps, so it cannot be searched for. Look up "
                     "%s on BscScan: %s. If any of them shows Success, run --mark-processed %s instead. Only if BscScan "
                     "shows none of them at all, or all of them show Fail, run this again with --checked-bscscan.", txid,
                     "this transaction" if len(hashes) == 1 else f"each of these {len(hashes)} transactions",
                     ", ".join(hashes), txid)
            if all(status == "missing" for _, status, _ in looks):
                note(logging.WARNING, f"BSC does not know tx {' or '.join(hashes)}, so another transaction from the "
                                      f"bridge wallet {sender} used nonce {rec['nonce']}. If nobody you know sent it, "
                                      f"the bridge key is in someone else's hands.")
        del state["inflight_mints"][txid]
        note(logging.INFO, f"In-flight mint for deposit {txid} dropped; the bridge will mint it again")

    for txid in map(check_txid, args.record_topup):
        if txid in state["topups"]:
            note(logging.INFO, f"FierCoin tx {txid} is already recorded as FIRC you added")
            continue
        if txid in pending_map:
            fail("FierCoin tx %s is a user's deposit (registered for minting to %s), not FIRC you added.",
                 txid, pending_map[txid])
        if txid in helper.processed or txid in state["inflight_mints"]:
            fail("FierCoin tx %s is recorded as a deposit (minted, or being minted), not FIRC you added.", txid)
        try:
            sats = helper.deposit_sats(txid, warn=False)
        except Exception as exc:
            fail("fiercoind's wallet does not know FierCoin tx %s (%s).", txid, exc)
        if not sats:
            fail("FierCoin tx %s is not a payment to the custodian address with %d confirmations yet.",
                 txid, cfg["confirm_min"])
        state["topups"][txid] = {"amount": sats, "recorded_at": time.time()}
        helper.mark_processed(txid)
        note(logging.INFO, f"Recorded {fmt_firc(sats)} FIRC you added to the custodian address in FierCoin tx {txid}. "
                           f"It backs WFIRC and payouts, and is never minted.")

    final = helper.final_block() if args.scan_tx else None
    scan_logs, scanned = [], []
    for h in args.scan_tx:
        h = h.strip().lower()
        if not BSC_TX_RE.match(h):
            fail("%r is not a BSC transaction hash (0x and 64 hex characters).", h)
        if h in scanned:
            continue
        receipt = receipt_of(w3, h)
        if receipt is None:
            fail("BSC will not give the details of tx %s (not a mined transaction, or too old for this BSC node), so "
                 "the burns and mints in it cannot be read here. Ask for help.", h)
        if receipt.status != 1:
            fail("BSC tx %s failed, so it burned and minted nothing.", h)
        if receipt.blockNumber > final:
            fail("BSC tx %s is not final yet; wait a minute, then run this again.", h)
        logs = [lg for lg in receipt.logs if lg["address"] == contract.address and lg["topics"]
                and Web3.to_hex(lg["topics"][0]) in (WRAPPED_TOPIC, REDEEMED_TOPIC)]
        if not logs:
            fail("BSC tx %s has no WFIRC unwrap (redeem) or mint in it.", h)
        scan_logs.extend(logs)
        scanned.append(h)
    if scan_logs:
        try:
            out = helper.handle_logs(scan_logs)  # all at once: handle_logs goes through them in chain order
        except Exception as exc:
            fail("Could not read the BSC transactions (%s).", exc)
        for level, msg, margs in out["alerts"]:
            note(level, msg % margs)
        for key, amount in out["destroyed"]:
            note(logging.INFO, f"Burn {key} names the custodian address — {fmt_firc(amount)} WFIRC destroyed, nothing "
                               f"to pay")
        for key in out["held"]:
            rec = state["payouts_due"][key]
            note(logging.CRITICAL, f"DO NOT PAY burn {key} ({fmt_firc(rec['amount'])} FIRC to {rec['firc_addr']}, "
                                   f"burned by {rec['evm_addr']}): {rec['hold']}")
        for key in out["held_refunds"]:
            rec = state["rejected_unwraps"][key]
            note(logging.CRITICAL, f"DO NOT REFUND burn {key} ({fmt_firc(rec['amount'])} WFIRC burned by "
                                   f"{rec['evm_addr']}, {rec['reason']}): {rec['hold']}. {refund_hold_advice(key, rec)}")
        for key in out["new"]:
            rec = state["payouts_due"][key]
            note(logging.INFO, f"Burn {key} ({fmt_firc(rec['amount'])} FIRC to {rec['firc_addr']}, burned by "
                               f"{rec['evm_addr']}) recorded. Do not pay it yet: once the burn scan has passed block "
                               f"{rec['block']}, the bridge checks it against the peg and announces it if it is covered.")
        if out["recorded"] or out["small"]:
            note(logging.WARNING, f"{out['recorded'] + len(out['small'])} burn(s) in these transactions cannot be paid "
                                  f"out (below the minimum, unreadable, or to an invalid address)")
        if not (out["alerts"] or out["destroyed"] or out["held"] or out["new"] or out["recorded"] or out["small"]):
            note(logging.INFO, f"BSC tx {', '.join(scanned)}: nothing new (already recorded, or mints by this bridge)")

    payouts, paid = state["payouts_due"], state["paid_unwraps"]
    canonical = {}

    def as_written(addr):
        """The address as fiercoind writes it (bech32 in lower case), so different spellings compare equal."""
        if addr not in canonical:
            info = firc.call("validateaddress", addr)
            canonical[addr] = (info.get("address") or addr) if info.get("isvalid") else addr
        return canonical[addr]

    def payment(firc_txid):
        """The FierCoin payment, once it is in a block."""
        try:
            tx = firc.call("gettransaction", firc_txid, True)
        except Exception as exc:
            try:
                behind = helper.payments_complete()
            except Exception:
                behind = None
            fail("fiercoind's wallet does not know FierCoin tx %s (%s)%s. Do NOT pay again. First check that you "
                 "copied the txid your wallet shows. If you paid from the custodian address, fiercoind has not seen "
                 "that payment yet: wait until your wallet shows it with a confirmation and fiercoind has caught up, "
                 "then run this again. If it was not paid from the custodian address, the bridge cannot see it: ask "
                 "for help.", firc_txid, exc, f"; {behind}" if behind else "")
        if tx.get("confirmations", 0) < 1:
            fail("FierCoin tx %s is not in a block yet (or was replaced). Wait until it has a confirmation, then run "
                 "this again.", firc_txid)
        return tx

    def sends_out(tx):
        """(address, sats) for each payment out of the custodian address. Change back to the custodian address can
        show as a send too; it stays in custody."""
        return [(as_written(d.get("address", "")), -to_sats(d["amount"])) for d in tx.get("details", [])
                if d.get("category") == "send" and as_written(d.get("address", "")) != as_written(cfg["custodian"])]

    def fee_on_top(firc_txid, excess):
        if excess > 0:
            note(logging.CRITICAL, f"FierCoin tx {firc_txid} took {fmt_firc(excess)} FIRC more from the custodian address "
                                   f"than it pays out for burns (the network fee was added on top instead of being "
                                   f"taken from the amount). The peg is now that much short, so mints stop and new "
                                   f"payouts are held: send {fmt_firc(excess)} FIRC to the custodian address from another "
                                   f"wallet, wait for {cfg['confirm_min']} confirmations, and record it with "
                                   f"--record-topup <firc txid>.")

    used = ({r.get("firc_txid") for r in paid.values()}
            | {r.get("refund_txid") for r in state["rejected_unwraps"].values()}) - {None}
    named = [key for key, _ in args.mark_paid]
    twice = sorted({key for key in named if named.count(key) > 1})
    if twice:
        fail("Burn %s is named more than once in --mark-paid.", ", ".join(twice))
    by_payment = {}
    for key, firc_txid in args.mark_paid:
        if key not in payouts:
            fail("No payout listed for burn %s.", key)
        by_payment.setdefault(check_txid(firc_txid), []).append(key)
    addr_of = {key: as_written(payouts[key]["firc_addr"]) for key in named}
    all_sends, sends_error = None, None
    if by_payment or any(k in payouts for k in args.release_hold):
        try:
            all_sends = helper.custody_sends()
        except Exception as exc:
            sends_error = exc
            if by_payment:
                note(logging.WARNING, f"Could not list the custodian address's payments ({exc}), so it was not checked "
                                      f"whether another payment also paid a burn recorded here.")
    for firc_txid, keys in by_payment.items():
        if any(r.get("refund_txid") == firc_txid for r in state["rejected_unwraps"].values()):
            fail("FierCoin tx %s is already recorded as a refund.", firc_txid)
        tx = payment(firc_txid)
        when = tx.get("time")
        for key in keys:
            made = helper.burn_time(payouts[key])
            if made is None:
                seen = payouts[key].get("recorded_at")
                if when and seen and when >= seen:
                    continue  # sent after the bridge recorded the burn, so after the burn
                fail("BSC did not say when burn %s was made (its block %d), so it cannot be checked that FierCoin tx %s "
                     "was sent after it. Wait a minute, then run this again.", key, payouts[key]["block"], firc_txid)
            if when and when < made - PAID_TIME_MARGIN:
                fail("FierCoin tx %s reached the custodian address's wallet at %s, before burn %s was made (%s), so it "
                     "cannot be that burn's payment. Record the payment that paid it.", firc_txid, utc(when), key,
                     utc(made))
        earlier = [k for k, r in paid.items() if r.get("firc_txid") == firc_txid]
        to_addr = {}
        for key in keys:
            to_addr.setdefault(as_written(payouts[key]["firc_addr"]), []).append(key)
        for addr, burns in to_addr.items():
            sent = sum(-to_sats(d["amount"]) for d in tx.get("details", [])
                       if d.get("category") == "send" and as_written(d.get("address", "")) == addr)
            before = [k for k in earlier if as_written(paid[k]["firc_addr"]) == addr]
            need = sum(payouts[k]["amount"] for k in burns) + sum(paid[k]["amount"] for k in before)
            count = len(burns) + len(before)
            if not need - count * PAYOUT_FEE_ALLOWANCE <= sent <= need:
                rest = [(k, r["amount"]) for k, r in payouts.items()
                        if k not in burns and as_written(r["firc_addr"]) == addr]
                sets = [x for x in pay_sets(need, count, rest, sent) if x]
                hint = (" It matches burn " + ", ".join(burns + list(sets[0])) + " together: if it paid them, run "
                        + " ".join(f"--mark-paid {k} {firc_txid}" for k in burns + list(sets[0])) + "."
                        if sets and not before else "")
                fail("FierCoin tx %s sends %s FIRC to %s, but burn(s) %s%s need %s FIRC there. If one payment covers "
                     "several burns, name them all in one command (--mark-paid B1 TX --mark-paid B2 TX).%s",
                     firc_txid, fmt_firc(sent), addr, ", ".join(burns),
                     f" (and {', '.join(before)}, already recorded with it)" if before else "", fmt_firc(need), hint)
        # Once every address this payment sends to has its burns recorded: the custodian address must not have
        # gone down by more than those burns (a fee added on top leaves the peg short).
        sends = sends_out(tx)
        covered = set(to_addr) | {as_written(paid[k]["firc_addr"]) for k in earlier}
        if sends and all(a in covered for a, _ in sends):
            fee_on_top(firc_txid, sum(v for _, v in sends) - to_sats(tx.get("fee", 0))
                       - sum(payouts[k]["amount"] for k in keys) - sum(paid[k]["amount"] for k in earlier))
        payout_addrs = {as_written(r["firc_addr"]) for r in list(payouts.values()) + list(paid.values())}
        for addr, sats in sends:
            if addr not in covered and addr not in payout_addrs:
                note(logging.CRITICAL, f"FierCoin tx {firc_txid} also sent {fmt_firc(sats)} FIRC to {addr}, which is "
                                       f"neither a payout's address nor the custodian address. If that is change, the "
                                       f"custodian address is now that much short, so mints stop and new payouts are "
                                       f"held: send it back to the custodian address, wait for {cfg['confirm_min']} "
                                       f"confirmations, and record it with --record-topup <firc txid>.")
        for addr, burns in to_addr.items():
            # other payments to this address that nothing is recorded with, beyond what the other payouts listed for
            # it could need: one of them may have paid these burns already (an older state file was put back)
            if all_sends is None:
                continue
            rest = [(k, r["amount"]) for k, r in payouts.items() if k not in named and as_written(r["firc_addr"]) == addr]
            others = {}
            # a payment this command records for a burn to this address is recorded with it here (one it records only
            # for burns to other addresses can still have paid this one too)
            recorded_here = {t for t, ks in by_payment.items() if any(addr_of[o] == addr for o in ks)}
            for k in burns:
                companions = rest + [(o, payouts[o]["amount"]) for o in burns if o != k]  # paid together before?
                others.update((t, sats) for t, sats, _ in helper.open_sends(payouts[k], all_sends, exclude=recorded_here)
                              if pay_sets(payouts[k]["amount"], 1, companions, sats))
            need_others = sum(a for _, a in rest)
            extra = sum(others.values()) - need_others
            if others and extra + PAYOUT_FEE_ALLOWANCE * len(others) >= min(payouts[k]["amount"] for k in burns):
                note(logging.CRITICAL, f"Burn {', '.join(burns)} may now be paid twice: FierCoin tx "
                                       f"{', '.join(others)} also sent {fmt_firc(sum(others.values()))} FIRC from the "
                                       f"custodian address to {addr}, and no payout or refund is recorded with "
                                       f"{'it' if len(others) == 1 else 'them'}. If one of them paid this burn as "
                                       f"well, ask its owner to send the extra back; if each paid another burn, record "
                                       f"it for that one with --mark-paid.")
        used.add(firc_txid)
        for key in keys:
            rec = payouts.pop(key)
            named_by_hold = rec.get("paid_by") or TXID_IN_TEXT.findall(rec.get("hold", ""))
            if all_sends is None and rec.get("hold_kind") == "paid" and firc_txid not in named_by_hold:
                note(logging.CRITICAL, f"Burn {key} was on hold because FierCoin tx {', '.join(named_by_hold)} from "
                                       f"the custodian address already seemed to pay it. You recorded FierCoin tx "
                                       f"{firc_txid}: if the earlier one paid this burn too, it was paid twice.")
            elif rec["status"] != "due":
                note(logging.WARNING, f"Burn {key} was {'ON HOLD' if rec['status'] == 'hold' else 'not announced yet'}; "
                                      f"recorded as paid because you paid it")
            rec.update(status="paid", firc_txid=firc_txid, paid_at=time.time())
            paid[key] = rec
            note(logging.INFO, f"Burn {key} recorded as paid in FierCoin tx {firc_txid}")

    for key, firc_txid in args.mark_refunded:
        rec = state["rejected_unwraps"].get(key)
        if rec is None or not rec.get("refund_owed"):
            fail("Burn %s is not a burn waiting for a refund (--dry-run lists them).", key)
        if rec.get("hold_kind"):
            fail("The refund for burn %s is ON HOLD: %s. Do not pay it yet. %s If you already paid it, release it "
                 "first with --release-hold %s, then run this again.", key, rec["hold"], refund_hold_advice(key, rec),
                 key)
        firc_txid = check_txid(firc_txid)
        if firc_txid in used:
            fail("FierCoin tx %s is already recorded as a payout or a refund.", firc_txid)
        tx = payment(firc_txid)
        sends = sends_out(tx)
        if len(sends) != 1:
            fail("FierCoin tx %s must send FIRC from the custodian address to one address (the refund), but it sends "
                 "to %d. Pay each refund on its own.", firc_txid, len(sends))
        to_addr, sent = sends[0]
        if not rec["amount"] - PAYOUT_FEE_ALLOWANCE <= sent <= rec["amount"]:
            fail("FierCoin tx %s sends %s FIRC, but the refund for burn %s is %s FIRC (up to 0.01 FIRC less when the "
                 "fee is taken from it).", firc_txid, fmt_firc(sent), key, fmt_firc(rec["amount"]))
        same = [k for k, r in payouts.items() if as_written(r["firc_addr"]) == to_addr
                and r["amount"] - PAYOUT_FEE_ALLOWANCE <= sent <= r["amount"]]
        if same:
            fail("FierCoin tx %s pays %s FIRC to %s, which is what payout %s is waiting for. If it is that payout, record "
                 "it with --mark-paid %s %s.", firc_txid, fmt_firc(sent), to_addr, same[0], same[0], firc_txid)
        fee_on_top(firc_txid, sent - to_sats(tx.get("fee", 0)) - rec["amount"])
        rec.update(refund_owed=False, refund_txid=firc_txid, refunded_to=to_addr, refunded_at=time.time())
        used.add(firc_txid)
        note(logging.INFO, f"Refund of burn {key} ({fmt_firc(rec['amount'])} FIRC) recorded as paid to {to_addr} in "
                           f"FierCoin tx {firc_txid}")

    for key in args.reject_payout:
        rec = payouts.pop(key, None)
        if rec is None:
            old = state["rejected_unwraps"].get(key)
            if old is not None and old.get("refund_owed"):
                old.update(refund_owed=False, refund_declined_at=time.time())
                note(logging.INFO, f"No refund for burn {key}: its {fmt_firc(old['amount'])} FIRC is no longer set aside")
                continue
            fail("No payout listed for burn %s.", key)
        state["rejected_unwraps"][key] = {
            "evm_addr": rec["evm_addr"], "amount": rec["amount"], "block": rec["block"],
            "firc_addr": rec["firc_addr"], "reason": "rejected by you, not paid", "rejected_at": time.time(),
            "was": rec.get("hold") or rec["status"], "refund_owed": False}
        note(logging.INFO, f"Burn {key} ({fmt_firc(rec['amount'])} FIRC to {rec['firc_addr']}, burned by "
                           f"{rec['evm_addr']}) will not be paid")

    for key in args.release_hold:
        rec = payouts.get(key)
        refund = state["rejected_unwraps"].get(key)
        if rec is None and refund is not None and refund.get("refund_owed") and refund.get("hold_kind"):
            note(logging.WARNING, f"The refund for burn {key} was on hold ({refund['hold']}); it is released because you "
                                  f"asked for it. Record it with --mark-refunded once you pay it.")
            refund["released_from_hold"] = refund.pop("hold")
            refund.pop("hold_kind")
            continue
        if rec is None or rec["status"] != "hold":
            fail("Burn %s is not a payout or refund on hold.", key)
        if rec["block"] > at_block:
            fail("The burn scan has not reached burn %s (block %d) yet. Start the bridge, let it catch up, stop it, then "
                 "run this again.", key, rec["block"])
        if all_sends is None:
            # it is announced as due right away, so it must be checked against the payments first
            fail("Could not list the custodian address's payments (%s), so it cannot be checked whether burn %s was "
                 "already paid. Do not pay it yet: wait until fiercoind is up to date and answers, then run this "
                 "again.", sends_error, key)
        room = room_at(exclude={key})
        if rec["amount"] > room:
            paid_holds = [k for k, r in payouts.items() if r.get("hold_kind") == "paid"]
            first = (f" A payment not recorded yet makes the FIRC look short: if one of the payments that the holds of "
                     f"burn {', '.join(paid_holds)} name paid a listed burn, record it first with the --mark-paid "
                     f"command its hold gives (--dry-run shows them). Otherwise, reject" if paid_holds else " Reject")
            fail("Paying burn %s (%s FIRC) would leave WFIRC or another listed payout without FIRC behind it: only %s "
                 "FIRC is spare once every other payout listed is set aside.%s the payouts you will not pay first "
                 "(--reject-payout), or add FIRC to the custodian address and record it with --record-topup <firc "
                 "txid>.", key, fmt_firc(rec["amount"]), fmt_firc(max(0, room)), first)
        if rec.get("hold_kind") == "minter":
            note(logging.WARNING, f"Burn {key} was {rec['hold']}; it is released because you asked for it")
        if rec.get("hold_kind") == "paid":
            named = rec.get("paid_by") or TXID_IN_TEXT.findall(rec.get("hold", ""))  # older files: the hold names it
            rec["sends_checked"] = sorted(set(rec.get("sends_checked", [])) | set(named))
            note(logging.WARNING, f"Burn {key} was on hold because FierCoin tx {', '.join(named)} might have paid it; "
                                  f"it is released because you said none of them did, and they are not counted as its "
                                  f"payment again. Pay it, then record that payment with --mark-paid.")
        rec["status"] = "due"
        rec["released_from_hold"] = rec.pop("hold", "")
        rec["released_with"] = sorted(state["unbacked_mints"])  # these outside mints do not hold it again
        rec.pop("hold_kind", None)
        rec.pop("paid_by", None)
        notes.append(("due", key))

    if (args.mark_paid or args.release_hold) and all_sends is not None:
        # the holds' advice is brought up to date now, so the next command you run follows current advice
        newly_paid, lifted = helper.apply_paid_check(helper.paid_checked(), all_sends)
        for k in newly_paid:
            note(logging.CRITICAL, f"DO NOT PAY burn {k} ({fmt_firc(payouts[k]['amount'])} FIRC to "
                                   f"{payouts[k]['firc_addr']}): {payouts[k]['hold']}")
        for k in lifted:
            note(logging.INFO, f"Burn {k}: the payments its hold named are recorded for other burns now; the bridge "
                               f"checks it again like a new payout")

    for target in args.mint_is_deposit:
        target = target.strip().lower()
        keys = [k for k, r in state["unbacked_mints"].items() if target in (k.lower(), r["bsc_tx"].lower())]
        if not keys:
            fail("No mint outside the bridge is recorded as %s (--dry-run lists them).", target)
        for key in keys:
            r = state["unbacked_mints"][key]
            # 'claims' is set when the mint was read; one read while fiercoind did not know the deposit yet (an older
            # version, after a whole server was put back) is checked against its text now
            txid = r.get("claims") or (r.get("text", "").strip().lower()
                                       if TXID_RE.match(r.get("text", "").strip().lower()) and not r.get("deposit")
                                       else None)
            if not txid and r.get("deposit_id") and not r.get("deposit"):
                try:
                    txid = helper.txid_of_deposit_id(r["deposit_id"])
                except Exception as exc:
                    fail("Could not match mint %s's deposit id to a deposit (%s). Try again in a minute.",
                         r["bsc_tx"], exc)
            if not txid:
                fail("Mint %s does not name a deposit with that deposit's amount, so it cannot be recorded as one.",
                     r["bsc_tx"])
            if txid in helper.processed:
                fail("Deposit %s is already recorded as minted, so mint %s cannot be its mint as well: it is WFIRC "
                     "without FIRC behind it.", txid, r["bsc_tx"])
            if txid in state["inflight_mints"]:
                fail("The bridge's own mint of deposit %s is already on its way (BSC tx %s), so mint %s cannot be "
                     "recorded as its mint: that deposit is minted by the bridge. Start the bridge and let that mint "
                     "settle (if it is never mined, the bridge sends it again).", txid,
                     state["inflight_mints"][txid]["bsc_tx"], r["bsc_tx"])
            try:
                sats = helper.deposit_sats(txid, warn=False, min_conf=1)
            except Exception as exc:
                fail("fiercoind could not say how much deposit %s paid (%s).", txid, exc)
            if sats != r["amount"]:
                fail("Deposit %s did not pay %s FIRC, so mint %s is not its mint.", txid, fmt_firc(r["amount"]),
                     r["bsc_tx"])
            r["deposit"] = txid
            r.pop("claims", None)
            helper.mark_processed(txid)
            note(logging.WARNING, f"Mint {r['bsc_tx']} ({fmt_firc(r['amount'])} WFIRC to {r['to']}) recorded as the "
                                  f"mint of deposit {txid}, as you said {r['to']} is the depositor's: nothing has to be "
                                  f"made up for it, and {txid} is not minted again. Payouts held because of it stay on "
                                  f"hold until you release or reject each one.")

    acked = []
    for target in args.ack_unbacked:
        target = target.strip().lower()
        keys = [k for k, r in state["unbacked_mints"].items() if target in (k.lower(), r["bsc_tx"].lower())]
        if not keys:
            fail("No mint outside the bridge is recorded as %s (--dry-run lists them).", target)
        for key in keys:
            rec = state["unbacked_mints"][key]
            if rec.get("acked") or key in acked:
                continue
            status, tx = lookup_tx(w3, rec["bsc_tx"])
            if status == "mined":
                rec["sender"] = tx["from"]
                rec["via"] = tx["to"] if tx.get("to") and tx["to"] != contract.address else None
            if rec.get("sender") is None and not args.checked_bscscan:
                fail("BSC would not say who sent mint %s. Look it up on BscScan and take the minter role away from its "
                     "sender (From) and, if its To is not the WFIRC contract, from that contract too; then run this "
                     "again with --checked-bscscan.", rec["bsc_tx"])
            for who in (rec.get("sender"), rec.get("via")):
                if who and contract.functions.hasRole(MINTER_ROLE, who).call():
                    if who == own_address and rec.get("deposit") and args.checked_bscscan:
                        continue  # you checked: an older state file or a second copy of the bridge sent it
                    if who == own_address:
                        fail("Mint %s was sent with this bridge's own key.%s Make a new bridge key, give it the minter "
                             "role, take the role away from %s, put the new key in the settings, then run this again.",
                             rec["bsc_tx"],
                             (" It minted deposit %s exactly, so if you are sure it came from an older copy of the state "
                              "file or a second copy of the bridge (and not from someone else), you may instead run "
                              "this again with --checked-bscscan." % rec["deposit"]) if rec.get("deposit") else
                             " So that key is in someone else's hands.", who)
                    fail("%s, which %s mint %s, still has the minter role. Take it away first (in MetaMask, from the "
                         "owner account), then run this again.", who,
                         "sent" if who == rec.get("sender") else "made", rec["bsc_tx"])
            if rec.get("via") and not args.checked_bscscan:
                fail("Mint %s went through contract %s, so the bridge cannot tell which contract holds the minter role. "
                     "On BscScan, open the WFIRC contract's Events and check that the minter role was taken away again "
                     "(RoleRevoked) from every account it was given to (RoleGranted), except the bridge wallet. Then run "
                     "this again with --checked-bscscan.", rec["bsc_tx"], rec["via"])
            acked.append(key)
    if acked:
        room = room_at()
        if room < 0:
            fail("WFIRC supply plus every payout listed is still %s FIRC more than the FIRC held, so this cannot be "
                 "closed yet. First reject the payouts you will not pay, above all burns of the WFIRC minted outside "
                 "the bridge (--reject-payout; --dry-run shows who burned each one). If WFIRC without FIRC behind it "
                 "is still out there, adding that much FIRC to the custodian address (--record-topup) is the only "
                 "other way, and it backs that WFIRC too, whoever holds it.", fmt_firc(-room))
        missing, made_up = allocate_cover(state, acked)
        if missing and not args.use_spare:
            fail("%s WFIRC minted outside the bridge is still out there and not made up for: the burns after it that "
                 "were rejected, declined or destroyed, and the FIRC added since it was found, do not cover it. The "
                 "custodian address holds enough spare FIRC to cover it, but if you go on, that spare FIRC backs it, "
                 "and whoever holds it can redeem it for FIRC. To accept that, run this again with "
                 "--use-spare. Otherwise reject the burns of it first (--reject-payout), or add that much FIRC "
                 "(--record-topup).", fmt_firc(missing))
        for (table, k), sats in made_up.items():
            r = state[table][k]
            # what this ack used is never counted again for a later outside mint; the rest of it still can be
            r["made_up_sats"] = r.get("made_up_sats", 0) + sats
            r["made_up_for"] = (r.get("made_up_for") or []) + list(acked)
        for key in acked:
            rec = state["unbacked_mints"][key]
            rec.update(acked=True, acked_at=time.time())
            if rec.get("deposit"):
                note(logging.WARNING, f"Mint {rec['bsc_tx']} (deposit {rec['deposit']}, {fmt_firc(rec['amount'])} WFIRC "
                                      f"to {rec['to']}) dealt with: mints resume.")
                continue
            note(logging.WARNING, f"Mint {rec['bsc_tx']} ({fmt_firc(rec['amount'])} WFIRC to {rec['to']}) dealt with: "
                                  f"mints resume, and burns found from now on are handled as usual. Payouts held "
                                  f"because of it stay on hold until you release (--release-hold) or reject "
                                  f"(--reject-payout) each one, and burns by {rec['to']} or by whoever sent the mint "
                                  f"always stay on hold for you.")
        if missing:
            note(logging.WARNING, f"{fmt_firc(missing)} WFIRC minted outside the bridge is still out there and is now "
                                  f"backed by spare FIRC (--use-spare): whoever holds it can redeem it for FIRC.")

    if args.move_burn_scan is not None:
        old = state["last_unwrap_block"]
        oldest = max(1, head - LOG_RETENTION_BLOCKS + OLDEST_MARGIN)  # BSC nodes still keep the logs from here on
        if str(args.move_burn_scan).strip().lower() == "oldest":
            if old >= oldest:
                fail("The burn scan (at block %d) is not behind what BSC nodes keep, so there is nothing to skip. Start "
                     "the bridge and let it catch up.", old)
            new = oldest
        else:
            try:
                new = int(str(args.move_burn_scan).strip())
            except ValueError:
                fail("--move-burn-scan takes a BSC block number or the word oldest (got %r).", args.move_burn_scan)
        if not 1 <= new <= head + 1:
            fail("--move-burn-scan must be a BSC block number from 1 to %d (the next block).", head + 1)
        if new < head - LOG_RETENTION_BLOCKS:
            fail("BSC nodes no longer keep the logs of block %d, so scanning from there would find nothing. Ask for "
                 "help.", new)
        if new > old:
            if head - old <= LOG_RETENTION_BLOCKS:
                fail("The burn scan (at block %d) can still read every block from there itself. Start the bridge and "
                     "let it catch up instead of moving it forward.", old)
            if new > oldest:
                fail("Moving the burn scan to block %d would skip blocks whose logs BSC nodes still keep, so the bridge "
                     "can read them itself. Use --move-burn-scan oldest (block %d now).", new, oldest)
            if not args.checked_bscscan:
                fail("Moving the burn scan forward from block %d to %d skips those blocks: burns there would not be "
                     "listed and mints there would not be checked. Do the steps in 'Burn scan gap' in the README first, "
                     "then run this again with --checked-bscscan.", old, new)
        state["last_unwrap_block"] = new
        if new > old:
            state["scan_jumps"].append({"from": old, "to": new, "head": head})
        note(logging.INFO, f"Burn scan moved from block {old} to block {new}")
        if new > old:
            note(logging.WARNING, f"Burns and mints in blocks {old} to {new - 1} are only what you added with --scan-tx. "
                                  f"Start the bridge within about two hours, so it reads everything from block {new} "
                                  f"on before BSC nodes drop those logs.")

    if args.nonces_checked:
        if not own_address:
            fail("--nonces-checked needs the bridge key: run it with --env-file /etc/fiercoin-bridge.env.")
        if not args.checked_bscscan:
            fail("--nonces-checked records that every transaction the bridge wallet has sent is accounted for. Check on "
                 "BscScan first (the bridge wallet's transactions; --scan-tx each mint among those this bridge did not "
                 "send), then run this again with --checked-bscscan.")
        latest = w3.eth.get_transaction_count(own_address, "latest")
        was = state["nonce_floors"].get(own_address)
        state["nonce_floors"][own_address] = latest
        state["nonce_floor_blocks"][own_address] = head
        note(logging.WARNING, f"Bridge wallet {own_address}: every transaction up to nonce {latest - 1} recorded as "
                              f"checked (it was {was if was is not None else 'not recorded'}). Mints resume.")

    return state


# ── Main ──────────────────────────────────────────────────────────────────────
def main():
    parser = argparse.ArgumentParser(description="wFIERC Bridge")
    parser.add_argument("--env-file", metavar="PATH",
                        help="read KEY=VALUE settings from this file (settings already in the environment win)")
    parser.add_argument("--dry-run", action="store_true",
                        help="report supply, custody, waiting deposits, payouts and state, then exit; sends nothing")
    parser.add_argument("--init-state", action="store_true",
                        help="create the state file, recording every confirmed deposit so far as already minted")
    parser.add_argument("--unwrap-start-block", type=int, metavar="BLOCK",
                        help="first BSC block to scan for burns, for a state file without a scan position "
                             "(default: the current block)")
    parser.add_argument("--mark-processed", action="append", default=[], metavar="FIRC_TXID",
                        help="record a deposit as already minted")
    parser.add_argument("--unmark", action="append", default=[], metavar="FIRC_TXID",
                        help="record a deposit as not minted, so the bridge mints it")
    parser.add_argument("--drop-inflight", action="append", default=[], metavar="FIRC_TXID",
                        help="forget an in-flight mint whose nonce another transaction used, so it is minted again")
    parser.add_argument("--record-topup", action="append", default=[], metavar="FIRC_TXID",
                        help="record FIRC you sent to the custodian address yourself, so it backs WFIRC and payouts "
                             "and is never minted")
    parser.add_argument("--scan-tx", action="append", default=[], metavar="BSC_TX",
                        help="read the WFIRC burns and mints in one BSC transaction, as the burn scan would")
    parser.add_argument("--mark-paid", action="append", default=[], nargs=2, metavar=("BURN", "FIRC_TXID"),
                        help="record the payout you made for a burn")
    parser.add_argument("--mark-refunded", action="append", default=[], nargs=2, metavar=("BURN", "FIRC_TXID"),
                        help="record the refund you paid for a burn that could not be paid out")
    parser.add_argument("--reject-payout", action="append", default=[], metavar="BURN",
                        help="record that a listed payout will not be paid (or that a burn which could not be paid "
                             "out gets no refund)")
    parser.add_argument("--release-hold", action="append", default=[], metavar="BURN",
                        help="list a payout that is on hold as due, if the peg covers it")
    parser.add_argument("--ack-unbacked", action="append", default=[], metavar="BSC_TX",
                        help="after taking the minter role from whoever minted outside the bridge, let minting resume")
    parser.add_argument("--move-burn-scan", metavar="BLOCK",
                        help="move the burn scan to this BSC block, or to 'oldest': the oldest block whose logs BSC "
                             "nodes still keep (after a long stop; see 'Burn scan gap' in the README)")
    parser.add_argument("--checked-bscscan", action="store_true",
                        help="with --drop-inflight, --ack-unbacked or --move-burn-scan: you checked on BscScan what "
                             "the message asked")
    parser.add_argument("--mint-is-deposit", action="append", default=[], metavar="BSC_TX",
                        help="a mint outside the bridge that names a deposit but went to another address really went "
                             "to the depositor: record it as that deposit's mint")
    parser.add_argument("--nonces-checked", action="store_true",
                        help="with --checked-bscscan: you checked on BscScan the bridge wallet's transactions the "
                             "bridge says it did not send")
    parser.add_argument("--use-spare", action="store_true",
                        help="with --ack-unbacked: let spare FIRC back WFIRC minted outside the bridge that is still "
                             "out there")
    args = parser.parse_args()

    state_cmd = bool(args.init_state or args.mark_processed or args.unmark or args.drop_inflight or args.record_topup
                     or args.scan_tx or args.mark_paid or args.mark_refunded or args.reject_payout or args.release_hold
                     or args.ack_unbacked or args.nonces_checked or args.mint_is_deposit
                     or args.unwrap_start_block is not None or args.move_burn_scan is not None)
    if state_cmd and args.dry_run:
        parser.error("--dry-run cannot be combined with commands that change the state file")
    if args.checked_bscscan and not (args.drop_inflight or args.ack_unbacked or args.move_burn_scan is not None
                                     or args.nonces_checked):
        parser.error("--checked-bscscan only goes with --drop-inflight, --ack-unbacked, --move-burn-scan or "
                     "--nonces-checked")
    if args.use_spare and not args.ack_unbacked:
        parser.error("--use-spare only goes with --ack-unbacked")

    if args.env_file:
        load_env_file(args.env_file)

    def setting(name, default, minimum):
        raw = os.environ.get(name, str(default)).strip()
        try:
            value = int(raw, 16) if raw.lower().startswith("0x") else int(raw, 10)
        except ValueError:
            log.error("%s must be a whole number (got %r)", name, raw); sys.exit(1)
        if value < minimum:
            log.error("%s must be at least %d (got %d)", name, minimum, value); sys.exit(1)
        return value

    custodian     = os.environ.get("CUSTODIAN_FIRC_ADDR", "")
    contract_addr = os.environ.get("WFIRC_CONTRACT_ADDRESS", "")
    evm_key       = os.environ.get("BRIDGE_EVM_KEY", "")
    bsc_rpc       = os.environ.get("BSC_RPC_URL", "https://bsc-rpc.publicnode.com")
    chain_id      = setting("BSC_CHAIN_ID", 56, 1)
    firc = FierCoinRPC(os.environ.get("FIERCOIN_RPC_URL",  "http://127.0.0.1:29332"),
                       os.environ.get("FIERCOIN_RPC_USER", "fiercoin"),
                       os.environ.get("FIERCOIN_RPC_PASS", ""),
                       os.environ.get("FIERCOIN_WALLET", ""))
    cfg = {
        "custodian":     custodian,
        "confirm_min":   setting("CONFIRM_MIN", 6, 1),
        "state_file":    resolve_path(os.environ.get("STATE_FILE", "bridge-state.json")),
        "pending_file":  resolve_path(os.environ.get("PENDING_FILE", "wrap-pending.json")),
        "max_log_range": setting("MAX_LOG_RANGE", 2000, 1),
        "unwrap_confs":  setting("UNWRAP_CONFIRMATIONS", 15, 0),
        "min_unwrap":    setting("MIN_UNWRAP_SATS", 10_000_000, 1),
        "max_gas_price": setting("MAX_GAS_PRICE", 5 * 10**9, 1),
        "firc_settle":   setting("FIERCOIN_SETTLE_SECONDS", FIRC_SETTLE_SECONDS, 0),
        "firc_min_peers": setting("FIERCOIN_MIN_PEERS", 1, 0),
    }
    interval = setting("POLL_INTERVAL", 30, 1)

    if not custodian:
        log.error("CUSTODIAN_FIRC_ADDR not set"); sys.exit(1)
    if not Web3.is_address(contract_addr):
        log.error("WFIRC_CONTRACT_ADDRESS is not set to a contract address (got %r)", contract_addr); sys.exit(1)

    w3 = Web3(Web3.HTTPProvider(bsc_rpc, request_kwargs={"timeout": 30}))
    w3.middleware_onion.inject(ExtraDataToPOAMiddleware, layer=0)
    if not w3.is_connected():
        log.error("Cannot connect to BSC RPC: %s", bsc_rpc); sys.exit(1)
    if w3.eth.chain_id != chain_id:
        log.error("%s is chain %d, expected %d", bsc_rpc, w3.eth.chain_id, chain_id); sys.exit(1)
    log.info("BSC connected — block %d (%s)", w3.eth.block_number, bsc_rpc)
    log.info("State file: %s", cfg["state_file"])

    contract = w3.eth.contract(address=Web3.to_checksum_address(contract_addr), abi=WFIRC_ABI)
    test_txid = "11" * 32
    try:
        on_chain_custody = contract.functions.custodyAddress().call()
        on_chain_id = contract.functions.depositIdFor(bytes.fromhex(test_txid), DEPOSIT_VOUT).call()
    except Exception:
        log.error("WFIRC_CONTRACT_ADDRESS %s is not the WrappedFierCoin contract on chain %d (the old WFIRC token "
                  "needs the old bridge)", contract_addr, chain_id)
        sys.exit(1)
    if custodian not in [a.strip() for a in on_chain_custody.split(",")]:
        log.error("CUSTODIAN_FIRC_ADDR (%s) is not among the contract's custody addresses (%s)",
                  custodian, on_chain_custody)
        sys.exit(1)
    if bytes(on_chain_id) != bytes(deposit_id(test_txid)):
        log.error("The contract works out deposit ids differently from this bridge, so its mints could not be "
                  "matched to deposits. Not starting.")
        sys.exit(1)

    if state_cmd:
        manage_state(args, cfg, w3, contract, firc)
        return

    if not os.path.exists(cfg["state_file"]):
        log.error("No state file at %s. The bridge will not start without one, because without it "
                  "every past deposit would be minted again. Create it with: "
                  "bridge.py --env-file /etc/fiercoin-bridge.env --init-state", cfg["state_file"])
        sys.exit(1)
    if not args.dry_run:
        lock_state(cfg["state_file"])

    if args.dry_run:
        account = None
        log.info("Dry run — nothing will be sent")
    else:
        if not evm_key:
            log.error("BRIDGE_EVM_KEY is not set, so the bridge cannot mint. Use --dry-run to only report.")
            sys.exit(1)
        try:
            account = w3.eth.account.from_key(evm_key)
        except Exception:
            log.error("BRIDGE_EVM_KEY is not a valid private key")
            sys.exit(1)
        log.info("Bridge EVM address: %s", account.address)
        if not contract.functions.hasRole(MINTER_ROLE, account.address).call():
            log.error("Bridge address %s does not hold MINTER_ROLE; mints will fail until it does", account.address)
        for role, name in ((RESERVE_REPORTER_ROLE, "RESERVE_REPORTER_ROLE"), (DEFAULT_ADMIN_ROLE, "DEFAULT_ADMIN_ROLE")):
            if contract.functions.hasRole(role, account.address).call():
                log.warning("Bridge address %s also holds %s. The reserves limit only protects you if the key on "
                            "this server cannot also raise it: give that job to a separate wallet kept off the "
                            "server, then take it away from this one.", account.address, name)

    try:
        info = firc.call("getblockchaininfo")
        log.info("FierCoin connected — height %d", info["blocks"])
    except Exception as exc:
        log.error("Cannot reach fiercoind: %s", exc)
        if account is not None:
            sys.exit(1)

    try:
        bridge = Bridge(w3, contract, account, firc, cfg)
    except StateFileError as exc:
        log.error("%s", exc)
        sys.exit(1)
    log.info("Custodian: %s  Contract: %s", custodian, contract_addr)
    bridge.report()
    if account is None:
        return
    bridge.save()  # stops now, rather than mid-mint, if the state file cannot be written

    def failed(what, exc):
        if isinstance(exc, Transient):
            log.warning("%s: %s", what, exc)
        else:
            log.error("%s failed: %s", what, exc)

    while True:
        try:
            scan_ok = bridge.process_unwraps()  # first, so every mint on the contract is checked before minting
        except Exception as exc:
            failed("Burn check", exc)
            scan_ok = False
        try:
            bridge.process_deposits(scan_ok)
        except Exception as exc:
            failed("Deposit check", exc)
        time.sleep(interval)


if __name__ == "__main__":
    main()
