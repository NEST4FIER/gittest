#!/usr/bin/env python3
"""Looks at FierCoin from outside and tells the owner when something needs them.

It asks four things, and only reads:
  1. Does the Explorer (and with it the server) answer?
  2. Has a new block come within the last hour?
  3. Did every deposit for a wrap get its wFIER?
  4. Was the FIRC for every unwrap sent?
  (and, with the same numbers: is there a FIRC for every wFIER?)

When something is wrong it opens one GitHub issue, assigned to the owner, so GitHub sends them an
email. It writes again only when something new goes wrong, and closes the issue when all is well.
Without --report it only prints what it finds. Python's own library only, no keys or passwords.
"""
import argparse
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
LABEL = "fiercoin-alert"
TITLE = "FierCoin needs you"
SATS = 100_000_000
FEE_ALLOWANCE = 1_000_000   # a payout may be this much (0.01 FIRC) short: the network fee comes off it
CLOCK_MARGIN = 7_200        # the two chains' clocks may differ by this many seconds
LISTED = 100                # the Explorer lists an address's newest 100 payments

# the first 4 bytes of keccak256 of each function's name and types, on the wFIER contract
TOTAL_SUPPLY = "0x18160ddd"      # totalSupply()
CUSTODY_ADDRESS = "0x875601eb"   # custodyAddress()
REDEMPTION_COUNT = "0x26ea3799"  # redemptionCount()
REDEMPTION = "0x4a1dc092"        # redemption(uint256)
DEPOSIT_ID = "0xda1289f3"        # depositIdFor(bytes32,uint32)
DEPOSIT_USED = "0x1ffc0261"      # depositUsed(bytes32)


class Unreachable(Exception):
    """A server didn't give a usable answer."""


def ask(url, body=None, headers=None, tries=3, wait=15, method=None):
    """The JSON a server answers with. Tries again before it gives up, so one hiccup is not an alarm."""
    data = None if body is None else json.dumps(body).encode()
    head = {"User-Agent": "fiercoin-watch", "Content-Type": "application/json", **(headers or {})}
    for n in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, data, head, method=method), timeout=20) as r:
                return json.loads(r.read() or b"null")
        except (OSError, ValueError) as e:   # URLError, timeouts and broken JSON are all one of these
            error = e
            if n + 1 < tries:
                time.sleep(wait)
    raise Unreachable(str(error)[:150])


def firc(sats):
    return f"{sats // SATS:,}.{sats % SATS:08d}".rstrip("0").rstrip(".")


