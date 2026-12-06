#!/usr/bin/env python3
"""
wFIERC Bridge — custodial bridge between FierCoin (FIRC) and Polygon (WFIRC ERC-20).

Wrap flow:
  User sends FIRC to CUSTODIAN_FIRC_ADDR.
  Bridge polls fiercoind → sees deposit with >= CONFIRM_MIN confirmations.
  Bridge calls WFIRC.mint(user_evm_addr, amount, from_firc) on Polygon.

Unwrap flow:
  User calls WFIRC.burn(amount, dest_firc_addr) on Polygon.
  Bridge polls Polygon logs → sees Unwrapped event.
  Bridge calls fiercoind sendtoaddress dest_firc_addr amount.

Configuration (all via environment variables):
  CUSTODIAN_FIRC_ADDR     FierCoin address that receives FIRC for wrapping
  WFIRC_CONTRACT_ADDRESS  Deployed WFIRC contract address on Polygon
  BRIDGE_EVM_KEY          Hex private key of the bridge's EVM wallet (MINTER_ROLE)
  POLYGON_RPC_URL         Polygon JSON-RPC endpoint (default: https://polygon-rpc.com)
  FIERCOIN_RPC_URL        fiercoind JSON-RPC URL (default: http://127.0.0.1:29332)
  FIERCOIN_RPC_USER       fiercoind RPC username (default: fiercoin)
  FIERCOIN_RPC_PASS       fiercoind RPC password
  CONFIRM_MIN             Confirmations before minting (default: 6)
  POLL_INTERVAL           Seconds between polls (default: 30)
  STATE_FILE              Path to bridge state JSON (default: bridge-state.json)
"""

import os, sys, json, time, logging, argparse
import requests
from web3 import Web3
from web3.middleware import ExtraDataToPOAMiddleware

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%Y-%m-%dT%H:%M:%S"
)
log = logging.getLogger("bridge")

# ── ABI (only the functions and events we use) ───────────────────────────────
WFIRC_ABI = [
    {
        "name": "mint",
        "type": "function",
        "inputs": [
            {"name": "to",       "type": "address"},
            {"name": "amount",   "type": "uint256"},
            {"name": "fromFirc", "type": "string"}
        ],
        "outputs": []
    },
    {
        "name": "totalSupply",
        "type": "function",
        "inputs": [],
        "outputs": [{"name": "", "type": "uint256"}]
    },
    {
        "name": "Unwrapped",
        "type": "event",
        "inputs": [
            {"name": "evmAddr",     "type": "address", "indexed": True},
            {"name": "fiercoinAddr","type": "string",  "indexed": False},
            {"name": "amount",      "type": "uint256", "indexed": False}
        ]
    }
]

# ── FierCoin RPC helper ───────────────────────────────────────────────────────
class FierCoinRPC:
    def __init__(self, url, user, password):
        self.url     = url
        self.auth    = (user, password)
        self._id     = 0

    def call(self, method, *params):
        self._id += 1
        r = requests.post(self.url, auth=self.auth, json={
            "jsonrpc": "1.0", "id": self._id,
            "method": method, "params": list(params)
        }, timeout=15)
        r.raise_for_status()
        body = r.json()
        if body.get("error"):
            raise RuntimeError(f"fiercoind {method}: {body['error']}")
        return body["result"]

    def list_received(self, confirmations=1):
        """Returns [{address, amount, confirmations, txids, label}, ...]"""
        return self.call("listreceivedbyaddress", confirmations, True, True)

    def send_to_address(self, address, amount_firc):
        """Sends FIRC (float) to address; returns txid."""
        return self.call("sendtoaddress", address, amount_firc)

# ── Bridge state ──────────────────────────────────────────────────────────────
def load_state(path):
    if os.path.exists(path):
        with open(path) as f:
            return json.load(f)
    return {"processed_txids": [], "last_unwrap_block": 0}

def save_state(path, state):
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        json.dump(state, f, indent=2)
    os.replace(tmp, path)

# ── Deposit amount encoding ───────────────────────────────────────────────────
# FIRC uses 8 decimals; we store deposit amounts in the OP_RETURN memo or in
# a separate lookup.  Since we can't embed the EVM address in a simple FIRC
# send, the user tells us their EVM address via the wrap.html form, which
# stores it in a pending-deposits table on our server.  For this bridge we
# read that table from a local JSON file (wrap-pending.json written by wrap.html
# backend / server).  Format: { "firc_txid": "0xEvmAddress", ... }

PENDING_FILE = os.environ.get("PENDING_FILE", "wrap-pending.json")

def load_pending():
    if os.path.exists(PENDING_FILE):
        with open(PENDING_FILE) as f:
            return json.load(f)
    return {}

