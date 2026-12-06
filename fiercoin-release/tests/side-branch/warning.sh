#!/bin/bash
# FierCoin 0.21.4.2: no false "We do not appear to fully agree with our peers" warning after a node
# leaves a heavy fake branch. Uses the 32-block fake branch 4968..4999 (fixtures/fake-4968-4999.hex),
# whose work is well above honest 5001 + 6 blocks, so 0.21.4.1 shows the warning (control).
# Ports 29725-29729.
set -u
. "$(dirname "$0")/env.sh"
is() { [ "$1" = "$2" ] || { echo "      (got '$1', want '$2')"; return 1; }; }
FAKE2=$HERE/fake-4968-4999.hex
[ "$(wc -l < $FAKE2)" = 32 ] || { echo "fake-4968-4999.hex not complete"; exit 1; }
B5001=$WORK/honest-block-5001.hex
if [ ! -s "$B5001" ]; then
  fresh R RW; node RW "$OLD" 29725 -connect=0 -listen=0 || exit 1
  c RW 29725 getblock "$H5001" 0 > "$B5001"; stopnode RW 29725
fi
F2TIP=$(hdrhash "$(sed -n '32p' $FAKE2)")
F2ROOT=$(hdrhash "$(sed -n '1p' $FAKE2)")

echo "### fixture: honest 0..4989, then the 32 fake blocks 4968..4999 under 0.21.4.1 (no checkpoint header)"
fresh VB W2
node W2 "$OLD" 29726 -connect=0 -listen=0 || exit 1
while read -r b; do r=$(c W2 29726 submitblock "$b" 2>&1); [ -z "$r" ] || echo "      submitblock: $r"; done < $FAKE2
check "W2 0.21.4.1 is on the heavy fake branch" is "$(c W2 29726 getbestblockhash)" "$F2TIP"
stopnode W2 29726

echo "### 0.21.4.2: the checkpoint arrives, the node recovers, restarts, gets block 5001"
fresh W2 W3
node W3 "$NEW" 29727 -connect=0 -listen=0 -checkblockindex=1 || exit 1
sed -n '491,501p' "$HHDR" | while read -r h; do r=$(c W3 29727 submitheader "$h" 2>&1); [ -n "$r" ] && echo "      submitheader: $r"; done
check "W3 rewound 32 blocks, back on honest 4989" is "$(c W3 29727 getbestblockhash)" "$H4989"
sed -n '491,501p' "$HBLK" | while read -r b; do c W3 29727 submitblock "$b" >/dev/null 2>&1; done
check "W3 on honest 5000" is "$(c W3 29727 getbestblockhash)" "$H5000"
check "W3 fake branch invalid" is "$(status_of W3 29727 $F2TIP)" "4999:invalid"
check "W3 no warning" is "$(field W3 29727 warnings)" ""
stopnode W3 29727
node W3 "$NEW" 29727 -connect=0 -listen=0 -checkblockindex=1 || exit 1
check "W3 after a restart: no warning" is "$(field W3 29727 warnings)" ""
r=$(c W3 29727 submitblock "$(cat $B5001)" 2>&1); check "W3 block 5001 accepted" is "$r" ""
check "W3 after block 5001: no warning" is "$(field W3 29727 warnings)" ""
check "W3 getnetworkinfo has no warning either" bash -c "! $CLI -datadir=$T/W3 -rpcport=29727 getnetworkinfo | grep -q 'fully agree'"
check "W3 no assertion" is "$(grep -c Assertion $T/W3/debug.log)" 0
stopnode W3 29727

echo "### control: the same recovered data dir under 0.21.4.1, restart, block 5001 again"
fresh W3 W4
node W4 "$OLD" 29728 -connect=0 -listen=0 || exit 1
c W4 29728 invalidateblock "$H5001" >/dev/null 2>&1; c W4 29728 reconsiderblock "$H5001" >/dev/null 2>&1
w=$(field W4 29728 warnings)
echo "    0.21.4.1 warnings: '$w'"
check "control: 0.21.4.1 shows the false warning (the fixture is heavy enough)" bash -c "grep -q 'fully agree' <<<\"$w\""
stopnode W4 29728
echo; echo "warning.sh: $FAILS failed"
exit $FAILS
