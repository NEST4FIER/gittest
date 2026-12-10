#!/usr/bin/env python3
"""
One-time repair after the December 2026 double mint of WFIRC.

FierCoin deposit 64083ac4…dae0cb1 (776 FIRC) was minted three times, so 2,328 WFIRC
exist for 776 locked FIRC. All of them sit in the old bridge account 0xb451…3c2AF,
whose private key was shown in console screenshots.

Run on the bridge server, with the bridge stopped:
    systemctl stop fiercoin-bridge
    /opt/bridge-venv/bin/python3 /opt/fiercoin-bridge/fix_double_mint.py

It asks for the address of a NEW MetaMask account (the new owner) and sends it
0.0001 BNB from the bridge wallet, so you can see in MetaMask that the address really
is yours. Then it asks (hidden) for the old account's private key, shows the plan and
waits for "yes":
  1. the bridge wallet sends the old account a little BNB for gas
  2. the old account gives DEFAULT_ADMIN_ROLE to the new owner
  3. the old account gives up DEFAULT_ADMIN_ROLE and MINTER_ROLE, burns the 1,552
     WFIRC that have no FIRC behind them (naming the custodian address, so the bridge
     pays nothing out) and moves the real 776 WFIRC to the new owner; these four are
     signed together and sent back to back
  4. the old account's leftover BNB goes to the new owner
and finally checks the whole end state.

Progress (the new owner's address and every transaction sent) is saved next to this
script, so if anything interrupts it, run it again: it continues with the same owner.
It stops if anyone other than this script has used the old key.

The options exist only to rehearse on a local test chain.
"""

import argparse, errno, fcntl, getpass, json, os, re, subprocess, sys, time, warnings
from decimal import Decimal, ROUND_DOWN

from eth_account import Account
from web3 import Web3
from web3.exceptions import TransactionNotFound, Web3RPCError
from web3.middleware import ExtraDataToPOAMiddleware

OLD_ACCOUNT    = "0xb45150e7746fb84423A2E1e69FdA2F0491F3c2AF"
OLD_NONCE      = 6                 # transactions 0-5 were all accounted for on Dec 10, 2026
WFIRC_CONTRACT = "0x80dF93531922dc14e9cb1C8197c112A73D8fb0E0"
CUSTODIAN_FIRC = "firc1ql00f5dqvxenlrlelme62q3pglerff2yy3mncyp"
BACKED_SATS    = 77_600_000_000    # 776 FIRC: the one real deposit, 64083ac4…dae0cb1
MINTED_SATS    = 3 * BACKED_SATS   # what the three mints created
EXCESS_SATS    = MINTED_SATS - BACKED_SATS
ADMIN_ROLE     = b"\x00" * 32
MINTER_ROLE    = Web3.keccak(text="MINTER_ROLE")
PING_WEI       = Web3.to_wei("0.0001", "ether")
GRANT_GAS      = 150_000
HERE           = os.path.dirname(os.path.abspath(__file__))
LONG_HEX_RE    = re.compile(r"[0-9a-fA-F]{60,}")   # a private key (64), or a transaction hash, in whatever was pasted
HASH_RE        = re.compile(r"0x[0-9a-f]{64}")
FINAL_WALK_LIMIT = 20_000          # BSC blocks (about 2.5 hours) the script goes back at most to show one is final
REANCHOR_GAP   = 300               # a final block this far above the part followed starts a new part (no long walk up)
COUNT_WAIT     = 5                 # seconds the final check lets pass before it counts nonces at a final block

ABI = [
    {"name": "totalSupply", "type": "function", "stateMutability": "view",
     "inputs": [], "outputs": [{"name": "", "type": "uint256"}]},
    {"name": "balanceOf", "type": "function", "stateMutability": "view",
     "inputs": [{"name": "account", "type": "address"}], "outputs": [{"name": "", "type": "uint256"}]},
    {"name": "custodianFiercoinAddr", "type": "function", "stateMutability": "view",
     "inputs": [], "outputs": [{"name": "", "type": "string"}]},
    {"name": "hasRole", "type": "function", "stateMutability": "view",
     "inputs": [{"name": "role", "type": "bytes32"}, {"name": "account", "type": "address"}],
     "outputs": [{"name": "", "type": "bool"}]},
    {"name": "grantRole", "type": "function", "stateMutability": "nonpayable",
     "inputs": [{"name": "role", "type": "bytes32"}, {"name": "account", "type": "address"}], "outputs": []},
    {"name": "renounceRole", "type": "function", "stateMutability": "nonpayable",
     "inputs": [{"name": "role", "type": "bytes32"}, {"name": "callerConfirmation", "type": "address"}],
     "outputs": []},
    {"name": "burn", "type": "function", "stateMutability": "nonpayable",
     "inputs": [{"name": "amount", "type": "uint256"}, {"name": "destFiercoinAddr", "type": "string"}], "outputs": []},
    {"name": "transfer", "type": "function", "stateMutability": "nonpayable",
     "inputs": [{"name": "to", "type": "address"}, {"name": "value", "type": "uint256"}],
     "outputs": [{"name": "", "type": "bool"}]},
]


class Stop(Exception):
    pass


def stop(msg):
    raise Stop(msg)


def wfirc(sats):
    text = f"{Decimal(sats) / Decimal(10**8):,.8f}".rstrip("0").rstrip(".")
    return f"{text} WFIRC"


def bnb(wei):
    value = (Decimal(wei) / Decimal(10**18)).quantize(Decimal("1e-9"), rounding=ROUND_DOWN).normalize()
    return f"{value:f} BNB"


def grouped(addr):
    body = addr[2:]
    return "0x " + " ".join(body[i:i + 4] for i in range(0, 40, 4))


def hex_text(h):
    """A hash as lower-case 0x text, whether web3 gave it as bytes or as text."""
    return (h if isinstance(h, str) else Web3.to_hex(h)).lower()


def read_env_value(path, key):
    value = None
    try:
        with open(path) as f:
            for line in f:
                line = line.strip()
                if line.startswith("export "):
                    line = line[len("export "):]
                if "=" in line and line.split("=", 1)[0].strip() == key:
                    value = line.split("=", 1)[1].strip()
                    if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
                        value = value[1:-1]
    except OSError as exc:
        stop(f"cannot read {path}: {exc}")
    return value


