#!/bin/bash
# FierCoin 0.21.4.2: validation-path tests without P2P (submitheader/submitblock), upgrade, downgrade,
# reindex and crash tests. Fixtures (built from the real chain with 0.21.4.1):
#   VB      honest blocks 0..4989
#   Vnopin  VB + 10 fake blocks 4990..4999 (more work than honest 0..5000), no checkpoint header
#   Vstuck  Vnopin + honest headers 4990..5000: the state 0.21.4.1 stays stuck in
# Ports 29700-29729.
set -u
. "$(dirname "$0")/env.sh"
asserts() { grep -c "Assertion" "$T/$1/debug.log" 2>/dev/null || true; }
noasserts() { [ "$(asserts $1)" = 0 ]; }
is() { [ "$1" = "$2" ] || { echo "      (got '$1', want '$2')"; return 1; }; }
has() { grep -q -- "$2" <<<"$1" || { echo "      (got '$1', want it to contain '$2')"; return 1; }; }

echo "### U0 (control): the stuck data dir under 0.21.4.1 stays on the fake branch"
fresh Vstuck U0
node U0 "$OLD" 29700 -connect=0 -listen=0 || exit 1
check "U0 0.21.4.1 stays on fake 4999" is "$(c U0 29700 getbestblockhash)" "$F4999"
stopnode U0 29700

echo "### U1: the stuck data dir started with 0.21.4.2, no peers"
fresh Vstuck U1
node U1 "$NEW" 29701 -connect=0 -listen=0 -checkblockindex=1 || exit 1
summary U1 29701 "U1 right after start"
check "U1 moved off the fake branch to honest 4989" is "$(c U1 29701 getbestblockhash)" "$H4989"
check "U1 headers = 5000" is "$(field U1 29701 headers)" 5000
check "U1 fake 4999 is invalid" is "$(status_of U1 29701 $F4999)" "4999:invalid"
check "U1 checkpoint 5000 is headers-only (never marked)" is "$(status_of U1 29701 $H5000)" "5000:headers-only"
check "U1 still syncing (gate)" is "$(field U1 29701 initialblockdownload)" True
check "U1 no warning" is "$(field U1 29701 warnings)" ""
check "U1 logged the rewind" grep -q "EnforceCheckpoints: the active chain leaves checkpoint 5000 at height 4989: disconnecting 10 block" "$T/U1/debug.log"
stopnode U1 29701
node U1 "$NEW" 29701 -connect=0 -listen=0 -checkblockindex=1 || exit 1
check "U1 after a restart: still at 4989" is "$(c U1 29701 getbestblockhash)" "$H4989"
check "U1 after a restart: fake still invalid" is "$(status_of U1 29701 $F4999)" "4999:invalid"
check "U1 after a restart: no warning" is "$(field U1 29701 warnings)" ""
check "U1 no assertion" noasserts U1
stopnode U1 29701

echo "### DOWNGRADE: the recovered U1 data dir under 0.21.4.1"
fresh U1 DG
node DG "$OLD" 29702 -connect=0 -listen=0 || exit 1
check "DG 0.21.4.1 stays recovered at 4989" is "$(c DG 29702 getbestblockhash)" "$H4989"
check "DG fake still invalid" is "$(status_of DG 29702 $F4999)" "4999:invalid"
stopnode DG 29702

