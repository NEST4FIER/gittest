#!/usr/bin/env python3
"""Tests `payout` with the real bridge.py and the real FierCoin node, on private test chains with pretend coins.
Usage: test_payout.py REPO_FOLDER WrappedFierCoin.json   (needs "web3>=7,<8" and "eth-tester[py-evm]")
The json file is the one `npx hardhat compile` makes: artifacts/contracts/WrappedFierCoin.sol/WrappedFierCoin.json"""
import importlib.machinery, importlib.util, json, os, re, subprocess, sys, tempfile, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from eth_account import Account
from eth_tester import EthereumTester, PyEVMBackend
from web3 import EthereumTesterProvider, Web3
REPO, TOKEN = Path(sys.argv[1]), json.loads(Path(sys.argv[2]).read_text())
TOOL = Path(__file__).with_name("payout"); BIN = REPO / "fiercoin-release/home-node/bin/x86_64"
BRIDGE = REPO / "fiercoin-release/wrapped-token/bridge/bridge.py"
W = Path(tempfile.mkdtemp(prefix="payout-")); F = 10**8; n_ok = 0; SECRET = "SECRETKEY123"
def ok(name, cond, detail=""):
    global n_ok
    if not cond: raise SystemExit(f"FAILED: {name}\n{detail}")
    n_ok += 1; print("PASS ", name, flush=True)
def until(what, t, timeout=30):
    end = time.time() + timeout
    while time.time() < end:
        try:
            if t(): return
        except Exception: pass
        time.sleep(.15)
    raise SystemExit("FAILED: timed out: " + what)
# --- pretend Base over http
prov = EthereumTesterProvider(EthereumTester(PyEVMBackend())); gate = threading.Lock(); w3 = Web3(prov)
raw_rpc = prov.request_func(w3, w3.middleware_onion)
def hexed(x):
    if isinstance(x, bool) or x is None or isinstance(x, str): return x
    if isinstance(x, int): return hex(x)
    if isinstance(x, (bytes, bytearray)): return "0x" + bytes(x).hex()
    if hasattr(x, "items"): return {k: hexed(v) for k, v in x.items()}
    return [hexed(v) for v in x]
def answer(method, params):
    if method == "eth_chainId": return {"result": "0x2105"}
    if method in ("eth_call", "eth_estimateGas"): params[0].setdefault("from", w3.eth.accounts[0]); params[0].pop("input", None) if "data" in params[0] else None
    try: r = raw_rpc(method, params)
    except Exception as e:
        if "NotFound" in type(e).__name__: return {"result": None}
        return {"error": {"code": -32000, "message": f"{type(e).__name__}: {e}"}}
    return {"error": r["error"]} if r.get("error") else {"result": hexed(r["result"])}
class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_POST(self):
        q = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        with gate: a = answer(q["method"], q["params"])
        a.update(jsonrpc="2.0", id=q["id"])
        b = json.dumps(a).encode(); self.send_response(200); self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)
srv = ThreadingHTTPServer(("127.0.0.1", 0), H); threading.Thread(target=srv.serve_forever, daemon=True).start()
RPC = f"http://127.0.0.1:{srv.server_port}/v3/{SECRET}"
# --- real FierCoin node, private chain
DD = W / "node"; DD.mkdir()
(DD / "fiercoin.conf").write_text("regtest=1\nserver=1\nfallbackfee=0.0001\nrpcuser=t\nrpcpassword=t\n[regtest]\nport=28101\nrpcport=28102\n")
def cli(*a, w=None):
    r = subprocess.run([BIN / "fiercoin-cli", f"-datadir={DD}", *([f"-rpcwallet={w}"] if w else []), *map(str, a)], capture_output=True, text=True)
    if r.returncode: raise RuntimeError(r.stderr)
    try: return json.loads(r.stdout)
    except ValueError: return r.stdout.strip()