def why_not_safe_to_run():
    """A reason the bridge may be running, or None when it is clearly stopped."""
    try:
        state = subprocess.run(["systemctl", "is-active", "fiercoin-bridge"],
                               capture_output=True, text=True).stdout.strip()
    except FileNotFoundError:
        state = "no systemctl"
    if state in ("active", "activating", "reloading", "refreshing", "deactivating"):
        return "the bridge service is running. Stop it first:  systemctl stop fiercoin-bridge ."
    if state not in ("inactive", "failed"):
        return (f"cannot tell whether the bridge service is running (systemctl says: {state or 'nothing'}). "
                "Stop it, and if you are sure it is stopped, run again with --no-service-check.")
    try:
        # any python process with bridge.py in its command line, interpreter options included (python3 -u ...)
        found = subprocess.run(["pgrep", "-af", r"python[0-9.]*\s.*bridge\.py"],
                               capture_output=True, text=True).stdout.strip()
    except FileNotFoundError:
        found = ""
    if found:
        return f"a bridge.py process is still running ({found.splitlines()[0]}). Stop it first."
    return None


def wipe_screen():
    # Screen first, then scrollback: the order `clear` uses. The other order lets terminals that keep a
    # cleared screen (tmux, PuTTY) put the screen, pasted key and all, back into the scrollback.
    print("\033[H\033[2J\033[3J", end="", flush=True)


def ask(prompt, key_hint=""):
    try:
        answer = input(prompt).strip()
    except EOFError:
        stop("no answer was typed. Nothing more was sent.")
    if LONG_HEX_RE.search(answer.replace(" ", "")):
        wipe_screen()
        stop("you pasted a long code (a PRIVATE KEY, or a transaction hash) at a question that did not ask for one. "
             "The screen has been cleared in case it was a key; do NOT take a screenshot of this window."
             f"{key_hint} Nothing more was sent.")
    return answer


def ask_key(prompt):
    """Reads the private key hidden. Without a terminal that can hide it (for example ssh without -t), Python shows
    what is pasted, so the screen and scrollback are cleared right after."""
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        try:
            key = getpass.getpass(prompt).strip()
        except EOFError:
            stop("no key was given. Nothing more was sent.")
    if any(issubclass(w.category, getpass.GetPassWarning) for w in caught):
        wipe_screen()
        print("This terminal could not hide the key while you pasted it, so the screen has been cleared. Do not take "
              "a screenshot of this window. (Next time connect with ssh -t.)")
    return key


def valid_progress(data):
    """True when a loaded progress file has the shape this script writes."""
    def is_hash(v):
        return isinstance(v, str) and HASH_RE.fullmatch(v) is not None
    if not isinstance(data, dict):
        return False
    for key in ("old_txs", "bridge_txs", "seen_mined"):
        if not (isinstance(data.get(key, []), list) and all(is_hash(h) for h in data.get(key, []))):
            return False
    nonces = data.get("tx_nonce", {})
    if not (isinstance(nonces, dict) and all(is_hash(h) and isinstance(n, int) and not isinstance(n, bool)
                                             and n >= 0 for h, n in nonces.items())):
        return False
    owner = data.get("owner")
    if owner is not None and not (isinstance(owner, str) and Web3.is_checksum_address(owner)):
        return False
    if data.get("owner_check_tx") is not None and not is_hash(data["owner_check_tx"]):
        return False
    start = data.get("start_block")
    if start is not None and (isinstance(start, bool) or not isinstance(start, int) or start < 0):
        return False
    pending = data.get("pending_owner")
    if pending is not None and not (isinstance(pending, dict) and isinstance(pending.get("address"), str)
                                    and Web3.is_checksum_address(pending["address"])
                                    and is_hash(pending.get("check_tx"))):
        return False
    return True


class Progress:
    def __init__(self, path, binding):
        self.path = path
        self.existed = os.path.exists(path)
        try:
            self.lock_fd = os.open(path + ".lock", os.O_CREAT | os.O_RDWR, 0o600)
        except OSError as exc:
            hint = ("Check that the folder exists" if exc.errno == errno.ENOENT
                    else "Run the script with sudo" if exc.errno in (errno.EACCES, errno.EPERM)
                    else "Check the disk")
            stop(f"cannot create {path}.lock ({exc.strerror}). {hint}. Nothing was sent.")
        try:
            fcntl.flock(self.lock_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            stop("this script is already running in another window. Use that one. Nothing was sent.")
        self.data = {"owner": None, "owner_check_tx": None, "start_block": None, "old_txs": [], "bridge_txs": [],
                     "tx_nonce": {}, "seen_mined": []}
        if self.existed:
            try:
                with open(path) as f:
                    loaded = json.load(f)
            except (OSError, ValueError) as exc:
                stop(f"the progress file {path} cannot be read ({exc}). Do not delete it; ask for help. "
                     "Nothing was sent.")
            if not valid_progress(loaded):
                stop(f"the progress file {path} is damaged. Do not delete it; ask for help. Nothing was sent.")
            self.data.update(loaded)
            for key, value in binding.items():
                if self.data.get(key) not in (None, value):
                    stop(f"the progress file {path} belongs to a different chain or contract (a test run?). "
                         f"Move it away (mv {path} {path}.old) and run again. Nothing was sent.")
        self.data.update(binding)

    def save(self):
        tmp = self.path + ".tmp"
        try:
            with open(tmp, "w") as f:
                json.dump(self.data, f, indent=2)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp, self.path)
        except OSError as exc:
            stop(f"cannot write the progress file {self.path} ({exc}). Check the disk, then run again. "
                 "Nothing more was sent.")


OUTSIDER = ("someone else is using the old key: the old account has sent transactions this script did not send. "
            "Nothing more was sent. Do not run this again; ask for help.")
OUTSIDER_WAITING = ("a transaction from the old account that this script did not send is waiting to be mined, so "
                    "someone else has the old key. Nothing more was sent. Do not run this again; ask for help.")
LOOKUP_FAILED = ("BSC did not answer some lookups (it may be busy or limiting requests), so the script cannot tell "
                 "whether anyone else has used the old key. Nothing is lost: wait a minute, then run the script again "
                 "(within two hours).")


def not_found_403(exc):
    """PublicNode's way of saying it has no such transaction (never sent, still pending, or much older than this
    repair): HTTP 403 {-32602 "Archive requests require a personal token"}."""
    response = getattr(exc, "response", None)
    return (response is not None and getattr(response, "status_code", None) == 403
            and "Archive requests" in (getattr(response, "text", "") or ""))


