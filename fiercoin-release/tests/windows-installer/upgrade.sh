#!/bin/bash
# Is it safe to install a new installer over an old one?
#
#   ./upgrade.sh OLD-INSTALLER.exe NEW-INSTALLER.exe NEW-VERSION      (for example 0.21.4.4)
#
# With Wine: installs the OLD installer, makes a wallet with it (and coins, on a private test
# network), installs the NEW installer over it, and checks that the wallet, its coins and the
# blockchain data are all still there and usable. Then goes back to the old version, to see that
# it can still use the data. Then uninstalls, and checks that the uninstaller removes the
# programs but leaves the wallet alone.
USAGE="usage: upgrade.sh OLD-INSTALLER.exe NEW-INSTALLER.exe NEW-VERSION"
OLD=$(realpath -e -- "${1:?$USAGE}") || exit 2
NEW=$(realpath -e -- "${2:?$USAGE}") || exit 2
NEWVER=${3:?$USAGE}
cd "$(dirname "$0")" && . ./env.sh || exit 2
version_ok "$NEWVER" || exit 2
need wine
need_linux CLI
T=${WORK:?}/upgrade
export WINEPREFIX=$T/wine
unset DISPLAY
fresh_dir "$T"
trap 'wineserver -k >/dev/null 2>&1' EXIT
wine wineboot -i >/dev/null 2>&1
ROAMING=$(ls -d "$WINEPREFIX"/drive_c/users/*/AppData/Roaming 2>/dev/null | grep -v Public | head -1)
[ -d "$ROAMING" ] || { fail "Wine did not make the user's folders (AppData\\Roaming): is Wine working?"; exit 1; }
PF="$WINEPREFIX/drive_c/Program Files/FierCoin"
DATA=$ROAMING/FierCoin
APPS='HKCU\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\FierCoin Core (64-bit)'   # the entry in Windows' list of apps
reg() { wine reg query "$APPS" /v "$1" 2>/dev/null | tr -d '\r' | awk -v k="$1" '$1==k {sub(/^[ \t]*[^ \t]+[ \t]+REG_[A-Z_]+[ \t]+/, ""); print}'; }
# apps_entry: 0 if the entry is there, 1 if it is gone. reg also ends with 1 when it could not run
# at all, so it must first read a key that every Wine setup has.
apps_entry() {
  wine reg query 'HKCU\Software\Wine' >/dev/null 2>&1 || { echo "Wine's reg does not work"; return; }
  wine reg query "$APPS" >/dev/null 2>&1; echo $?
}
ver() { wine "$PF/daemon/fiercoind.exe" --version 2>/dev/null | head -1 | tr -d '\r'; }
node() { (cd "$T" && nohup wine "$PF/daemon/fiercoind.exe" "$@" -dnsseed=0 -upnp=0 -listen=0 -connect=0 -printtoconsole=0 >"$T/node.out" 2>&1 &); }
m() { "$CLI" -datadir="$DATA" -rpcport=29851 "$@"; }            # the real network's settings, no connections
r() { "$CLI" -regtest -datadir="$DATA" -rpcport=29852 "$@"; }   # a private test network
has_wallet() { [ -f "$DATA/wallets/main/wallet.dat" ] || [ -f "$DATA/main/wallet.dat" ]; }
# snapshot: every file in the data folder (wallets, chain, settings) with its checksum.
snapshot() { (cd "$DATA" 2>/dev/null && find . -type f -print0 | LC_ALL=C sort -z | xargs -0r sha256sum); }
trap 'm stop >/dev/null 2>&1; r stop >/dev/null 2>&1; sleep 3; wineserver -k >/dev/null 2>&1' EXIT

echo "== 1. Install the old version =="
wine "$OLD" /S >/dev/null 2>&1; sleep 2
installed_ok "$PF" && pass "the old installer put the programs in C:\\Program Files\\FierCoin" || { fail "old install: the programs are missing"; exit 1; }
OLDVER=$(ver)
check_older "$OLDVER" "$NEWVER"
echo "      Windows' list of apps says: version $(reg DisplayVersion), link $(reg URLInfoAbout)"

echo; echo "== 2. Make a wallet with the old version =="
node -rpcport=29851
wait_rpc m || { fail "the old node did not start"; tail -5 "$T/node.out"; exit 1; }
is "the node that answers is the old version" "$(running_version m)" "$OLDNUM"
m -named createwallet wallet_name=main load_on_startup=true >/dev/null   # what "Create a new wallet" in the wallet window does
is "the old version made the wallet 'main'" "$(m listwallets | tr -d ' \n[]')" '"main"'
ADDR=$(m getnewaddress); LEGACY=$(m getnewaddress "" legacy)
SEED=$(m getwalletinfo | grep hdseedid | tr -d ' ,')
[ -n "$ADDR" ] && [ -n "$LEGACY" ] && [ -n "$SEED" ] \
  && pass "the wallet gave two addresses ($ADDR and $LEGACY) and has a seed" \
  || fail "the wallet did not give its addresses and seed (got '$ADDR', '$LEGACY', '$SEED')"
stop_node "$DATA/debug.log" m
# Coins, on a private test network, in the same data folder (its "regtest" subfolder).
node -regtest -rpcport=29852 -fallbackfee=0.0001
wait_rpc r || { fail "the old node did not start (private test network)"; exit 1; }
r -named createwallet wallet_name=coins load_on_startup=true >/dev/null
RADDR=$(r getnewaddress)
r generatetoaddress 101 "$RADDR" >/dev/null
is "old version: balance of the test wallet" "$(r getbalance)" "50.00000000"
TIP=$(r getbestblockhash)
stop_node "$DATA/regtest/debug.log" r

echo; echo "== 3. Install the new version over it =="
wine "$NEW" /S >/dev/null 2>&1; sleep 2
is "the installed program now says" "$(ver)" "FierCoin Core version v$NEWVER"
is "Windows' list of apps: version" "$(reg DisplayVersion)" "$NEWVER"
is "Windows' list of apps: link" "$(reg URLInfoAbout)" "https://nest4fier.github.io/gittest/fiercoin/"
is "Windows' list of apps: name" "$(reg DisplayName)" "FierCoin Core (64-bit)"
has_wallet && pass "the wallet file is still in the data folder" || fail "the wallet file is gone after the upgrade"
grep -q 'The Litecoin Core developers' "$PF/COPYING.txt" && grep -q 'The FierCoin Core developers' "$PF/COPYING.txt" \
  && pass "the installed license (COPYING.txt) names the Litecoin Core and FierCoin Core developers" || fail "the installed license does not name both"

echo; echo "== 4. Open the old wallet with the new version =="
node -rpcport=29851
wait_rpc m || { fail "the new node did not start on the old data"; tail -5 "$T/node.out"; exit 1; }
is "the node that answers is the new version" "$(running_version m)" "$NEWVER"
is "the wallet 'main' opened by itself" "$(m listwallets | tr -d ' \n[]')" '"main"'
is "its firc1 address is still the wallet's own" "$(m getaddressinfo "$ADDR" | grep -c '"ismine": true')" 1
is "its old-style address is still the wallet's own" "$(m getaddressinfo "$LEGACY" | grep -c '"ismine": true')" 1
is "same wallet seed" "$(m getwalletinfo | grep hdseedid | tr -d ' ,')" "$SEED"
stop_node "$DATA/debug.log" m
node -regtest -rpcport=29852 -fallbackfee=0.0001
wait_rpc r || { fail "the new node did not start on the old test chain"; exit 1; }
is "the node that answers is the new version (private test network)" "$(running_version r)" "$NEWVER"
is "the new version kept the chain (same newest block)" "$(r getbestblockhash)" "$TIP"
is "new version: balance of the test wallet" "$(r getbalance)" "50.00000000"
TX=$(r sendtoaddress "$(r getnewaddress)" 1.5)
r generatetoaddress 1 "$RADDR" >/dev/null
is "the new version can spend the old wallet's coins (payment confirmed)" "$(r gettransaction "$TX" | grep -c '"confirmations": 1')" 1
TIP2=$(r getbestblockhash); BALANCE2=$(r getbalance)
stop_node "$DATA/regtest/debug.log" r

echo; echo "== 5. Going back: the old version on data the new version has used =="
wine "$OLD" /S >/dev/null 2>&1; sleep 2
is "the old version is installed again" "$(ver)" "$OLDVER"
node -regtest -rpcport=29852 -fallbackfee=0.0001
wait_rpc r || { fail "the old node did not start on data the new version has used"; exit 1; }
is "the node that answers is the old version" "$(running_version r)" "$OLDNUM"
is "the old version reads the chain the new version wrote (same newest block)" "$(r getbestblockhash)" "$TIP2"
is "the old version opens the wallet the new version used (same balance)" "$(r getbalance)" "$BALANCE2"
stop_node "$DATA/regtest/debug.log" r
wine "$NEW" /S >/dev/null 2>&1; sleep 2
is "the new version is installed again" "$(ver)" "FierCoin Core version v$NEWVER"

echo; echo "== 6. Uninstall =="
snapshot >"$T/data-before-uninstall.txt"
wine "$PF/uninstall.exe" /S >/dev/null 2>&1
# The uninstaller hands its work to a copy of itself (Un.exe) and returns at once. wineserver -w
# waits until every Wine program here has ended, so the checks below see all the copy did.
timeout 120 wineserver -w 2>/dev/null || fail "the uninstaller was still running after 2 minutes"
snapshot >"$T/data-after-uninstall.txt"
[ ! -e "$PF/fiercoin-qt.exe" ] && [ ! -e "$PF/daemon" ] && pass "the uninstaller removed the programs" || fail "programs are still there after uninstalling"
rc=$(apps_entry)
[ "$rc" = 1 ] && pass "the entry in Windows' list of apps is gone" || fail "the entry in Windows' list of apps is still there (reg query: $rc)"
if ! has_wallet; then
  fail "the uninstaller removed the wallet!"
elif [ ! -s "$T/data-before-uninstall.txt" ]; then
  fail "could not list the data folder before uninstalling"
elif cmp -s "$T/data-before-uninstall.txt" "$T/data-after-uninstall.txt"; then
  pass "uninstalling left the wallet and the data folder alone ($(wc -l <"$T/data-before-uninstall.txt") files, none changed)"
else
  fail "the uninstaller changed the data folder ($(diff "$T/data-before-uninstall.txt" "$T/data-after-uninstall.txt" | grep -c '^[<>]') line(s) differ: compare $T/data-before-uninstall.txt and $T/data-after-uninstall.txt)"
fi

finish upgrade