node = subprocess.Popen([BIN / "fiercoind", f"-datadir={DD}", "-printtoconsole=0"])
# --- systemctl that runs the real bridge
fake = W / "bin"; fake.mkdir(); PID = W / "pid"; ENVF = W / "bridge.env"
(fake / "systemctl").write_text(f"""#!{sys.executable}
import os, signal, subprocess, sys, time
P = {str(PID)!r}; a = sys.argv[1]
pid = int(open(P).read()) if os.path.exists(P) else 0
def alive():
    try: return pid and open(f"/proc/{{pid}}/stat").read().split(")")[1].split()[0] != "Z"
    except OSError: return False
open({str(W / 'systemctl.log')!r}, "a").write(a + "\\n")
if a == "is-active": sys.exit(0 if alive() else 3)
if a == "stop" and alive():
    os.kill(pid, 15)
    while alive(): time.sleep(.05)
if a == "start" and not alive():
    p = subprocess.Popen([{sys.executable!r}, {str(BRIDGE)!r}, "--env-file", {str(ENVF)!r}], stdout=open({str(W / 'bridge.log')!r}, "a"), stderr=subprocess.STDOUT, start_new_session=True)
    open(P, "w").write(str(p.pid))
"""); (fake / "systemctl").chmod(0o755)
ENV = {**os.environ, "PATH": f"{fake}:{BIN}:{os.environ['PATH']}", "PAYOUT_ENV_FILE": str(ENVF), "PAYOUT_PYTHON": sys.executable, "PAYOUT_BRIDGE": str(BRIDGE),
       "PAYOUT_DATADIR": str(DD), "PAYOUT_HOME": str(W / "home"), "PAYOUT_WAIT": "0.3"}
