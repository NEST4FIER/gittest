#!/bin/bash
# Does one damaged wallet lock the whole app?
#
#   ./damaged.sh NEW.apk
#
# The node has a list of wallets that it opens at its start. If the file of one of them is damaged, the node stops, at
# every start, so nobody could open the other wallets either. The app now starts it a second time without that list, and
# its page then opens the wallets one by one. This runs the app's node the way it runs on a phone, with the app's own code for
# its start (NodeProcess.java and WalletFolders.java), on a private test network, on six phones:
#   1. "Savings" is damaged in the middle.
#   2. The beginning of the first wallet, "phone", is damaged, so the node doesn't even recognize the file as a wallet.
#   3. Only one key in "Savings" is damaged. The node finds that much later, when it opens the wallet.
#   4. The node can't start for another reason. Two tries are enough, and the app says why. With a full storage it doesn't even try.
#   5. The node crashes at its start, so there is a second try. It stops later, or somebody turns it off: no second try.
#   6. The file of "Savings" is gone, and then its folder too.
# (What the page shows is tested in ../../mesh-gateway/wallet-browser.test.js.)
NEW=$(realpath "${1:?usage: damaged.sh NEW.apk}") || exit 2
cd "$(dirname "$0")" && . ./env.sh && . ./phones.sh
need python3 unzip java javac; need_phone_files
T=$WORK/damaged
rm -rf "$T"; mkdir -p "$T"
unpack_node "$NEW" "$T/app" || { echo "Could not take the node out of $NEW"; exit 2; }
compile "$APP_SRC/WalletFolders.java" "$APP_SRC/NodeProcess.java" WalletFoldersCli.java NodeCli.java

# The app starts the node through this. It counts the starts. With a file "hold" the node stands still right there, with a
# file "never" it stops every time, and always leaves a list of wallets to open, and with a file "deaf" it hears nothing.
cat >"$T/node.sh" <<'SH'
echo >>starts.txt
rm hold 2>/dev/null && kill -STOP $$
[ -e never ] && { echo '{"wallet":["Savings"]}' >settings.json; exit 1; }
[ -e deaf ] && exec sleep 120
exec "$@"
SH
# app_start: turns FierCoin on. app.txt is what the app gets to know.
app_start() {
  rm -f "$DATA/starts.txt" "$TOP/app.txt"
  phone_cmd "$T/app" "$TOP" "${OPTIONS[@]}"
  java -cp "$T/java" org.fiercoin.wallet.NodeCli "$DATA" "$CLI" -regtest -datadir="$TOP" -rpcport="$PORT" -rpcuser=fier -rpcpassword="$RPCPASS" \
    -- sh "$T/node.sh" "${PHONE_CMD[@]}" >"$TOP/app.txt" 2>>"$T/java.txt" &
  PHONE_PIDS+=($!)
}
# app_wait <words>: waits until the app gets to know one of these things (words like answers\|ended)
app_wait() { local _; for _ in $(seq 1 600); do grep -q "^\($1\)" "$TOP/app.txt" 2>/dev/null && return; sleep 0.1; done; fail "waited in vain for: $1"; return 1; }
app_on() { app_start; app_wait 'answers\|ended\|failed'; }
app_off() { touch "$TOP/off"; app_end; }   # turns FierCoin off
app_end() { app_wait 'ended\|failed' && wait "${PHONE_PIDS[-1]}"; }   # waits until the app has nothing left to do for its node
app_says() { paste -sd, "$TOP/app.txt"; }
starts() { cat "$DATA/starts.txt" 2>/dev/null | wc -l; }   # how many times the app has started its node since FierCoin was turned on
node_pid() { pgrep -P "${PHONE_PIDS[-1]}" -f libfiercoind; }
# app_start_held: the same as app_start, but the node stands still at its very start
app_start_held() { touch "$DATA/hold"; app_start; local _; for _ in $(seq 1 100); do [ "$(ps -o state= -p "$(node_pid)" 2>/dev/null)" = T ] && return; sleep 0.1; done; fail "the node does not stand still"; }
# alone: what the node says when it is started without the app's code
alone() {
  start_phone "$T/app" "$TOP" "${OPTIONS[@]}"; wait_rpc up
  if c getblockcount >/dev/null 2>&1; then off; echo "nothing, it runs"; else sed -n "s#$DATA/##; s/^Error: //p" "$TOP/output.txt" | tail -1; fi
}
sum() { sha256sum <"$DATA/$1/wallet.dat" | cut -c1-16; }

is "the app starts its node only through NodeProcess.java, and tells it what it has to know" \
   "$(cat "$APP_SRC"/*.java | grep -o 'new NodeProcess(\|new RunTask(\|command\.start()\|new ProcessBuilder(\|node\.replied(code)\|node\.stopping()\|node\.waitForEnd()\|putString("lasterror", problem)' | sort | uniq -c | awk '{printf "%s%s ", $1, $NF}')" \
   "1command.start() 1NodeProcess( 1ProcessBuilder( 1RunTask( 1node.replied(code) 1node.stopping() 1node.waitForEnd() 1problem) "
