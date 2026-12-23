# FierCoin Android app tests: shared helpers, sourced by every script in this folder.
#
# You can set these first (see README.md):
#   NODE          a released Linux fiercoind to test against (default: the signed 0.21.4.3 release's,
#                 the version the server and home nodes ran before 0.21.4.4; unpacked into $WORK the first time)
#   CLI           a Linux fiercoin-cli                        (default: the same release's)
#   WORK          a folder for the test data                  (default: ~/fiercoin-android-app-test)
#   QEMU          the ARM64 emulator                          (default: qemu-aarch64-static, or the copy setup.sh fetched)
#   ANDROID_ROOT  Android's own system files                  (default: $WORK/android-root, made by setup.sh)
# The nodes use the ports 29870-29899 on 127.0.0.1. Nothing goes out to the internet, except in live.sh.
HERE=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
WORK=${WORK:-$HOME/fiercoin-android-app-test}
OLDREL=$WORK/linux-0.21.4.3
if [ -z "${NODE:-}" ] || [ -z "${CLI:-}" ]; then
  [ -x "$OLDREL/bin/fiercoind" ] || { mkdir -p "$OLDREL" &&
    tar -xzf "$HERE/../../swap/release/v0.21.4.3/fiercoin-0.21.4.3-x86_64-linux-gnu.tar.gz" -C "$OLDREL" --strip-components=1; } ||
    { echo "Could not unpack the 0.21.4.3 release into $OLDREL (see README.md)."; exit 2; }
fi
NODE=${NODE:-$OLDREL/bin/fiercoind}
CLI=${CLI:-$OLDREL/bin/fiercoin-cli}
ANDROID_ROOT=${ANDROID_ROOT:-$WORK/android-root}
QEMU=${QEMU:-$(command -v qemu-aarch64-static || echo "$WORK/qemu/usr/bin/qemu-aarch64-static")}
APP_SRC=$HERE/../../android-app/src/org/fiercoin/wallet
# The options the app gives its node, read from the app's own code (NodeService.java), so the tests
# run the node exactly the way the phone does. The folder, the port, the password and the seed nodes
# are added by each test.
mapfile -t APP_ARGS < <(grep -o 'cmd.add("-[^"]*")' "$APP_SRC/NodeService.java" | sed 's/^cmd.add("//; s/")$//')
FAILS=0
pass() { echo "PASS  $*"; }
fail() { echo "FAIL  $*"; FAILS=$((FAILS+1)); }
# is <label> <what we got> <what it must be>
is()   { if [ "$2" = "$3" ]; then pass "$1 ($2)"; else fail "$1: got '$2', expected '$3'"; fi; }
need() { local p; for p in "$@"; do command -v "$p" >/dev/null || { echo "This test needs '$p' (see README.md)."; exit 2; }; done; }
# need_phone_files: QEMU and Android's own system files must be there (setup.sh gets them).
need_phone_files() {
  [ -x "$QEMU" ] && [ -f "$ANDROID_ROOT/system/bin/linker64" ] && return 0
  echo "This test runs the phone's node on this computer. Run ./setup.sh first (see README.md)."; exit 2
}
# unpack_node <app.apk> <folder>: takes the app's node (libfiercoind.so) and its C++ library out of the app.
unpack_node() { rm -rf "$2"; mkdir -p "$2" && unzip -q -o -j "$1" 'lib/arm64-v8a/*' -d "$2"; }
# phone_node <folder> <options...>: runs the node from <folder> on Android's own system files, with QEMU.
# Like the app, it finds its C++ library through LD_LIBRARY_PATH.
phone_node() { local d=$1; shift; "$QEMU" -L "$ANDROID_ROOT" -E LD_LIBRARY_PATH="$d" "$d/libfiercoind.so" "$@"; }
# phone_cmd <folder> <data folder> <options...>: PHONE_CMD is then the command that runs the node from <folder> with
# the app's own options.
phone_cmd() {
  local d=$1 data=$2; shift 2
  PHONE_CMD=("$QEMU" -L "$ANDROID_ROOT" -E LD_LIBRARY_PATH="$d" "$d/libfiercoind.so" -datadir="$data" "${APP_ARGS[@]}" "$@")
}
# start_phone <folder> <data folder> <options...>: starts that node in the background the way the app does:
# in its data folder, its output going to output.txt there.
PHONE_PIDS=()
start_phone() {
  phone_cmd "$@"
  mkdir -p "$2"
  (cd "$2" && exec "${PHONE_CMD[@]}" >"$2/output.txt" 2>&1) &
  PHONE_PIDS+=($!)
}
# end_phones: after the test, stops any phone node that is still running.
end_phones() { local p _; for _ in $(seq 1 30); do kill -0 "${PHONE_PIDS[@]}" 2>/dev/null || return 0; sleep 1; done
  for p in "${PHONE_PIDS[@]}"; do kill "$p" 2>/dev/null; done; }
# A password for the node's control port, as the app makes one for each phone.
RPCPASS=$(od -An -N12 -tx1 /dev/urandom | tr -d ' \n')
# wait_rpc <cli function>: waits until a node answers.
wait_rpc() { local _; for _ in $(seq 1 180); do "$@" getblockcount >/dev/null 2>&1 && return 0; sleep 1; done; return 1; }
# wait_is <wanted value> <command...>: waits until the command prints the wanted value.
wait_is()  { local want=$1 _; shift; for _ in $(seq 1 180); do [ "$("$@" 2>/dev/null)" = "$want" ] && return 0; sleep 1; done; return 1; }
# wait_ge <number> <command...>: waits until the command prints a number at least this big.
wait_ge()  { local want=$1 n _; shift; for _ in $(seq 1 180); do n=$("$@" 2>/dev/null); [ "${n:-0}" -ge "$want" ] 2>/dev/null && return 0; sleep 1; done; return 1; }
# stop_node <its debug.log> <cli function>: asks a node to stop and waits until it has shut down.
stop_node() {
  local log=$1 before _; shift
  before=$(grep -c 'Shutdown: done' "$log" 2>/dev/null); before=${before:-0}
  "$@" stop >/dev/null 2>&1
  for _ in $(seq 1 120); do [ "$(grep -c 'Shutdown: done' "$log" 2>/dev/null)" -gt "$before" ] && break; sleep 1; done
  sleep 2
}
# json <key> <cli function and arguments...>: one plain value from a node's JSON answer.
json() { local k=$1; shift; "$@" 2>/dev/null | python3 -c 'import json,sys; v=json.load(sys.stdin, parse_float=str)
for p in sys.argv[1].split("."): v=v[int(p)] if isinstance(v,list) else v[p]
print(json.dumps(v) if isinstance(v,(dict,list,bool)) or v is None else v)' "$k"; }
# finish <name of the test>: prints the last line and returns the number of failures.
finish() { echo; if [ "$FAILS" = 0 ]; then echo "All $1 checks passed."; else echo "$FAILS $1 check(s) FAILED."; fi; return "$FAILS"; }