class Chain:
    def __init__(self, w3, chain_id, progress, old, old_nonce):
        self.w3 = w3
        self.chain_id = chain_id
        self.progress = progress
        self.old = old
        self.old_nonce = old_nonce
        # BSC's final chain as far as this run has followed it: height -> (hash, parent hash), for every height from
        # final_lo to final_hi. Each was reached from a block BSC called final by following parent hashes, so each is
        # final; what a node says is at a given height is never taken.
        self.final_chain, self.final_lo, self.final_hi = {}, None, None
        self.too_far_back = set()  # heights not checked: more than FINAL_WALK_LIMIT blocks below what was followed
        self.headers_ok = True     # the node answers eth_getHeaderByHash (only the header, not the transaction list)

    def link(self, txhash):
        h = txhash if isinstance(txhash, str) else Web3.to_hex(txhash)  # a hash saved in the progress file is text
        return f"https://bscscan.com/tx/{h}" if self.chain_id == 56 else h

    def receipt(self, txhash):
        # PublicNode answers HTTP 403 for a transaction it has no receipt for (not yet mined,
        # never sent, or too old), so any lookup error counts as "no receipt".
        try:
            return self.w3.eth.get_transaction_receipt(txhash)
        except Exception:
            return None

    def lookup(self, txhash):
        """("mined", tx), ("pending", tx), ("missing", None) or ("unknown", error). PublicNode still answers
        this for a mined transaction days after it stops giving out the receipt."""
        try:
            tx = self.w3.eth.get_transaction(txhash)
        except TransactionNotFound:
            return "missing", None
        except Exception as exc:
            return ("missing", None) if not_found_403(exc) else ("unknown", exc)
        return ("mined" if tx.get("blockNumber") is not None else "pending"), tx

    def unexplained_nonces(self, who, first_nonce, final_only=False, at_least=0):
        """(nonces the account has used since first_nonce that none of this script's transactions explain, whether some
        lookups went unanswered). A transaction of this script explains its nonce once its block is shown to be final;
        it is then remembered, so a much later run still knows that nonce was used by this script. With
        final_only=False (checks in the middle of a run) one that is only in a block counts too, so a block that is
        slow to become final is not taken for someone else's transaction; the final check counts only final ones.
        Anything unexplained is looked at again twice, 5 s apart, before it is reported, because a lagging or
        rate-limiting node can hide a transaction for a moment. In the final check the count used never goes down: it
        is the highest of at_least (read at a final block by its hash), every 'latest' read and every 'pending' one,
        since a node that is behind can only show fewer."""
        data = self.progress.data
        top = at_least
        for attempt in range(3):
            ours, unsure = set(), False
            fin = self.final_block()
            for h in set(data["old_txs"]):
                if h in data["seen_mined"] and h in data["tx_nonce"]:
                    # shown final when it was remembered, so no reorganisation can swap it any more
                    ours.add(data["tx_nonce"][h])
                    continue
                state, tx = self.lookup(h)
                if state == "mined" and tx["from"] == who:
                    final = self.is_final(tx["blockNumber"], tx.get("blockHash"), fin)
                    if final:
                        self.remember_mined(h, tx["nonce"])
                        ours.add(tx["nonce"])
                    elif not final_only:
                        ours.add(tx["nonce"])
                    elif final is None:
                        unsure = True
                elif state == "unknown":
                    unsure = True
            count = self.w3.eth.get_transaction_count(who, "latest")
            if final_only:
                top = max(top, count, self.w3.eth.get_transaction_count(who, "pending"))
                count = top
            missing = sorted(set(range(first_nonce, count)) - ours)
            if not missing:
                return [], False
            if attempt < 2:
                time.sleep(5)
        return missing, unsure

    def stop_if_outsider(self):
        unexplained, unsure = self.unexplained_nonces(self.old, self.old_nonce)
        if unexplained:
            stop(LOOKUP_FAILED if unsure else OUTSIDER)

    def remember_mined(self, h, nonce=None):
        """Records that one of this script's transactions was seen mined (and its nonce), once."""
        data, changed = self.progress.data, False
        if h not in data["seen_mined"]:
            data["seen_mined"].append(h)
            changed = True
        if nonce is not None and h not in data["tx_nonce"]:
            data["tx_nonce"][h] = nonce
            changed = True
        if changed:
            self.progress.save()

    def known_floor(self):
        """The old account's nonce is at least one more than that of every transaction of this script seen mined."""
        data = self.progress.data
        return max([data["tx_nonce"][h] + 1 for h in data["old_txs"] if h in data["seen_mined"] and h in data["tx_nonce"]],
                   default=self.old_nonce)

    def next_old_nonce(self):
        """The old account's next nonce, once it is clear that nobody else has used the key or is about to."""
        floor = self.known_floor()
        for attempt in range(4):
            latest = self.w3.eth.get_transaction_count(self.old, "latest")
            # A node that has not caught up with the newest block can answer "latest" below this script's own mined
            # transactions, or "pending" below "latest": wait for it. Only more pending than mined, on a node that is
            # up to date, means a transaction is waiting.
            if latest >= floor and self.w3.eth.get_transaction_count(self.old, "pending") <= latest:
                break
            time.sleep(3)  # none of this script's transactions is waiting at this point, so it is someone else's
        else:
            if latest < floor:
                stop("BSC's records were a moment behind (they do not show this script's last transaction yet). "
                     "Nothing is lost: wait a minute, then run the script again.")
            self.stop_if_outsider()
            stop(OUTSIDER_WAITING)
        self.stop_if_outsider()
        return latest

    def final_block(self):
        """The newest block BSC calls final, or None when it does not answer: then nothing new counts as final this
        time, and the next look asks again. No block asked for by its number ever stands in for it."""
        try:
            return self.w3.eth.get_block("finalized")
        except Exception:
            return None

    def header_by_hash(self, block_hash):
        """{number, hash, parentHash} of the block with this hash; raises when the node does not give it. Only the
        header is asked for where the node allows it (eth_getHeaderByHash), so a long walk does not download every
        block's transaction list; a node that refuses that call is asked for whole blocks from then on."""
        if self.headers_ok:
            try:
                resp = self.w3.provider.make_request("eth_getHeaderByHash", [block_hash])
                r = resp.get("result") if isinstance(resp, dict) else None
            except Exception:
                r = None
            if r:
                n = r["number"]
                return {"number": int(n, 16) if isinstance(n, str) else int(n), "hash": r["hash"],
                        "parentHash": r["parentHash"]}
            b = self.w3.eth.get_block(block_hash)
            self.headers_ok = False
            return b
        return self.w3.eth.get_block(block_hash)

    def block_by_hash(self, block_hash):
        """The block (header) with this hash, or None. Every node that has it gives the same one, so a failed answer
        (a node that is behind, or busy) is simply asked again."""
        want = hex_text(block_hash)
        for attempt in range(4):
            try:
                b = self.header_by_hash(want)
                if hex_text(b["hash"]) == want:
                    return b
            except Exception:
                pass
            if attempt < 3:
                time.sleep(0.5 * (attempt + 1))
        return None

    def forget_final_chain(self):
        self.final_chain, self.final_lo, self.final_hi = {}, None, None

    def follow_final_up(self, fin):
        """Follows the final chain from the final block `fin` down to the part already followed, and joins the two.
        False when BSC did not answer, or when they do not join: two answers about what is final disagree, which BSC
        cannot do, so one was wrong and nothing followed so far is kept."""
        top = fin["number"]
        if self.final_chain and top - self.final_hi > REANCHOR_GAP:
            # far above what was followed (the script waited for an answer, for example): start again from this final
            # block rather than walk up to it; anything lower still needed is followed down again, with progress shown
            self.forget_final_chain()
        if not self.final_chain:
            self.final_chain = {top: (hex_text(fin["hash"]), hex_text(fin["parentHash"]))}
            self.final_lo = self.final_hi = top
            return True
        found = [(top, hex_text(fin["hash"]), hex_text(fin["parentHash"]))]
        while found[-1][0] > self.final_hi + 1:
            b = self.block_by_hash(found[-1][2])
            if b is None or b["number"] != found[-1][0] - 1:
                return False
            found.append((b["number"], hex_text(b["hash"]), hex_text(b["parentHash"])))
        if found[-1][2] != self.final_chain[self.final_hi][0]:
            self.forget_final_chain()
            return False
        for n, h, parent in found:
            self.final_chain[n] = (h, parent)
        self.final_hi = top
        return True

    def follow_final_down(self, number):
        """Follows the final chain down from the lowest block followed so far to height `number`, one parent at a
        time, by hash. False when BSC did not answer, or when that is more than FINAL_WALK_LIMIT blocks back."""
        total = self.final_lo - number
        if total > FINAL_WALK_LIMIT:
            self.too_far_back.add(number)
            return False
        if total > 2_000:
            print(f"   checking BSC's final blocks back to block {number} ({total:,} blocks; this can take a "
                  "while)", flush=True)
        while self.final_lo > number:
            b = self.block_by_hash(self.final_chain[self.final_lo][1])
            if b is None or b["number"] != self.final_lo - 1:
                return False
            self.final_lo -= 1
            self.final_chain[self.final_lo] = (hex_text(b["hash"]), hex_text(b["parentHash"]))
            done = total - (self.final_lo - number)
            if total > 2_000 and done % 2_000 == 0:
                print(f"   ... {done:,} of {total:,}", flush=True)
        return True

    def is_final(self, number, block_hash, fin=None):
        """True when the block at height `number` with this hash is part of BSC's final chain; False when it is not
        (not final yet, or on another fork); None when that could not be checked (BSC did not answer, or the block is
        too far back). The final chain is followed from the newest final block one parent at a time, by hash, so what
        a node says is at a given height never counts, and a node still on a losing fork cannot vouch for a block.
        What was followed is kept for the rest of the run, so later checks only look at newer blocks."""
        if block_hash is None:
            return False
        if not self.final_chain or number > self.final_hi:
            b = fin if fin is not None else self.final_block()
            if b is None:
                return None
            if b["number"] < number:
                return False  # not final yet
            if not self.follow_final_up(b):
                return None
        if number < self.final_lo and not self.follow_final_down(number):
            return None
        return self.final_chain[number][0] == hex_text(block_hash)

    def later_final_block(self, wait):
        """The newest block BSC calls final once at least `wait` seconds have passed and it is at or above the newest
        block there was when this was called (on BSC, about ten blocks later), joined to the final chain followed so
        far: whatever was mined until then is in it. The highest of the answers is kept, so one node that is behind
        cannot hold it back. None if BSC does not get there, or does not answer, within about a minute and a half."""
        begin, best = time.time(), None
        try:
            floor = self.w3.eth.block_number
        except Exception:
            floor = 0
        while time.time() - begin < 90:
            b = self.final_block()
            if (b is not None and (best is None or b["number"] > best["number"])
                    and self.is_final(b["number"], b["hash"], b) is True):
                best = b
            if best is not None and best["number"] >= floor and time.time() - begin >= wait:
                return best
            time.sleep(1)
        return None

    def nonce_at(self, who, block):
        """How many transactions `who` had sent as of this block, asked for by the block's hash (EIP-1898): a node that
        does not have that block answers with an error, never with another block's count. None if no node answers."""
        for attempt in range(4):
            try:
                resp = self.w3.provider.make_request("eth_getTransactionCount",
                                                     [who, {"blockHash": hex_text(block["hash"])}])
                r = resp.get("result") if isinstance(resp, dict) else None
                if r is not None:
                    return int(r, 16) if isinstance(r, str) else int(r)
            except Exception:
                pass
            if attempt < 3:
                time.sleep(1 + attempt)
        return None

    def final_receipt(self, txhash):
        """The receipt once its block is final (BSC finalises a block within seconds), so a chain reorganisation can
        no longer swap the transaction for another one with the same nonce. None until then."""
        receipt = self.receipt(txhash)
        if receipt is None or not self.is_final(receipt.blockNumber, receipt.get("blockHash")):
            return None
        return receipt

    def wait(self, txhash, label, sender=None):
        deadline = time.time() + 180
        next_look = time.time() + 6
        receipt = self.final_receipt(txhash)
        while receipt is None and time.time() < deadline:
            if sender == self.old and time.time() >= next_look:
                # someone with the key can replace a waiting transaction (same nonce, higher price)
                self.stop_if_outsider()
                next_look = time.time() + 6
            time.sleep(1)
            receipt = self.final_receipt(txhash)
        if receipt is None:
            if sender == self.old:
                self.stop_if_outsider()
            if self.receipt(txhash) is not None:
                stop(f"{label} is in a block ({self.link(txhash)}), but BSC has not marked that block final after 3 "
                     "minutes. Nothing is lost: wait a few minutes, then run the script again (within two hours); it "
                     "continues where it stopped.")
            stop(f"{label} was sent ({self.link(txhash)}) but is not confirmed after 3 minutes. Nothing is lost: "
                 "wait a few minutes, then run the script again (within two hours); it continues where it stopped.")
        h = txhash if isinstance(txhash, str) else Web3.to_hex(txhash)  # a hash saved in the progress file is text
        # remembered (its block is final), so a much later re-run still knows this nonce was used by this script
        self.remember_mined(h)
        if receipt.status != 1:
            stop(f"{label} failed on-chain ({self.link(txhash)}). Run the script again to retry.")
        return receipt

    def sign(self, acct, tx, log_key):
        tx = dict(tx)
        tx["chainId"] = self.chain_id
        signed = acct.sign_transaction(tx)
        # recorded before sending, so a re-run can tell this script's transactions from anyone else's
        txhash = Web3.to_hex(signed.hash)
        if txhash not in self.progress.data[log_key]:
            self.progress.data[log_key].append(txhash)
            self.progress.data["tx_nonce"][txhash] = tx["nonce"]
            self.progress.save()
        return signed

    def broadcast(self, signed, label, who, sender, ours_waiting=0):
        """ours_waiting: how many of this script's own old-account transactions may still be waiting to be mined."""
        def known(exc):
            text = str(exc).lower()
            return "already known" in text or "known transaction" in text

        try:
            self.w3.eth.send_raw_transaction(signed.raw_transaction)
            return
        except Exception as exc:
            first = exc
        if known(first):
            return
        text = str(first).lower()
        time.sleep(5)  # a few BSC blocks, so another sender's transaction, if any, is mined and shows
        # The node may have taken it although its answer was lost (a gateway error): look it up, and offer the
        # same signed bytes once more. That is always safe: the same transaction can only be mined once.
        if self.lookup(signed.hash)[0] in ("mined", "pending"):
            return
        try:
            self.w3.eth.send_raw_transaction(signed.raw_transaction)
            return
        except Exception as exc:
            if known(exc):
                return
            second = exc
        if sender == self.old:
            self.stop_if_outsider()
            waiting = (self.w3.eth.get_transaction_count(self.old, "pending")
                       - self.w3.eth.get_transaction_count(self.old, "latest"))
            # Unless BSC itself turned both attempts down, the node may have taken this very transaction although
            # its answers were lost (a gateway error), so it can be one of those waiting.
            maybe_ours = 0 if isinstance(first, Web3RPCError) and isinstance(second, Web3RPCError) else 1
            if waiting > ours_waiting + maybe_ours:
                stop(OUTSIDER_WAITING)
        if "enough funds" in text or "insufficient funds" in text:
            stop(f"{who} ran short of gas money for {label} (the gas price may have gone up). Nothing is lost: "
                 "run the script again and it will top the account up.")
        if "nonce too low" in text or "replacement" in text:
            stop(f"BSC's records were a moment behind, so {label} was turned down. Nothing is lost: wait a "
                 "minute, then run the script again.")
        stop(f"{label} from {who} did not go through, or BSC's answer to it was lost ({first}). Nothing is lost: "
             "run the script again; it checks what happened and continues.")

    def send_and_wait(self, acct, tx, label, log_key, who, show_link=True, before_send=None):
        tx = dict(tx)
        tx.setdefault("gasPrice", self.w3.eth.gas_price)
        if acct.address == self.old:
            tx["nonce"] = self.next_old_nonce()
        else:
            tx["nonce"] = self.w3.eth.get_transaction_count(acct.address, "pending")
        signed = self.sign(acct, tx, log_key)
        if before_send:
            before_send(Web3.to_hex(signed.hash))
        self.broadcast(signed, label, who, acct.address)
        print(f"   sent {label}" + (f": {self.link(signed.hash)}" if show_link else ""))
        self.wait(signed.hash, label, acct.address)
        print("   confirmed")
        return Web3.to_hex(signed.hash)


