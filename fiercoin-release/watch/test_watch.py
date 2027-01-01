"""Tests the hourly check with made-up servers: nothing goes out to the internet.
Run: python3 -m unittest discover -v -s fiercoin-release/watch"""
import contextlib
import io
import json
import os
import unittest

import watch

with open(os.path.join(watch.HERE, "settings.json")) as f:
    SETTINGS = json.load(f)
NOW = 1_800_000_000
HOUR = 3600
CUSTODY = "firc1qr59zyxgxd3kujd3k4qcrxyfayvwjc99k46f8u5"
PERSON = "firc1qg065usdtngslj4lsyyvv0d4r3xe45yyvfa5397"
A, B, C = "aa" * 32, "bb" * 32, "cc" * 32
S = watch.SATS


def w(n):
    return f"{n:064x}"


def string(text):
    raw = text.encode()
    return w(len(raw)) + raw.hex().ljust(-(-len(raw) // 32) * 64, "0")


class World:
    """The Explorer and Base, as the check sees them: healthy unless a test changes something."""
    def __init__(self):
        self.block_age = 300
        self.supply = 100 * S
        self.balance = 100
        self.custody_txs = [{"txid": A, "delta": 100 * S, "time": NOW - 50 * HOUR}]
        self.minted = {A}
        self.unwraps = []   # (amount, address, time, settled)
        self.person = []
        self.down = set()
        self.waits = []

    def ask(self, url, body=None, headers=None, tries=3, wait=0, method=None):
        where = "base" if body else "explorer"
        if where in self.down or url in self.down:
            raise watch.Unreachable("timed out")
        if body:
            return {"result": "0x" + self.contract(body["params"][0]["data"])}
        path = url[len(SETTINGS["explorer"]):]
        if path == "/api/blocks":
            return [{"height": 11480, "time": NOW - self.block_age}]
        if path == "/api/address/" + CUSTODY:
            return {"balance": self.balance, "txs": self.custody_txs}
        if path == "/api/address/" + PERSON:
            return {"txs": self.person}
        raise watch.Unreachable("HTTP Error 404: Not Found")

    def contract(self, data):
        code, rest = data[:10], data[10:]
        if code == watch.TOTAL_SUPPLY:
            return w(self.supply)
        if code == watch.CUSTODY_ADDRESS:
            return w(32) + string(CUSTODY)
        if code == watch.REDEMPTION_COUNT:
            return w(len(self.unwraps))
        if code == watch.REDEMPTION:
            amount, to, when, settled = self.unwraps[int(rest, 16)]
            return w(32) + w(1) + w(amount) + w(192) + w(when) + w(settled) + w(0) + string(to)
        if code == watch.DEPOSIT_ID:
            return rest[:64]
        if code == watch.DEPOSIT_USED:
            return w(rest in self.minted)
        raise AssertionError(data)

    def burn(self, age=5 * HOUR, amount=10 * S, settled=0, to=PERSON):
        self.unwraps.append((amount, to, NOW - age, settled))
        self.supply -= amount

    def pay(self, txid, age=1 * HOUR, amount=10 * S, fee=1100, from_custody=True):
        self.person.insert(0, {"txid": txid, "delta": amount - fee, "time": NOW - age})
        if from_custody:
            self.custody_txs.insert(0, {"txid": txid, "delta": -amount, "time": NOW - age})
            self.balance -= amount / S

    def look(self, **changes):
        with contextlib.redirect_stdout(io.StringIO()):
            return watch.look({**SETTINGS, **changes}, NOW, self.ask, self.waits.append)

    def keys(self, **changes):
        return sorted(self.look(**changes)[0])


class Checks(unittest.TestCase):
    def setUp(self):
        self.world = World()

    def test_healthy(self):
        self.assertEqual(self.world.look(), ({}, ()))

    def test_block_limit(self):
        self.world.block_age = 60 * 60
        self.assertEqual(self.world.keys(), [])
        self.world.block_age += 1
        self.assertEqual(self.world.keys(), ["blocks"])

    def test_explorer_down_is_told_and_the_rest_is_unchecked(self):
        self.world.down = {"explorer"}
        found, unchecked = self.world.look()
        self.assertEqual(sorted(found), ["explorer"])
        self.assertIn("unwrap", unchecked)

    def test_base_down_is_tried_again_and_then_told(self):
        self.world.down = {"base"}
        found, unchecked = self.world.look()
        self.assertEqual((sorted(found), unchecked), (["unseen"], ("short", "deposit", "unwrap")))
        self.assertEqual(len(self.world.waits), 2)

    def test_a_hiccup_is_no_alarm(self):
        self.world.down = {"base"}
        self.world.waits = type("Waits", (list,), {"append": lambda _, s: self.world.down.clear()})()
        self.assertEqual(self.world.look(), ({}, ()))

    def test_second_base_service_is_used(self):
        self.world.down = {SETTINGS["base_rpcs"][0]}
        self.assertEqual(self.world.look(), ({}, ()))

    def test_deposit_waits(self):
        self.world.custody_txs.insert(0, {"txid": B, "delta": 5 * S, "time": NOW - 5 * HOUR})
        self.world.balance = 105
        self.assertEqual(self.world.keys(), [])
        self.world.custody_txs[0]["time"] = NOW - 7 * HOUR
        self.assertEqual(self.world.keys(), ["deposit:" + B])
        self.assertIn("5 FIRC arrived 7 hours ago", self.world.look()[0]["deposit:" + B])
        self.assertEqual(self.world.keys(ignore_deposits=[B]), [])
        self.world.minted.add(B)
        self.assertEqual(self.world.keys(), [])

    def test_unwrap_waits_then_is_paid(self):
        self.world.burn(age=20 * 60)
        self.assertEqual(self.world.keys(), [])   # not final on Base yet
        self.world.unwraps.clear()
        self.world.burn()
        self.assertEqual(self.world.keys(), ["unwrap:0"])
        self.assertEqual(self.world.keys(ignore_unwraps=[0]), [])
        self.world.pay(B)
        self.assertEqual(self.world.keys(), [])

    def test_payment_from_another_wallet_does_not_count(self):
        self.world.burn()
        self.world.pay(B, from_custody=False)
        self.assertEqual(self.world.keys(), ["unwrap:0"])

    def test_wrong_amount_or_earlier_payment_does_not_count(self):
        self.world.burn()
        self.world.pay(B, fee=watch.FEE_ALLOWANCE + 1)
        self.world.pay(C, age=9 * HOUR)
        self.assertIn("unwrap:0", self.world.keys())

    def test_one_payment_pays_one_unwrap(self):
        self.world.burn()
        self.world.burn(age=4 * HOUR)
        self.world.pay(B)
        self.assertEqual(self.world.keys(), ["unwrap:1"])
        self.world.pay(C)
        self.assertEqual(self.world.keys(), [])

    def test_payment_to_a_busy_address_dropped_off_its_list(self):
        self.world.burn()
        busy = [{"txid": f"{n:064x}", "delta": 50 * S, "time": NOW - n} for n in range(watch.LISTED)]
        self.world.person = busy
        self.assertEqual(self.world.keys(), ["unwrap:0"])
        self.world.pay(B)
        self.world.person = busy
        self.assertEqual(self.world.keys(), [])

    def test_settled_on_the_contract_counts_as_paid(self):
        self.world.burn(settled=1)
        self.assertEqual(self.world.keys(), [])

    def test_unwrap_to_an_address_that_does_not_exist(self):
        for to in ("firc1qnosuchaddressatall000", "../../x y"):
            self.world.unwraps.clear()
            self.world.burn(to=to)
            self.assertEqual(self.world.keys(), ["unwrap:0"])

    def test_unwraps_older_than_the_explorers_list_are_left_out(self):
        self.world.burn(age=40 * HOUR)
        self.world.custody_txs = [{"txid": A, "delta": 1, "time": NOW - 30 * HOUR}] * watch.LISTED
        self.assertEqual(self.world.keys(), [])

    def test_less_firc_than_wfier(self):
        self.world.balance = 99
        self.assertEqual(self.world.keys(), ["short"])


class GitHub:
    """A repository that keeps its issue and what was written."""
    def __init__(self):
        self.issue, self.calls = None, []

    def __call__(self, method, path, body):
        self.calls.append((method, path.split("?")[0]))
        if method == "GET":
            return [self.issue] if self.issue and self.issue["state"] == "open" else []
        if path == "/issues":
            self.issue = {"number": 7, "state": "open", "user": {"login": "github-actions[bot]"}, **body}
        elif method == "PATCH":
            self.issue.update(body)

    def run(self, found, unchecked=()):
        self.calls = []
        watch.report(found, unchecked, self, "owner", "1 January 2027, 06:00")
        return [c for c in self.calls if c[0] != "GET"]


class Telling(unittest.TestCase):
    def setUp(self):
        self.hub = GitHub()

    def test_nothing_to_tell(self):
        self.assertEqual(self.hub.run({}), [])

    def test_from_first_alarm_to_all_well(self):
        self.assertEqual(self.hub.run({"blocks": "No block."}), [("POST", "/issues")])
        self.assertEqual(self.hub.issue["assignees"], ["owner"])
        # the same problem again: no new email
        self.assertEqual(self.hub.run({"blocks": "No block for longer."}), [("PATCH", "/issues/7")])
        self.assertIn("for longer", self.hub.issue["body"])
        # one more problem: written as a comment, which sends an email
        self.assertEqual(self.hub.run({"blocks": "x", "unwrap:0": "y"}), [("PATCH", "/issues/7"), ("POST", "/issues/7/comments")])
        self.assertEqual(self.hub.run({}), [("POST", "/issues/7/comments"), ("PATCH", "/issues/7")])
        self.assertEqual(self.hub.issue["state"], "closed")
        self.assertEqual(self.hub.run({}), [])

    def test_what_could_not_be_checked_stays(self):
        self.hub.run({"unwrap:0": "An unwrap waits."})
        self.assertEqual(self.hub.run({}, ("short", "deposit", "unwrap")), [("PATCH", "/issues/7")])
        self.assertIn("An unwrap waits.", self.hub.issue["body"])
        self.assertEqual(self.hub.issue["state"], "open")

    def test_someone_elses_issue_is_left_alone(self):
        self.hub.issue = {"number": 3, "state": "open", "user": {"login": "stranger"}, "body": "<!-- watch:{} -->"}
        self.assertEqual(self.hub.run({}), [])


if __name__ == "__main__":
    unittest.main()
