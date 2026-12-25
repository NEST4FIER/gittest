#!/usr/bin/env python3
"""Runs the reporter against the real programs on a private test setup: two FierCoin nodes (a "server" with the wallet and
the explorer, a "Pi" without a wallet), the real wFIER contract on a local copy of Base, and the real bridge.
Usage: integration_test.py GITTEST_CHECKOUT HARDHAT_DIR TOKEN_JSON EXPLORER_BINARY"""
import hashlib, hmac, http.server, json, os, secrets, shutil, subprocess, sys, tempfile, threading, time
from decimal import Decimal
from pathlib import Path

import requests
from eth_account import Account
from web3 import Web3

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import reporter as r

REPO, HARDHAT, TOKEN_JSON, EXPLORER = map(Path, sys.argv[1:5])
BIN = REPO / "fiercoin-release/home-node/bin/x86_64"
BRIDGE = REPO / "fiercoin-release/wrapped-token/bridge/bridge.py"
W = Path(tempfile.mkdtemp(prefix="reporter-test-"))
F = r.SATS
procs, passed = [], []


def ok(name, condition, detail=""):
    if not condition:
        raise SystemExit(f"FAILED: {name}  {detail}")
    passed.append(name)
    print(f"PASS  {name}", flush=True)


def until(what, test, timeout=40):
    end = time.time() + timeout
    while time.time() < end:
        try:
            if test():
                return
        except (requests.RequestException, r.Retry, OSError):
            pass
        time.sleep(0.2)
    raise SystemExit(f"FAILED: timed out waiting for {what}")


def start(name, cmd, **kw):
    p = subprocess.Popen([str(c) for c in cmd], stdout=open(W / f"{name}.log", "w"), stderr=subprocess.STDOUT, **kw)
    procs.append(p)
    return p


def rpcauth(user, password):
    salt = secrets.token_hex(16)
    return f"{user}:{salt}${hmac.new(salt.encode(), password.encode(), hashlib.sha256).hexdigest()}"


def fier_node(name, port, rpc, extra):
    d = W / name
    d.mkdir()
    (d / "fiercoin.conf").write_text(f"regtest=1\nserver=1\nfallbackfee=0.0001\nrpcauth={rpcauth('test', 'test')}\n[regtest]\n"
                                     f"port={port}\nrpcport={rpc}\nrpcbind=127.0.0.1\nrpcallowip=127.0.0.1\n" + extra)
    start(name, [BIN / "fiercoind", f"-datadir={d}", "-printtoconsole=0"])
    node = r.Node(f"http://127.0.0.1:{rpc}", "test", "test")
    until(name, lambda: node.call("getblockcount") >= 0)
    return node