echo "### T4: fooled without the checkpoint header; honest headers, then honest blocks arrive"
fresh Vnopin T4
node T4 "$NEW" 29703 -connect=0 -listen=0 -checkblockindex=1 || exit 1
check "T4 starts on fake 4999" is "$(c T4 29703 getbestblockhash)" "$F4999"
check "T4 counts as syncing (gate)" is "$(field T4 29703 initialblockdownload)" True
sed -n '491,501p' "$HHDR" | while read -r h; do r=$(c T4 29703 submitheader "$h" 2>&1); [ -n "$r" ] && echo "      submitheader: $r"; done
summary T4 29703 "T4 after honest headers 4990..5000"
check "T4 rewound to honest 4989" is "$(c T4 29703 getbestblockhash)" "$H4989"
check "T4 fake invalid" is "$(status_of T4 29703 $F4999)" "4999:invalid"
check "T4 5000 headers-only" is "$(status_of T4 29703 $H5000)" "5000:headers-only"
sed -n '491,501p' "$HBLK" | while read -r b; do r=$(c T4 29703 submitblock "$b" 2>&1); [ -n "$r" ] && echo "      submitblock: $r"; done
summary T4 29703 "T4 after honest blocks 4990..5000"
check "T4 on honest 5000" is "$(c T4 29703 getbestblockhash)" "$H5000"
check "T4 done syncing" is "$(field T4 29703 initialblockdownload)" False
check "T4 no warning" is "$(field T4 29703 warnings)" ""
check "T4 fake block 4999 offered again: duplicate-invalid" has "$(c T4 29703 submitblock "$(sed -n '10p' $FAKE)" 2>&1)" "duplicate-invalid"
check "T4 fake header 4990 offered again: refused" has "$(c T4 29703 submitheader "$(sed -n '1p' $FAKE | cut -c1-160)" 2>&1)" "duplicate"
c T4 29703 reconsiderblock "$F4990"
check "T4 reconsiderblock fake 4990: tip stays 5000" is "$(c T4 29703 getbestblockhash)" "$H5000"
check "T4 reconsiderblock fake 4990: fake stays invalid" is "$(status_of T4 29703 $F4999)" "4999:invalid"
check "T4 reconsiderblock logged 'stay invalid'" grep -q "off the chain of checkpoint 5000 stay invalid" "$T/T4/debug.log"
c T4 29703 preciousblock "$F4999" >/dev/null 2>&1
check "T4 preciousblock fake 4999: tip stays 5000" is "$(c T4 29703 getbestblockhash)" "$H5000"
echo "    invalidateblock 5000 (the checkpoint itself), then reconsiderblock 5000"
c T4 29703 invalidateblock "$H5000"
check "T4 invalidateblock 5000: tip 4999 honest" is "$(c T4 29703 getblockcount)" 4999
check "T4 invalidateblock 5000: fake still invalid" is "$(status_of T4 29703 $F4999)" "4999:invalid"
c T4 29703 reconsiderblock "$H5000"
check "T4 reconsiderblock 5000: back on 5000" is "$(c T4 29703 getbestblockhash)" "$H5000"
check "T4 reconsiderblock 5000: fake still invalid" is "$(status_of T4 29703 $F4999)" "4999:invalid"
stopnode T4 29703
node T4 "$NEW" 29703 -connect=0 -listen=0 -checkblockindex=1 || exit 1
check "T4 after a restart: on 5000" is "$(c T4 29703 getbestblockhash)" "$H5000"
check "T4 after a restart: no warning" is "$(field T4 29703 warnings)" ""
check "T4 no assertion" noasserts T4
stopnode T4 29703

echo "### PNB: the checkpoint arrives inside a full block (honest blocks 4990..4999, then block 5000)"
fresh Vnopin PNB
node PNB "$NEW" 29704 -connect=0 -listen=0 -checkblockindex=1 || exit 1
sed -n '491,500p' "$HBLK" | while read -r b; do r=$(c PNB 29704 submitblock "$b" 2>&1); [ "$r" != "inconclusive" ] && echo "      submitblock: $r"; done
check "PNB honest 4990..4999 stored, fake still active (less work)" is "$(c PNB 29704 getbestblockhash)" "$F4999"
r=$(c PNB 29704 submitblock "$(sed -n '501p' "$HBLK")" 2>&1)
check "PNB block 5000 accepted" is "$r" ""
check "PNB on honest 5000" is "$(c PNB 29704 getbestblockhash)" "$H5000"
check "PNB fake invalid" is "$(status_of PNB 29704 $F4999)" "4999:invalid"
check "PNB done syncing" is "$(field PNB 29704 initialblockdownload)" False
check "PNB no assertion" noasserts PNB
stopnode PNB 29704

