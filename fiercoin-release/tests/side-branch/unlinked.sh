#!/bin/bash
# FierCoin 0.21.4.2: a fake block arrives before its honest parent's data (normal with parallel block
# download). The checkpoint header then marks the fake block while it waits in m_blocks_unlinked; when
# the parent's data arrives, the node must stay consistent (-checkblockindex=1 aborted on the first
# draft). Start: honest blocks 0..4988 (S-4988). Ports 29740-29741.
set -u
. "$(dirname "$0")/env.sh"
is() { [ "$1" = "$2" ] || { echo "      (got '$1', want '$2')"; return 1; }; }
for cbi in 1 0; do
  fresh S-4988 S2
  "$NEW" -datadir=$T/S2 -rpcport=29740 $COMMON -connect=0 -listen=0 -checkblockindex=$cbi -daemon=0 >$T/S2.out 2>$T/S2.err &
  pid=$!
  for _ in $(seq 1 240); do c S2 29740 getblockcount >/dev/null 2>&1 && break; sleep 0.5; done
  c S2 29740 submitheader "$(sed -n '490p' $HHDR)"                                          # honest header 4989
  sed -n '1,10p' "$FAKE" | while read -r b; do c S2 29740 submitheader "${b:0:160}" >/dev/null 2>&1; done   # fake headers 4990..4999
  r=$(c S2 29740 submitblock "$(sed -n '1p' $FAKE)" 2>&1); echo "    fake block 4990 (parent has no data yet): ${r:-accepted}"
  sed -n '491,501p' "$HHDR" | while read -r h; do c S2 29740 submitheader "$h" >/dev/null 2>&1; done        # honest headers 4990..5000: the checkpoint
  check "[cbi=$cbi] fake marked invalid while waiting for its parent" is "$(status_of S2 29740 $F4999)" "4999:invalid"
  r=$(c S2 29740 submitblock "$(sed -n '490p' $HBLK)" 2>&1); echo "    honest block 4989: ${r:-accepted}"
  sleep 2
  check "[cbi=$cbi] node still running after the parent's data arrived" kill -0 $pid
  check "[cbi=$cbi] tip honest 4989" is "$(c S2 29740 getbestblockhash 2>&1)" "$H4989"
  sed -n '491,501p' "$HBLK" | while read -r b; do c S2 29740 submitblock "$b" >/dev/null 2>&1; done
  check "[cbi=$cbi] then honest blocks 4990..5000: tip 5000" is "$(c S2 29740 getbestblockhash 2>&1)" "$H5000"
  check "[cbi=$cbi] fake still invalid" is "$(status_of S2 29740 $F4999)" "4999:invalid"
  c S2 29740 stop >/dev/null 2>&1; wait $pid; rc=$?
  check "[cbi=$cbi] clean exit" is "$rc" 0
  # restart: LoadBlockIndex rebuilds m_blocks_unlinked and the candidates from disk
  "$NEW" -datadir=$T/S2 -rpcport=29740 $COMMON -connect=0 -listen=0 -checkblockindex=1 -daemon=0 >>$T/S2.out 2>>$T/S2.err &
  pid=$!
  for _ in $(seq 1 240); do c S2 29740 getblockcount >/dev/null 2>&1 && break; sleep 0.5; done
  check "[cbi=$cbi] after a restart (-checkblockindex=1): tip 5000" is "$(c S2 29740 getbestblockhash 2>&1)" "$H5000"
  c S2 29740 stop >/dev/null 2>&1; wait $pid; rc=$?
  check "[cbi=$cbi] clean exit after restart" is "$rc" 0
  grep -q Assertion $T/S2.err && { echo "      stderr: $(tr '\n' ' ' < $T/S2.err | cut -c1-300)"; }
done
echo; echo "unlinked.sh: $FAILS failed"
exit $FAILS