try:
    # ---------- the FierCoin side
    ALLOWED = (HERE / "rpc-allowed.txt").read_text().strip()
    server = fier_node("server", 28001, 29443, "")
    pi = fier_node("pi", 28002, 28012, f"disablewallet=1\nconnect=127.0.0.1:28001\nrpcauth={rpcauth('wfier-reporter', 'pw')}\n"
                                       f"rpcwhitelistdefault=0\nrpcwhitelist=wfier-reporter:{ALLOWED}\n")
    server.call("createwallet", "miner")
    server.call("createwallet", "custody")
    miner, vault = (r.Node(f"http://127.0.0.1:29443/wallet/{n}", "test", "test") for n in ("miner", "custody"))
    mine_to = miner.call("getnewaddress", "", "bech32")
    custody = vault.call("getnewaddress", "", "bech32")
    until("the nodes to connect", lambda: pi.call("getconnectioncount") > 0)

    def mine(n=1):
        server.call("generatetoaddress", n, mine_to)
        until("the Pi's node to catch up", lambda: pi.call("getbestblockhash") == server.call("getbestblockhash"))

    def pay(amount):
        return miner.call("sendtoaddress", custody, amount)

    mine(125)
    start("explorer", [EXPLORER, "-regtest", f"-datadir={W}/server", "-listen", "127.0.0.1:28020", "-nobrowser"])
    until("the explorer", lambda: requests.get("http://127.0.0.1:28020/api/status", timeout=2).json().get("indexed", 0) >= 125)

    # ---------- the Base side
    start("base", ["npx", "hardhat", "node", "--port", "28030"], cwd=HARDHAT, start_new_session=True)
    RPC = "http://127.0.0.1:28030"
    w3 = Web3(Web3.HTTPProvider(RPC))
    until("the local Base", w3.is_connected)
    admin, someone = w3.eth.accounts[0], w3.eth.accounts[1]
    art = json.loads(TOKEN_JSON.read_text())
    tx = w3.eth.contract(abi=art["abi"], bytecode=art["bytecode"]).constructor(admin, 0, 2_000_000 * F, custody).transact({"from": admin})
    token = w3.eth.contract(address=w3.eth.wait_for_transaction_receipt(tx)["contractAddress"], abi=art["abi"])
    f = token.functions
    MINTER, REPORTER = f.MINTER_ROLE().call(), f.RESERVE_REPORTER_ROLE().call()

    def do(call, sender=admin):
        rc = w3.eth.wait_for_transaction_receipt(call.transact({"from": sender}))
        assert rc["status"] == 1
        return rc

    def refused(call, sender):
        try:
            call.call({"from": sender})
            return False
        except Exception:
            return True

    key_file, state_file, settings = W / "key", W / "state.json", W / "settings"
    me = r.new_key(key_file)
    settings.write_text(f"""# test settings
CUSTODY_ADDRESS={custody}
TOKEN_ADDRESS={token.address}
BASE_RPC_URL={RPC}
EXPLORER_URL=http://127.0.0.1:28020
FIERCOIN_RPC_URL=http://127.0.0.1:28012
FIERCOIN_RPC_USER=wfier-reporter
FIERCOIN_RPC_PASS=pw
KEY_FILE={key_file}
STATE_FILE={state_file}
FIERCOIN_CHAIN=regtest
MAX_RISE_PER_DAY=1,500
MIN_GAP_SECONDS=0
STUCK_SECONDS=2
RECEIPT_WAIT_SECONDS=3
POLL_SECONDS=1
MAX_FEE_GWEI=5
""")
    cfg = r.load_settings(settings)
    rep = r.make_reporter(cfg)
    fresh = lambda: r.make_reporter(cfg)  # what a restart does: everything again from disk
    reported = lambda: f.reportedReserves().call()
    sent = lambda: w3.eth.get_transaction_count(me)

    # ---------- the key
    pay(100); mine(6)
    d = rep.step()
    ok("without the reporter job, nothing is sent", d.action == "hold" and "reporter job" in d.why and sent() == 0, d)
    do(f.grantRole(REPORTER, me))
    try:
        rep.step(); no_eth = ""
    except r.Retry as exc:
        no_eth = str(exc)
    ok("without fee money, it says so", "ETH" in no_eth and sent() == 0, no_eth)
    w3.eth.wait_for_transaction_receipt(w3.eth.send_transaction({"from": admin, "to": me, "value": 10**16}))
    do(f.grantRole(MINTER, me))
    d = rep.step()
    ok("a key that could also make wFIER is refused", d.action == "hold" and "make wFIER" in d.why and sent() == 0, d)
    do(f.revokeRole(MINTER, me))

    # ---------- a deposit
    d = rep.step()
    ok("a confirmed deposit is reported exactly", d.action == "rise" and reported() == 100 * F, d)
    ok("the reporter's key can't make wFIER", refused(f.wrap(me, 1, b"\1" * 32), me))
    pay(200)
    ok("an unconfirmed deposit isn't counted", rep.step().action == "none")
    mine(5)
    ok("five confirmations aren't enough", rep.step().action == "none" and reported() == 100 * F)
    ok("the token refuses wFIER before the report", refused(f.wrap(someone, 300 * F, b"\2" * 32), admin))
    mine(1)
    d = rep.step()
    ok("the sixth confirmation is reported", d.action == "rise" and reported() == 300 * F, d)
    do(f.wrap(someone, 300 * F, b"\2" * 32))
    ok("the token then lets the wFIER be made", f.totalSupply().call() == 300 * F)
    n = sent(); rep.step(); fresh().step()
    ok("nothing more is sent when nothing changed, restart included", sent() == n)

    # ---------- the second set of books
    pay(50); mine(6)
    real = cfg.explorer

    class Liar(http.server.BaseHTTPRequestHandler):
        mode = "hash"
        def do_GET(self):
            text = requests.get(real + self.path, timeout=5).text
            body = json.loads(text)
            if Liar.mode == "hash" and "hash" in body: body["hash"] = "0" * 64
            if Liar.mode == "low" and "balance" in body: body["balance"] = 1
            self.send_response(200); self.end_headers(); self.wfile.write(json.dumps(body).encode())
        def log_message(self, *a): pass
    liar = http.server.ThreadingHTTPServer(("127.0.0.1", 28021), Liar)
    threading.Thread(target=liar.serve_forever, daemon=True).start()
    for mode, port, name in (("hash", 28021, "is on another chain"), ("low", 28021, "shows fewer coins"), ("", 28099, "is down")):
        Liar.mode = mode
        rep.cfg = cfg._replace(explorer=f"http://127.0.0.1:{port}")
        d = rep.step()
        ok(f"no higher number while the explorer {name}", d.action == "hold" and reported() == 300 * F, d)
    rep.cfg = cfg
    rep.step()
    ok("it goes through once the explorer agrees", reported() == 350 * F)

    # ---------- the node
    pay(10); mine(6)
    pi.call("setnetworkactive", False)
    until("the Pi to drop off", lambda: pi.call("getconnectioncount") == 0)
    try:
        rep.step(); why = ""
    except r.Retry as exc:
        why = str(exc)
    ok("nothing is reported while this node is cut off", "isn't connected" in why and reported() == 350 * F, why)
    pi.call("setnetworkactive", True)
    until("the Pi to come back", lambda: pi.call("getconnectioncount") > 0, 90)
    until("the Pi to catch up", lambda: pi.call("getbestblockhash") == server.call("getbestblockhash"))
    rep.step()
    ok("it carries on once the node is back", reported() == 360 * F)

    # ---------- a power cut between writing down and sending, then a stuck report
    pay(10); mine(6)
    n = sent()
    real_send = rep.token.w3.eth.send_raw_transaction
    def power_cut(raw): raise KeyboardInterrupt
    rep.token.w3.eth.send_raw_transaction = power_cut
    try: rep.step()
    except KeyboardInterrupt: pass
    ok("a power cut before sending leaves the old number", reported() == 360 * F and sent() == n)
    time.sleep(2.1)
    rep = fresh(); rep.step()
    ok("after the restart it is sent once", reported() == 370 * F and sent() == n + 1, (reported(), sent()))
    pay(10); mine(6)
    w3.provider.make_request("evm_setAutomine", [False]); w3.provider.make_request("evm_setIntervalMining", [0])
    n = sent(); rep.step()
    first = dict(rep.state["pending"])
    d = rep.step()
    second = rep.state["pending"]
    ok("a stuck report is sent again with the same number and a higher fee",
       d.action == "resend" and second["nonce"] == first["nonce"] and second["fee"] > first["fee"], d)
    ok("a report on its way counts once towards the daily limit", len(rep.state["rises"]) == 6, rep.state["rises"])
    w3.provider.make_request("evm_mine", []); w3.provider.make_request("evm_setAutomine", [True]); w3.provider.make_request("evm_setIntervalMining", [500])
    rep.step()
    ok("only one of the two lands", reported() == 380 * F and sent() == n + 1 and rep.state["pending"] is None)

    pay(5); mine(6)
    n, real_count = sent(), rep.token.w3.eth.get_transaction_count
    rep.token.w3.eth.get_transaction_count = lambda *a: real_count(*a) - 1  # a Base copy that hasn't seen our last report
    try: rep.step()
    except Exception as exc: print("     ", exc)
    rep.token.w3.eth.get_transaction_count = real_count
    ok("a Base copy that is behind can't confuse its counter", reported() == 385 * F and sent() == n + 1, reported())

    # ---------- the daily limit
    pay(1200); mine(6)
    d = rep.step()
    ok("a jump past the daily limit waits for a report by hand", d.action == "hold" and "by hand" in d.why and reported() == 385 * F, d)
    do(f.reportReserves(1585 * F, "by hand"))
    ok("after a report by hand it is content", rep.step().action == "none")

    # ---------- turning wFIER back into FierCoin
    shortfall = lambda: len(token.events.ReserveShortfall().get_logs(from_block=0))
    do(f.redeem(100 * F, "firc1qxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx"), someone)
    ok("a redemption alone changes no report (the coins are still held)", rep.step().action == "none")
    vault.call("sendtoaddress", mine_to, 100, "", "", True)
    until("the payout to reach the Pi", lambda: len(pi.call("getrawmempool")) == 1)
    d1 = rep.step(); d2 = rep.step()
    ok("a payout lowers the report by exactly the payout", (d1.action, d2.action) == ("wait", "drop") and reported() == 1485 * F, (d1, d2, reported()))
    mine(1); a = rep.step().action; mine(6); b = rep.step().action
    ok("change from the payout never looks like missing coins", (a, b) == ("none", "none") and shortfall() == 0 and reported() == 1485 * F, (a, b))

    # ---------- the whole thing, with the real bridge and the reporter as a service
    do(f.wrap(someone, 1485 * F - f.totalSupply().call(), b"\3" * 32))  # every coin held is now spoken for
    bridge_key = Account.create()
    w3.eth.wait_for_transaction_receipt(w3.eth.send_transaction({"from": admin, "to": bridge_key.address, "value": 10**16}))
    do(f.grantRole(MINTER, bridge_key.address))
    env = {**os.environ, "CUSTODIAN_FIRC_ADDR": custody, "WFIRC_CONTRACT_ADDRESS": token.address, "BRIDGE_EVM_KEY": bridge_key.key.hex(),
           "BSC_RPC_URL": RPC, "BSC_CHAIN_ID": "8453", "FIERCOIN_RPC_URL": "http://127.0.0.1:29443", "FIERCOIN_WALLET": "custody",
           "FIERCOIN_RPC_USER": "test", "FIERCOIN_RPC_PASS": "test", "POLL_INTERVAL": "1", "FIERCOIN_SETTLE_SECONDS": "0",
           "STATE_FILE": str(W / "bridge.json"), "PENDING_FILE": str(W / "pending.json")}
    init = subprocess.run([sys.executable, BRIDGE, "--init-state"], env=env, capture_output=True, text=True)
    ok("the real bridge starts on the test setup", init.returncode == 0, init.stderr[-600:])
    friend = w3.eth.accounts[5]
    deposit = pay(25)
    (W / "pending.json").write_text(json.dumps({deposit: friend}))
    start("bridge", [sys.executable, BRIDGE], env=env)
    mine(6)
    until("the bridge to ask for a report", lambda: "WAITING FOR A RESERVES REPORT" in (W / "bridge.log").read_text() or f.balanceOf(friend).call())
    ok("the real bridge waits for a report", f.balanceOf(friend).call() == 0)
    service = start("service", [sys.executable, HERE / "reporter.py", "--settings", settings, "run"])
    until("the friend's wFIER", lambda: f.balanceOf(friend).call() == 25 * F)
    ok("a friend's 25 FIRC becomes 25 wFIER with nobody touching the contract", reported() == 1510 * F, reported())
    check = subprocess.run([sys.executable, HERE / "reporter.py", "--settings", settings, "check"], capture_output=True, text=True)
    print("-" * 60 + "\n" + check.stdout + "-" * 60)
    ok("the check command agrees and sends nothing", "Allowed to report:    yes, and nothing else" in check.stdout and "Nothing was sent" in check.stdout, check.stdout + check.stderr)
    twin = subprocess.run([sys.executable, HERE / "reporter.py", "--settings", settings, "run"], capture_output=True, text=True, timeout=20)
    ok("a second copy refuses to run", "already running" in twin.stderr, twin.stderr)

    # ---------- coins taken out of custody
    subprocess.run(["true"])
    vault.call("sendtoaddress", mine_to, 1485, "", "", True)
    until("the lower report", lambda: reported() == 25 * F)
    ok("coins taken from custody lower the report by themselves, with a public warning", shortfall() == 1)
    ok("and no more wFIER can be made", refused(f.wrap(someone, 1 * F, b"\7" * 32), admin))

    # ---------- off switch
    do(f.revokeRole(REPORTER, me))
    pay(5); mine(6)
    until("the service to notice", lambda: "doesn't have the reporter job" in (W / "service.log").read_text())
    ok("after revokeRole it can't report any more", reported() == 25 * F and refused(f.reportReserves(1, "x"), me) and service.poll() is None)
    ok("the key never shows in the log or the saved state", key_file.read_text().strip()[2:] not in (W / "service.log").read_text() + state_file.read_text())
    used = [rc["gasUsed"] for rc in (w3.eth.get_transaction_receipt(l["transactionHash"]) for l in token.events.ReservesReported().get_logs(from_block=0)) if rc["from"] == me]
    print(f"\n{len(passed)} checks passed. Gas per report: {min(used)} to {max(used)}, {len(used)} reports.")
    print("Service log:\n" + (W / "service.log").read_text())
finally:
    for p in reversed(procs):
        p.terminate()
    for p in procs:
        try: p.wait(15)
        except subprocess.TimeoutExpired: p.kill()
    subprocess.run(["pkill", "-f", "hardhat node --port 28030"])
    if len(sys.argv) > 5: print("kept", W)
    else: shutil.rmtree(W, ignore_errors=True)
