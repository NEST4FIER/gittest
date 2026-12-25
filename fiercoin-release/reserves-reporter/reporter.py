#!/usr/bin/env python3
"""
wFIER reserves reporter: tells the wFIER token on Base how much FierCoin its custody address really holds.

The token only makes new wFIER while the total stays within the last reported reserves. This program sends that
report by itself. It belongs on a small computer at home (a Raspberry Pi), NOT on the bridge server: the server holds
the key that makes wFIER, and keeping the two apart means a break-in at one of them can't do both jobs.

Rules it keeps
  * It counts the custody coins itself, on this computer's own FierCoin node. It never takes anybody's word for them.
  * The number only goes UP for coins with CONFIRMATIONS confirmations that aren't being spent, and only when the
    FierCoin explorer, a second set of books, is on the same chain and shows at least as much.
  * It never goes up by more than MAX_RISE_PER_DAY in 24 hours. Past that it waits for a report by hand.
  * The number goes DOWN on this node's word alone, once two looks in a row agree. Change that comes back from your own
    payouts is counted, so a payout doesn't look like missing coins.
  * Its key must hold the reporter job and nothing else. If the key can also make wFIER, pause or administer the token,
    the program refuses to send.
  * Once a day it repeats the report even when nothing changed, so anyone can see on BaseScan that it is alive.

Commands
  reporter.py --settings FILE new-key   makes this computer's key and shows its public address
  reporter.py --settings FILE check     looks at everything and says what it would do; sends nothing
  reporter.py --settings FILE run       the service: looks every POLL_SECONDS and reports when needed
"""
import argparse, fcntl, hashlib, json, logging, os, re, stat, sys, time
from collections import namedtuple
from decimal import Decimal
from pathlib import Path

import requests
from eth_account import Account
from web3 import Web3
from web3.exceptions import TransactionNotFound

SATS = 100_000_000
DAY = 86_400
COINBASE_MATURITY = 100
log = logging.getLogger("reporter")


class Stop(Exception):
    """Something only a person can put right."""


class Retry(Exception):
    """Not now; the next look will probably work."""


# ---------------------------------------------------------------- the decision (no network, no keys)

Rules = namedtuple("Rules", "min_rise max_rise_per_day min_gap refresh")
Decision = namedtuple("Decision", "action amount why")   # amount is None when nothing should be sent


def firc(sats):
    return f"{Decimal(int(sats)) / SATS:,.8f}".rstrip("0").rstrip(".")


def decide(mature, change, reported, reported_at, now, rises, seen_low, second_book, rules):
    """What to report. `mature`: fully confirmed coins not being spent. `change`: younger coins coming back from our own
    payouts. A higher number only ever comes from `mature`; `change` only keeps a payout from looking like a loss."""
    held = mature + change
    if held < reported:
        if seen_low != held:
            return Decision("wait", None, f"custody holds {firc(held)}, less than the {firc(reported)} reported; "
                                          "looking once more before saying so")
        return Decision("drop", held, f"custody holds {firc(held)}, less than the {firc(reported)} reported")

    refresh_due = now - reported_at >= rules.refresh
    rise = mature - reported
    blocked = None
    if rise > 0 and (rise >= rules.min_rise or refresh_due):
        today = sum(amount for at, amount in rises if now - at < DAY)
        if today + rise > rules.max_rise_per_day:
            blocked = Decision("hold", None, f"custody holds {firc(mature)}, but going up by {firc(rise)} would pass the "
                               f"limit of {firc(rules.max_rise_per_day)} in 24 hours. If the deposit is right, report it "
                               "by hand from your CoolWallet, or raise MAX_RISE_PER_DAY")
        elif now - reported_at < rules.min_gap:
            blocked = Decision("wait", None, f"custody holds {firc(mature)}; the last report is under "
                                             f"{rules.min_gap // 60} minutes old, so this one goes a little later")
        else:
            agrees, why = second_book()
            if agrees:
                return Decision("rise", mature, f"custody went up by {firc(rise)} to {firc(mature)}")
            blocked = Decision("hold", None, f"this node counts {firc(mature)}, but the explorer doesn't agree yet: {why}")
    if refresh_due:
        return Decision("refresh", reported, "daily report, no change" + (f" ({blocked.why})" if blocked else ""))
    return blocked or Decision("none", None, f"up to date: {firc(reported)} reported, {firc(held)} held")


# ---------------------------------------------------------------- small helpers

