# FierCoin Android app tests: phones with several wallets. restore.sh and damaged.sh source this after env.sh.
# $T is the test's own folder. $T/app has the app's node, and $T/java the app's code for the wallets' folders.

# compile <files...>: the app's own Java code and its helpers here, to run on this computer.
compile() { mkdir -p "$T/java"; javac -d "$T/java" "$@" 2>"$T/java.txt" || { cat "$T/java.txt"; exit 2; }; }

# use <phone> <port>: the phone the commands below are for. DATA is where its node keeps everything
# (on the test network that is the folder "regtest").
use() { PHONE=$1 PORT=$2 TOP=$T/$1/files/fiercoin; DATA=$TOP/regtest
        OPTIONS=(-regtest -rpcport="$PORT" -rpcpassword="$RPCPASS" -connect=0 -listen=0); }
c()   { "$CLI" -regtest -datadir="$TOP" -rpcport="$PORT" -rpcuser=fier -rpcpassword="$RPCPASS" "$@"; }
w()   { local wallet=$1; shift; c -rpcwallet="$wallet" "$@"; }
up()  { ! kill -0 "${PHONE_PIDS[-1]}" 2>/dev/null || c "$@"; }   # don't go on waiting for a node that has stopped
on()  { start_phone "$T/app" "$TOP" "${OPTIONS[@]}"; wait_rpc up
        c getblockcount >/dev/null 2>&1 || { fail "the node of the phone '$PHONE' did not start"; tail -5 "$TOP/output.txt"; exit 1; }; }
off() { stop_node "$DATA/debug.log" c; }
# cut_off: the node dies on the spot, as when Android updates the app while it runs.
cut_off() { kill -9 "${PHONE_PIDS[-1]}"; wait "${PHONE_PIDS[-1]}" 2>/dev/null; }
# folders save <backup> <folder> | folders restore <backup> | folders back | folders names | folders aside: what the app does. "back" prints the wallets
# that came back, {old name=new name}, and "names" all wallets on this phone, [name, name]. "aside" puts the list of wallets
# to open aside, if it may.
folders() { java -cp "$T/java" org.fiercoin.wallet.WalletFoldersCli "$1" "$DATA" "${@:2}" 2>>"$T/java.txt"; }
new_wallet() { c createwallet "$1" false false "" false false true >/dev/null; }   # as the app makes one
pick() { local n; for n in "$@"; do c loadwallet "$n" true >/dev/null 2>&1; done; }     # as the app does when somebody picks one
coins() { json mine.trusted w "$1" getbalances 2>/dev/null; }
# names <listwalletdir | listwallets>: the wallets the node finds (like the app's list, without one that has no
# name), or the ones it has open (all of them), in alphabetical order
names() { c "$1" | python3 -c 'import json,sys; v=json.load(sys.stdin)
print(*sorted(filter(None, (x["name"] for x in v["wallets"])) if isinstance(v,dict) else (x or "(no-name)" for x in v)))'; }
layout() { (cd "$DATA" && find . ! -name .lock | sort | md5sum | cut -c1-8); }   # changes when anything moves
# whole <wallet> <coins> <address>: the wallet still has its coins and its address
whole() { is "'$1' has its coins" "$(coins "$1")" "$2"; is "'$1' has its address" "$(json ismine w "$1" getaddressinfo "$3" 2>/dev/null)" true; }

# first_phone <port>: the phone "first" has two wallets, "phone" and "Savings" (7 coins), and there is a backup from another
# phone ($T/backup.dat, 3 coins). The phones of the test are copies of it.
first_phone() {
  echo; echo "== A phone with two wallets, and a backup from another phone =="
  trap 'c stop >/dev/null 2>&1; end_phones' EXIT
  local name
  use first "$1"; mkdir -p "$DATA"   # the app makes this folder, not the node, so the node adds no folder "wallets"
  on
  for name in phone Savings other; do new_wallet "$name"; done
  PHONE_ADDR=$(w phone getnewaddress "" bech32) SAVINGS_ADDR=$(w Savings getnewaddress "" bech32) OTHER_ADDR=$(w other getnewaddress "" bech32)
  w phone generatetoaddress 101 "$PHONE_ADDR" >/dev/null
  w phone sendmany "" "{\"$SAVINGS_ADDR\":7,\"$OTHER_ADDR\":3}" >/dev/null
  w phone generatetoaddress 1 "$PHONE_ADDR" >/dev/null
  PHONE_COINS=$(coins phone)
  is "'Savings' has coins" "$(coins Savings)" 7.00000000
  is "the other phone's wallet has coins" "$(coins other)" 3.00000000
  w other backupwallet "$T/backup.dat"
  c unloadwallet other false >/dev/null
  off
  rm -r "$DATA/other"   # only its backup file is left, as if it came from another phone
  is "the node has made no folder 'wallets'" "$(ls -d "$DATA/wallets" 2>/dev/null)" ""
}

# together <how many>: runs phone1, phone2... at the same time. Each one's lines are shown together.
together() {
  local n pids=()
  for n in $(seq "$1"); do (trap 'c stop >/dev/null 2>&1; end_phones' EXIT; PHONE_PIDS=(); FAILS=0; "phone$n"; exit "$FAILS") >"$T/phone$n.txt" 2>&1 & pids[n]=$!; done
  for n in $(seq "$1"); do wait "${pids[n]}"; FAILS=$((FAILS + $?)); cat "$T/phone$n.txt"; done
}
