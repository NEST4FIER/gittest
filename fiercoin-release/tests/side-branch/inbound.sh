#!/bin/bash
# FierCoin 0.21.4.2: recovery when the only honest peer is INBOUND. V's outbound (preferred) peer is
# the attacker X, connected with -connect so it is a manual peer that is never disconnected; the
# honest node N dials V. V must download 4990..5000 from N while X stays connected (the first draft
# stalled at 4989 for as long as X stayed). Also U2: a data dir fooled under 0.21.4.1 (Vnopin) started
# with 0.21.4.2 next to X, then meeting N. Ports 29745-29759.
set -u
. "$(dirname "$0")/env.sh"
is() { [ "$1" = "$2" ] || { echo "      (got '$1', want '$2')"; return 1; }; }

echo "### INBOUND: honest peer only inbound, attacker manual outbound"
fresh Vnopin XI; fresh N NI; rm -rf "$T/VI"
node XI "$OLD" 29745 -connect=0 -listen=1 -bind=127.0.0.1 -port=29746 || exit 1
node NI "$OLD" 29747 -connect=0 -listen=1 -bind=127.0.0.1 -port=29748 -debug=net || exit 1
node VI "$NEW" 29749 -connect=127.0.0.1:29746 -listen=1 -bind=127.0.0.1 -port=29744 -debug=net -checkblockindex=1 || exit 1
waittip VI 29749 "$F4999" 180
check "VI synced the fake branch from X, counts as syncing" is "$(field VI 29749 initialblockdownload)" True
c NI 29747 addnode 127.0.0.1:29744 onetry
for _ in $(seq 1 180); do [ "$(c VI 29749 getbestblockhash 2>/dev/null)" = "$H5000" ] && break; sleep 0.5; done
summary VI 29749 "VI after N connected (inbound at VI)"
check "VI reached honest 5000 from its inbound peer" is "$(c VI 29749 getbestblockhash)" "$H5000"
check "VI fake invalid" is "$(status_of VI 29749 $F4999)" "4999:invalid"
check "VI attacker (manual) still connected" bash -c "$CLI -datadir=$T/VI -rpcport=29749 getpeerinfo | grep -q '127.0.0.1:29746'"
check "VI no assertion" is "$(grep -c Assertion $T/VI/debug.log)" 0
check "N did not punish VI" is "$(grep -c Misbehaving $T/NI/debug.log)" 0
c VI 29749 getpeerinfo | python3 -I -c "import json,sys; [print('    peer', p['id'], p['addr'], 'inbound' if p['inbound'] else 'outbound', p.get('connection_type'), 'synced_blocks', p.get('synced_blocks')) for p in json.load(sys.stdin)]"
grep -E "Requesting block .* \(5000\)|EnforceCheckpoints|Leaving Initial" $T/VI/debug.log | tail -4 | cut -c1-170
stopnode VI 29749; stopnode NI 29747; stopnode XI 29745

echo "### U2: a data dir fooled under 0.21.4.1 (no checkpoint header) starts with 0.21.4.2 next to X, then meets N"
fresh Vnopin XU; fresh N NU; fresh Vnopin U2
node XU "$OLD" 29750 -connect=0 -listen=1 -bind=127.0.0.1 -port=29751 || exit 1
node NU "$OLD" 29752 -connect=0 -listen=1 -bind=127.0.0.1 -port=29753 -debug=net || exit 1
node U2 "$NEW" 29754 -connect=127.0.0.1:29751 -listen=0 -debug=net -checkblockindex=1 || exit 1
sleep 5
check "U2 next to the attacker only: fake tip, syncing" bash -c "[ \"\$($CLI -datadir=$T/U2 -rpcport=29754 getbestblockhash)\" = $F4999 ]"
check "U2 counts as syncing (gate)" is "$(field U2 29754 initialblockdownload)" True
c U2 29754 addnode 127.0.0.1:29753 onetry
waittip U2 29754 "$H5000" 60
summary U2 29754 "U2 after meeting N"
check "U2 on honest 5000" is "$(c U2 29754 getbestblockhash)" "$H5000"
check "U2 fake invalid" is "$(status_of U2 29754 $F4999)" "4999:invalid"
check "U2: N punished nobody" is "$(grep -c Misbehaving $T/NU/debug.log)" 0
check "U2 no assertion" is "$(grep -c Assertion $T/U2/debug.log)" 0
stopnode U2 29754; stopnode NU 29752; stopnode XU 29750
echo; echo "inbound.sh: $FAILS failed"
exit $FAILS