def main():
    p = argparse.ArgumentParser(description="One-time repair of the December 2026 WFIRC double mint")
    p.add_argument("--rpc", default="https://bsc-rpc.publicnode.com")
    p.add_argument("--chain-id", type=int, default=56)
    p.add_argument("--contract", default=WFIRC_CONTRACT)
    p.add_argument("--old-account", default=OLD_ACCOUNT)
    p.add_argument("--old-nonce", type=int, default=OLD_NONCE)
    p.add_argument("--env-file", default="/etc/fiercoin-bridge.env")
    p.add_argument("--progress-file", default=os.path.join(HERE, "fix_double_mint.progress.json"))
    p.add_argument("--no-service-check", action="store_true")
    args = p.parse_args()

    if not args.no_service_check:
        reason = why_not_safe_to_run()
        if reason:
            stop(reason + " Nothing was sent.")

    w3 = Web3(Web3.HTTPProvider(args.rpc, request_kwargs={"timeout": 30}))
    w3.middleware_onion.inject(ExtraDataToPOAMiddleware, layer=0)
    if not w3.is_connected():
        stop(f"cannot reach {args.rpc}. Check the internet connection and run again.")
    if w3.eth.chain_id != args.chain_id:
        stop(f"{args.rpc} is chain {w3.eth.chain_id}, expected {args.chain_id}")

    ct  = w3.eth.contract(address=Web3.to_checksum_address(args.contract), abi=ABI)
    old = Web3.to_checksum_address(args.old_account)
    bridge_key = read_env_value(args.env_file, "BRIDGE_EVM_KEY")
    if not bridge_key:
        stop(f"BRIDGE_EVM_KEY is not set in {args.env_file}")
    try:
        bridge = Account.from_key(bridge_key)
    except Exception:
        stop(f"BRIDGE_EVM_KEY in {args.env_file} is not a valid private key")
    del bridge_key
    progress = Progress(args.progress_file, {"chain_id": args.chain_id, "contract": ct.address, "old": old})
    chain = Chain(w3, args.chain_id, progress, old, args.old_nonce)

    def has(role, who):
        return ct.functions.hasRole(role, who).call()

    def tokens(who):
        return ct.functions.balanceOf(who).call()

    def role_names(who):
        names = [n for n, r in (("admin", ADMIN_ROLE), ("minter", MINTER_ROLE)) if has(r, who)]
        return ", ".join(names) or "none"

    # ── Nobody but this script may have used the old key ──────────────────────
    if w3.eth.get_code(old):
        stop("someone has attached contract code to the old account, so its key is in someone else's hands. "
             "Nothing was sent. Do not continue; ask for help.")
    for who, name in ((old, "the old account"), (bridge.address, "the bridge wallet")):
        if w3.eth.get_transaction_count(who, "pending") > w3.eth.get_transaction_count(who, "latest"):
            stop(f"{name} ({who}) has a transaction still waiting to be mined. Wait a minute and run again. "
                 "Nothing was sent.")
    unexplained, unsure = chain.unexplained_nonces(old, args.old_nonce)
    if unexplained and unsure:
        stop(LOOKUP_FAILED)
    if unexplained:
        hint = (f" (If you ran this script before from a different folder, or its progress file {args.progress_file} "
                "was deleted or moved, that would also explain this: put the file back.)") if not progress.existed else ""
        stop(f"the old account has sent {len(unexplained)} transaction(s) this script did not send "
             f"(nonce {', '.join(map(str, unexplained))}), so someone else may be using the old key.{hint} "
             "Nothing more was sent. Do not continue; ask for help.")

    # ── The custodian address must be the one the bridge treats as destroy-only ──
    env_custodian = read_env_value(args.env_file, "CUSTODIAN_FIRC_ADDR")
    on_chain_custodian = ct.functions.custodianFiercoinAddr().call()
    if on_chain_custodian != CUSTODIAN_FIRC:
        stop(f"the contract's custodian address is {on_chain_custodian}, not {CUSTODIAN_FIRC}. Only an admin can "
             "change it, so someone may have the old key. Nothing was sent. Do not start the bridge; ask for help.")
    if env_custodian is not None and env_custodian != CUSTODIAN_FIRC:
        stop(f"CUSTODIAN_FIRC_ADDR in {args.env_file} is {env_custodian}, not {CUSTODIAN_FIRC}. Fix the setting, "
             "then run again. Nothing was sent.")
    if progress.data["start_block"] is None:
        # the next block: whatever is already in this one happened before the script started
        progress.data["start_block"] = w3.eth.block_number + 1
        progress.save()

    # ── Where things stand ────────────────────────────────────────────────────
    total = ct.functions.totalSupply().call()
    old_tokens = tokens(old)
    print("Now:")
    print(f"  WFIRC in existence: {wfirc(total)}  (backed: {wfirc(BACKED_SATS)})")
    print(f"  Old account   {old}: {wfirc(old_tokens)}, {bnb(w3.eth.get_balance(old))}, roles: {role_names(old)}")
    print(f"  Bridge wallet {bridge.address}: {bnb(w3.eth.get_balance(bridge.address))}, roles: {role_names(bridge.address)}")

    if total == MINTED_SATS and old_tokens == MINTED_SATS:
        need_burn, need_move = True, True
    elif total == MINTED_SATS and old_tokens == EXCESS_SATS:
        need_burn, need_move = True, False
    elif total == BACKED_SATS and old_tokens in (BACKED_SATS, 0):
        need_burn, need_move = False, old_tokens == BACKED_SATS
    else:
        stop(f"WFIRC supply is {wfirc(total)} and the old account holds {wfirc(old_tokens)}. That is not "
             "what this script was written for, so it will not burn or move anything. Nothing was sent.")

    owner = progress.data["owner"]
    fee = 21_000 * w3.eth.gas_price
    if (owner and not need_burn and not need_move and not has(ADMIN_ROLE, old) and not has(MINTER_ROLE, old)
            and has(ADMIN_ROLE, owner) and w3.eth.get_balance(old) <= fee):
        print("\nEverything is already done.")
        return final_check(w3, ct, chain, args, owner, old, bridge, has, tokens)

    # ── New owner ─────────────────────────────────────────────────────────────
    if owner:
        check_tx = progress.data.get("owner_check_tx")
        state, tx = chain.lookup(check_tx) if check_tx else ("missing", None)
        if state == "unknown":
            stop(LOOKUP_FAILED)
        # BSC stops answering for old transactions after a few days; then the payment this script saw mined, and the
        # admin role the owner holds on this contract, show it is the same owner on this chain
        seen_here = state == "missing" and check_tx in progress.data["seen_mined"] and has(ADMIN_ROLE, owner)
        if not seen_here and (state != "mined" or tx["to"] != owner or tx["from"] != bridge.address):
            stop(f"the saved new owner {owner} has no check payment on this chain. Move the progress file away "
                 f"(mv {args.progress_file} {args.progress_file}.old) and run again. Nothing was sent.")
        print(f"\nNew owner (saved from the earlier run): {owner}")
    else:
        typed = ask("\nPaste the address of your NEW MetaMask account (the new owner): ",
                    " The address is 42 characters and starts with 0x.")
        if not re.fullmatch(r"0x[0-9a-fA-F]{40}", typed):
            stop("that is not a BSC address (42 characters starting with 0x). Nothing was sent.")
        body = typed[2:]
        if body != body.lower() and body != body.upper() and not Web3.is_checksum_address(typed):
            stop("that address has a typo: its capital letters do not match the rest. Copy it again from "
                 "MetaMask. Nothing was sent.")
        owner = Web3.to_checksum_address(typed)
        if owner in (old, bridge.address, ct.address) or int(owner, 16) == 0:
            stop("the new owner must be a fresh MetaMask account, not the old account, "
                 "the bridge wallet or the contract. Nothing was sent.")
        if w3.eth.get_code(owner):
            stop("that address is a smart contract or smart account. Use a plain new MetaMask account. "
                 "Nothing was sent.")
        if not (has(ADMIN_ROLE, old) or has(ADMIN_ROLE, owner)):
            stop("the old account no longer has the admin role, and this address does not have it either. "
                 "Nothing was sent. Ask for help.")
        print(f"\nChecking that this address is really yours:\n   {grouped(owner)}")
        earlier = progress.data.get("pending_owner") or {}
        check_tx = None
        if earlier.get("address") == owner:
            state, tx = chain.lookup(earlier["check_tx"])
            if state == "unknown":
                stop(LOOKUP_FAILED)
            if state == "pending":
                print("   the check payment from the earlier run is on its way")
                chain.wait(earlier["check_tx"], "the check payment", bridge.address)
                state, tx = chain.lookup(earlier["check_tx"])
                if state == "unknown":
                    stop(LOOKUP_FAILED)
            if state == "mined" and tx["to"] == owner and tx["from"] == bridge.address:
                if earlier["check_tx"] in progress.data["seen_mined"]:
                    check_tx = earlier["check_tx"]  # shown final when it was remembered
                elif chain.is_final(tx["blockNumber"], tx.get("blockHash")):
                    check_tx = earlier["check_tx"]
                    chain.remember_mined(check_tx)
                elif tx["blockNumber"] not in chain.too_far_back:
                    check_tx = earlier["check_tx"]
                    chain.wait(check_tx, "the check payment", bridge.address)  # remembered once its block is final
                # otherwise it is too far back to show that it is final, and a new check payment is sent below
                if check_tx:
                    print("   the check payment from the earlier run already reached it")
            elif (state == "missing" and earlier["check_tx"] in progress.data["seen_mined"]
                  and w3.eth.get_balance(owner) > 0):
                # seen mined by the earlier run; BSC no longer answers for a transaction that old
                check_tx = earlier["check_tx"]
                print("   the check payment from the earlier run already reached it")
        if check_tx is None:
            if w3.eth.get_balance(bridge.address) < PING_WEI + 2 * fee:
                stop(f"the bridge wallet {bridge.address} needs at least {bnb(PING_WEI + 2 * fee)} for this check. "
                     "Nothing was sent.")

            def remember(txhash):
                # so that a run stopped before "seen" does not send a second check payment to the same address
                progress.data["pending_owner"] = {"address": owner, "check_tx": txhash}
                progress.save()

            print(f"   the bridge wallet sends it {bnb(PING_WEI)}")
            check_tx = chain.send_and_wait(bridge, {"to": owner, "value": PING_WEI, "gas": 21_000},
                                           "the check payment", "bridge_txs", "the bridge wallet", show_link=False,
                                           before_send=remember)
        print("\nOpen MetaMask itself (not a website), choose your NEW account, and make sure the network is")
        print(f"BNB Chain. Its balance should now be {bnb(w3.eth.get_balance(owner))} (MetaMask may round it).")
        if ask('Type "seen" once MetaMask shows it: ').lower() != "seen":
            stop("you did not confirm the address. Nothing else was sent.")
        progress.data["owner"] = owner
        progress.data["owner_check_tx"] = check_tx
        progress.data.pop("pending_owner", None)
        progress.save()

    if not has(ADMIN_ROLE, old) and not has(ADMIN_ROLE, owner):
        stop(f"neither the old account nor {owner} has the admin role. Do not continue; ask for help.")

    # ── Old key ───────────────────────────────────────────────────────────────
    key = ask_key(f"\nPaste the private key of the OLD account {old} (it stays hidden): ")
    if re.fullmatch(r"0x[0-9a-fA-F]{40}", key):
        stop("that is an address, not a private key. This prompt needs the PRIVATE KEY of the old account "
             "(\"wFIERC Bridge\" in MetaMask). Nothing more was sent.")
    if not re.fullmatch(r"(0x)?[0-9a-fA-F]{64}", key):
        stop("the key is incomplete or has extra characters: it must be 64 characters (0-9 and a-f), with or "
             "without 0x in front. Copy it again from MetaMask. Nothing more was sent.")
    try:
        acct = Account.from_key(key)
    except Exception:
        stop("that is not a valid private key. Copy it again from MetaMask. Nothing more was sent.")
    del key
    if acct.address != old:
        stop(f"that key belongs to {acct.address}, not the old account {old}. Check that you exported the key "
             "of the right MetaMask account (the one called \"wFIERC Bridge\"). Nothing more was sent.")

    # ── Plan ──────────────────────────────────────────────────────────────────
    grant   = not has(ADMIN_ROLE, owner)
    drop_ad = has(ADMIN_ROLE, old)
    drop_mi = has(MINTER_ROLE, old)
    batch   = [("give up the admin role", drop_ad), ("give up the minter role", drop_mi),
               (f"burn {wfirc(EXCESS_SATS)} (no FIRC is paid out for these)", need_burn),
               (f"move {wfirc(BACKED_SATS)} to the new owner", need_move)]
    gas_price = w3.eth.gas_price
    limits = ([GRANT_GAS] if grant else []) + [100_000] * (drop_ad + drop_mi) \
        + [150_000] * need_burn + [120_000] * need_move
    need = (sum(limits) + 21_000) * gas_price * 2
    topup = max(0, need - w3.eth.get_balance(old)) if limits else 0

    print(f"\nPlan (new owner {owner}):")
    print(f"  1. the bridge wallet sends the old account {bnb(topup)} for gas" if topup else
          "  1. gas for the old account: not needed")
    print("  2. the old account gives the admin role to the new owner" if grant else
          "  2. admin role for the new owner: already done")
    print("  3. the old account, back to back:")
    for text, todo in batch:
        print(f"       {text}" if todo else f"       {text.split(' (')[0]}: already done")
    print("  4. whatever gas money is left goes to the new owner")
    if ask('\nType "yes" to go ahead: ').lower() != "yes":
        stop("you did not type yes. Nothing more was sent.")

    # The questions above can take minutes: look again before any money moves.
    unexplained, unsure = chain.unexplained_nonces(old, args.old_nonce)
    waiting = w3.eth.get_transaction_count(old, "pending") - w3.eth.get_transaction_count(old, "latest")
    if unexplained and unsure:
        stop(LOOKUP_FAILED)
    if unexplained or waiting > 0 or w3.eth.get_code(old):
        stop("someone else used the old key while the script was waiting for your answers. Nothing more was "
             "sent. Do not run this again; ask for help.")

    # ── 1. Gas for the old account ────────────────────────────────────────────
    print("\n1. Gas for the old account")
    if topup:
        if w3.eth.get_balance(bridge.address) < topup + fee:
            stop(f"the bridge wallet {bridge.address} needs {bnb(topup + fee)} and has "
                 f"{bnb(w3.eth.get_balance(bridge.address))}. Nothing more was sent.")
        chain.send_and_wait(bridge, {"to": old, "value": topup, "gas": 21_000}, "the gas money", "bridge_txs",
                            "the bridge wallet")
        time.sleep(3)  # a few BSC blocks, so a watching bot that drains the account shows up before we rely on it
        for attempt in range(4):
            unexplained, unsure = chain.unexplained_nonces(old, args.old_nonce)
            if unexplained and not unsure:
                stop("the old key was used by someone else right after the gas money arrived, so someone else has "
                     "the old key and is watching it. Nothing more was sent. Do not run this again; ask for help.")
            # none of this script's old-account transactions is waiting now, so a waiting one is someone else's
            waiting = w3.eth.get_transaction_count(old, "pending") - w3.eth.get_transaction_count(old, "latest")
            if not unexplained and waiting <= 0 and w3.eth.get_balance(old) >= need:
                break
            time.sleep(3)
        else:
            if waiting > 0:
                stop(OUTSIDER_WAITING)
            if unexplained:
                stop(LOOKUP_FAILED)
            stop("the gas money does not show in the old account yet. Nothing is lost: wait a minute, then run "
                 "the script again.")
    else:
        print("   not needed")

    # ── 2. Admin role to the new owner ────────────────────────────────────────
    print("2. Admin role to the new owner")
    if grant:
        chain.send_and_wait(acct, {"to": ct.address, "value": 0, "gas": GRANT_GAS, "gasPrice": w3.eth.gas_price,
                                   "data": ct.encode_abi("grantRole", [ADMIN_ROLE, owner])},
                            "giving the admin role", "old_txs", "the old account")
    if not has(ADMIN_ROLE, owner):
        stop("the new owner does not have the admin role, so the old account keeps it. Run again to retry.")
    print("   the new owner has the admin role")

    # ── 3. Old account: give up roles, burn, move (signed together) ───────────
    print("3. The old account gives up its roles, burns the extra WFIRC and moves yours")
    calls = []
    if drop_ad:
        calls.append(("giving up the admin role", ct.encode_abi("renounceRole", [ADMIN_ROLE, old]), 100_000))
    if drop_mi:
        calls.append(("giving up the minter role", ct.encode_abi("renounceRole", [MINTER_ROLE, old]), 100_000))
    if need_burn:
        calls.append(("the burn", ct.encode_abi("burn", [EXCESS_SATS, CUSTODIAN_FIRC]), 150_000))
    if need_move:
        calls.append(("moving your WFIRC", ct.encode_abi("transfer", [owner, BACKED_SATS]), 120_000))
    if calls:
        gas_price = w3.eth.gas_price
        nonce = chain.next_old_nonce()
        signed = [(label, chain.sign(acct, {"to": ct.address, "data": data, "gas": gas, "gasPrice": gas_price,
                                            "nonce": nonce + i, "value": 0}, "old_txs"))
                  for i, (label, data, gas) in enumerate(calls)]
        for i, (label, s) in enumerate(signed):
            chain.broadcast(s, label, "the old account", old, ours_waiting=i)
            print(f"   sent {label}: {chain.link(s.hash)}")
        for label, s in signed:
            chain.wait(s.hash, label, old)
            print(f"   confirmed: {label}")
    else:
        print("   already done")

    # ── 4. Leftover BNB to the new owner ──────────────────────────────────────
    print("4. Leftover gas money to the new owner")
    gas_price = w3.eth.gas_price
    left_bnb = w3.eth.get_balance(old)
    fee = 21_000 * gas_price
    if left_bnb > fee:
        chain.send_and_wait(acct, {"to": owner, "value": left_bnb - fee, "gas": 21_000, "gasPrice": gas_price},
                            f"{bnb(left_bnb - fee)} to the new owner", "old_txs", "the old account")
    else:
        print("   nothing worth sending")

    return final_check(w3, ct, chain, args, owner, old, bridge, has, tokens)


