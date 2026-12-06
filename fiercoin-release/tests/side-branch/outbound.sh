#!/bin/bash
# FierCoin 0.21.4.2: the attacker is an AUTOMATIC outbound peer (picked from the address manager, as
# for a real new node), the honest node only reaches the victim inbound, and the honest chain goes
# well past the last checkpoint (the whole real chain). Once the checkpoint marks the fake branch, the
# victim must drop the attacker (its best block is off the checkpointed chain) and sync the whole
# chain from the inbound peer, also past the checkpoint where only the usual download rules apply
# (V runs with a 24 h tip age, so it stays in initial download until it gets near the tip).
# X listens on 11.22.33.44:29333 (an alias on lo; automatic peers must use the default port).
# Ports 29760-29769 and 29333.
set -u
. "$(dirname "$0")/env.sh"
is() { [ "$1" = "$2" ] || { echo "      (got '$1', want '$2')"; return 1; }; }
XIP=11.22.33.44
python3 -I $HERE/netutil.py alias-add $XIP || { echo "FAIL  could not add the address alias"; exit 1; }
trap 'python3 -I $HERE/netutil.py alias-del' EXIT
fresh Vnopin XO; fresh R NO; rm -rf "$T/VO"
node XO "$OLD" 29760 -connect=0 -listen=1 -bind=$XIP -port=29333 -debug=net || exit 1
node NO "$OLD" 29762 -connect=0 -listen=1 -bind=127.0.0.1 -port=29763 -debug=net || exit 1
NTIP=$(c NO 29762 getbestblockhash); NH=$(c NO 29762 getblockcount)
node VO "$NEW" 29764 -listen=1 -bind=127.0.0.1 -port=29765 -discover=0 -debug=net -checkblockindex=1 -maxtipage=86400 || exit 1
python3 -I $HERE/netutil.py addr 127.0.0.1 29765 $XIP 29333
for _ in $(seq 1 120); do c VO 29764 getpeerinfo | grep -q "\"$XIP:29333\"" && break; sleep 0.5; done
c VO 29764 getpeerinfo | python3 -I -c "import json,sys; [print('    peer', p['id'], p['addr'], p.get('connection_type')) for p in json.load(sys.stdin)]"
check "VO connected to the attacker on its own (outbound-full-relay)" bash -c "$CLI -datadir=$T/VO -rpcport=29764 getpeerinfo | python3 -I -c \"import json,sys; sys.exit(0 if any(p['addr']=='$XIP:29333' and p.get('connection_type')=='outbound-full-relay' for p in json.load(sys.stdin)) else 1)\""
waittip VO 29764 "$F4999" 180
check "VO synced the fake branch from the attacker" is "$(c VO 29764 getbestblockhash)" "$F4999"
c NO 29762 addnode 127.0.0.1:29765 onetry
for _ in $(seq 1 360); do [ "$(c VO 29764 getbestblockhash 2>/dev/null)" = "$NTIP" ] && break; sleep 0.5; done
summary VO 29764 "VO after the honest node connected (inbound at VO)"
check "VO dropped the attacker once its chain was marked" grep -q "Disconnecting outbound peer=.*off the checkpointed chain" "$T/VO/debug.log"
check "VO synced the honest chain to $NH from its inbound peer" is "$(c VO 29764 getbestblockhash)" "$NTIP"
check "VO fake invalid" is "$(status_of VO 29764 $F4999)" "4999:invalid"
check "VO done syncing" is "$(field VO 29764 initialblockdownload)" False
check "VO no assertion" is "$(grep -c Assertion $T/VO/debug.log)" 0
check "N did not punish VO" is "$(grep -c Misbehaving $T/NO/debug.log)" 0
c VO 29764 getpeerinfo | python3 -I -c "import json,sys; [print('    peer', p['id'], p['addr'], p.get('connection_type'), 'synced_blocks', p.get('synced_blocks')) for p in json.load(sys.stdin)]"
grep -E "EnforceCheckpoints|Disconnecting outbound|Misbehaving|Leaving Initial" "$T/VO/debug.log" | tail -6 | cut -c1-180
stopnode VO 29764; stopnode NO 29762; stopnode XO 29760
echo; echo "outbound.sh: $FAILS failed"
exit $FAILS
