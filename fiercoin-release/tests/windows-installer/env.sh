# FierCoin Windows installer tests: shared helpers, sourced by every script in this folder.
#
# You can set these first (see README.md):
#   NODE  a released Linux fiercoind to test against (default: the signed 0.21.4.3 release's, the
#         version the server and home nodes ran before 0.21.4.4; unpacked into $WORK the first time).
#         It must be older than the new wallet: compat.sh stops otherwise.
#   CLI   a Linux fiercoin-cli                        (default: the same release's)
#   WORK  a folder for the test data                  (default: ~/fiercoin-windows-installer-test)
#         Each test deletes and remakes its own subfolder of it: compat, upgrade or window. It
#         won't delete one that these tests did not make.
# A relative path is taken from the folder you start the test from. NODE and CLI may also be a
# program's bare name: it is then looked up on your PATH, like the shell does.
# The nodes use the ports 29810-29862 on 127.0.0.1. Nothing goes out to the internet.
# Every test does: cd "$(dirname "$0")" && . ./env.sh, so $OLDPWD is the folder it was started from.
for v in WORK NODE CLI; do
  case ${!v} in
    ""|/*) ;;                                                     # not set, or a full path
    */*) printf -v "$v" '%s/%s' "$OLDPWD" "${!v}" ;;              # a relative path
    *) if [ "$v" = WORK ]; then printf -v "$v" '%s/%s' "$OLDPWD" "${!v}"
       else printf -v "$v" '%s' "$(command -v -- "${!v}" || echo "${!v}")"; fi ;;   # a bare name
  esac
done
HERE=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd) || exit 2
WORK=${WORK:-$HOME/fiercoin-windows-installer-test}
OLDREL=$WORK/linux-0.21.4.3
if [ -z "${NODE:-}" ] || [ -z "${CLI:-}" ]; then
  [ -x "$OLDREL/bin/fiercoind" ] || { mkdir -p "$OLDREL" &&
    tar -xzf "$HERE/../../swap/release/v0.21.4.3/fiercoin-0.21.4.3-x86_64-linux-gnu.tar.gz" -C "$OLDREL" --strip-components=1; } ||
    { echo "Could not unpack the 0.21.4.3 release into $OLDREL (see README.md)."; exit 2; }