# ── Wrap: FIRC deposit → mint wFIERC ─────────────────────────────────────────
def process_deposits(firc_rpc, wfirc, account, state, confirm_min):
    pending = load_pending()
    received = firc_rpc.list_received(confirm_min)

    for entry in received:
        for txid in entry.get("txids", []):
            if txid in state["processed_txids"]:
                continue
            evm_addr = pending.get(txid)
            if not evm_addr:
                log.debug("No EVM address on record for txid %s — skipping", txid)
                continue

            amount_firc  = entry["amount"]
            amount_sats  = int(round(amount_firc * 1e8))
            from_firc    = entry["address"]

            log.info("Minting %d sats to %s for txid %s", amount_sats, evm_addr, txid)
            try:
                nonce = wfirc.w3.eth.get_transaction_count(account.address)
                tx = wfirc.contract.functions.mint(
                    Web3.to_checksum_address(evm_addr),
                    amount_sats,
                    from_firc
                ).build_transaction({
                    "from":  account.address,
                    "nonce": nonce,
                    "gas":   120_000,
                    "gasPrice": wfirc.w3.eth.gas_price
                })
                signed = account.sign_transaction(tx)
                txhash = wfirc.w3.eth.send_raw_transaction(signed.raw_transaction)
                receipt = wfirc.w3.eth.wait_for_transaction_receipt(txhash, timeout=120)
                if receipt.status != 1:
                    log.error("Mint tx failed: %s", txhash.hex())
                    continue
                log.info("Minted — Polygon tx: %s", txhash.hex())
            except Exception as exc:
                log.error("Mint failed for %s: %s", txid, exc)
                continue

            state["processed_txids"].append(txid)

# ── Unwrap: Unwrapped event → send FIRC ──────────────────────────────────────
def process_unwraps(firc_rpc, wfirc, state):
    from_block = max(state["last_unwrap_block"], 1)
    to_block   = wfirc.w3.eth.block_number

    if from_block > to_block:
        return

    logs = wfirc.contract.events.Unwrapped.get_logs(
        from_block=from_block, to_block=to_block
    )

    for evt in logs:
        block_key = f"{evt.blockNumber}:{evt.logIndex}"
        if block_key in state.get("processed_unwraps", []):
            continue

        evm_addr  = evt.args.evmAddr
        firc_addr = evt.args.fiercoinAddr
        amount_sats = evt.args.amount
        amount_firc = amount_sats / 1e8

        log.info("Releasing %.8f FIRC to %s (from %s)", amount_firc, firc_addr, evm_addr)
        try:
            txid = firc_rpc.send_to_address(firc_addr, amount_firc)
            log.info("FierCoin tx: %s", txid)
        except Exception as exc:
            log.error("sendtoaddress failed: %s", exc)
            continue

        if "processed_unwraps" not in state:
            state["processed_unwraps"] = []
        state["processed_unwraps"].append(block_key)

    state["last_unwrap_block"] = to_block + 1

# ── Main ──────────────────────────────────────────────────────────────────────
class WFIRCContract:
    def __init__(self, w3, address):
        self.w3       = w3
        self.contract = w3.eth.contract(
            address=Web3.to_checksum_address(address),
            abi=WFIRC_ABI
        )

def main():
    parser = argparse.ArgumentParser(description="wFIERC Bridge")
    parser.add_argument("--dry-run", action="store_true",
                        help="Connect and log; do not send any transactions")
    args = parser.parse_args()

    custodian   = os.environ.get("CUSTODIAN_FIRC_ADDR", "")
    contract_addr = os.environ.get("WFIRC_CONTRACT_ADDRESS", "")
    evm_key     = os.environ.get("BRIDGE_EVM_KEY", "")
    polygon_rpc = os.environ.get("POLYGON_RPC_URL", "https://polygon-rpc.com")
    firc_url    = os.environ.get("FIERCOIN_RPC_URL",  "http://127.0.0.1:29332")
    firc_user   = os.environ.get("FIERCOIN_RPC_USER", "fiercoin")
    firc_pass   = os.environ.get("FIERCOIN_RPC_PASS", "")
    confirm_min = int(os.environ.get("CONFIRM_MIN",    "6"))
    interval    = int(os.environ.get("POLL_INTERVAL",  "30"))
    state_file  = os.environ.get("STATE_FILE", "bridge-state.json")

    if not custodian:
        log.error("CUSTODIAN_FIRC_ADDR not set"); sys.exit(1)
    if not contract_addr:
        log.error("WFIRC_CONTRACT_ADDRESS not set"); sys.exit(1)

    w3 = Web3(Web3.HTTPProvider(polygon_rpc))
    w3.middleware_onion.inject(ExtraDataToPOAMiddleware, layer=0)
    if not w3.is_connected():
        log.error("Cannot connect to Polygon RPC: %s", polygon_rpc); sys.exit(1)
    log.info("Polygon connected — block %d", w3.eth.block_number)

    wfirc = WFIRCContract(w3, contract_addr)

    if args.dry_run or not evm_key:
        supply = wfirc.contract.functions.totalSupply().call()
        log.info("WFIRC total supply: %d sats (%.8f FIRC)", supply, supply / 1e8)
        log.info("Dry-run complete — no transactions sent")
        return

    account = w3.eth.account.from_key(evm_key)
    log.info("Bridge EVM address: %s", account.address)

    firc_rpc = FierCoinRPC(firc_url, firc_user, firc_pass)
    try:
        info = firc_rpc.call("getblockchaininfo")
        log.info("FierCoin connected — height %d", info["blocks"])
    except Exception as exc:
        log.error("Cannot reach fiercoind: %s", exc); sys.exit(1)

    state = load_state(state_file)
    log.info("Bridge started. Custodian: %s  Contract: %s", custodian, contract_addr)

    while True:
        try:
            process_deposits(firc_rpc, wfirc, account, state, confirm_min)
            process_unwraps(firc_rpc, wfirc, state)
            save_state(state_file, state)
        except Exception as exc:
            log.error("Poll error: %s", exc)
        time.sleep(interval)

if __name__ == "__main__":
    main()
