#!/bin/bash
# Peers that show the checkpointed headers and then hold the blocks they are asked for (stallpeer.py)
# must not slow down a node's sync, and must not stop the recovery of a node fooled by a fake branch.
#  A  a new node with an honest outbound peer, and 8 such peers connecting in: as fast as without them;
#     they are asked for no block below the checkpoint (0.21.4.1 never asks them either)
#  B  the same with 4 peers that each send one block every 1.5 s
#  C  a node fooled by its only outbound peer, with 8 such peers connecting in: they show it the
#     checkpoint, and it asks them for the blocks; then an honest peer is added. The blocks they hold
#     go to the honest peer at once
#  D  the same with 2 such peers, and the honest node connecting in instead: each holds them for 30 s
#     at most
#  E  a new node whose only outbound peer shows headers up to 4000 and then nothing more, and sends no
#     block; an honest node connects in. The node waits a minute for its outbound peer, then syncs
#     from the honest one
#  F  the same with an outbound peer that shows nothing at all: the node syncs from the honest one at
#     once. The control: 0.21.4.1 stays stuck
#  G  as C, with one peer that sends each block it is asked for 28 s later (so a timeout that restarts
#     with every block would never fire): the blocks go to the honest peer at once
#  H  a node stuck under 0.21.4.1 restarts with 0.21.4.2: a peer connects in first, shows the
#     checkpoint and sends each block 140 s after it is asked; the honest outbound peer answers a few
#     seconds later. Back on block 5000 within 30 s of the start
#  I  the node's only outbound (manual) peer shows the checkpointed headers but offers no NODE_WITNESS,
#     so it is never asked for a block: the node downloads from the honest node that connects in
#  J  the same with a pruned outbound peer (NODE_NETWORK_LIMITED)
#  K  as D, with 6 holding peers from one network group (11.1.x.x) and the honest node from another:
#     after the first of them times out, the others are passed over, so the honest node gets the blocks
#     about 30 s after the repair, not after 6 x 30 s. Needs root (addresses on the loopback)
# Ports 29770-29777.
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
startpeers() { # startpeers <log name> <k> <mode> <seconds> [stallpeer.py options]: peers connecting in to V (port 29773)
  local n=$1 k=$2 mode=$3 s=$4; shift 4
  python3 -I ./stallpeer.py inbound 127.0.0.1 29773 "$HALL" --k "$k" --mode "$mode" --blocks "$T/SH:29770" --reconnect \
    --seconds "$s" --log "$T/$n.peers.log" "$@" > "$T/$n.peers.out" 2>&1 &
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

fooled() { # fooled <name> <k> [<mode> [stallpeer.py options]]: a node fooled by its only outbound peer, k peers
  local n=$1 k=$2 mode=${3:-stall}   # connecting in that show it the checkpoint (default: they hold every block)
  shift 2; [ $# -gt 0 ] && shift
  fresh Vnopin SX; fresh Vnopin $n
  node SX "$OLD" 29774 -connect=0 -listen=1 -bind=127.0.0.1 -port=29775 || return 1
  node $n "$NEW" 29772 -connect=127.0.0.1:29775 -listen=1 -bind=127.0.0.1 -port=29773 -discover=0 -debug=net || return 1
  for _ in $(seq 1 40); do [ "$(c $n 29772 getconnectioncount)" -ge 1 ] && break; sleep 0.25; done
  is "$(c $n 29772 getbestblockhash)" "$F4999" || return 1
  startpeers $n "$k" "$mode" 400 "$@"
  waittip $n 29772 "$H4989" 60      # it learned the checkpoint from them and left the fake branch
}
fooled_end() { # fooled_end <name> <timeout|release>: how the blocks they were asked for reached another peer
  check "$1 on the honest chain" is "$(c $1 29772 getbestblockhash)" "$H5000"
  check "$1 fake branch invalid" is "$(status_of $1 29772 "$F4999")" "4999:invalid"
  stoppeers $1
  if [ "$2" = timeout ]; then
    check "$1 the peers were asked for blocks and timed out after 30 s" grep -q 'asked because it showed the checkpointed chain; disconnecting' "$T/$1/debug.log"
  else
    check "$1 the blocks they were asked for went to the honest outbound peer at once" grep -q 'A preferred peer now shows the checkpointed chain: asking it for the' "$T/$1/debug.log"
  fi
  stopnode $1 29772; stopnode SX 29774
}

echo "### C. a fooled node, 8 stalling peers connecting in, then an honest outbound peer"
if fooled SC 8; then
  sleep 10
  c SC 29772 addnode 127.0.0.1:29771 onetry
  t=$(reach SC 29772 5000 300); echo "    5000 after ${t}s from meeting the honest peer"
  check "C on block 5000 within 15 s" le "$t" 15
  fooled_end SC release
else
  echo "FAIL  C setup: the fooled node did not leave the fake branch"; FAILS=$((FAILS+1)); kill -INT $PEERS 2>/dev/null; stopnode SC 29772; stopnode SX 29774
fi

echo "### D. a fooled node, 2 stalling peers connecting in, then the honest node connecting in"
if fooled SD 2; then
  sleep 10
  c SH 29770 addnode 127.0.0.1:29773 onetry
  t=$(reach SD 29772 5000 400); echo "    5000 after ${t}s from the honest node connecting in"
  check "D on block 5000 within 120 s" le "$t" 120
  fooled_end SD timeout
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

echo "### G. as C, with one peer that sends each block it is asked for 28 s later"
if fooled SG 1 slow --interval 28; then
  sleep 10
  c SG 29772 addnode 127.0.0.1:29771 onetry
  t=$(reach SG 29772 5000 300); echo "    5000 after ${t}s from meeting the honest peer"
  check "G on block 5000 within 15 s" le "$t" 15
  fooled_end SG release
else
  echo "FAIL  G setup: the fooled node did not leave the fake branch"; FAILS=$((FAILS+1)); kill -INT $PEERS 2>/dev/null; stopnode SG 29772; stopnode SX 29774
fi

echo "### H. a stuck node restarts; a slow peer connects in first; the honest outbound peer answers a few seconds later"
fresh Vstuck SHV; rm -rf "$T/SH2"
node SHV "$NEW" 29772 -connect=127.0.0.1:29777 -listen=1 -bind=127.0.0.1 -port=29773 -discover=0 -debug=net || exit 1
hstart=$(date +%s)
startpeers SHV 1 slow 200 --interval 140 --first 5000
sleep 5
fresh N SH2
node SH2 "$OLD" 29776 -connect=0 -listen=1 -bind=127.0.0.1 -port=29777 || exit 1
t=$(reach SHV 29772 5000 300); [ "$t" != "--" ] && t=$(( $(date +%s) - hstart ))
echo "    5000 ${t}s after the start"
check "H on block 5000 within 30 s of the start" le "$t" 30
check "H on the honest chain" is "$(c SHV 29772 getbestblockhash)" "$H5000"
stoppeers SHV
stopnode SHV 29772; stopnode SH2 29776

unaskable() { # unaskable <name> <services>: the only outbound peer shows the checkpointed headers, offers <services>
  local n=$1 sv=$2
  python3 -I ./stallpeer.py outbound 29776 "$HALL" --services "$sv" --seconds 120 --log "$T/$n.peers.log" > "$T/$n.peers.out" 2>&1 &
  PEERS=$!
  sleep 1
  fresh Vstuck $n
  node $n "$NEW" 29772 -connect=127.0.0.1:29776 -listen=1 -bind=127.0.0.1 -port=29773 -discover=0 -debug=net || return 1
  for _ in $(seq 1 40); do [ "$(c $n 29772 getconnectioncount)" -ge 1 ] && break; sleep 0.25; done
  sleep 2
  c SH 29770 addnode 127.0.0.1:29773 onetry
  t=$(reach $n 29772 5000 90); echo "    5000 after ${t}s from the honest node connecting in"
}
echo "### I. the only outbound peer shows the checkpoint but offers no NODE_WITNESS; the honest node connects in"
unaskable SI 0x1
check "I on block 5000 within 15 s" le "$t" 15
stoppeers SI; stopnode SI 29772
echo "### J. the same with a pruned outbound peer"
unaskable SJ 0x1000408
check "J on block 5000 within 15 s" le "$t" 15
stoppeers SJ; stopnode SJ 29772

echo "### K. as D, with 6 holding peers from one network group and the honest node from another"
KIPS="11.1.0.1 11.1.0.2 11.1.0.3 11.1.0.4 11.1.0.5 11.1.0.6"
if python3 -I ./netutil.py alias-add $KIPS; then
  trap 'python3 -I ./netutil.py alias-del 6' EXIT
  if fooled SK 6 stall --sources "$(echo $KIPS | tr ' ' ,)"; then
    sleep 5
    c SH 29770 addnode 127.0.0.1:29773 onetry
    t=$(reach SK 29772 5000 300); echo "    5000 after ${t}s from the honest node connecting in"
    check "K on block 5000 within 45 s (6 x 30 s if they took turns)" le "$t" 45
    check "K only one of them was asked and timed out" is "$(grep -c 'asked because it showed the checkpointed chain; disconnecting' "$T/SK/debug.log")" 1
    fooled_end SK timeout
  else
    echo "FAIL  K setup: the fooled node did not leave the fake branch"; FAILS=$((FAILS+1)); kill -INT $PEERS 2>/dev/null; stopnode SK 29772; stopnode SX 29774
  fi
  python3 -I ./netutil.py alias-del 6; trap - EXIT
else
  echo "FAIL  K could not add the addresses (run as root)"; FAILS=$((FAILS+1))
fi

stopnode SH 29770
echo; echo "stall.sh: $FAILS failed"
exit $FAILS