def to_sats(amount):
    sats = Decimal(str(amount)) * SATS
    if sats != sats.to_integral_value():
        raise ValueError(f"{amount} has more than 8 decimals")
    return int(sats)


def hash160(data):
    digest = hashlib.sha256(data).digest()
    try:
        return hashlib.new("ripemd160", digest).digest()
    except ValueError:  # some systems leave the old hash out of OpenSSL
        from Crypto.Hash import RIPEMD160
        return RIPEMD160.new(digest).digest()


def new_state():
    return {"version": 1, "rises": [], "seen_low": None, "pending": None, "last_block": 0, "next_nonce": 0}


def load_state(path):
    path = Path(path)
    if not path.exists():
        return new_state()
    try:
        state = json.loads(path.read_text())
        if state["version"] != 1 or not isinstance(state["rises"], list) or "pending" not in state:
            raise ValueError("unknown layout")
        return state
    except (ValueError, KeyError, TypeError) as exc:
        raise Stop(f"{path} is damaged ({exc}). It remembers today's reports, so nothing is sent without it. "
                   "If the reports on BaseScan look right, delete that file and start again.")


def save_state(path, state):
    path = Path(path)
    tmp = path.with_name(path.name + ".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        json.dump(state, f)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


def new_key(path):
    try:
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        raise Stop(f"{path} already exists. A key is never replaced by this command.")
    account = Account.create()
    with os.fdopen(fd, "w") as f:
        f.write(account.key.hex() + "\n")
        f.flush()
        os.fsync(f.fileno())
    return account.address


def load_key(path):
    try:
        mode = stat.S_IMODE(os.stat(path).st_mode)
        text = Path(path).read_text().strip()
    except OSError as exc:
        raise Stop(f"can't read the key file: {exc}")
    if mode & 0o077:
        raise Stop(f"{path} can be read by other users of this computer (mode {mode:o}). Set it to 600.")
    try:
        return Account.from_key(text)
    except Exception:
        raise Stop(f"{path} doesn't hold a usable key")  # never shows what it holds


# ---------------------------------------------------------------- FierCoin: this computer's own node

class Node:
    def __init__(self, url, user, password):
        self.url, self.auth = url, (user, password)

    def call(self, method, *params):
        try:
            r = requests.post(self.url, auth=self.auth, timeout=120,
                              json={"jsonrpc": "1.0", "id": 1, "method": method, "params": list(params)})
        except requests.RequestException:
            raise Retry("the FierCoin node on this computer isn't answering")
        if r.status_code in (401, 403):
            raise Retry(f"the FierCoin node refused {method} (password or allowed-commands list)")
        try:
            body = json.loads(r.text, parse_float=Decimal)
        except ValueError:
            raise Retry(f"the FierCoin node gave an unreadable answer to {method} (HTTP {r.status_code})")
        if body.get("error"):
            raise Retry(f"FierCoin node, {method}: {body['error'].get('message')}")
        return body["result"]


Custody = namedtuple("Custody", "mature change height deep_height deep_hash")


def check_node(node, chain, min_peers, max_tip_age, now):
    info = node.call("getblockchaininfo")
    if info["chain"] != chain:
        raise Stop(f"the FierCoin node is on the {info['chain']} network, not {chain}")
    if info["initialblockdownload"] or info["blocks"] < info["headers"]:
        raise Retry(f"the FierCoin node is still catching up ({info['blocks']} of {info['headers']} blocks)")
    if node.call("getconnectioncount") < min_peers:
        raise Retry("the FierCoin node isn't connected to any other node")
    age = now - node.call("getblockheader", info["bestblockhash"])["time"]
    if age > max_tip_age:
        raise Retry(f"the newest FierCoin block is {age // 3600} hours old, so this node may be cut off")
    return info["bestblockhash"]


def is_own_spend(tx, program):
    """True if every input was signed with the custody address's own key (a P2WPKH input shows its public key)."""
    if not program or not tx["vin"]:
        return False
    for vin in tx["vin"]:
        witness = vin.get("txinwitness") or []
        if len(witness) != 2 or len(witness[1]) != 66 or hash160(bytes.fromhex(witness[1])) != program:
            return False
    return True


def read_custody(node, address, confirmations):
    valid = node.call("validateaddress", address)
    if not valid.get("isvalid"):
        raise Stop(f"{address} isn't a FierCoin address")
    script = valid["scriptPubKey"]
    program = bytes.fromhex(valid["witness_program"]) if script.startswith("0014") else None

    scan = node.call("scantxoutset", "start", [f"addr({address})"])
    if not scan or not scan.get("success"):
        raise Retry("the FierCoin node couldn't finish counting")
    tip = scan["height"]
    mature = change = 0
    for coin in scan["unspents"]:
        out = node.call("gettxout", coin["txid"], coin["vout"], True)
        if out is None:
            continue  # a payment waiting for its block is spending it
        age = tip - coin["height"] + 1
        if out["coinbase"] and age < COINBASE_MATURITY:
            continue
        if age >= confirmations:
            mature += to_sats(coin["amount"])
        elif is_own_spend(node.call("getrawtransaction", coin["txid"], True,
                                    node.call("getblockhash", coin["height"])), program):
            change += to_sats(coin["amount"])
    for txid in node.call("getrawmempool"):
        tx = node.call("getrawtransaction", txid, True)
        if is_own_spend(tx, program):
            for out in tx["vout"]:
                if out.get("scriptPubKey", {}).get("hex") == script and node.call("gettxout", txid, out["n"], True):
                    change += to_sats(out["value"])
    if node.call("getbestblockhash") != scan["bestblock"]:
        raise Retry("a new FierCoin block came in while counting")
    deep = max(tip - confirmations + 1, 0)
    return Custody(mature, change, tip, deep, node.call("getblockhash", deep))


def explorer_agrees(base, address, custody):
    """The second set of books: the explorer must have the same confirmed block and show at least as many coins."""
    try:
        block = requests.get(f"{base}/api/block/{custody.deep_height}", timeout=30)
        block.raise_for_status()
        page = requests.get(f"{base}/api/address/{address}", timeout=30)
        page.raise_for_status()
        their_hash = json.loads(block.text)["hash"]
        balance = to_sats(json.loads(page.text, parse_float=Decimal)["balance"])
    except (requests.RequestException, ValueError, KeyError, TypeError, ArithmeticError):
        return False, "it isn't answering"
    if their_hash != custody.deep_hash:
        return False, f"it has a different block {custody.deep_height}"
    if balance < custody.mature:
        return False, f"it shows {firc(balance)}"
    return True, ""


# ---------------------------------------------------------------- Base: the wFIER token

def _view(name, out, *ins):
    return {"type": "function", "stateMutability": "view", "name": name,
            "inputs": [{"name": f"a{i}", "type": t} for i, t in enumerate(ins)], "outputs": [{"name": "", "type": out}]}


ABI = [_view("reportedReserves", "uint256"), _view("reservesReportedAt", "uint256"), _view("totalSupply", "uint256"),
       _view("custodyAddress", "string"), _view("decimals", "uint8"), _view("hasRole", "bool", "bytes32", "address"),
       {"type": "function", "stateMutability": "nonpayable", "name": "reportReserves", "outputs": [],
        "inputs": [{"name": "reserves", "type": "uint256"}, {"name": "proofUri", "type": "string"}]}]
REPORTER_ROLE = Web3.keccak(text="RESERVE_REPORTER_ROLE")
OTHER_ROLES = {"make wFIER": Web3.keccak(text="MINTER_ROLE"), "pause the token": Web3.keccak(text="PAUSER_ROLE"),
               "administer the token": b"\x00" * 32}
TokenState = namedtuple("TokenState", "block time reported reported_at supply")


class Token:
    def __init__(self, w3, address, chain_id, custody):
        self.w3, self.chain_id, self.custody = w3, chain_id, custody
        self.contract = w3.eth.contract(address=Web3.to_checksum_address(address), abi=ABI)

    def read(self, at_least):
        head = self.w3.eth.get_block("latest")
        block = head["number"]
        if block < at_least:
            raise Retry("the Base connection answered from a copy that is behind")
        f = self.contract.functions
        return TokenState(block, head["timestamp"], *(call().call(block_identifier=block)
                                   for call in (f.reportedReserves, f.reservesReportedAt, f.totalSupply)))

    def problem(self, address):
        """Why this key must not send now, or None."""
        f = self.contract.functions
        if self.w3.eth.chain_id != self.chain_id:
            raise Stop(f"the Base connection is for chain {self.w3.eth.chain_id}, not {self.chain_id}")
        if f.decimals().call() != 8 or f.custodyAddress().call() != self.custody:
            return "the token names a different custody address than this program's settings"
        for job, role in OTHER_ROLES.items():
            if f.hasRole(role, address).call():
                return f"this key can also {job}. It must only be able to report, so nothing is sent"
        if not f.hasRole(REPORTER_ROLE, address).call():
            return (f"this key doesn't have the reporter job (yet, or any more). Your CoolWallet gives it with grantRole, "
                    f"for {address}")
        return None


# ---------------------------------------------------------------- putting it together

class Reporter:
    def __init__(self, cfg, node, token, account, state, now=time.time):
        self.cfg, self.node, self.token, self.account, self.state, self.now = cfg, node, token, account, state, now

    def save(self):
        save_state(self.cfg.state_file, self.state)

    def look(self):
        """Reads both chains and decides. Changes nothing."""
        token = self.token.read(self.state["last_block"])
        now = token.time  # Base's clock: a Raspberry Pi has none of its own that survives a power cut
        check_node(self.node, self.cfg.chain, self.cfg.min_peers, self.cfg.max_tip_age, now)
        custody = read_custody(self.node, self.cfg.custody, self.cfg.confirmations)
        pending = self.state["pending"]
        rises = [r for r in self.state["rises"] if not (pending and r == pending["rise"])]
        decision = decide(custody.mature, custody.change, token.reported, token.reported_at, now, rises,
                          self.state["seen_low"],
                          lambda: explorer_agrees(self.cfg.explorer, self.cfg.custody, custody), self.cfg.rules)
        return custody, token, decision

    def step(self):
        """One look, and one report if it is needed. Returns the decision."""
        if self.state["pending"]:
            self.settle(wait=0)
        custody, token, decision = self.look()
        held = custody.mature + custody.change
        self.state["seen_low"] = held if held < token.reported else None
        self.save()
        if held < token.supply:
            log.error("SHORTFALL: custody holds %s FIRC but %s wFIER exist. New wFIER stops by itself. Find out where the "
                      "coins went.", firc(held), firc(token.supply))
        pending = self.state["pending"]
        if pending:
            if int(self.now()) - pending["sent_at"] < self.cfg.stuck_after and pending["amount"] <= held:
                return Decision("wait", None, "the last report is still on its way")
            amount = decision.amount
            if amount is None:
                # Nothing new to say: repeat what is safe, so the old number can't land later if it is now too high.
                amount = min(pending["amount"], token.reported if pending["amount"] > held else pending["amount"], held)
            decision = Decision("resend", amount, "the last report got stuck; sending it again with a higher fee")
        if decision.amount is not None:
            problem = self.token.problem(self.account.address)
            if problem:
                return Decision("hold", None, problem)
            self.send(decision, custody, token, held)
        return decision

    def send(self, decision, custody, token, held):
        amount, old = decision.amount, self.state["pending"]
        if amount > held:
            raise Stop("refusing to report more than custody holds")  # can't happen; checked again on purpose
        w3, me = self.token.w3, self.account.address
        proof = f"FierCoin custody {self.cfg.custody}, counted at block {custody.height}"
        call = self.token.contract.functions.reportReserves(amount, proof)
        tip = w3.eth.max_priority_fee
        fee = 2 * w3.eth.get_block("latest")["baseFeePerGas"] + tip
        if old:
            fee, tip = max(fee, old["fee"] * 5 // 4 + 1), max(tip, old["tip"] * 5 // 4 + 1)
        if fee > self.cfg.max_fee:
            raise Retry(f"Base fees are unusually high ({fee / 1e9:.3f} gwei); waiting for them to come down")
        gas = call.estimate_gas({"from": me}) * 13 // 10
        balance = w3.eth.get_balance(me)
        if balance < gas * fee:
            raise Retry(f"the reporter's wallet {me} needs a little more ETH on Base for fees")
        nonce = old["nonce"] if old else max(w3.eth.get_transaction_count(me, "latest"),
                                                      self.state["next_nonce"])
        signed = self.account.sign_transaction(call.build_transaction({
            "from": me, "chainId": self.token.chain_id, "nonce": nonce, "gas": gas,
            "maxFeePerGas": fee, "maxPriorityFeePerGas": tip}))
        now = int(self.now())
        if old and old["rise"] in self.state["rises"]:
            self.state["rises"].remove(old["rise"])
        rise = [token.time, amount - token.reported] if amount > token.reported else None
        self.state["rises"] = [r for r in self.state["rises"] if token.time - r[0] < DAY] + ([rise] if rise else [])
        self.state["pending"] = {"nonce": nonce, "amount": amount, "fee": fee, "tip": tip, "sent_at": now, "rise": rise,
                                 "hashes": (old["hashes"] if old else []) + [Web3.to_hex(signed.hash)]}
        self.save()  # written down before it leaves, so a power cut can't make us forget it
        w3.eth.send_raw_transaction(signed.raw_transaction)
        log.info("Reporting %s FIRC: %s. Transaction %s", firc(amount), decision.why, Web3.to_hex(signed.hash))
        self.settle(wait=self.cfg.receipt_wait)
        if balance < 30 * gas * fee:
            log.warning("Fee money is getting low in %s: %.6f ETH on Base left", me, balance / 1e18)

    def settle(self, wait):
        """Finds out whether the last report landed."""
        w3, pending, until = self.token.w3, self.state["pending"], time.time() + wait
        while True:
            for h in pending["hashes"]:
                try:
                    receipt = w3.eth.get_transaction_receipt(h)
                except TransactionNotFound:
                    continue
                self.state.update(pending=None, last_block=receipt["blockNumber"], next_nonce=pending["nonce"] + 1)
                self.save()
                if receipt["status"] == 1:
                    log.info("Report landed in Base block %s", receipt["blockNumber"])
                else:
                    log.error("The token refused the report (transaction %s)", h)
                return
            if time.time() >= until:
                break
            time.sleep(1)
        if w3.eth.get_transaction_count(self.account.address, "latest") > pending["nonce"]:
            # Its number was used, but no receipt yet: a lagging copy, or somebody else used this key.
            if int(self.now()) - pending["sent_at"] < self.cfg.stuck_after:
                raise Retry("waiting for Base to show the last report")
            log.error("Something else sent a transaction with this computer's key (number %s). If that wasn't you, take the "
                      "reporter job away with your CoolWallet (revokeRole).", pending["nonce"])
            self.state["pending"] = None
            self.save()


# ---------------------------------------------------------------- settings and commands

Config = namedtuple("Config", "custody token_address chain_id rpc_url explorer node_url node_user node_pass key_file "
                              "state_file chain confirmations min_peers max_tip_age rules max_fee poll stuck_after "
                              "receipt_wait")


def load_settings(path):
    values = {}
    try:
        for n, line in enumerate(Path(path).read_text().splitlines(), 1):
            line = line.strip()
            if line and not line.startswith("#"):
                name, eq, value = line.partition("=")
                if not eq:
                    raise Stop(f"{path}, line {n}: expected NAME=VALUE")
                values[name.strip()] = value.strip()
    except OSError as exc:
        raise Stop(f"can't read the settings: {exc}")

    def get(name, default=None, kind=str, low=None):
        raw = values.pop(name, None)
        if raw in (None, ""):
            if default is None:
                raise Stop(f"{path}: {name} is missing")
            return default
        try:
            value = kind(raw)
            if low is not None and value < low:
                raise ValueError
            return value
        except (ValueError, ArithmeticError):
            raise Stop(f"{path}: {name}={raw} isn't usable" + (f" (at least {low})" if low is not None else ""))

    amount = lambda text: to_sats(Decimal(text.replace(",", "")))
    cfg = Config(
        custody=get("CUSTODY_ADDRESS"), token_address=get("TOKEN_ADDRESS"), chain_id=get("BASE_CHAIN_ID", 8453, int),
        rpc_url=get("BASE_RPC_URL", "https://mainnet.base.org"), explorer=get("EXPLORER_URL").rstrip("/"),
        node_url=get("FIERCOIN_RPC_URL", "http://127.0.0.1:29332"), node_user=get("FIERCOIN_RPC_USER"),
        node_pass=get("FIERCOIN_RPC_PASS"), key_file=get("KEY_FILE"), state_file=get("STATE_FILE"),
        chain=get("FIERCOIN_CHAIN", "main"), confirmations=get("CONFIRMATIONS", 6, int, 1),
        min_peers=get("MIN_PEERS", 1, int, 0), max_tip_age=get("MAX_TIP_AGE", 6 * 3600, int, 60),
        rules=Rules(get("MIN_RISE", 1 * SATS, amount, 1), get("MAX_RISE_PER_DAY", 25_000 * SATS, amount, 0),
                    get("MIN_GAP_SECONDS", 600, int, 0), get("REFRESH_SECONDS", DAY, int, 60)),
        max_fee=get("MAX_FEE_GWEI", 500_000_000, lambda t: int(Decimal(t) * 10**9), 1), poll=get("POLL_SECONDS", 120, int, 1),
        stuck_after=get("STUCK_SECONDS", 180, int, 1), receipt_wait=get("RECEIPT_WAIT_SECONDS", 60, int, 0))
    if values:
        raise Stop(f"{path}: unknown setting {', '.join(sorted(values))}")
    return cfg


def make_reporter(cfg):
    account = load_key(cfg.key_file)
    w3 = Web3(Web3.HTTPProvider(cfg.rpc_url, request_kwargs={"timeout": 30}))
    return Reporter(cfg, Node(cfg.node_url, cfg.node_user, cfg.node_pass),
                    Token(w3, cfg.token_address, cfg.chain_id, cfg.custody), account, load_state(cfg.state_file))


def plain(exc, cfg):
    """An error in one line, without the connection address (it can hold a private access key)."""
    text = str(exc).replace(cfg.rpc_url, "<Base connection>")
    for part in re.split(r"[/?&=]", cfg.rpc_url.split("://", 1)[-1])[1:]:  # what comes after the host name
        if len(part) >= 8:
            text = text.replace(part, "<hidden>")
    return re.sub(r"https?://\S+", "<address>", text)[:300]


def cmd_check(cfg):
    rep = make_reporter(cfg)
    print(f"{'This computer:':<22}{rep.account.address}")
    try:
        lines = check_lines(cfg, rep)
    except Retry as exc:
        lines = [("Not ready", exc)]
    except Stop:
        raise
    except Exception as exc:
        lines = [("Not ready", f"no usable answer from Base ({type(exc).__name__}: {plain(exc, cfg)})")]
    for name, value in lines:
        print(f"{name + ':':<22}{value}")
    print("Nothing was sent.")


def check_lines(cfg, rep):
    custody, token, decision = rep.look()
    problem = rep.token.problem(rep.account.address)
    agrees, why = explorer_agrees(cfg.explorer, cfg.custody, custody)
    held = custody.mature + custody.change
    return [
        ("FierCoin block", custody.height),
        ("Held in custody", f"{firc(held)} FIRC"),
        ("  fully confirmed", f"{firc(custody.mature)} FIRC"),
        ("Explorer agrees", "yes" if agrees else f"no, {why}"),
        ("Last report", f"{firc(token.reported)} FIRC, {(token.time - token.reported_at) / 3600:.1f} hours ago"),
        ("wFIER that exist", firc(token.supply)),
        ("Fee money", f"{rep.token.w3.eth.get_balance(rep.account.address) / 1e18:.6f} ETH on Base"),
        ("Allowed to report", "yes, and nothing else" if not problem else f"NO: {problem}"),
        ("What it would do", f"{decision.action}: {decision.why}")]


def cmd_run(cfg):
    rep = make_reporter(cfg)
    lock = open(str(cfg.state_file) + ".lock", "w")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        raise Stop("another copy of the reporter is already running")
    log.info("Reserves reporter started. Key %s, custody %s", rep.account.address, cfg.custody)
    last, said_at = None, 0
    while True:
        level, text = logging.INFO, None
        try:
            decision = rep.step()
            if decision.amount is None:
                text = decision.why
                level = logging.WARNING if decision.action == "hold" else logging.INFO
        except Stop:
            raise
        except Retry as exc:
            level, text = logging.WARNING, f"Not reporting for now: {exc}"
        except Exception as exc:  # a dropped connection or an odd answer must never end the service
            level, text = logging.WARNING, f"Not reporting for now: {type(exc).__name__}: {plain(exc, cfg)}"
        if text and (text != last or time.time() - said_at > 3600):
            log.log(level, "%s", text)
            last, said_at = text, time.time()
        time.sleep(cfg.poll)


def main():
    parser = argparse.ArgumentParser(description="Reports the FierCoin held behind wFIER to the token on Base.")
    parser.add_argument("--settings", required=True)
    parser.add_argument("command", choices=["new-key", "check", "run"])
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s", datefmt="%Y-%m-%d %H:%M:%S")
    try:
        cfg = load_settings(args.settings)
        if args.command == "new-key":
            print(new_key(cfg.key_file))
        else:
            {"check": cmd_check, "run": cmd_run}[args.command](cfg)
    except (Stop, Retry) as exc:
        sys.exit(f"STOPPED: {exc}")
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