fi
NODE=${NODE:-$OLDREL/bin/fiercoind}
CLI=${CLI:-$OLDREL/bin/fiercoin-cli}
export WORK NODE CLI   # run-all.sh's tests get the same full paths
export WINEDEBUG=-all                        # keep Wine quiet
# No pop-ups asking to install Mono or Gecko, and no menu entries or icons in your Linux desktop
# for the programs the tests install.
export WINEDLLOVERRIDES="mscoree,mshtml=;winemenubuilder.exe=d"
unset TMPDIR                                 # Ubuntu 24.04's Wine (9.0) crashes at start when TMPDIR is set
FAILS=0
pass() { echo "PASS  $*"; }
fail() { echo "FAIL  $*"; FAILS=$((FAILS+1)); }
# is <label> <what we got> <what it must be>. An empty value is a FAIL: it means nothing was read.
is() {
  if [ -z "$3" ]; then fail "$1: there is nothing to compare with (got '$2')"
  elif [ "$2" = "$3" ]; then pass "$1 ($2)"
  else fail "$1: got '$2', expected '$3'"; fi
}
need() { local p; for p in "$@"; do command -v "$p" >/dev/null || { echo "This test needs '$p' (see README.md)."; exit 2; }; done; }
# need_linux NODE CLI: the Linux programs these name must be there and able to run.
need_linux() {
  local v; for v in "$@"; do
    [ -f "${!v}" ] && [ -x "${!v}" ] || { echo "$v must name a Linux program that can run (got '${!v}', see README.md)."; exit 2; }
  done
}
# fresh_dir <folder>: deletes what a test left there last time and makes the folder again, empty.
# It only deletes a folder these tests made (with the mark file, or the Wine folder of an older
# run), never one of yours that has the same name.
MARK=.fiercoin-installer-test
fresh_dir() {
  if [ -e "$1" ] && [ ! -e "$1/$MARK" ] && [ ! -d "$1/wine/drive_c" ]; then
    echo "$1 was not made by these tests, so they won't delete it. Move it away, or set WORK to another folder."
    exit 2
  fi
  rm -rf "$1" && mkdir -p "$1" && touch "$1/$MARK" || { echo "Could not make the folder $1."; exit 2; }
}
# wait_rpc <cli function>: waits until a node answers.
wait_rpc() { local _; for _ in $(seq 1 180); do "$@" getblockcount >/dev/null 2>&1 && return 0; sleep 1; done; return 1; }
# wait_is <wanted value> <command...>: waits until the command prints the wanted value.
wait_is()  { local want=$1 _; shift; for _ in $(seq 1 120); do [ "$("$@" 2>/dev/null)" = "$want" ] && return 0; sleep 1; done; return 1; }
# running_version <cli function>: the version of the node that answers, for example 0.21.4.4.
running_version() { "$@" getnetworkinfo 2>/dev/null | tr -d '\r' | sed -n 's|.*"subversion": "/FierCoinCore:\([^/"]*\)/".*|\1|p'; }
# peer_version <cli function>: the version its peer said it runs in the handshake (/FierCoinCore:x/).
peer_version() { "$@" getpeerinfo 2>/dev/null | tr -d '\r' | sed -n 's|.*"subver": "/FierCoinCore:\([^/"]*\)/".*|\1|p' | head -1; }
# version_ok <version>: NEW-VERSION must be four numbers, like 0.21.4.4.
version_ok() { [[ $1 =~ ^[0-9]+\.[0-9]+\.[0-9]+\.[0-9]+$ ]] && return 0; echo "NEW-VERSION must be four numbers, like 0.21.4.4 (got '$1')."; return 1; }
# vnum <what a program says>: its version number ("FierCoin Core version v0.21.4.2" gives 0.21.4.2).
vnum() { echo "$1" | grep -oE 'v[0-9]+(\.[0-9]+){2,3}' | head -1 | tr -d v; }
# older <version> <other version>: true if the first is older than the second.
older() { [ -n "$1" ] && [ -n "$2" ] && [ "$1" != "$2" ] && [ "$(printf '%s\n' "$1" "$2" | sort -V | head -1)" = "$1" ]; }
# check_older <what the old program says, for example "FierCoin Core version v0.21.4.2"> <new version>
# An upgrade test means nothing unless the "old" installer really is older. Sets OLDNUM (0.21.4.2),
# or stops the test.
check_older() {
  OLDNUM=$(vnum "$1")
  if older "$OLDNUM" "$2"; then
    pass "the old installer is an older version ($1)"
  else
    fail "the old installer must be older than $2 (its program says '$1')"
    echo "Stopping the test here: it needs an older installer to upgrade from."
    exit 1
  fi
}
# shutdowns <debug.log>: how many times the node has finished shutting down (0 if there's no log yet).
shutdowns() { local n; n=$(grep -c 'Shutdown: done' "$1" 2>/dev/null); echo "${n:-0}"; }
# stop_node <its debug.log> <cli function>: asks a node to stop and waits until it has shut down.
# If it doesn't, the test stops here: the next steps would run against the wrong node.
stop_node() {
  local log=$1 before _; shift
  before=$(shutdowns "$log")
  "$@" stop >/dev/null 2>&1
  for _ in $(seq 1 120); do
    [ "$(shutdowns "$log")" -gt "$before" ] && { sleep 2; return 0; }
    sleep 1
  done
  fail "a node did not stop within 2 minutes (its log: $log)"
  echo "Stopping the test here: the next steps need that node to be stopped."
  exit 1
}
# installed_ok <folder>: after a silent install, are the programs there?
installed_ok() {
  [ -f "$1/fiercoin-qt.exe" ] && [ -f "$1/daemon/fiercoind.exe" ] && return 0
  echo "      The installer put nothing in place. Its first stage is a 32-bit program: is 32-bit Wine installed (wine32:i386)?"
  return 1
}
# finish <name of the test>: prints the last line and returns the number of failures.
finish() { echo; if [ "$FAILS" = 0 ]; then echo "All $1 checks passed."; else echo "$FAILS $1 check(s) FAILED."; fi; return "$FAILS"; }
