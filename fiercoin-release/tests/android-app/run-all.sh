#!/bin/bash
# Runs every Android app test and prints one line per test.
#
#   ./run-all.sh PUBLISHED.apk NEW.apk NEW-VERSION      (for example 0.21.4.4)
#
# PUBLISHED.apk is the app people have today (fiercoin-site/download/FierCoin-Android.apk on the
# website's branch). Run ./setup.sh once first. LIVE=1 also runs live.sh (needs the internet).
# The logs go to $WORK (default: ~/fiercoin-android-app-test).
OLD=$(realpath "${1:?usage: run-all.sh PUBLISHED.apk NEW.apk NEW-VERSION}") && NEW=$(realpath "${2:?}") || exit 2
NEWVER=${3:?}
cd "$(dirname "$0")" && . ./env.sh
mkdir -p "$WORK"
echo "published app: $OLD"
echo "new app:       $NEW ($(sha256sum "$NEW" | cut -d' ' -f1))"
failed=0; count=0
run() {   # run <name> <command...>
  local name=$1; shift
  "$@" >"$WORK/$name.log" 2>&1
  local code=$? p f
  # The shell tests mark a good check "PASS", check-apk.py marks it "ok".
  p=$(grep -cE '^(PASS|ok) ' "$WORK/$name.log"); f=$(grep -c '^FAIL' "$WORK/$name.log")
  if [ "$code" != 0 ] && [ "$f" = 0 ]; then
    echo "$name: could not run (exit code $code; log: $WORK/$name.log)"
  else
    echo "$name: $p passed, $f failed (log: $WORK/$name.log)"
  fi
  count=$((count + 1)); [ "$code" = 0 ] || failed=$((failed + 1))
}
run check-apk python3 ./check-apk.py "$NEW" "$NEWVER" --older-than "$OLD"
run compat ./compat.sh "$NEW"
run upgrade ./upgrade.sh "$OLD" "$NEW"
run restore ./restore.sh "$NEW"
run damaged ./damaged.sh "$NEW"
[ -n "${LIVE:-}" ] && run live ./live.sh "$NEW" "$OLD"
echo "all: $failed of $count tests failed"
exit $failed