def unexpected_grants(w3, ct, start, owner, latest=None):
    """Every RoleGranted since the script started, up to block `latest` (default: the newest), other than the admin
    role to the new owner."""
    topic = Web3.to_hex(Web3.keccak(text="RoleGranted(bytes32,address,address)"))
    found = []
    latest = w3.eth.block_number if latest is None else latest
    while start <= latest:
        end = min(latest, start + 4_999)
        for lg in w3.eth.get_logs({"address": ct.address, "topics": [topic], "fromBlock": start, "toBlock": end}):
            role = bytes(lg["topics"][1])
            account = Web3.to_checksum_address(bytes(lg["topics"][2])[-20:])
            if not (role == ADMIN_ROLE and account == owner):
                found.append(account)
        start = end + 1
    return found


def unfinal_own(chain, old):
    """[(hash, block number)] of this script's old-account transactions that a lookup shows in a block not yet shown
    to be final. One shown final now is remembered."""
    data, out = chain.progress.data, []
    fin = chain.final_block()
    for h in set(data["old_txs"]):
        if h in data["seen_mined"]:
            continue  # shown final when it was remembered
        state, tx = chain.lookup(h)
        if state == "mined" and tx["from"] == old:
            if chain.is_final(tx["blockNumber"], tx.get("blockHash"), fin):
                chain.remember_mined(h, tx["nonce"])
            else:
                out.append((h, tx["blockNumber"]))
    return out


