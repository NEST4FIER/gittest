#!/bin/bash
# FierCoin 0.21.4.2: the decisive reproduction over the network. X = attacker (0.21.4.1, fake blocks
# 4990..4999 active, no checkpoint header) is a brand-new victim V's only peer, so V syncs the fake
# branch. Then V meets an honest node N (0.21.4.1, tip 5000; no whitelist, N announces nothing).
# 0.21.4.2 must recover; 0.21.4.1 is run as the control and must stay on the fake branch.
# Ports 29730-29739.
set -u
. "$(dirname "$0")/env.sh"
is() { [ "$1" = "$2" ] || { echo "      (got '$1', want '$2')"; return 1; }; }
run() {
    local label=$1 VBIN=$2
    echo "######## V = $label"
    fresh Vnopin X; fresh N N1
    node X "$OLD" 29730 -connect=0 -listen=1 -bind=127.0.0.1 -port=29731 || return 1
    node N1 "$OLD" 29732 -connect=0 -listen=1 -bind=127.0.0.1 -port=29733 -debug=net || return 1
    rm -rf "$T/V"
    node V "$VBIN" 29734 -connect=127.0.0.1:29731 -listen=0 -debug=net -checkblockindex=1 || return 1
    waittip V 29734 "$F4999" 180
    summary V 29734 "V after syncing from the attacker only"
    if [ "$label" = new ]; then
        check "[$label] on the fake branch V counts as syncing (gate)" is "$(field V 29734 initialblockdownload)" True
    fi
    local t0=$(date +%s.%N)
    c V 29734 addnode 127.0.0.1:29733 onetry
    for _ in $(seq 1 240); do [ "$(c V 29734 getbestblockhash 2>/dev/null)" = "$H5000" ] && break; sleep 0.25; done
    echo "    elapsed after addnode: $(python3 -I -c "import sys,time; print('%.1f s' % (time.time()-float(sys.argv[1])))" $t0)"
    sleep 3
    summary V 29734 "V after meeting the honest node (60 s max)"
    if [ "$label" = new ]; then
        check "[$label] V on honest 5000" is "$(c V 29734 getbestblockhash)" "$H5000"
        check "[$label] V fake branch invalid" is "$(status_of V 29734 $F4999)" "4999:invalid"
        check "[$label] V done syncing" is "$(field V 29734 initialblockdownload)" False
        check "[$label] V no warning" is "$(field V 29734 warnings)" ""
        check "[$label] honest N did not punish V" is "$(grep -c Misbehaving $T/N1/debug.log)" 0
        check "[$label] V still connected to N" is "$(c N1 29732 getconnectioncount)" 1
        check "[$label] V no assertion (-checkblockindex=1)" is "$(grep -c Assertion $T/V/debug.log)" 0
    else
        check "[$label] control: 0.21.4.1 stays on the fake branch" is "$(c V 29734 getbestblockhash)" "$F4999"
        check "[$label] control: honest N disconnected V for the fake chain" grep -q "bad-fork-prior-to-checkpoint" "$T/N1/debug.log"
    fi
    echo "    -- N's log about V:"; grep -E "Misbehaving|bad-fork|disconnecting" "$T/N1/debug.log" | tail -3 | cut -c1-160
    echo "    -- V's log:"; grep -E "initial getheaders|EnforceCheckpoints|Leaving InitialBlockDownload|Disconnecting outbound" "$T/V/debug.log" | tail -6 | cut -c1-200
    stopnode V 29734; stopnode N1 29732; stopnode X 29730
    rm -rf "$T/V-$label"; cp -a "$T/V" "$T/V-$label"
}
run new "$NEW"
run old "$OLD"
echo; echo "p2p.sh: $FAILS failed"
exit $FAILS
