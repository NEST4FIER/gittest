#!/bin/bash
# Runs every Windows installer test and prints one line per test.
#
#   ./run-all.sh OLD-INSTALLER.exe NEW-INSTALLER.exe NEW-VERSION      (for example 0.21.4.4)
#
# OLD-INSTALLER.exe is the one people have installed today (fiercoin-site/download on the website's
# branch). The logs go to $WORK (default: ~/fiercoin-windows-installer-test).
USAGE="usage: run-all.sh OLD-INSTALLER.exe NEW-INSTALLER.exe NEW-VERSION"
OLD=$(realpath -e -- "${1:?$USAGE}") || exit 2
NEW=$(realpath -e -- "${2:?$USAGE}") || exit 2
NEWVER=${3:?$USAGE}
cd "$(dirname "$0")" && . ./env.sh || exit 2
version_ok "$NEWVER" || exit 2
mkdir -p "${WORK:?}" || exit 2
echo "old installer: $OLD"
echo "new installer: $NEW ($(sha256sum "$NEW" | cut -d' ' -f1))"
failed=0
run() {   # run <name> <command...>
  local name=$1; shift
  "$@" >"$WORK/$name.log" 2>&1
  local code=$? p f
  # The shell tests mark a good check "PASS", check-installer.py marks it "ok".
  p=$(grep -cE '^(PASS|ok) ' "$WORK/$name.log"); f=$(grep -c '^FAIL' "$WORK/$name.log")
  if [ "$code" != 0 ] && [ "$f" = 0 ]; then
    echo "$name: could not run (exit code $code; log: $WORK/$name.log)"
  else
    echo "$name: $p passed, $f failed (log: $WORK/$name.log)"
  fi
  [ "$code" = 0 ] || failed=$((failed + 1))
}
run check-installer python3 ./check-installer.py "$NEW" "$NEWVER"
run compat ./compat.sh "$NEW"
run upgrade ./upgrade.sh "$OLD" "$NEW" "$NEWVER"
run upgrade-window ./upgrade-window.sh "$OLD" "$NEW" "$NEWVER"
echo "all: $failed of 4 tests failed"
[ "$failed" = 0 ] && echo "Now look at $WORK/window/pictures/new-about.png: it is the wallet's own About window."
exit $failed
