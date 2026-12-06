#!/bin/bash
# Peers that show the checkpointed headers and then hold the blocks they are asked for (stallpeer.py)
# must not slow down a node's sync, and must not stop the recovery of a node fooled by a fake branch.
#  A  a new node with an honest outbound peer, and 8 such peers connecting in: as fast as without them;
#     they are asked for no block below the checkpoint (0.21.4.1 never asks them either)
#  B  the same with 4 peers that each send one block every 1.5 s
#  C  a node fooled by its only outbound peer, with 8 such peers connecting in: they show it the
#     checkpoint, and it asks them for the blocks; then an honest peer is added. The blocks they hold
#     go to the honest peer within 30 s, not after many minutes
#  D  the same with 2 such peers, and the honest node connecting in instead
#  E  a new node whose only outbound peer shows headers up to 4000 and then nothing more, and sends no
#     block; an honest node connects in. The node waits a minute for its outbound peer, then syncs
#     from the honest one
#  F  the same with an outbound peer that shows nothing at all: the node syncs from the honest one at
#     once. The control: 0.21.4.1 stays stuck
# Ports 29770-29776.
cd "$(dirname "$0")"
. ./env.sh
HALL=$WORK/honest-headers-0-5000.hex
mstart=; elapsed() { echo $(( $(date +%s) - mstart )); }
# reach <name> <rpcport> <height> <timeout>: wait until the node has that many blocks; prints seconds or --
reach() { local n=$1 r=$2 h=$3 s=$4; mstart=$(date +%s); for _ in $(seq 1 $((s*4))); do [ "$(c $n $r getblockcount 2>/dev/null)" -ge "$h" ] 2>/dev/null && { elapsed; return 0; }; sleep 0.25; done; echo "--"; return 1; }
le() { [ "$1" != "--" ] && [ "$1" -le "$2" ]; }
ge() { [ "$1" != "--" ] && [ "$1" -ge "$2" ]; }
is() { [ "$1" = "$2" ] || { echo "      (got '$1', want '$2')"; return 1; }; }
asked() { sed -n 's/.*blocks_asked=\([0-9]*\).*/\1/p' "$1" | tail -1; }
startpeers() { # startpeers <log name> <k> <mode> <seconds>: stalling peers connecting in to V (port 29773)
  python3 -I ./stallpeer.py inbound 127.0.0.1 29773 "$HALL" --k "$2" --mode "$3" --blocks "$T/SH:29770" --reconnect \
    --seconds "$4" --log "$T/$1.peers.log" > "$T/$1.peers.out" 2>&1 &
  PEERS=$!
}
stoppeers() { kill -INT $PEERS 2>/dev/null; wait $PEERS 2>/dev/null; cat "$T/$1.peers.out"; }

echo "### the honest node, and its headers for the stalling peers"
fresh N SH
node SH "$OLD" 29770 -connect=0 -listen=1 -bind=127.0.0.1 -port=29771 || exit 1
[ -s "$HALL" ] && [ "$(wc -l < "$HALL")" = 5001 ] || python3 -I ./stallpeer.py headers "$T/SH" 29770 "$HALL"

vnew() { # vnew <name> <binary> <connect> [args]: a new node with an empty data dir
  local n=$1 b=$2 to=$3; shift 3; rm -rf "$T/$n"
  node $n "$b" 29772 -connect="$to" -listen=1 -bind=127.0.0.1 -port=29773 -discover=0 -debug=net "$@"
}

echo "### A. a new node, an honest outbound peer, 8 stalling peers connecting in"
vnew SA0 "$NEW" 127.0.0.1:29771 || exit 1
BASE=$(reach SA0 29772 5000 300); echo "    without stalling peers: 5000 after ${BASE}s"
stopnode SA0 29772
[ "$BASE" = "--" ] && { echo "FAIL  A the node does not sync even without stalling peers"; exit 1; }
SLOW=$((BASE * 2 + 10))
vnew SA "$NEW" 127.0.0.1:29771 || exit 1
for _ in $(seq 1 40); do [ "$(field SA 29772 headers)" -ge 1 ] 2>/dev/null && break; sleep 0.25; done
startpeers SA 8 stall 120
t=$(reach SA 29772 5000 120); echo "    with 8 stalling peers: 5000 after ${t}s"
check "A syncs as fast (at most ${SLOW}s)" le "$t" "$SLOW"
check "A left the initial download" is "$(field SA 29772 initialblockdownload)" False
stoppeers SA
check "A the stalling peers were asked for no block" is "$(asked "$T/SA.peers.out")" 0
stopnode SA 29772