def span(seconds):
    minutes = int(seconds // 60)
    if minutes < 120:
        return f"{minutes} minutes"
    return f"{minutes // 60} hours" if minutes < 2880 else f"{minutes // 1440} days"


# ── reading Base ─────────────────────────────────────────────────────────────
def word(data, n):
    return int(data[2 + 64 * n:2 + 64 * (n + 1)], 16)


def text_at(data, byte):
    raw = bytes.fromhex(data[2:])
    size = int.from_bytes(raw[byte:byte + 32], "big")
    return raw[byte + 32:byte + 32 + size].decode("ascii", "replace")


def base_reader(settings, ask=ask):
    """A function that calls the contract, on the first of the Base services that answers."""
    def call(data):
        error = "no Base service is set"
        for url in settings["base_rpcs"]:
            try:
                d = ask(url, {"jsonrpc": "2.0", "id": 1, "method": "eth_call",
                              "params": [{"to": settings["wfier_contract"], "data": data}, "latest"]}, tries=2, wait=5)
                if isinstance(d, dict) and re.fullmatch(r"0x([0-9a-f]{64})+", str(d.get("result"))):
                    return d["result"]
                error = f"{url} gave no number"
            except Unreachable as e:
                error = str(e)
        raise Unreachable(error)
    return call


def read_unwrap(call, n):
    d = call(REDEMPTION + f"{n:064x}")
    start = word(d, 0) // 32
    return {"n": n, "amount": word(d, start + 1), "to": text_at(d, 32 * (start + word(d, start + 2) // 32)),
            "time": word(d, start + 3), "settled": bool(word(d, start + 4))}


# ── the checks: each gives {key: what to tell the owner} ─────────────────────
def check_blocks(get, settings, now):
    """Whether the Explorer answers and the newest block is young enough."""
    try:
        newest = get("/api/blocks")[0]
        height, age = int(newest["height"]), now - int(newest["time"])
    except (Unreachable, LookupError, TypeError, ValueError):
        return {"explorer": "**The Explorer doesn't answer.** Your server may be off or stuck, and then wraps, the web "
                            "wallet and the backup miner stop too. Look in DigitalOcean if the server is running."}
    if age <= settings["max_minutes_without_block"] * 60:
        return {}
    return {"blocks": f"**No new block for {span(age)}** (the newest is {height:,}). Payments and wraps wait until one "
                      "comes. Nothing is lost. Switch a mining computer on, and ask your server chat why the server's "
                      "backup miner found none."}


def check_bridge(get, call, settings, now):
    """Deposits without wFIER, unwraps without FIRC, and whether every wFIER is covered."""
    found = {}
    supply = word(call(TOTAL_SUPPLY), 0)   # read first: a wrap or a payout in between then can't look like a shortfall
    custody_data = call(CUSTODY_ADDRESS)
    custody = text_at(custody_data, word(custody_data, 0))
    unwraps = [read_unwrap(call, n) for n in range(word(call(REDEMPTION_COUNT), 0))]
    account = get("/api/address/" + custody)
    try:
        balance = round(account["balance"] * SATS)
        txs = [(t["txid"], int(t["delta"]), int(t["time"])) for t in account["txs"]]
    except (LookupError, TypeError, ValueError):
        raise Unreachable("the Explorer's answer about the deposit address is incomplete")

    if balance + FEE_ALLOWANCE < supply:
        found["short"] = (f"**There is less FIRC than wFIER.** {firc(supply)} wFIER exist, but only {firc(balance)} FIRC "
                          "sit at the deposit address. Don't pay anything out. Ask your bridge chat first.")

    for txid, delta, when in txs:
        if delta <= 0 or now - when < settings["max_hours_deposit_waits"] * 3600 or txid in settings["ignore_deposits"]:
            continue
        deposit = call(DEPOSIT_ID + txid + "0" * 64)[2:]
        if not word(call(DEPOSIT_USED + deposit), 0):
            found["deposit:" + txid] = (f"**A deposit still has no wFIER.** {firc(delta)} FIRC arrived {span(now - when)} "
                                        f"ago (transaction `{txid}`). Ask your bridge chat to look at the bridge's log.")

    # Payments out of the deposit address. Each pays for one unwrap only. Unwraps from before the oldest
    # payment the Explorer lists can't be checked any more, so they are left out.
    out = {t[0] for t in txs if t[1] < 0}
    oldest = min((t[2] for t in txs), default=0) if len(txs) >= LISTED else 0
    used, received = set(), {}
    for u in unwraps:
        if u["settled"] or u["n"] in settings["ignore_unwraps"] or u["time"] < oldest:
            continue
        if u["to"] not in received:
            received[u["to"]] = payments_to(get, u["to"])
        theirs = received[u["to"]]
        paid = next((t for t, delta, when in theirs if t in out and t not in used
                     and u["amount"] - FEE_ALLOWANCE <= delta <= u["amount"] and when >= u["time"] - CLOCK_MARGIN), None)
        if not paid and len(theirs) >= LISTED and theirs[0][2] > u["time"]:
            # a busy address: the payment may have dropped off its list, so go by what left the deposit address
            paid = next((t for t, delta, when in sorted(txs, key=lambda t: t[2]) if t not in used
                         and abs(-delta - u["amount"]) <= FEE_ALLOWANCE and when >= u["time"] - CLOCK_MARGIN), None)
        if paid:
            used.add(paid)
        elif now - u["time"] >= settings["max_minutes_unwrap_waits"] * 60:
            found[f"unwrap:{u['n']}"] = (
                f"**An unwrap waits to be paid.** {firc(u['amount'])} wFIER were burned {span(now - u['time'])} ago "
                f"(unwrap number {u['n']}), and the FIRC hasn't left the deposit address. On your server, pay it with the "
                "`payout` tool, or ask your bridge chat to help. Pay only what the bridge itself calls due.")
    return found


def payments_to(get, address):
    """What an address received, oldest first. An address FierCoin doesn't know has received nothing."""
    if not re.fullmatch(r"[A-Za-z0-9]{20,90}", address):
        return []
    answer = get("/api/address/" + address, missing={"txs": []})
    try:
        return sorted(((t["txid"], int(t["delta"]), int(t["time"])) for t in answer["txs"]), key=lambda t: t[2])
    except (LookupError, TypeError, ValueError):
        raise Unreachable("the Explorer's answer about an address is incomplete")


def explorer_reader(settings, ask=ask):
    def get(path, missing=None):
        try:
            return ask(settings["explorer"] + path)
        except Unreachable as e:
            if missing is not None and re.search(r"HTTP Error 40[04]", str(e)):
                return missing
            raise
    return get


def look(settings, now, ask=ask, sleep=time.sleep):
    """(what is wrong, which kinds of problem could not be checked this time)"""
    get = explorer_reader(settings, ask)
    found = check_blocks(get, settings, now)
    if "explorer" in found:
        return found, ("blocks", "short", "deposit", "unwrap")
    for n in range(3):   # the public Base services have hiccups, so look again before worrying the owner
        if n:
            sleep(90)
        try:
            found.update(check_bridge(get, base_reader(settings, ask), settings, now))
            return found, ()
        except Unreachable as e:
            print("The bridge could not be checked:", e)
    found["unseen"] = ("**The bridge couldn't be checked.** The public Base services or the Explorer didn't answer three "
                       "times in a row. Nothing is known to be wrong. If this stays for a day, ask your chat to look at it.")
    return found, ("short", "deposit", "unwrap")


# ── telling the owner ────────────────────────────────────────────────────────
def issue_body(found, when):
    lines = [f"- {text}" for _, text in sorted(found.items())]
    return ("\n".join(lines) + f"\n\nLast looked: {when} UTC. This check looks every hour and closes this issue by itself "
            "when all is well.\n\n*Nobody needs your secret words, keys or passwords to fix this. Never write them here: "
            "everyone can read this page.*\n\n<!-- watch:" + json.dumps(found, sort_keys=True).replace("-->", "") + " -->")


def remembered(body):
    m = re.search(r"<!-- watch:(\{.*\}) -->", body or "", re.S)
    try:
        return json.loads(m.group(1)) if m else {}
    except ValueError:
        return {}


def report(found, unchecked, github, owner, when):
    """Opens, updates or closes the one issue. `github(method, path, body)` talks to this repository."""
    issues = [i for i in github("GET", f"/issues?state=open&labels={LABEL}&per_page=100", None)
              if "pull_request" not in i and i["user"]["login"] == "github-actions[bot]"]
    issue = issues[0] if issues else None
    before = remembered(issue["body"]) if issue else {}
    # what could not be checked now is still as it was
    found = {**{k: t for k, t in before.items() if k.split(":")[0] in unchecked}, **found}
    if not issue:
        if not found:
            return "all is well"
        github("POST", "/issues", {"title": TITLE, "body": issue_body(found, when), "labels": [LABEL], "assignees": [owner]})
        return "opened an issue"
    path = f"/issues/{issue['number']}"
    if not found:
        github("POST", path + "/comments", {"body": "All is well again."})
        github("PATCH", path, {"state": "closed", "state_reason": "completed"})
        return "closed the issue"
    github("PATCH", path, {"body": issue_body(found, when)})
    new = [t for k, t in sorted(found.items()) if k not in before]
    if new:
        github("POST", path + "/comments", {"body": "New:\n\n" + "\n".join(f"- {t}" for t in new)})
        return "updated the issue and wrote what is new"
    return "updated the issue"


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--report", action="store_true", help="tell the owner through a GitHub issue")
    ap.add_argument("--try-alert", action="store_true", help="add a practice alert, to see if the email arrives")
    args = ap.parse_args()
    with open(os.path.join(HERE, "settings.json")) as f:
        settings = json.load(f)
    found, unchecked = look(settings, time.time())
    if args.try_alert:
        found["practice"] = "**This is only a practice alert.** If you got an email about it, the check can reach you."
    for text in found.values():
        print("-", text)
    print(f"{len(found)} thing(s) to tell." + (f" Not checked: {', '.join(unchecked)}." if unchecked else ""))
    if args.report:
        repo, token = os.environ["GITHUB_REPOSITORY"], os.environ["GITHUB_TOKEN"]
        api = os.environ.get("GITHUB_API_URL", "https://api.github.com") + "/repos/" + repo

        def github(method, path, body):
            # only reading is tried again: a second POST could write the same thing twice
            return ask(api + path, body, {"Authorization": "Bearer " + token, "Accept": "application/vnd.github+json"},
                       tries=3 if method == "GET" else 1, method=method)
        print(report(found, unchecked, github, repo.split("/")[0], time.strftime("%-d %B %Y, %H:%M", time.gmtime())))


if __name__ == "__main__":
    sys.exit(main())