echo "### HDR: fake headers only, then the honest headers with the checkpoint, then the fake block"
fresh VB HDR
node HDR "$NEW" 29705 -connect=0 -listen=0 -checkblockindex=1 -minimumchainwork=0 || exit 1
sed -n '1,10p' "$FAKE" | while read -r b; do r=$(c HDR 29705 submitheader "${b:0:160}" 2>&1); [ -n "$r" ] && echo "      submitheader fake: $r"; done
check "HDR headers = fake 4999" is "$(field HDR 29705 headers)" 4999
sed -n '491,501p' "$HHDR" | while read -r h; do r=$(c HDR 29705 submitheader "$h" 2>&1); [ -n "$r" ] && echo "      submitheader: $r"; done
check "HDR headers = 5000" is "$(field HDR 29705 headers)" 5000
check "HDR fake headers marked invalid" is "$(status_of HDR 29705 $F4999)" "4999:invalid"
check "HDR fake block 4990 refused" has "$(c HDR 29705 submitblock "$(sed -n '1p' $FAKE)" 2>&1)" "duplicate-invalid"
check "HDR fake block 4990 not stored" bash -c "! $CLI -datadir=$T/HDR -rpcport=29705 getblock $F4990 0 >/dev/null 2>&1"
check "HDR no assertion" noasserts HDR
stopnode HDR 29705

echo "### T3 (control): -checkpoints=0 keeps the old, vulnerable behaviour"
fresh Vnopin T3
node T3 "$NEW" 29706 -connect=0 -listen=0 -checkpoints=0 || exit 1
sed -n '491,501p' "$HHDR" | while read -r h; do c T3 29706 submitheader "$h" >/dev/null 2>&1; done
check "T3 -checkpoints=0 stays on fake 4999" is "$(c T3 29706 getbestblockhash)" "$F4999"
check "T3 logged no EnforceCheckpoints run" bash -c "! grep -q 'EnforceCheckpoints:' $T/T3/debug.log"
stopnode T3 29706

echo "### R1: -reindex of the recovered T4 data dir (the marks are rebuilt by the startup pass)"
fresh T4 R1
node R1 "$NEW" 29707 -connect=0 -listen=0 -reindex -checkblockindex=1 || exit 1
waitcount R1 29707 5000 180; sleep 2
check "R1 after -reindex: on 5000" is "$(c R1 29707 getbestblockhash)" "$H5000"
check "R1 after -reindex: fake invalid" is "$(status_of R1 29707 $F4999)" "4999:invalid"
check "R1 no assertion" noasserts R1
stopnode R1 29707

echo "### R2: -reindex-chainstate of the stuck data dir (empty active chain during the pass)"
fresh Vstuck R2
node R2 "$NEW" 29708 -connect=0 -listen=0 -reindex-chainstate -checkblockindex=1 || exit 1
waitcount R2 29708 4989 180; sleep 2
check "R2 after -reindex-chainstate: on 4989" is "$(c R2 29708 getbestblockhash)" "$H4989"
check "R2 after -reindex-chainstate: fake invalid" is "$(status_of R2 29708 $F4999)" "4999:invalid"
check "R2 no assertion" noasserts R2
stopnode R2 29708

echo "### K: kill -9 at moments around the startup rewind, then restart with -checkblockindex=1"
for d in 0 0.002 0.005 0.01 0.02 0.05 0.2 1.0; do
  fresh Vstuck K
  "$NEW" -datadir="$T/K" -rpcport=29709 $COMMON -connect=0 -listen=0 -checkblockindex=1 -daemon=0 >/dev/null 2>&1 &
  pid=$!
  for _ in $(seq 1 4000); do grep -q "EnforceCheckpoints: the active chain leaves" "$T/K/debug.log" 2>/dev/null && break; sleep 0.001; done
  sleep $d; kill -9 $pid 2>/dev/null; wait $pid 2>/dev/null; rm -f "$T/K/fiercoind.pid"
  where=$(grep -c "marked .* block index entries" "$T/K/debug.log")
  node K "$NEW" 29709 -connect=0 -listen=0 -checkblockindex=1 || { echo "FAIL  K(+$d s) did not start: $(tail -2 $T/K/debug.log)"; FAILS=$((FAILS+1)); continue; }
  check "K(kill +$d s, rewind finished before kill: $where): restarts on 4989, fake invalid, no assertion" \
    bash -c "[ \"\$($CLI -datadir=$T/K -rpcport=29709 getbestblockhash)\" = $H4989 ] && [ \$(grep -c Assertion $T/K/debug.log) = 0 ]"
  check "K(kill +$d s): fake invalid" is "$(status_of K 29709 $F4999)" "4999:invalid"
  stopnode K 29709
