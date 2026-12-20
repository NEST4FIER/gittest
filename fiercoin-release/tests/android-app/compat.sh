#!/bin/bash
# Does the new app's node work with the nodes people run today?
#
#   ./compat.sh NEW.apk
#
# The app's node runs on this computer the way it runs on a phone (QEMU, Android's own system files,
# the app's own options), next to a released Linux node ($NODE in env.sh: by default the signed
# 0.21.4.3 release, the version the network ran before 0.21.4.4).
#   Part 1, on a private test network ("regtest"): the Linux node mines a chain, the phone node
#     syncs it, makes its wallet the way the app does, and coins go both ways (the app's normal
#     Send and its other way to send). The Linux node accepts the blocks the phone mines, also
#     with the app's built-in miner. The in-app explorer's lookups work.
#   Part 2: each node opens a copy of the other one's wallet file and sees the same coins.
#   Part 3, with the real network's settings but no outside connection: the two nodes connect,
#     agree on the first block and stay connected.
NEW=$(realpath "${1:?usage: compat.sh NEW.apk}") || exit 2
cd "$(dirname "$0")" && . ./env.sh
need python3 unzip; need_phone_files
T=$WORK/compat
rm -rf "$T"; mkdir -p "$T/A" "$T/MA"
unpack_node "$NEW" "$T/app" || { echo "Could not take the node out of $NEW"; exit 2; }

a()  { "$CLI" -regtest -datadir="$T/A" -rpcport=29871 "$@"; }
p()  { "$CLI" -regtest -datadir="$T/P" -rpcport=29873 -rpcuser=fier -rpcpassword="$RPCPASS" "$@"; }
pw() { p -rpcwallet=phone "$@"; }   # the app talks to its wallet "phone"
ma() { "$CLI" -datadir="$T/MA" -rpcport=29881 "$@"; }
mp() { "$CLI" -datadir="$T/MP" -rpcport=29883 -rpcuser=fier -rpcpassword="$RPCPASS" "$@"; }
start_a() { "$NODE" -regtest -datadir="$T/A" -port=29870 -rpcport=29871 -bind=127.0.0.1 -listen=1 -dnsseed=0 -upnp=0 \
              -fallbackfee=0.0001 -daemon >/dev/null; wait_rpc a; }
# Like the app, which adds its seed nodes with -addnode. Here the seed is the Linux node.
start_p() { start_phone "$T/app" "$T/P" -regtest -rpcport=29873 -rpcpassword="$RPCPASS" -port=29872 -bind=127.0.0.1 \
              -addnode=127.0.0.1:29870; wait_rpc p; }
waiting() { "$1" getrawmempool | grep -c "$2"; }   # 1 when node $1 holds the unconfirmed payment $2
trap 'for c in a p ma mp; do $c stop >/dev/null 2>&1; done; end_phones' EXIT

echo "== The two programs =="
echo "Linux node: $("$NODE" --version | head -1)"
echo "phone node: $(phone_node "$T/app" -version 2>/dev/null | head -1)"

echo; echo "== Part 1: private test network =="
start_a || { fail "the Linux node did not start"; exit 1; }
a createwallet a >/dev/null
AADDR=$(a getnewaddress)
a generatetoaddress 110 "$AADDR" >/dev/null
is "Linux node mined a chain" "$(a getblockcount)" 110
start_p || { fail "the phone node did not start"; tail -5 "$T/P/output.txt" "$T/P/regtest/debug.log"; exit 1; }
pass "the phone node started with the app's own options"
wait_is 110 p getblockcount && pass "phone node synced the chain from the Linux node (110 blocks)" || fail "phone node did not sync: it is at block $(p getblockcount)"
is "both nodes have the same newest block" "$(p getbestblockhash)" "$(a getbestblockhash)"
echo "      phone node sees its peer as: $(json 0.subver p getpeerinfo)"
echo "      Linux node sees its peer as: $(json 0.subver a getpeerinfo)"

# The app's first start: createwallet ['phone', false, false, '', false, false, true], then a bech32 address.
p createwallet phone false false "" false false true >/dev/null
is "the app's wallet 'phone' is open" "$(p listwallets | tr -d ' \n[]')" '"phone"'
PADDR=$(pw getnewaddress "" bech32)
case "$PADDR" in rfirc1*) pass "the phone wallet made an address ($PADDR)";; *) fail "unexpected address format: $PADDR";; esac
TX1=$(a sendtoaddress "$PADDR" 10)
wait_is 1 waiting p "$TX1" && pass "phone node received the Linux wallet's payment (unconfirmed)" || fail "the payment did not reach the phone node"
a generatetoaddress 1 "$AADDR" >/dev/null
wait_is 111 p getblockcount
is "phone wallet balance after 1 confirmation (getbalances, as the app shows it)" "$(json mine.trusted pw getbalances)" "10.00000000"

# The app's normal Send: sendtoaddress.
BACK=$(a getnewaddress)
TX2=$(pw sendtoaddress "$BACK" 3)
wait_is 1 waiting a "$TX2" && pass "Linux node received the phone wallet's payment (unconfirmed)" || fail "the payment did not reach the Linux node"
# The phone node mines the next block. The Linux node must accept it.
PBLOCK=$(pw generatetoaddress 1 "$PADDR" | tr -d '[]" \n')
wait_is 112 a getblockcount
is "Linux node accepted the block the phone node mined" "$(a getbestblockhash)" "$PBLOCK"
is "that block holds the phone wallet's payment" "$(json confirmations a gettransaction "$TX2")" 1
is "Linux wallet received 3 FIRC back" "$(a getreceivedbyaddress "$BACK")" "3.00000000"

