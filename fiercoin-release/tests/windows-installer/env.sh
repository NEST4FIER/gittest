# FierCoin Windows installer tests: shared helpers, sourced by every script in this folder.
#
# You can set these first (see README.md):
#   NODE  a released Linux fiercoind to test against (default: the signed 0.21.4.3 release's, the
#         version the server and home nodes ran before 0.21.4.4; unpacked into $WORK the first time)
#   CLI   a Linux fiercoin-cli                        (default: the same release's)
#   WORK  a folder for the test data                  (default: ~/fiercoin-windows-installer-test)
# The nodes use the ports 29810-29862 on 127.0.0.1. Nothing goes out to the internet.
HERE=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
WORK=${WORK:-$HOME/fiercoin-windows-installer-test}
OLD=$WORK/linux-0.21.4.3
if [ -z "${NODE:-}" ] || [ -z "${CLI:-}" ]; then
  [ -x "$OLD/bin/fiercoind" ] || { mkdir -p "$OLD" &&
    tar -xzf "$HERE/../../swap/release/v0.21.4.3/fiercoin-0.21.4.3-x86_64-linux-gnu.tar.gz" -C "$OLD" --strip-components=1; } ||
    { echo "Could not unpack the 0.21.4.3 release into $OLD (see README.md)."; exit 2; }
fi
NODE=${NODE:-$OLD/bin/fiercoind}
CLI=${CLI:-$OLD/bin/fiercoin-cli}
export WINEDEBUG=-all                        # keep Wine quiet
export WINEDLLOVERRIDES="mscoree,mshtml="    # no pop-ups asking to install Mono or Gecko
unset TMPDIR                                 # Ubuntu 24.04's Wine (9.0) crashes at start when TMPDIR is set
FAILS=0
pass() { echo "PASS  $*"; }
fail() { echo "FAIL  $*"; FAILS=$((FAILS+1)); }
# is <label> <what we got> <what it must be>
is()   { if [ "$2" = "$3" ]; then pass "$1 ($2)"; else fail "$1: got '$2', expected '$3'"; fi; }
need() { local p; for p in "$@"; do command -v "$p" >/dev/null || { echo "This test needs '$p' (see README.md)."; exit 2; }; done; }
# wait_rpc <cli function>: waits until a node answers.
wait_rpc() { local _; for _ in $(seq 1 180); do "$@" getblockcount >/dev/null 2>&1 && return 0; sleep 1; done; return 1; }
# wait_is <wanted value> <command...>: waits until the command prints the wanted value.
wait_is()  { local want=$1 _; shift; for _ in $(seq 1 120); do [ "$("$@" 2>/dev/null)" = "$want" ] && return 0; sleep 1; done; return 1; }
# stop_node <its debug.log> <cli function>: asks a node to stop and waits until it has shut down.
stop_node() {
  local log=$1 before _; shift
  before=$(grep -c 'Shutdown: done' "$log" 2>/dev/null); before=${before:-0}
  "$@" stop >/dev/null 2>&1
  for _ in $(seq 1 120); do [ "$(grep -c 'Shutdown: done' "$log" 2>/dev/null)" -gt "$before" ] && break; sleep 1; done
  sleep 2
}
# installed_ok <folder>: after a silent install, are the programs there?
installed_ok() {
  [ -f "$1/fiercoin-qt.exe" ] && [ -f "$1/daemon/fiercoind.exe" ] && return 0
  echo "      The installer put nothing in place. Its first stage is a 32-bit program: is 32-bit Wine installed (wine32:i386)?"
  return 1
}
# finish <name of the test>: prints the last line and returns the number of failures.
finish() { echo; if [ "$FAILS" = 0 ]; then echo "All $1 checks passed."; else echo "$FAILS $1 check(s) FAILED."; fi; return "$FAILS"; }
