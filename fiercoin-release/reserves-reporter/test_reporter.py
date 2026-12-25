"""Rules tests: the part that decides what may be reported. No network, no keys."""
import json, os, stat
import pytest
import reporter as r

F = r.SATS
CFG = r.Rules(min_rise=1 * F, max_rise_per_day=25_000 * F, min_gap=600, refresh=86_400)
NOW = 1_800_000_000


def decide(mature, reported, change=0, second=True, rises=(), reported_age=3600, seen_low=None, cfg=CFG):
    return r.decide(mature=mature * F, change=change * F, reported=reported * F, reported_at=NOW - reported_age,
                    now=NOW, rises=[[NOW - age, amt * F] for age, amt in rises],
                    seen_low=None if seen_low is None else seen_low * F, second_book=lambda: (second, "why"), rules=cfg)


def test_new_confirmed_deposit_is_reported_exactly():
    d = decide(mature=16_001, reported=11_001)
    assert (d.action, d.amount) == ("rise", 16_001 * F)


def test_nothing_changes_nothing_sent():
    assert decide(mature=11_001, reported=11_001).action == "none"


def test_young_coins_never_raise_the_report():
    d = decide(mature=11_001, change=5_000, reported=11_001)
    assert d.action == "none"


def test_rise_needs_the_second_book():
    assert decide(mature=16_001, reported=11_001, second=False).action == "hold"


def test_rise_over_the_daily_limit_waits_for_a_person():
    d = decide(mature=40_000, reported=11_001)
    assert d.action == "hold" and "by hand" in d.why


def test_earlier_rises_today_count_towards_the_limit():
    assert decide(mature=16_001, reported=11_001, rises=[(3600, 21_000)]).action == "hold"
    assert decide(mature=16_001, reported=11_001, rises=[(90_000, 21_000)]).action == "rise"


def test_tiny_payments_do_not_burn_fees():
    assert decide(mature=11_001.5, reported=11_001).action == "none"


def test_rises_keep_a_gap_between_them():
    d = decide(mature=16_001, reported=11_001, reported_age=60)
    assert d.action == "wait"


def test_a_drop_is_reported_after_two_equal_looks_even_without_the_second_book():
    assert decide(mature=9_000, reported=11_001, second=False).action == "wait"
    d = decide(mature=9_000, reported=11_001, second=False, seen_low=9_000, reported_age=1)
    assert (d.action, d.amount) == ("drop", 9_000 * F)


def test_a_drop_that_moves_between_looks_is_looked_at_again():
    assert decide(mature=9_000, reported=11_001, seen_low=8_000).action == "wait"


def test_change_from_your_own_payout_is_not_a_shortfall():
    # one 10,000 coin pays out 100: 9,900 comes back as young change
    d = decide(mature=1_001, change=9_900, reported=11_001, seen_low=10_901)
    assert (d.action, d.amount) == ("drop", 10_901 * F)


def test_daily_refresh_repeats_the_same_number():
    d = decide(mature=11_001, reported=11_001, reported_age=86_401)
    assert (d.action, d.amount) == ("refresh", 11_001 * F)


def test_refresh_picks_up_small_payments_but_only_if_both_books_agree():
    d = decide(mature=11_001.5, reported=11_001, reported_age=86_401)
    assert (d.action, d.amount) == ("rise", int(11_001.5 * F))
    d = decide(mature=11_001.5, reported=11_001, reported_age=86_401, second=False)
    assert (d.action, d.amount) == ("refresh", 11_001 * F)


def test_never_more_than_held_whatever_the_inputs():
    import random
    rnd = random.Random(7)
    for _ in range(20_000):
        m, c, rep = rnd.randrange(50_000), rnd.randrange(50_000), rnd.randrange(50_000)
        d = decide(m, rep, change=c, second=rnd.random() < .5, reported_age=rnd.randrange(200_000),
                   seen_low=rnd.choice([None, m + c]), rises=[(rnd.randrange(100_000), rnd.randrange(30_000))])
        if d.amount is not None:
            assert d.amount <= (m + c) * F
            if d.amount > rep * F:
                assert d.amount == m * F  # a higher number only ever comes from fully confirmed coins


def test_sats_are_exact():
    from decimal import Decimal
    assert r.to_sats(Decimal("11001.01514833")) == 1100101514833
    with pytest.raises(ValueError):
        r.to_sats(Decimal("0.123456789"))


def test_hash160_known_answer():
    # BIP-173's example key and program
    pub = bytes.fromhex("0279BE667EF9DCBBAC55A06295CE870B07029BFCDB2DCE28D959F2815B16F81798")
    assert r.hash160(pub).hex() == "751e76e8199196d454941c45d1b3a323f1433bd6"


def test_state_is_saved_whole_and_private(tmp_path):
    p = tmp_path / "state.json"
    s = r.load_state(p)
    s["rises"].append([1, 2, 3])
    r.save_state(p, s)
    assert r.load_state(p)["rises"] == [[1, 2, 3]]
    assert stat.S_IMODE(os.stat(p).st_mode) == 0o600


def test_damaged_state_stops_instead_of_forgetting_the_daily_limit(tmp_path):
    p = tmp_path / "state.json"
    p.write_text("{oops")
    with pytest.raises(r.Stop):
        r.load_state(p)


def test_key_file_must_be_private(tmp_path):
    p = tmp_path / "key"
    addr = r.new_key(p)
    assert r.load_key(p).address == addr
    with pytest.raises(r.Stop):
        r.new_key(p)  # never overwrites a key
    os.chmod(p, 0o644)
    with pytest.raises(r.Stop):
        r.load_key(p)


def test_check_says_in_one_line_when_base_does_not_answer(tmp_path):
    import subprocess, sys
    addr = r.new_key(tmp_path / "key")
    (tmp_path / "s").write_text(f"CUSTODY_ADDRESS=firc1x\nTOKEN_ADDRESS=0xBd450459D86bACC61D590EAbfa025A592E7a29c8\n"
                                f"EXPLORER_URL=http://127.0.0.1:9\nBASE_RPC_URL=http://127.0.0.1:9/v3/secretkey\nFIERCOIN_RPC_URL=http://127.0.0.1:9\n"
                                f"FIERCOIN_RPC_USER=a\nFIERCOIN_RPC_PASS=b\nKEY_FILE={tmp_path}/key\nSTATE_FILE={tmp_path}/state\n")
    out = subprocess.run([sys.executable, r.__file__, "--settings", tmp_path / "s", "check"], capture_output=True, text=True)
    assert addr in out.stdout and "Not ready" in out.stdout and "Nothing was sent" in out.stdout
    assert "Traceback" not in out.stderr and "secretkey" not in out.stdout + out.stderr


def test_daily_limit_is_1000_unless_the_settings_say_otherwise(tmp_path):
    base = "CUSTODY_ADDRESS=a\nTOKEN_ADDRESS=b\nEXPLORER_URL=c\nFIERCOIN_RPC_USER=d\nFIERCOIN_RPC_PASS=e\nKEY_FILE=f\nSTATE_FILE=g\n"
    (tmp_path / "s").write_text(base)
    assert r.load_settings(tmp_path / "s").rules.max_rise_per_day == 1_000 * F
    (tmp_path / "s").write_text(base + "MAX_RISE_PER_DAY=2,500\n")
    assert r.load_settings(tmp_path / "s").rules.max_rise_per_day == 2_500 * F