svc = lambda a: subprocess.run([fake / "systemctl", a]).returncode
seen = []
def tool(*a, typed="", wait=True):
    p = subprocess.Popen([sys.executable, TOOL, *a], env=ENV, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    p.stdin.write(typed); p.stdin.close()
    if not wait: return p
    o = p.stdout.read(); p.wait(); seen.append(o); return p.returncode, o
def finish(p): o = p.stdout.read(); p.wait(); seen.append(o); return p.returncode, o
try:
    until("node", lambda: cli("getblockcount") >= 0)
    for w in ("miner", "wfier-base"): cli("createwallet", w)
    me, HOLD = cli("getnewaddress", "", "bech32", w="miner"), cli("getnewaddress", "", "bech32", w="wfier-base")
    mine = lambda n=1: cli("generatetoaddress", n, me); mine(130)
    user = [cli("getnewaddress", "", "bech32", w="miner") for _ in range(9)]
    admin, holder = w3.eth.accounts[:2]
    def do(c, s=admin):
        with gate: rc = w3.eth.wait_for_transaction_receipt(c.transact({"from": s}))
        assert rc["status"] == 1; return rc
    r0 = do(w3.eth.contract(abi=TOKEN["abi"], bytecode=TOKEN["bytecode"]).constructor(admin, 0, 2_000_000 * F, HOLD)); token = w3.eth.contract(address=r0["contractAddress"], abi=TOKEN["abi"]); f = token.functions
    key = Account.create()
    with gate: w3.eth.send_transaction({"from": admin, "to": key.address, "value": 10**18})
    do(f.grantRole(f.MINTER_ROLE().call(), key.address)); do(f.setMinRedeem(10_000_000)); do(f.grantRole(f.RESERVE_REPORTER_ROLE().call(), admin))
    ST = W / "state.json"; PEND = W / "pending.json"; PEND.write_text("{}")
    def envfile(wallet="wfier-base"):
        ENVF.write_text(f"CUSTODIAN_FIRC_ADDR={HOLD}\nWFIRC_CONTRACT_ADDRESS={token.address}\nBRIDGE_EVM_KEY={key.key.hex()}\nBSC_RPC_URL={RPC}\nBSC_CHAIN_ID=8453\nFIERCOIN_RPC_URL=http://127.0.0.1:28102\n"
            f"FIERCOIN_WALLET={wallet}\nFIERCOIN_RPC_USER=t\nFIERCOIN_RPC_PASS=t\nPOLL_INTERVAL=1\nFIERCOIN_SETTLE_SECONDS=0\nFIERCOIN_MIN_PEERS=0\nCONFIRM_MIN=2\nSTATE_FILE={ST}\nPENDING_FILE={PEND}\n")
    envfile(); r = subprocess.run([sys.executable, BRIDGE, "--env-file", ENVF, "--init-state"], capture_output=True, text=True); ok("the real bridge starts on the test chains", r.returncode == 0, r.stdout + r.stderr)
    state = lambda: json.loads(ST.read_text())
    held = lambda: round(sum(u["amount"] for u in cli("listunspent", 0, w="wfier-base")) * F)
    got = lambda a: round(float(cli("getreceivedbyaddress", a, 0, w="miner")) * F)
    sends = lambda: len({t["txid"] for t in cli("listtransactions", "*", 1000, w="wfier-base") if t["category"] == "send"})
    svc("start")
    def wrap(*amounts):
        m = json.loads(PEND.read_text())
        for a in amounts: m[cli("sendtoaddress", HOLD, a, w="miner")] = holder
        PEND.write_text(json.dumps(m)); mine(2); want = f.totalSupply().call() + sum(round(a * F) for a in amounts); do(f.reportReserves(want + 10**6 * F, "t"))
        until("mint", lambda: f.totalSupply().call() == want, 60)
    def unwrap(amount, to):
        k0 = set(state()["payouts_due"]); do(f.redeem(round(amount * F), to), holder)
        until("due", lambda: [k for k, v in state()["payouts_due"].items() if k not in k0 and v["status"] == "due"], 60)
    paid = lambda: len(state()["paid_unwraps"])
    def by_hand(to, amount):
        raw = cli("fundrawtransaction", cli("createrawtransaction", "[]", json.dumps([{to: amount}])), json.dumps({"changeAddress": HOLD, "subtractFeeFromOutputs": [0]}), w="wfier-base")["hex"]
        return cli("sendrawtransaction", cli("signrawtransactionwithwallet", raw, w="wfier-base")["hex"])
    def balanced(): return held() == f.totalSupply().call() + sum(v["amount"] for v in state()["payouts_due"].values())
    def pay_and_mine(typed="PAY\n"):
        p = tool(typed=typed, wait=False); until("sent", lambda: cli("getrawmempool"), 60); mine(); return finish(p)
    wrap(100, 60.5, 40.00123)
    c, o = tool(); ok("nobody waiting: it says so and does nothing", c == 0 and "Nobody is waiting" in o, o)

    unwrap(20, user[0])
    c, o = tool("--look"); print(o); ok("--look shows the unwrap and sends nothing", "Owed:          20 FIRC" in o and user[0] in o and "Nothing was sent" in o and sends() == 0, o)
    for t in ("\n", "pay\n", "yes\n", ""):
        c, o = tool(typed=t); ok(f"typing {t.strip() or 'nothing'!r} sends nothing", sends() == 0 and not cli("getrawmempool") and "PAID" not in o, o)
    c, o = pay_and_mine(); print(o)
    ok("PAY: paid, recorded, coins match, bridge back on", c == 0 and "DONE" in o and "match?      Yes" in o and "running:     Yes" in o and paid() == 1 and balanced() and 20 * F - 10**6 <= got(user[0]) < 20 * F, o)
    c, o = tool(typed="PAY\n"); ok("running it again pays nobody", "Nobody is waiting" in o and sends() == 1, o)

    unwrap(100, user[1]) if any(abs(u["amount"] - 100) < 1e-9 for u in cli("listunspent", w="wfier-base")) else unwrap(60.5, user[1])
    c, o = pay_and_mine(); ok("a coin of exactly the right size is used, with no change", c == 0 and balanced() and paid() == 2, o)
    total = held() / F; unwrap(round(total - 5, 8), user[2]); c, o = pay_and_mine(); ok("several coins together pay a big one, and the change comes back whole", c == 0 and balanced() and paid() == 3, o)

    wrap(50, 25); unwrap(10, user[3]); unwrap(10, user[3])
    c, o = pay_and_mine(); ok("two equal unwraps to one address: the first is paid and recorded", c == 0 and paid() == 4 and "waiting:    1" in o, o)
    until("second still due", lambda: [v for v in state()["payouts_due"].values() if v["status"] == "due"], 60)
    c, o = pay_and_mine(); ok("then the second, once", c == 0 and paid() == 5 and balanced() and got(user[3]) > 2 * (10 * F - 10**6), o)

    # the window closes while it waits for a block
    unwrap(5, user[4]); n = sends(); p = tool(typed="PAY\n", wait=False); until("sent", lambda: cli("getrawmempool"), 60); time.sleep(1); p.kill(); finish(p)
    until("bridge holds it", lambda: any(v["status"] == "hold" for v in state()["payouts_due"].values()), 60)
    p = tool(typed="PAY\n", wait=False); time.sleep(2); mine(); c, o = finish(p); print(o); ok("window closed after paying: running it again records that payment and sends no second one", c == 0 and sends() == n + 1 and paid() == 6 and balanced() and "not paying again" in o, o)

    # it dies after writing the payment down, before sending it
    unwrap(6, user[5]); n = sends(); os.environ.update({k: v for k, v in ENV.items() if k.startswith("PAYOUT") or k == "PATH"})
    ld = importlib.machinery.SourceFileLoader("payout_mod", str(TOOL)); m = importlib.util.module_from_spec(importlib.util.spec_from_loader("payout_mod", ld)); ld.exec_module(m)
    x = m.Payout(); k, rec = next(iter(state()["payouts_due"].items())); nn = x.build(rec); nn["status"] = "sending"; x.write_note(k, nn)
    p = tool(wait=False); until("sent", lambda: cli("getrawmempool"), 60); mine(); c, o = finish(p); ok("power lost just before sending: the same payment goes out once", c == 0 and sends() == n + 1 and paid() == 7 and balanced(), o)

    # cut off while recording, after the bridge was switched off
    unwrap(3, user[8]); n = sends(); k = next(iter(state()["payouts_due"])); p = tool(typed="PAY\n", wait=False); until("sent", lambda: cli("getrawmempool"), 60); time.sleep(1); p.kill(); finish(p); mine()
    svc("stop"); x.write_note(k, {**x.note(k), "restart": True}); c, o = tool(); ok("cut off while recording: running it again records it and switches the bridge back on", c == 0 and sends() == n + 1 and paid() == 8 and "running:     Yes" in o and balanced(), o)

    # someone already paid it by hand from the holding wallet
    unwrap(7, user[6]); n = sends(); svc("stop"); t = by_hand(user[6], 7); mine()
    c, o = tool(typed="PAY\n"); ok("already paid by hand: it refuses to pay again", c == 1 and "STOPPED" in o and sends() == n + 1, o)
    c, o = tool("--record", t); ok("--record records that payment", paid() == 9 and "DONE" in o, o)
    svc("start"); wrap(30)

    # a changed bridge record (as after a break-in) can't redirect the money
    unwrap(8, user[7]); n = sends(); svc("stop"); good = ST.read_text(); ST.write_text(good.replace(user[7], user[8]))
    c, o = tool(typed="PAY\n"); print(o); ok("a changed address in the bridge's records is caught against Base", c == 1 and "different amount or address" in o and sends() == n and not cli("getrawmempool"), o)
    s = json.loads(good); next(iter(s["payouts_due"].values()))["amount"] = 9 * F; ST.write_text(json.dumps(s)); c, o = tool(typed="PAY\n"); ok("a changed amount is caught too", c == 1 and "STOPPED" in o and sends() == n, o)
    s = json.loads(good); next(iter(s["payouts_due"].values())).update(status="hold", hold="a test reason"); ST.write_text(json.dumps(s)); c, o = tool(typed="PAY\n"); ok("a payout on hold is never paid, and the reason is shown", c == 1 and "a test reason" in o and sends() == n, o)
    ST.write_text(good); svc("start")
    # Base unreachable
    ENVF.write_text(ENVF.read_text().replace(RPC, f"http://127.0.0.1:9/v3/{SECRET}")); c, o = tool(typed="PAY\n"); ok("Base unreachable: it stops", c == 1 and "STOPPED" in o and sends() == n, o); envfile()
    # two windows
    p = subprocess.Popen([sys.executable, TOOL], env=ENV, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    until("lock", lambda: (W / "home/lock").exists()); time.sleep(3); c, o = tool(typed="PAY\n"); ok("a second window is refused", c == 1 and "another window" in o, o); p.stdin.write("\n"); p.stdin.close(); finish(p); ok("and Enter in the first sends nothing", sends() == n)
    # the holding key moved to a home computer: the server only looks
    cli("createwallet", "watch", "true", "true"); cli("importaddress", HOLD, "h", "true", w="watch"); svc("stop"); envfile("watch"); svc("start")
    c, o = tool(typed="PAY\n"); print(o); ok("key not on the server: it shows what to send and pays nothing", c == 0 and "isn't on this server" in o and sends() == n and "8 FIRC" in o, o)
    t = by_hand(user[7], 8); p = tool("--record", t, wait=False); time.sleep(1.5); mine(); c, o = finish(p); ok("and --record finishes it, with the bridge back on", c == 0 and "DONE" in o and "running:     Yes" in o and "match?      Yes" in o, o)
    # coins missing from the holding address
    svc("stop"); envfile(); svc("start"); unwrap(4, user[8]); svc("stop"); by_hand(me, 3); mine(2); n = sends()
    c, o = tool(typed="PAY\n"); print(o); ok("coins missing behind the tokens: it refuses to pay", c == 1 and "PEG BROKEN" in o and sends() == n, o)
    c, o = tool("--record", "nonsense"); ok("a wrong command only shows the help", c == 2 and "payout --look" in o, o)
    allout = "\n".join(seen); ok("no key or password shows in anything it printed", SECRET not in allout and key.key.hex().removeprefix("0x") not in allout)
    ok("its notes are private files", all((q.stat().st_mode & 0o77) == 0 for q in (W / "home").glob("*.json") if q.name.startswith("0x")))
    print(f"\n{n_ok} checks passed")
finally:
    svc("stop"); node.terminate(); node.wait(30); print("logs in", W)
