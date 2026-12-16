#!/bin/bash
# The same upgrade, through the wallet window (fiercoin-qt.exe), with pictures.
#
#   ./upgrade-window.sh OLD-INSTALLER.exe NEW-INSTALLER.exe NEW-VERSION
#
# With Wine, on a hidden screen (Xvfb):
#   1. Installs the OLD version. The wallet window is told, the way it remembers it itself (in the
#      Windows registry), to keep its data in a folder the user chose: C:\MyFierCoinData.
#   2. The old wallet window makes a wallet with coins on a private test network.
#   3. The NEW installer goes over it, and the new wallet window is started the same way. It must
#      find that folder by itself, open the same wallet and show the same coins.
#   4. Help > About is opened from the menu, like a user would.
# Pictures go to $WORK/window/pictures: old-main.png, new-main.png, new-menu.png, new-about.png.
# Look at new-about.png: it must show the new version, the credit line and the right links.
USAGE="usage: upgrade-window.sh OLD-INSTALLER.exe NEW-INSTALLER.exe NEW-VERSION"
OLD=$(realpath -e -- "${1:?$USAGE}") || exit 2
NEW=$(realpath -e -- "${2:?$USAGE}") || exit 2
NEWVER=${3:?$USAGE}
cd "$(dirname "$0")" && . ./env.sh || exit 2
version_ok "$NEWVER" || exit 2
need wine Xvfb xdotool openbox import
need_linux CLI
T=${WORK:?}/window
PICS=$T/pictures
export WINEPREFIX=$T/wine
fresh_dir "$T"; mkdir -p "$PICS"
for n in $(seq 95 140); do [ -e /tmp/.X11-unix/X$n ] || break; done   # a free screen number
Xvfb :$n -screen 0 1180x760x24 -nolisten tcp >/dev/null 2>&1 &
XPID=$!
sleep 2
export DISPLAY=:$n   # every Wine program below must see this screen, or Wine stops drawing windows
openbox >/dev/null 2>&1 &
WMPID=$!
PF="$WINEPREFIX/drive_c/Program Files/FierCoin"
CHOSEN="$WINEPREFIX/drive_c/MyFierCoinData"
r() { "$CLI" -regtest -datadir="$CHOSEN" -rpcport=29862 "$@"; }
LOG=$CHOSEN/regtest/debug.log
trap 'r stop >/dev/null 2>&1; sleep 3; wineserver -k >/dev/null 2>&1; kill $WMPID $XPID 2>/dev/null' EXIT
wine wineboot -i >/dev/null 2>&1
ROAMING=$(ls -d "$WINEPREFIX"/drive_c/users/*/AppData/Roaming 2>/dev/null | grep -v Public | head -1)
[ -d "$ROAMING" ] || { fail "Wine did not make the user's folders (AppData\\Roaming): is Wine working?"; exit 1; }
ver() { wine "$PF/daemon/fiercoind.exe" --version 2>/dev/null | head -1 | tr -d '\r'; }
window() { (cd "$PF" && nohup wine ./fiercoin-qt.exe -regtest -server -rpcport=29862 -fallbackfee=0.0001 \
             -connect=0 -listen=0 -upnp=0 -dnsseed=0 -splash=0 >"$T/window.out" 2>&1 &); wait_rpc r; }
main_window() { xdotool search --onlyvisible --name '^FierCoin Core( - .*)?$' 2>/dev/null | head -1; }
titles() { xdotool search --onlyvisible --name '.' 2>/dev/null | while read -r id; do xdotool getwindowname "$id" 2>/dev/null; done | grep -v '^$' | sort -u | tr '\n' '|'; }
close_window() {   # File > Exit (Ctrl+Q), like a user. If the window doesn't close, it is stopped another way and this returns 1.
  local before _; before=$(shutdowns "$LOG")
  xdotool windowactivate --sync "$(main_window)" 2>/dev/null; sleep 1
  xdotool key --clearmodifiers ctrl+q
  for _ in $(seq 1 90); do [ "$(shutdowns "$LOG")" -gt "$before" ] && { sleep 3; return 0; }; sleep 1; done
  stop_node "$LOG" r; return 1
}
installer_entries() {   # what the installer wrote in the Windows registry
  local k; for k in 'HKCU\SOFTWARE\FierCoin Core (64-bit)' 'HKCU\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\FierCoin Core (64-bit)' 'HKCR\fiercoin'; do
    wine reg query "$k" /s 2>/dev/null | tr -d '\r' | grep -v '^$'
  done
}
start_menu() { (cd "$ROAMING/Microsoft/Windows/Start Menu/Programs" 2>/dev/null && find . -type f | sort); }

echo "== 1. Old version: install, and remember a data folder the user chose =="
wine "$OLD" /S >/dev/null 2>&1; sleep 2
installed_ok "$PF" && pass "the old installer put the wallet in C:\\Program Files\\FierCoin" || { fail "old install: the programs are missing"; exit 1; }
OLDVER=$(ver)
check_older "$OLDVER" "$NEWVER"
mkdir -p "$CHOSEN"
wine reg add 'HKCU\Software\FierCoin\FierCoin-Qt' /v strDataDir /t REG_SZ /d 'C:\MyFierCoinData' /f >/dev/null 2>&1
installer_entries >"$T/registry-old.txt"; start_menu >"$T/start-menu-old.txt"
[ -s "$T/registry-old.txt" ] && pass "read the old installer's entries in the Windows registry ($(wc -l <"$T/registry-old.txt") lines)" \
  || fail "found no entries of the old installer in the Windows registry"
[ -s "$T/start-menu-old.txt" ] && pass "the old installer made Start menu entries ($(tr '\n' ';' <"$T/start-menu-old.txt"))" \
  || fail "the old installer made no Start menu entries"

echo; echo "== 2. Old wallet window: make a wallet with coins =="
window || { fail "the old wallet window did not start"; echo "      windows on screen: $(titles)"; exit 1; }
for _ in $(seq 1 60); do [ -n "$(main_window)" ] && break; sleep 1; done
is "the node in the old window is the old version" "$(running_version r)" "$OLDNUM"
is "the old window used the chosen folder (newest start line in its log)" "$(grep -o 'FierCoin Core version v[0-9.a-z-]*' "$LOG" 2>/dev/null | tail -1)" "$OLDVER"
r -named createwallet wallet_name=savings load_on_startup=true >/dev/null
ADDR=$(r getnewaddress)
r generatetoaddress 101 "$ADDR" >/dev/null
is "old version: balance of the wallet 'savings'" "$(r getbalance)" "50.00000000"
TIP=$(r getbestblockhash); SEED=$(r getwalletinfo | grep hdseedid | tr -d ' ,')
sleep 6
echo "      windows on screen: $(titles)"
import -window root "$PICS/old-main.png"
close_window && pass "the old window closed cleanly" || fail "the old window did not close from File > Exit"

echo; echo "== 3. Install the new version over it =="
wine "$NEW" /S >/dev/null 2>&1; sleep 2
is "the installed program now says" "$(ver)" "FierCoin Core version v$NEWVER"
installer_entries >"$T/registry-new.txt"; start_menu >"$T/start-menu-new.txt"
echo "      what changed in the Windows registry (< old, > new):"
diff "$T/registry-old.txt" "$T/registry-new.txt" | grep '^[<>]' | sed 's/^/        /'
is "registry: the installer wrote the same number of entries" "$(wc -l <"$T/registry-new.txt")" "$(wc -l <"$T/registry-old.txt")"
CHANGED=$(diff "$T/registry-old.txt" "$T/registry-new.txt" | grep '^>' | awk '{print $2}' | sort | tr '\n' ' ')
# The version must change (the old installer is older). The link may change too: it did after 0.21.4.2.
case "$CHANGED" in
  "DisplayVersion "|"DisplayVersion URLInfoAbout ") pass "registry: nothing changed but the version and the link (${CHANGED% })";;
  *) fail "registry: the version must change, and nothing but the version and the link (changed: '${CHANGED% }')";;
esac
is "registry: the version in Windows' list of apps" "$(awk '$1=="DisplayVersion" {print $3}' "$T/registry-new.txt")" "$NEWVER"
cmp -s "$T/start-menu-old.txt" "$T/start-menu-new.txt" && pass "the Start menu entries are the same ($(tr '\n' ';' <"$T/start-menu-new.txt"))" \
  || { fail "the Start menu entries changed"; diff "$T/start-menu-old.txt" "$T/start-menu-new.txt"; }

echo; echo "== 4. New wallet window on the old data =="
window || { fail "the new wallet window did not start"; echo "      windows on screen: $(titles)"; exit 1; }
for _ in $(seq 1 60); do [ -n "$(main_window)" ] && break; sleep 1; done
TITLES=$(titles)
echo "      windows on screen: $TITLES"
is "the node in the new window is the new version" "$(running_version r)" "$NEWVER"
[ -n "$(main_window)" ] && pass "the new wallet window is on screen" || fail "the new wallet window did not appear"
if [ -z "$TITLES" ]; then fail "could not read the titles of the windows on screen"
elif grep -qi 'welcome' <<<"$TITLES"; then fail "the new window showed the first-run Welcome screen (it lost its settings)"
else pass "no first-run Welcome screen"; fi
is "the new window found the chosen folder by itself (newest start line in its log)" "$(grep -o 'FierCoin Core version v[0-9.a-z-]*' "$LOG" | tail -1)" "FierCoin Core version v$NEWVER"
[ ! -e "$ROAMING/FierCoin" ] && pass "no second data folder was made in the default place" || fail "a data folder appeared in the default place: $(ls "$ROAMING/FierCoin")"
is "the wallet 'savings' opened by itself" "$(r listwallets | tr -d ' \n[]')" '"savings"'
is "same wallet seed" "$(r getwalletinfo | grep hdseedid | tr -d ' ,')" "$SEED"
is "same newest block" "$(r getbestblockhash)" "$TIP"
is "new version: balance of the wallet 'savings'" "$(r getbalance)" "50.00000000"
sleep 6
import -window root "$PICS/new-main.png"
xdotool windowactivate --sync "$(main_window)" 2>/dev/null; sleep 1
xdotool key --clearmodifiers alt+h; sleep 2
import -window root "$PICS/new-menu.png"
xdotool key --clearmodifiers a; sleep 2
ABOUT=; for _ in $(seq 1 20); do ABOUT=$(xdotool search --onlyvisible --name '^About FierCoin Core' 2>/dev/null | head -1); [ -n "$ABOUT" ] && break; sleep 1; done
[ -n "$ABOUT" ] && pass "Help > About opened from the menu (picture: $PICS/new-about.png)" || fail "Help > About did not open"
sleep 2
import -window root "$PICS/new-about.png"
xdotool key --clearmodifiers Return; sleep 1
close_window && pass "the new window closed cleanly" || fail "the new window did not close from File > Exit"
timeout 60 wineserver -w 2>/dev/null   # Wine writes its registry file when it stops
KEYS=$(grep -o '^\[Software\\\\[^]]*\(FierCoin\|fiercoin\|nest4fier\)[^]]*\]' "$WINEPREFIX/user.reg" | grep -vi 'Uninstall\|Classes\|FierCoin Core (64-bit)' | LC_ALL=C sort -u | tr "\n" " ")
is "the wallet window keeps its settings where the old one did" "$KEYS" '[Software\\FierCoin\\FierCoin-Qt-regtest] [Software\\FierCoin\\FierCoin-Qt] '

finish "wallet window"