# The app's other way to send (a PSBT: made, signed and finished by the wallet, then sent).
BACK2=$(a getnewaddress)
PSBT=$(json psbt pw walletcreatefundedpsbt '[]' "[{\"$BACK2\":2}]" 0 '{}')
PSBT=$(json psbt pw walletprocesspsbt "$PSBT")
HEX=$(json hex p finalizepsbt "$PSBT")
TX3=$(p sendrawtransaction "$HEX")
wait_is 1 waiting a "$TX3" && pass "Linux node received the PSBT payment (unconfirmed)" || fail "the PSBT payment did not reach the Linux node"

# The app's miner button: setgenerate true <threads> <the wallet's address>.
pw setgenerate true 1 "$PADDR" >/dev/null
wait_ge 114 a getblockcount
pw setgenerate false >/dev/null
is "the miner stops when asked" "$(json generating p getgenerate)" "false"
[ "$(a getblockcount)" -ge 114 ] && pass "Linux node accepted the blocks of the app's built-in miner (now at $(a getblockcount))" \
  || fail "the built-in miner's blocks did not reach the Linux node (at $(a getblockcount))"
wait_is "$(a getbestblockhash)" p getbestblockhash
is "both nodes have the same newest block" "$(p getbestblockhash)" "$(a getbestblockhash)"
[ "$(json confirmations a gettransaction "$TX3")" -ge 1 ] 2>/dev/null && pass "the miner's blocks hold the PSBT payment" || fail "the PSBT payment is not in a block"
is "Linux wallet received 2 FIRC from the PSBT" "$(a getreceivedbyaddress "$BACK2")" "2.00000000"
# The in-app explorer: any transaction by its ID (the app runs with -txindex=1), and a block with its transactions.
is "explorer: looks up a transaction by its ID" "$(json txid p getrawtransaction "$TX1" true)" "$TX1"
is "explorer: reads a block with its transactions" "$(json tx.1.txid p getblock "$PBLOCK" 2)" "$TX2"
PBAL=$(json mine.trusted pw getbalances); ABAL=$(a getbalance)

echo; echo "== Part 2: each node opens the other one's wallet file =="
stop_node "$T/P/regtest/debug.log" p; stop_node "$T/A/regtest/debug.log" a
mkdir -p "$T/P/regtest/wallets/from-linux" "$T/A/regtest/wallets/from-phone"
cp "$T/A/regtest/wallets/a/wallet.dat" "$T/P/regtest/wallets/from-linux/"
cp "$T/P/regtest/wallets/phone/wallet.dat" "$T/A/regtest/wallets/from-phone/"
start_a || { fail "the Linux node did not start again"; exit 1; }
start_p || { fail "the phone node did not start again"; exit 1; }
is "the phone wallet opened by itself again" "$(p listwallets | tr -d ' \n[]')" '"phone"'
p loadwallet from-linux >/dev/null 2>&1
a loadwallet from-phone >/dev/null 2>&1
is "phone node opens the Linux node's wallet file and sees its coins" "$(p -rpcwallet=from-linux getbalance 2>&1)" "$ABAL"
is "Linux node opens the phone's wallet file and sees its coins" "$(a -rpcwallet=from-phone getbalance 2>&1)" "$PBAL"
is "the Linux wallet's address belongs to the copy on the phone" "$(json ismine p -rpcwallet=from-linux getaddressinfo "$AADDR")" true
is "the phone wallet's address belongs to the copy on Linux" "$(json ismine a -rpcwallet=from-phone getaddressinfo "$PADDR")" true
stop_node "$T/P/regtest/debug.log" p; stop_node "$T/A/regtest/debug.log" a

echo; echo "== Part 3: the real network's settings, on this computer only =="
"$NODE" -datadir="$T/MA" -port=29880 -rpcport=29881 -bind=127.0.0.1 -listen=1 -connect=0 -dnsseed=0 -upnp=0 \
  -disablewallet -daemon >/dev/null
wait_rpc ma || { fail "the Linux node did not start with the real network's settings"; exit 1; }
start_phone "$T/app" "$T/MP" -rpcport=29883 -rpcpassword="$RPCPASS" -port=29882 -bind=127.0.0.1 -connect=127.0.0.1:29880 -dnsseed=0
wait_rpc mp || { fail "the phone node did not start with the real network's settings"; tail -5 "$T/MP/output.txt" "$T/MP/debug.log"; exit 1; }
GENESIS=71be9b5072981f23c2eeac18ffc20d99cabc31b82ff7cf23353c9ef6cae5a2b3
is "Linux node: first block (genesis)" "$(ma getblockhash 0)" $GENESIS
is "phone node: first block (genesis)" "$(mp getblockhash 0)" $GENESIS
is "phone node: chain name" "$(json chain mp getblockchaininfo)" main
wait_is 1 mp getconnectioncount; wait_is 1 ma getconnectioncount
is "the two nodes are connected (phone side)" "$(mp getconnectioncount)" 1
is "the two nodes are connected (Linux side)" "$(ma getconnectioncount)" 1
sleep 5
echo "      phone node sees its peer as: $(json 0.subver mp getpeerinfo)"
echo "      Linux node sees its peer as: $(json 0.subver ma getpeerinfo)"
is "the handshake finished and nobody was dropped" "$(mp getconnectioncount)" 1
stop_node "$T/MP/debug.log" mp; stop_node "$T/MA/debug.log" ma

finish compatibility
