"""Tests for bridge.py that need no BSC/Base server and no fiercoind: a fake chain stands in for both.

Run from this folder (with the bridge's requirements installed, plus pytest):

    python3 -m pytest -q test_bridge.py
"""

import json
import logging
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bridge  # noqa: E402

CONTRACT = "0x" + "11" * 20

# The numbers seen on the server on 2026-12-22 (Base mainnet, base-rpc.publicnode.com)
SCAN_AT = 73_573_672
FRESH_FINAL = 73_575_000      # what an up-to-date copy names as final
LAGGING_FINAL = 73_335_384    # what a lagging copy names (about 262,000 blocks, days, behind)


class FakeEth:
    """Answers like a load-balanced public server: each "finalized" answer comes from the next copy in `finals`.
    eth_getLogs answers [] for blocks up to `have` and refuses later ones the way op-geth does."""

    chain_id = 8453

    def __init__(self, finals, have=None, logs_error=None):
        self.finals = list(finals)
        self.answers = 0
        self.have = have
        self.logs_error = logs_error
        self.log_reads = []

    def get_block(self, ident):
        assert ident == "finalized"
        number = self.finals[self.answers % len(self.finals)]
        self.answers += 1
        return {"number": number}

    @property
    def block_number(self):
        return max(self.finals) + 5_000

    def get_logs(self, flt):
        self.log_reads.append((flt["fromBlock"], flt["toBlock"]))
        if self.logs_error is not None:
            raise self.logs_error
        if self.have is not None and flt["toBlock"] > self.have:
            raise ValueError({"code": -32602, "message": f"block range extends beyond current head block: requested "
                                                         f"{flt['toBlock']}, head {self.have}"})
        return []


class FakeW3:
    def __init__(self, eth):
        self.eth = eth


class FakeContract:
    address = CONTRACT


def make_bridge(tmp_path, eth, start=SCAN_AT, highest_final=0, max_log_range=100_000):
    state = bridge.new_state()
    state.update(last_unwrap_block=start, mint_watch_from=start, token_contract=CONTRACT, highest_final=highest_final)
    cfg = {"custodian": "Fcustodian", "confirm_min": 6, "state_file": str(tmp_path / "state.json"),
           "pending_file": str(tmp_path / "pending.json"), "max_log_range": max_log_range, "unwrap_confs": 15,
           "min_unwrap": 10_000_000}
    return bridge.Bridge(FakeW3(eth), FakeContract(), None, None, cfg, state=state)


class Clock:
    """Stands in for time.time(): each poll is 30 seconds after the one before, as with POLL_INTERVAL=30."""

    def __init__(self):
        self.now = 1_800_000_000.0

    def __call__(self):
        return self.now


@pytest.fixture
def clock(monkeypatch):
    c = Clock()
    monkeypatch.setattr(bridge.time, "time", c)
    return c


def poll(b, clock, times):
    results = []
    for _ in range(times):
        results.append(b.process_unwraps())
        clock.now += 30
    return results


def move_scan_advice(caplog):
    return [r for r in caplog.records if "--move-burn-scan" in r.getMessage()]


def errors(caplog):
    return [r for r in caplog.records if r.levelno >= logging.ERROR]


# ── A server whose copies disagree on the final block ─────────────────────────

def test_alternating_final_block_gives_no_move_advice_and_scan_resumes(tmp_path, clock, caplog):
    """The server's answers alternate between an up-to-date copy and one days behind, as PublicNode did."""
    caplog.set_level(logging.DEBUG, logger="bridge")
    eth = FakeEth([FRESH_FINAL, LAGGING_FINAL])
    b = make_bridge(tmp_path, eth)

    results = poll(b, clock, 10)

    assert move_scan_advice(caplog) == []
    assert errors(caplog) == []
    assert results == [True, False] * 5           # fresh answers scan, lagging ones skip the poll
    assert b.state["last_unwrap_block"] == FRESH_FINAL + 1
    assert b.state["highest_final"] == FRESH_FINAL
    # the lagging answer is never used to read logs, and nothing is read twice
    assert eth.log_reads == [(SCAN_AT, FRESH_FINAL)]
    lag = [r for r in caplog.records if "copy that is behind" in r.getMessage()]
    assert len(lag) == 1 and lag[0].levelno == logging.WARNING  # at most once an hour, not every poll


