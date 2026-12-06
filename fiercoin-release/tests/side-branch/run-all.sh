#!/bin/bash
# Runs every side-branch test against $NEW and prints one line per script. Needs the fixtures
# (fixtures.sh) and root for outbound.sh (it adds an address to the loopback interface).
cd "$(dirname "$0")"
. ./env.sh
echo "build under test: $NEW ($($NEW -version | head -1))"
failed=0
for s in tests p2p unlinked inbound outbound warning stall; do
  ./$s.sh > "$WORK/$s.log" 2>&1
  p=$(grep -c '^PASS' "$WORK/$s.log"); f=$(grep -c '^FAIL' "$WORK/$s.log")
  echo "$s: $p passed, $f failed (log: $WORK/$s.log)"
  failed=$((failed + f))
done
./kloop.sh 24 > "$WORK/kloop.log" 2>&1
echo "kloop: $(tail -1 "$WORK/kloop.log")"
grep -q ' 0 failures' "$WORK/kloop.log" || failed=$((failed + 1))
echo "all: $failed failed"
exit $failed