is "if somebody turns FierCoin on at the moment when it is off, that is never lost" "$(grep -oh 'stopSelf([^)]*)' "$APP_SRC"/*.java)" "stopSelf(lastStart)"
unzip -p "$NEW" classes.dex | grep -aq NodeProcess || echo "NOTE  this app file doesn't have the code for damaged wallets yet: what is tested here is the code in the source, with this app's node"

first_phone 29874
on; w Savings backupwallet "$T/savings.dat"; off
for p in middle start key other stops gone; do cp -a "$T/first" "$T/$p"; done

phone1() {
  echo; echo "== 1. 'Savings' is damaged in the middle =="
  use middle 29874
  dd if=/dev/zero of="$DATA/Savings/wallet.dat" bs=4096 seek=100 count=1 conv=notrunc status=none; SUM=$(sum Savings)
  is "the problem is there: the node doesn't start" "$(alone)" '"Savings/wallet.dat" corrupt. Try using the wallet tool bitcoin-wallet to salvage or restoring a backup.'
  app_on
  is "with the app's code it runs" "$(app_says)" answers
  is "on its second try" "$(starts)" 2
  is "no wallet is open yet, and the old list is only put aside" "$(names listwallets) $(tr -d ' \n' <"$DATA/settings-old.json")" ' {"wallet":["phone","Savings"]}'
  pick Savings phone   # what the page does
  is "the healthy wallet is open" "$(names listwallets)" phone
  whole phone "$PHONE_COINS" "$PHONE_ADDR"
  app_off; app_on
  is "the next start works on the first try" "$(starts)" 1
  is "the healthy wallet opens by itself again" "$(names listwallets)" phone
  whole phone "$PHONE_COINS" "$PHONE_ADDR"
  is "the damaged file is as it was" "$(sum Savings)" "$SUM"
  R=$(folders restore "$T/savings.dat"); c loadwallet "$R" true >/dev/null
  echo "      a backup of it, restored as '$R':"
  whole "$R" 7.00000000 "$SAVINGS_ADDR"
  app_off
}

phone2() {
  echo; echo "== 2. The beginning of the first wallet is damaged =="
  use start 29875
  dd if=/dev/urandom of="$DATA/phone/wallet.dat" bs=4096 count=1 conv=notrunc status=none; SUM=$(sum phone)
  is "the problem is there: the node doesn't start" "$(alone)" "Failed to load database path 'phone'. Data is not in recognized format."
  app_on
  is "with the app's code it runs" "$(app_says)" answers
  is "the node doesn't find the damaged wallet" "$(names listwalletdir)" Savings
  is "the app does, so it can say so" "$(folders names)" "[Savings, phone]"
  pick phone Savings
  is "the healthy wallet is open" "$(names listwallets)" Savings
  whole Savings 7.00000000 "$SAVINGS_ADDR"
  is "the node makes no new wallet over the damaged one" "$(new_wallet phone 2>&1 | grep -o corrupt)" corrupt
  is "the damaged file is as it was" "$(sum phone)" "$SUM"
  app_off
}

phone3() {
  echo; echo "== 3. One key in 'Savings' is damaged =="
  use key 29876
  # Changes one byte in a record that is in use: the last one of the checksum of a private key.
  python3 - "$DATA/Savings/wallet.dat" <<'PY'
import struct, sys
b = bytearray(open(sys.argv[1], 'rb').read()); size = struct.unpack_from('<I', b, 20)[0]
def record():
    for p in range(0, len(b), size):
        if b[p + 25] != 5: continue   # only pages with records
        at = struct.unpack_from('<%dH' % struct.unpack_from('<H', b, p + 20)[0], b, p + 26)
        for name, value in zip(at[::2], at[1::2]):
            if b[p + name + 3:p + name + 8] == b'\x03key!': return p + value
r = record(); b[r + 2 + struct.unpack_from('<H', b, r)[0]] ^= 1
open(sys.argv[1], 'wb').write(b)
PY
  is "the problem is there: the node doesn't start" "$(alone)" "Error loading Savings/wallet.dat: Wallet corrupted"
  app_on
  is "with the app's code it runs" "$(app_says)" answers
  pick Savings phone
  is "the healthy wallet is open" "$(names listwallets)" phone
  whole phone "$PHONE_COINS" "$PHONE_ADDR"
  app_off
}

