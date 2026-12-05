#!/bin/bash
# FierCoin home node: runs a FierCoin node on a home computer or a Raspberry Pi, so the network
# doesn't depend on one server. It passes blocks and payments along and helps new wallets find
# the network. It holds no coins and doesn't mine.
#
# On a 64-bit Raspberry Pi OS, Debian 11 or newer, or Ubuntu 20.04 or newer (PC or Raspberry Pi):
#   curl -fsSL https://raw.githubusercontent.com/NEST4FIER/gittest/claude/salon-work-website-95l1m7/fiercoin-release/home-node/install.sh | sudo bash
# (No curl? First run: sudo apt install -y curl)
#
# Safe to run again: it updates FierCoin and keeps the blockchain.
# To remove it, the same command with "-s -- --uninstall" after "sudo bash".
set -euo pipefail

BASE="${FIERCOIN_BASE:-https://raw.githubusercontent.com/NEST4FIER/gittest/claude/salon-work-website-95l1m7/fiercoin-release/home-node}"
URL="$BASE/install.sh"
APP=/opt/fiercoin
DATA=/var/lib/fiercoin
# Everything inside $DATA is read and written as the fiercoin user, never as root, so nothing
# placed there (a link to another file, say) can make root read or change anything else.
AS=(runuser -u fiercoin --)
CLI=("${AS[@]}" "$APP/fiercoin-cli" -datadir="$DATA")

say() { printf '\n\033[1;33m==> %s\033[0m\n' "$*"; }
die() { printf '\n\033[1;31mERROR: %s\033[0m\n' "$*" >&2; exit 1; }

[ "$(id -u)" = 0 ] || die "Please put 'sudo' in front of 'bash':  curl -fsSL $URL | sudo bash"
# The FierCoin server installer uses the same folders and node service: never touch a server.
[ ! -e /etc/systemd/system/fiercoin-explorer.service ] ||
  die "This computer runs the FierCoin server, which is already a full node. Nothing to do here."

remove_tor_lines() {
  if grep -q '^# >>> FierCoin Tor control' /etc/tor/torrc 2>/dev/null; then
    sed -i '/^# >>> FierCoin Tor control/,/^# <<< FierCoin Tor control/d' /etc/tor/torrc
    systemctl restart tor@default 2>/dev/null || true
  fi
}

if [ "${1:-}" = --uninstall ]; then
  say "Removing the FierCoin home node"
  systemctl disable --now fiercoind 2>/dev/null || true
  rm -f /etc/systemd/system/fiercoind.service
  systemctl daemon-reload 2>/dev/null || true
  rm -rf "$APP" "$DATA"
  [ "$(readlink /usr/local/bin/fiercoin-cli 2>/dev/null)" = "$APP/fiercoin-cli" ] && rm -f /usr/local/bin/fiercoin-cli
  remove_tor_lines
  if command -v ufw >/dev/null; then ufw delete allow 29333/tcp >/dev/null 2>&1 || true; fi
  if id fiercoin >/dev/null 2>&1; then userdel fiercoin 2>/dev/null || true; fi
  echo "Done: the FierCoin home node is gone. (Tor itself stays installed and running.)"
  exit 0
fi

# Which build fits this computer. A 64-bit kernel can run a 32-bit system, so ask the package system.
arch=$(dpkg --print-architecture 2>/dev/null || uname -m)
case "$arch" in
  amd64 | x86_64) ARCH=x86_64 ;;
  arm64 | aarch64) ARCH=aarch64 ;;
  armhf | armel | armv7l | armv6l | i386 | i686)
    die "This is a 32-bit system ($arch). FierCoin needs a 64-bit one. On a Raspberry Pi 3, 4 or 5,
install 'Raspberry Pi OS (64-bit)' with Raspberry Pi Imager, then run this again." ;;
  *) die "FierCoin's home node runs on 64-bit PCs and Raspberry Pis; this computer is '$arch'." ;;
esac
command -v apt-get >/dev/null || die "This installer works on Debian, Ubuntu and Raspberry Pi OS (it needs apt-get)."
glibc=$(getconf GNU_LIBC_VERSION 2>/dev/null | awk '{print $2}' || true)
glibc=${glibc:-0}
[ "$(printf '%s\n' 2.31 "$glibc" | sort -V | head -1)" = 2.31 ] ||
  die "This system is too old (C library $glibc). Please use Debian 11, Ubuntu 20.04, Raspberry Pi OS 'Bullseye', or newer."

say "Installing what the node needs (Tor gives it a .onion address)"
export DEBIAN_FRONTEND=noninteractive
APT="apt-get -o DPkg::Lock::Timeout=600"
$APT update -qq || echo "(Couldn't refresh the package lists; trying with what's there.)"
$APT install -y -qq curl ca-certificates >/dev/null
TOR_OK=1
$APT install -y -qq tor >/dev/null 2>&1 || TOR_OK=0