def final_check(w3, ct, chain, args, owner, old, bridge, has, tokens):
    # Nothing counts until the script's own transactions are final: a reorganisation could still swap one of them for
    # someone else's with the same nonce. BSC finalises blocks within seconds.
    for attempt in range(30):
        waiting = unfinal_own(chain, old)
        if all(n in chain.too_far_back for _, n in waiting):
            break
        time.sleep(2)
    if waiting:
        far = [h for h, n in waiting if n in chain.too_far_back]
        slow = [h for h, n in waiting if n not in chain.too_far_back]
        if slow:
            print("\nNOT FINISHED: BSC has not marked the block(s) of these transactions final yet: "
                  + ", ".join(chain.link(h) for h in slow) + ".")
        if far:
            print("\nNOT FINISHED: these transactions of this script, from an earlier run, are too far back for the "
                  "script to check that BSC has made them final: " + ", ".join(chain.link(h) for h in far)
                  + ". Do not start the bridge; ask for help.")
        else:
            print("Do not start the bridge yet: wait a few minutes, then run the script again (within two hours) to "
                  "repeat the check.")
        return 1
    # The old account's nonces are counted as of a block BSC made final after this check began, asked for by its hash:
    # a node that is behind cannot answer for that block, so it cannot hide a transaction sent just before it.
    at = chain.later_final_block(COUNT_WAIT)
    count_at = chain.nonce_at(old, at) if at is not None else None
    strangers = unexpected_grants(w3, ct, chain.progress.data["start_block"], owner,
                                  max(w3.eth.block_number, at["number"] if at is not None else 0))
    # only transactions shown final count here: a node still on a losing fork can show this script's transaction
    # where the final chain has someone else's with the same nonce
    unexplained, unsure = chain.unexplained_nonces(old, args.old_nonce, final_only=True, at_least=count_at or 0)
    if unexplained and not unsure:
        nonce_check = (False, "nobody else used the old key")
    elif unexplained or count_at is None:
        unsure = True
        nonce_check = (False, "nobody else used the old key: BSC did not answer some lookups, so this could not be "
                              "checked; run the script again in a minute to repeat the check")
    else:
        nonce_check = (True, "nobody else used the old key")
    checks = [
        (ct.functions.totalSupply().call() == BACKED_SATS, f"WFIRC in existence is {wfirc(BACKED_SATS)}"),
        (tokens(owner) >= BACKED_SATS, f"the new owner holds {wfirc(BACKED_SATS)}"),
        (has(ADMIN_ROLE, owner), "the new owner has the admin role"),
        (not has(MINTER_ROLE, owner), "the new owner does not have the minter role"),
        (has(MINTER_ROLE, bridge.address), "the bridge wallet has the minter role"),
        (not has(ADMIN_ROLE, bridge.address), "the bridge wallet does not have the admin role"),
        (not has(ADMIN_ROLE, old) and not has(MINTER_ROLE, old), "the old account has no roles"),
        (tokens(old) == 0, "the old account holds no WFIRC"),
        (ct.functions.custodianFiercoinAddr().call() == CUSTODIAN_FIRC, "the custodian address is unchanged"),
        nonce_check,
        (not strangers, "no role was given to anyone else" + (f" (given to: {', '.join(strangers)})" if strangers else "")),
    ]
    print("\nFinal check:")
    for ok, text in checks:
        print(f"  {'OK     ' if ok else 'PROBLEM'}  {text}")
    if all(ok for ok, _ in checks):
        print("\nALL CHECKS PASSED. Next: create the bridge's state file and start the bridge (see the guide).")
        return 0
    if [text for ok, text in checks if not ok] == [nonce_check[1]] and unsure:
        print("\nNOT FINISHED: BSC did not answer every lookup, so one check could not be made. Do not start the "
              "bridge yet: wait a minute, then run the script again (within two hours) to repeat the check.")
        return 1
    print("\nPROBLEM: something is not as it should be. Do not start the bridge; ask for help.")
    return 1


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Stop as exc:
        print(f"\nSTOPPED: {exc}")
        sys.exit(1)
    except KeyboardInterrupt:
        print("\nStopped by you. Run the script again within two hours to continue where it left off.")
        sys.exit(1)
    except Exception as exc:
        print(f"\nSTOPPED: lost contact with BSC, or BSC turned something down ({type(exc).__name__}: {exc}).")
        print("Nothing is lost. Wait a minute, then run the script again (within two hours): it continues where it "
              "stopped.")
        sys.exit(1)