phone4() {
  echo; echo "== 4. The node can't start for another reason =="
  use other 29877
  touch "$TOP/full"; app_on
  is "the phone's storage is full: the app says so" "$(app_says)" "failed: This phone's storage is full. Make some room, then try again."
  is "and doesn't start the node, which would empty its list then" "$(starts)" 0
  rm "$TOP/full"
  # Another program has the port where the app talks to its node.
  python3 -u -m http.server "$PORT" --bind 127.0.0.1 --directory "$T/java" >"$TOP/port.txt" 2>&1 &
  OTHER=$!; while kill -0 "$OTHER" 2>/dev/null && ! grep -qs Serving "$TOP/port.txt"; do sleep 0.1; done
  app_on
  is "the app says why" "$(app_says)" "failed: Unable to start HTTP server. See debug log for details."
  is "after two tries" "$(starts)" 2
  : >"$DATA/settings.json"   # the storage got full while the node wrote its new list
  app_on
  is "turned on again, it says so again" "$(app_says)" "failed: Unable to start HTTP server. See debug log for details."
  is "after one try, because there is no list any more" "$(starts)" 1
  kill "$OTHER"
  app_on
  is "without that other program, the node runs" "$(app_says)" answers
  is "the list is lost, but the app finds both wallets" "$(folders names)" "[Savings, phone]"
  pick Savings phone
  whole phone "$PHONE_COINS" "$PHONE_ADDR"; whole Savings 7.00000000 "$SAVINGS_ADDR"
  app_off
  # The list of its blocks is damaged. The node tells this without the word "Error".
  mv "$DATA/blocks/index/CURRENT" "$TOP/current"; echo damaged >"$DATA/blocks/index/CURRENT"; app_on
  is "the node's blocks are damaged: the app says why it doesn't start" "$(app_says)" "failed: Error opening block database."
  is "after two tries" "$(starts)" 2
  mv "$TOP/current" "$DATA/blocks/index/CURRENT"; app_on
  is "with whole blocks, the node runs" "$(app_says)" answers
  app_off
  touch "$DATA/never"; app_on
  is "a node that stops every time, without a word: the app says so" "$(app_says)" "failed: It stopped right after its start (code 1)."
  is "after two tries, although there is a new list each time" "$(starts)" 2
}

phone5() {
  echo; echo "== 5. The node crashes, or somebody turns it off =="
  use stops 29878
  app_on; LIST=$(cat "$DATA/settings.json")
  is "while a node uses the folder, its list of wallets to open stays" "$(folders aside) $(cat "$DATA/settings.json")" "false $LIST"
  kill -9 "$(node_pid)"; app_end
  is "it crashes after it has worked: the app says that it is off" "$(app_says)" answers,ended
  is "and doesn't start it again by itself" "$(starts)" 1
  app_start_held; kill -9 "$(node_pid)"; app_wait 'answers\|ended\|failed'
  is "it crashes at its start: the app starts it again" "$(app_says)" answers
  is "once" "$(starts)" 2
  pick Savings phone
  whole phone "$PHONE_COINS" "$PHONE_ADDR"; whole Savings 7.00000000 "$SAVINGS_ADDR"
  app_off
  is "turned off, nothing is wrong" "$(app_says)" "answers,turned off,ended"
  dd if=/dev/urandom of="$DATA/Savings/wallet.dat" bs=4096 count=1 conv=notrunc status=none; LIST=$(cat "$DATA/settings.json")
  app_start_held; touch "$TOP/off"; app_wait 'turned off'; kill -CONT "$(node_pid)"; app_end
  is "turned off at its start, before the node notices a damaged wallet: nothing is wrong either" "$(app_says)" "turned off,ended"
  is "the app doesn't start it again" "$(starts)" 1
  is "and the list of wallets to open stays" "$(cat "$DATA/settings.json")" "$LIST"
  touch "$DATA/deaf"; app_start_held; kill -CONT "$(node_pid)"; touch "$TOP/off"; app_end
  is "a node that doesn't hear that it is turned off is ended after half a minute" "$(app_says)" "turned off,ended"
  touch "$TOP/off"; app_start; app_end
  is "turned off before the app has even started it: the node isn't started at all" "$(starts)" 0
}

phone6() {
  echo; echo "== 6. The file of 'Savings' is gone =="
  use gone 29879
  rm "$DATA/Savings/wallet.dat"   # for example, the phone has repaired its storage after a power cut
  is "the problem is there: the node doesn't start" "$(alone)" "Failed to load database path 'Savings'. Data is not in recognized format."
  app_on
  is "with the app's code it runs" "$(app_says)" answers
  pick phone
  is "it says why 'Savings' doesn't open, in words that the page knows" "$(c loadwallet Savings true 2>&1 | grep -o 'Data is not in recognized format')" "Data is not in recognized format"
  rm -r "$DATA/Savings"
  is "without its folder too" "$(c loadwallet Savings true 2>&1 | grep -o 'Path does not exist')" "Path does not exist"
  is "the healthy wallet is open" "$(names listwallets)" phone
  whole phone "$PHONE_COINS" "$PHONE_ADDR"
  app_off
}

together 6
finish damaged