say "Downloading FierCoin for $ARCH"
TMP=$(mktemp -d)
trap 'rm -rf "$TMP"' EXIT
mkdir -p "$TMP/$ARCH"
for f in "$ARCH/fiercoind" "$ARCH/fiercoin-cli" SHA256SUMS; do
  curl -fsSL "$BASE/bin/$f" -o "$TMP/$f" || die "Could not download $f. Check the internet connection and try again."
done
(cd "$TMP" && grep " $ARCH/" SHA256SUMS | sha256sum -c --quiet) ||
  die "Downloaded files are damaged (checksum mismatch). Try again."
# The list of other FierCoin nodes to connect to. Optional: the built-in seed list works without it.
curl -fsSL "$BASE/peers.txt" -o "$TMP/peers.txt" 2>/dev/null || : >"$TMP/peers.txt"

say "Installing"
id fiercoin >/dev/null 2>&1 || useradd --system --home-dir "$DATA" --shell /usr/sbin/nologin fiercoin
mkdir -p "$APP" "$DATA"
chown fiercoin:fiercoin "$DATA" # its own folder; everything inside is written as the fiercoin user
systemctl stop fiercoind 2>/dev/null || true
install -m 755 "$TMP/$ARCH/fiercoind" "$TMP/$ARCH/fiercoin-cli" "$APP/"
ln -sf "$APP/fiercoin-cli" /usr/local/bin/fiercoin-cli

[ ! -L "$DATA/fiercoin.conf" ] || die "$DATA/fiercoin.conf is a link, not a file. Remove it and run this again."
if [ ! -e "$DATA/fiercoin.conf" ]; then
  "${AS[@]}" tee "$DATA/fiercoin.conf" >/dev/null <<'EOF'
# FierCoin home node settings
server=1
listen=1
rpcbind=127.0.0.1
rpcallowip=127.0.0.1
# A home node holds no coins.
disablewallet=1
# Gentle on a Raspberry Pi or a home connection.
maxconnections=40
dbcache=50
EOF
fi
# Other nodes from peers.txt, refreshed on every run. Only plain addresses get through, so the
# list can never change any other setting.
"${AS[@]}" sed -i '/^# >>> FierCoin peers/,/^# <<< FierCoin peers/d' "$DATA/fiercoin.conf"
peers=$(grep -Eo '^[^#[:space:]]+' "$TMP/peers.txt" |
  grep -E '^(([0-9]{1,3}\.){3}[0-9]{1,3}|\[[0-9a-fA-F:]+\]|[a-z2-7]{56}\.onion):[0-9]{1,5}$' | head -50 || true)
if [ -n "$peers" ]; then
  {
    echo "# >>> FierCoin peers (other nodes, from peers.txt; the installer refreshes this part)"
    echo "$peers" | sed 's/^/addnode=/'
    echo "# <<< FierCoin peers"
  } | "${AS[@]}" tee -a "$DATA/fiercoin.conf" >/dev/null
fi

cat >/etc/systemd/system/fiercoind.service <<EOF
[Unit]
Description=FierCoin home node
After=network-online.target
Wants=network-online.target

[Service]
User=fiercoin
Group=fiercoin
ExecStart=$APP/fiercoind -datadir=$DATA -printtoconsole=0
ExecStop=$APP/fiercoin-cli -datadir=$DATA stop
Restart=always
RestartSec=10
TimeoutStopSec=120
# Stay out of the way of whatever else this computer does.
Nice=10
# It only needs its own folder.
NoNewPrivileges=true
PrivateTmp=true
PrivateDevices=true
ProtectSystem=full
ProtectHome=true

[Install]
WantedBy=multi-user.target
EOF

# A firewall is the owner's choice at home: only open FierCoin's port if one is already on.
if command -v ufw >/dev/null && ufw status 2>/dev/null | grep -q '^Status: active'; then
  ufw allow 29333/tcp >/dev/null
fi

if [ "$TOR_OK" = 1 ]; then
  say "Setting up Tor (a .onion address for this node)"
  # The node makes its own .onion address through Tor's control port. Tor problems never stop
  # the install: the node then just runs without an .onion address.
  if grep -q '^# >>> FierCoin Tor control' /etc/tor/torrc 2>/dev/null; then
    : # already added on an earlier run
  elif grep -Eq '^[[:space:]]*ControlPort' /etc/tor/torrc 2>/dev/null; then
    echo "Tor already has its own ControlPort in /etc/tor/torrc, so it was left alone."
    echo "For a .onion address, the fiercoin user must be able to use it (cookie auth"
    echo "readable by the debian-tor group: CookieAuthFileGroupReadable 1)."
  else
    cat >>/etc/tor/torrc <<'EOF' || TOR_OK=0