done

H4980=$(hdrhash "$(sed -n '481p' "$HHDR")"); H4981=$(hdrhash "$(sed -n '482p' "$HHDR")")
alive() { c $1 $2 getblockcount >/dev/null 2>&1; }

echo "### C1: reconsiderblock on an honest node with -checkblockindex=1 (invalidateblock 4980, reconsiderblock 4981)"
fresh R C1
node C1 "$NEW" 29720 -connect=0 -listen=0 -checkblockindex=1 || exit 1
c1tip=$(c C1 29720 getbestblockhash)
c C1 29720 invalidateblock $H4980; c C1 29720 reconsiderblock $H4981; sleep 2
check "C1 still running" alive C1 29720
check "C1 back on its tip" is "$(c C1 29720 getbestblockhash)" "$c1tip"
check "C1 no assertion" noasserts C1
stopnode C1 29720

echo "### C2: the same on a repaired node (fake 4990..4999 marked; reconsiderblock 4990)"
fresh Vnopin C2
node C2 "$NEW" 29721 -connect=0 -listen=0 -checkblockindex=1 || exit 1
for h in $(sed -n '491,501p' "$HHDR"); do c C2 29721 submitheader $h; done
for b in $(sed -n '491,501p' "$HBLK"); do c C2 29721 submitblock $b >/dev/null; done
waittip C2 29721 "$H5000" 60
c C2 29721 invalidateblock $H4980; c C2 29721 reconsiderblock $H4990; sleep 2
check "C2 still running" alive C2 29721
check "C2 back on 5000" is "$(c C2 29721 getbestblockhash)" "$H5000"
check "C2 fake 4999 still invalid" is "$(status_of C2 29721 $F4999)" "4999:invalid"
check "C2 no assertion" noasserts C2
stopnode C2 29721

echo "### C3: the coins on disk sit on the marked fake tip; a start with -checkpoints=0, then a normal start"
fresh Vnopin C3
node C3 "$NEW" 29722 -connect=0 -listen=0 || exit 1
for h in $(sed -n '491,501p' "$HHDR"); do c C3 29722 submitheader $h; done
waittip C3 29722 "$H4989" 60
stopnode C3 29722
rm -rf "$T/C3/chainstate"; cp -a "$T/Vnopin/chainstate" "$T/C3/chainstate"
if node C3 "$NEW" 29722 -connect=0 -listen=0 -checkpoints=0; then
  check "C3 -checkpoints=0: starts, on the fake 4999 it was left on" is "$(c C3 29722 getbestblockhash)" "$F4999"
  stopnode C3 29722
else
  echo "FAIL  C3 -checkpoints=0: does not start: $(tail -1 "$T/C3/debug.log")"; FAILS=$((FAILS+1))
fi
check "C3 -checkpoints=0: no assertion" noasserts C3
node C3 "$NEW" 29722 -connect=0 -listen=0 -checkblockindex=1 || exit 1
check "C3 normal start: moved off to 4989" is "$(c C3 29722 getbestblockhash)" "$H4989"
check "C3 normal start: fake 4999 invalid" is "$(status_of C3 29722 $F4999)" "4999:invalid"
stopnode C3 29722

echo; echo "tests.sh: $FAILS failed"
exit $FAILS