def test_lag_warning_repeats_at_most_once_an_hour(tmp_path, clock, caplog):
    caplog.set_level(logging.INFO, logger="bridge")
    b = make_bridge(tmp_path, FakeEth([FRESH_FINAL, LAGGING_FINAL]))
    poll(b, clock, 2 * 3_600 // 30)  # two hours of polls

    lag = [r for r in caplog.records if "copy that is behind" in r.getMessage()]
    assert len(lag) == 2
    assert move_scan_advice(caplog) == [] and errors(caplog) == []


def test_final_advancing_on_fresh_copies_keeps_scanning(tmp_path, clock, caplog):
    """Fresh copies move forward between lagging answers; every fresh answer is scanned up to, with no gaps."""
    caplog.set_level(logging.INFO, logger="bridge")
    finals = []
    for i in range(6):
        finals += [FRESH_FINAL + 200 * i, FRESH_FINAL - 2_000, LAGGING_FINAL]
    eth = FakeEth(finals)
    b = make_bridge(tmp_path, eth)

    poll(b, clock, len(finals))

    assert move_scan_advice(caplog) == [] and errors(caplog) == []
    assert b.state["last_unwrap_block"] == FRESH_FINAL + 1_000 + 1
    covered = SCAN_AT
    for frm, to in eth.log_reads:
        assert frm == covered  # each read starts right after the one before
        covered = to + 1
    assert covered == FRESH_FINAL + 1_000 + 1


def test_small_lag_skips_quietly(tmp_path, clock, caplog):
    """A copy only a little behind (normal between servers) skips the poll without a warning."""
    caplog.set_level(logging.INFO, logger="bridge")
    b = make_bridge(tmp_path, FakeEth([FRESH_FINAL, FRESH_FINAL - 190]))
    assert poll(b, clock, 4) == [True, False, True, False]
    assert [r for r in caplog.records if r.levelno >= logging.WARNING] == []


def test_lagging_answers_first_after_a_restart(tmp_path, clock, caplog):
    """Started (or upgraded: no final block remembered yet) while the lagging copy answers: no ERROR, and the scan
    goes on as soon as an up-to-date copy answers."""
    caplog.set_level(logging.INFO, logger="bridge")
    eth = FakeEth([LAGGING_FINAL, LAGGING_FINAL, LAGGING_FINAL, FRESH_FINAL])
    b = make_bridge(tmp_path, eth, highest_final=0)

    assert poll(b, clock, 4) == [False, False, False, True]
    assert move_scan_advice(caplog) == [] and errors(caplog) == []
    assert b.state["last_unwrap_block"] == FRESH_FINAL + 1
    waits = [r for r in caplog.records if "asks again each poll" in r.getMessage()]
    assert len(waits) == 1 and waits[0].levelno == logging.WARNING


def test_newest_final_block_is_kept_in_the_state_file(tmp_path, clock):
    b = make_bridge(tmp_path, FakeEth([FRESH_FINAL]))
    poll(b, clock, 1)
    with open(tmp_path / "state.json") as f:
        assert json.load(f)["highest_final"] == FRESH_FINAL


# ── The real mistake still gets the ERROR ─────────────────────────────────────

def test_mistyped_scan_position_still_gets_the_error(tmp_path, clock, caplog):
    caplog.set_level(logging.INFO, logger="bridge")
    typo = FRESH_FINAL * 10  # e.g. --unwrap-start-block with an extra digit
    b = make_bridge(tmp_path, FakeEth([FRESH_FINAL, LAGGING_FINAL]), start=typo, highest_final=FRESH_FINAL)

    poll(b, clock, bridge.AHEAD_GRACE // 30 - 1)
    assert errors(caplog) == []  # not yet: a fresh copy might still answer

    assert poll(b, clock, 2) == [False, False]
    advice = move_scan_advice(caplog)
    assert len(advice) == 1 and advice[0].levelno == logging.ERROR
    assert str(FRESH_FINAL) in advice[0].getMessage()  # names the newest final block ever seen, not a lagging one
    assert b.state["last_unwrap_block"] == typo


def test_scan_a_little_ahead_is_not_a_mistake(tmp_path, clock, caplog):
    """Within AHEAD_MARGIN of the final block (e.g. started at a block just after it) waits without any warning."""
    caplog.set_level(logging.INFO, logger="bridge")
    b = make_bridge(tmp_path, FakeEth([FRESH_FINAL]), start=FRESH_FINAL + 500)
    assert poll(b, clock, 3) == [True, True, True]
    assert [r for r in caplog.records if r.levelno >= logging.WARNING] == []


# ── eth_getLogs from a copy that does not have the blocks ─────────────────────

@pytest.mark.parametrize("message", [
    "block range extends beyond current head block: requested 73575000, head 73400000",  # geth, op-geth, reth
    "One of the blocks specified in filter (fromBlock, toBlock or blockHash) cannot be found.",  # Nethermind, Alchemy
    "header not found",
    "unknown block",
    "block not found",
])
def test_logs_from_a_copy_without_the_blocks_are_not_no_events(tmp_path, clock, caplog, message):
    eth = FakeEth([FRESH_FINAL], logs_error=ValueError({"code": -32602, "message": message}))
    b = make_bridge(tmp_path, eth)
    with pytest.raises(bridge.Transient):
        b.process_unwraps()
    assert b.state["last_unwrap_block"] == SCAN_AT  # nothing counted as read
    assert len(eth.log_reads) == 1                  # and not split into smaller reads


def test_copy_behind_on_logs_then_fresh(tmp_path, clock):
    """The final block comes from a fresh copy but the log read lands on one behind it: tried again next poll."""
    eth = FakeEth([FRESH_FINAL], have=FRESH_FINAL - 10)
    b = make_bridge(tmp_path, eth)
    with pytest.raises(bridge.Transient):
        b.process_unwraps()
    assert b.state["last_unwrap_block"] == SCAN_AT
    eth.have = None
    assert b.process_unwraps() is True
    assert b.state["last_unwrap_block"] == FRESH_FINAL + 1


@pytest.mark.parametrize("message", ["request limit reached", "Too Many Requests", "rate limit exceeded"])
def test_rate_limit_is_a_passing_problem(message):
    eth = FakeEth([FRESH_FINAL], logs_error=ValueError({"code": -32011, "message": message}))
    with pytest.raises(bridge.Transient):
        bridge.get_logs_split(FakeW3(eth), {}, 1, 100)
    assert len(eth.log_reads) == 1


def test_too_big_range_is_still_split():
    class Eth(FakeEth):
        def get_logs(self, flt):
            self.log_reads.append((flt["fromBlock"], flt["toBlock"]))
            if flt["toBlock"] - flt["fromBlock"] >= 100:
                raise ValueError("413 Client Error: Payload Too Large")
            return []

    eth = Eth([FRESH_FINAL])
    assert bridge.get_logs_split(FakeW3(eth), {}, 1, 200) == []
    assert (1, 200) in eth.log_reads and len(eth.log_reads) > 1


# ── State files ───────────────────────────────────────────────────────────────

def test_state_file_from_before_this_version_loads(tmp_path):
    state = bridge.new_state()
    del state["highest_final"]
    path = tmp_path / "old.json"
    path.write_text(json.dumps(state))
    assert bridge.load_state(str(path))["highest_final"] == 0


def test_damaged_highest_final_is_refused(tmp_path):
    state = bridge.new_state()
    state["highest_final"] = "soon"
    path = tmp_path / "bad.json"
    path.write_text(json.dumps(state))
    with pytest.raises(bridge.StateFileError):
        bridge.load_state(str(path))