# >>> FierCoin Tor control (added by the FierCoin home node installer)
# Lets the FierCoin node create and keep its own .onion address.
ControlPort 9051
CookieAuthentication 1
CookieAuthFileGroupReadable 1
# <<< FierCoin Tor control
EOF
  fi
  usermod -aG debian-tor fiercoin || TOR_OK=0
  systemctl enable tor >/dev/null 2>&1 || true
  systemctl restart tor@default || TOR_OK=0
  systemctl is-active --quiet tor@default || TOR_OK=0
fi

say "Starting FierCoin"
systemctl daemon-reload
systemctl enable fiercoind >/dev/null 2>&1
systemctl restart fiercoind
for _ in $(seq 1 90); do # the node reads its blockchain before it answers
  "${CLI[@]}" getblockcount >/dev/null 2>&1 && break
  sleep 2
done
systemctl is-active --quiet fiercoind && "${CLI[@]}" getblockcount >/dev/null 2>&1 || {
  systemctl --no-pager status fiercoind | tail -20 || true
  die "FierCoin did not start. Send a photo or screenshot of the text above to whoever gave you this command."
}

# The router said it opened FierCoin's port (UPnP) since the node last started. The node also
# learns the router's public address when it asks, even if opening the port then fails, so only
# this line in its log means other computers can really connect.
upnp_ok() {
  "${AS[@]}" awk '/Core version/ { ok = 0 } /UPnP Port Mapping successful/ { ok = 1 } END { exit !ok }' "$DATA/debug.log" 2>/dev/null
}
# Up to a minute for the .onion address, and for the router to answer.
ONION="" PUBLIC="" UPNP=0
for _ in $(seq 1 30); do
  net=$("${CLI[@]}" getnetworkinfo 2>/dev/null || true)
  [ "$TOR_OK" = 1 ] && ONION=$(grep -Eo '[a-z2-7]{56}\.onion' <<<"$net" | head -1 || true)
  PUBLIC=$(grep -Eo '"address": "([0-9]{1,3}\.){3}[0-9]{1,3}"' <<<"$net" | grep -Eo '([0-9]{1,3}\.){3}[0-9]{1,3}' |
    grep -Ev '^(10|127|0)\.|^192\.168\.|^169\.254\.|^172\.(1[6-9]|2[0-9]|3[01])\.|^100\.(6[4-9]|[7-9][0-9]|1[01][0-9]|12[0-7])\.' | head -1 || true)
  if upnp_ok; then UPNP=1; fi
  { [ -n "$ONION" ] || [ "$TOR_OK" = 0 ]; } && [ "$UPNP" = 1 ] && break
  sleep 2
done
BLOCKS=$("${CLI[@]}" getblockcount 2>/dev/null || echo 0)
PEERS=$("${CLI[@]}" getconnectioncount 2>/dev/null || echo 0)
[ "$PEERS" = 1 ] && PEERWORD=computer || PEERWORD=computers
VERSION=$("${AS[@]}" "$APP/fiercoind" -version 2>/dev/null | sed -n 1p) # never run a download as root
ASK="sudo -u fiercoin fiercoin-cli -datadir=$DATA"

if [ -n "$ONION" ]; then
  ADDRLINE="Tor address: $ONION:29333

  Please send that address to whoever gave you this command. With it,
  the main server and other home nodes can always reach this node,
  through Tor, even when your router keeps other computers out."
elif [ "$TOR_OK" = 1 ]; then
  ADDRLINE="Tor address: not ready yet. In a few minutes, see it with:
    $ASK getnetworkinfo | grep onion
  and send it to whoever gave you this command."
else
  ADDRLINE="Tor address: Tor could not be set up. The node works without it."
fi
# "Yes" needs both: the router opened the port, and the router's own outside address is public.
# Behind a provider's shared network (CGNAT) or a second router, opening the port isn't enough.
if [ "$UPNP" = 1 ] && [ -n "$PUBLIC" ]; then
  REACHLINE="Reachable from the internet: yes (your router opened FierCoin's port)."
elif [ -n "$ONION" ]; then
  REACHLINE="Reachable from the internet: through Tor. (Your router didn't open the port,
  and that's fine: the node also connects out and helps.)"
else
  REACHLINE="Reachable from the internet: not directly (your router didn't open the port).
  That's fine: the node still connects out and helps."
fi

cat <<EOF

=====================================================
  Your FierCoin home node is running. Thank you!
=====================================================
  $VERSION
  Blocks so far:    $BLOCKS (it catches up by itself in a few minutes)
  Connected to:     $PEERS other $PEERWORD
  $REACHLINE

  $ADDRLINE

  It starts by itself whenever this computer starts. It uses a little
  internet and very little disk space, and it holds no coins.

  Useful commands:
    $ASK getblockcount       (how many blocks)
    $ASK getconnectioncount  (how many computers)
    sudo systemctl restart fiercoind   (restart the node)
  Update:  run the same command again.
  Remove:  curl -fsSL $URL | sudo bash -s -- --uninstall
=====================================================
EOF
