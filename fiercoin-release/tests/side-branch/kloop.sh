#!/bin/bash
# Repeat: start the stuck data dir, kill -9 right after the rewind starts, restart (foreground) and
# record whether it comes up. Keeps the data dir of the first failure as KF-<n>.
set -u
. "$(dirname "$0")/env.sh"
N=${1:-20}; fails=0
for i in $(seq 1 $N); do
  d=$(python3 -I -c "print([0,0.001,0.002,0.003][$i % 4])")
  fresh Vstuck KL
  "$NEW" -datadir="$T/KL" -rpcport=29719 $COMMON -connect=0 -listen=0 -checkblockindex=1 -daemon=0 >/dev/null 2>&1 &
  pid=$!
  for _ in $(seq 1 4000); do grep -q "EnforceCheckpoints: the active chain leaves" "$T/KL/debug.log" 2>/dev/null && break; sleep 0.001; done
  sleep $d; kill -9 $pid; wait $pid 2>/dev/null; rm -f $T/KL/fiercoind.pid
  after=$(sed -n '/the active chain leaves/,$p' $T/KL/debug.log | wc -l)
  cp -a $T/KL $T/KL-before
  "$NEW" -datadir="$T/KL" -rpcport=29719 $COMMON -connect=0 -listen=0 -checkblockindex=1 -daemon=0 > $T/KL.out 2> $T/KL.err &
  pid=$!; ok=0
  for _ in $(seq 1 120); do c KL 29719 getblockcount >/dev/null 2>&1 && { ok=1; break; }; kill -0 $pid 2>/dev/null || break; sleep 0.5; done
  if [ $ok = 1 ]; then
    echo "$i (+$d s, $after lines after the rewind line): ok blocks=$(c KL 29719 getblockcount)"
    c KL 29719 stop >/dev/null; wait $pid
  else
    fails=$((fails+1))
    echo "$i (+$d s, $after lines): FAILED alive=$(kill -0 $pid 2>/dev/null && echo yes || echo no) stderr=$(tr '\n' ' ' < $T/KL.err | cut -c1-300)"
    if kill -0 $pid 2>/dev/null; then
      (command -v gdb >/dev/null && gdb -p $pid -batch -ex 'thread apply all bt 12' 2>/dev/null | grep -E '^#|^Thread' | head -80) > $T/KL-stack.txt
      for t in /proc/$pid/task/*; do echo "$t $(cat $t/comm) $(cat $t/wchan 2>/dev/null)"; done >> $T/KL-stack.txt
      kill -9 $pid; wait $pid 2>/dev/null
    fi
    rm -rf $T/KF-$i; cp -a $T/KL-before $T/KF-$i; cp $T/KL/debug.log $T/KF-$i.debug.log
    [ $fails -ge 2 ] && break
  fi
  rm -rf $T/KL-before
done
echo "kloop: $fails failures in $i runs"