echo "### B. the same with 4 peers that send one block every 1.5 s"
vnew SB "$NEW" 127.0.0.1:29771 || exit 1
for _ in $(seq 1 40); do [ "$(field SB 29772 headers)" -ge 1 ] 2>/dev/null && break; sleep 0.25; done
startpeers SB 4 drip 120
t=$(reach SB 29772 5000 120); echo "    with 4 slow peers: 5000 after ${t}s"
check "B syncs as fast (at most ${SLOW}s)" le "$t" "$SLOW"
stoppeers SB
check "B the slow peers were asked for no block" is "$(asked "$T/SB.peers.out")" 0
stopnode SB 29772

fooled() { # fooled <name> <k>: a node fooled by its only outbound peer, k stalling peers connecting in
  local n=$1 k=$2
  fresh Vnopin SX; fresh Vnopin $n
  node SX "$OLD" 29774 -connect=0 -listen=1 -bind=127.0.0.1 -port=29775 || return 1
  node $n "$NEW" 29772 -connect=127.0.0.1:29775 -listen=1 -bind=127.0.0.1 -port=29773 -discover=0 -debug=net || return 1
  for _ in $(seq 1 40); do [ "$(c $n 29772 getconnectioncount)" -ge 1 ] && break; sleep 0.25; done
  is "$(c $n 29772 getbestblockhash)" "$F4999" || return 1
  startpeers $n "$k" stall 400
  waittip $n 29772 "$H4989" 60      # it learned the checkpoint from them and left the fake branch
}
fooled_end() { # fooled_end <name>
  check "$1 on the honest chain" is "$(c $1 29772 getbestblockhash)" "$H5000"
  check "$1 fake branch invalid" is "$(status_of $1 29772 "$F4999")" "4999:invalid"
  stoppeers $1
  check "$1 the stalling peers were asked for blocks and timed out after 30 s" grep -q 'asked because it showed the checkpointed chain; disconnecting' "$T/$1/debug.log"
  stopnode $1 29772; stopnode SX 29774
}

echo "### C. a fooled node, 8 stalling peers connecting in, then an honest outbound peer"
if fooled SC 8; then
  sleep 10
  c SC 29772 addnode 127.0.0.1:29771 onetry
  t=$(reach SC 29772 5000 300); echo "    5000 after ${t}s from meeting the honest peer"
  check "C on block 5000 within 60 s" le "$t" 60
  fooled_end SC
else
  echo "FAIL  C setup: the fooled node did not leave the fake branch"; FAILS=$((FAILS+1)); kill -INT $PEERS 2>/dev/null; stopnode SC 29772; stopnode SX 29774
fi

echo "### D. a fooled node, 2 stalling peers connecting in, then the honest node connecting in"
if fooled SD 2; then
  sleep 10
  c SH 29770 addnode 127.0.0.1:29773 onetry
  t=$(reach SD 29772 5000 400); echo "    5000 after ${t}s from the honest node connecting in"
  check "D on block 5000 within 120 s" le "$t" 120
  fooled_end SD
else
  echo "FAIL  D setup: the fooled node did not leave the fake branch"; FAILS=$((FAILS+1)); kill -INT $PEERS 2>/dev/null; stopnode SD 29772; stopnode SX 29774
fi

grace() { # grace <name> <binary> <upto> <timeout>: a new node whose only outbound peer shows headers up to <upto>
  local n=$1 b=$2 upto=$3 s=$4
  python3 -I ./stallpeer.py outbound 29776 "$HALL" --upto "$upto" --seconds $((s + 30)) --log "$T/$n.peers.log" > "$T/$n.peers.out" 2>&1 &
  PEERS=$!
  sleep 1
  vnew $n "$b" 127.0.0.1:29776 || return 1
  for _ in $(seq 1 40); do [ "$(c $n 29772 getconnectioncount)" -ge 1 ] && break; sleep 0.25; done
  c SH 29770 addnode 127.0.0.1:29773 onetry
  t=$(reach $n 29772 5000 "$s"); echo "    5000 after ${t}s from the honest node connecting in"
}

echo "### E. a new node whose outbound peer shows headers up to 4000, then nothing; the honest node connects in"
grace SE "$NEW" 4000 240
check "E on block 5000 within $((120 + BASE)) s" le "$t" $((120 + BASE))
check "E it waited about a minute for its outbound peer first" ge "$t" 50
stoppeers SE; stopnode SE 29772

echo "### F. the same with an outbound peer that shows nothing"
grace SF "$NEW" 0 240
check "F on block 5000 as fast as a normal sync (at most ${SLOW}s)" le "$t" "$SLOW"
stoppeers SF; stopnode SF 29772
grace SF-old "$OLD" 0 150
check "F control: 0.21.4.1 is still not on block 5000 after 150 s" is "$t" "--"
stoppeers SF-old; stopnode SF-old 29772

stopnode SH 29770
echo; echo "stall.sh: $FAILS failed"
exit $FAILS
