#!/bin/bash
# FierCoin server setup: runs a FierCoin node (the network's always-on meeting point),
# the FierCoin Explorer website, and the FierCoin web wallet for iPhone.
# A free secure (https) address is set up automatically: https://<ip-with-dashes>.sslip.io
#
# Use on a fresh Ubuntu 24.04 or 26.04 server, logged in as root:
#   curl -fsSL https://raw.githubusercontent.com/NEST4FIER/gittest/claude/salon-work-website-95l1m7/fiercoin-release/server/install.sh | bash
#
# Safe to run again: it updates the programs and keeps the blockchain.
#
# It also gives welcome coins (25 FIRC for each new wallet, from the node's "welcome"
# wallet), and keeps blocks coming: when no new block has come for 10 minutes, the server
# mines with one low-priority thread into that wallet (see fiercoin-keeper). For a
# different gift: FIERCOIN_WELCOME=10 (0 turns welcome coins off).
set -euo pipefail

BASE="${FIERCOIN_BASE:-https://raw.githubusercontent.com/NEST4FIER/gittest/claude/salon-work-website-95l1m7/fiercoin-release/server/bin}"
APP=/opt/fiercoin
DATA=/var/lib/fiercoin
WELCOME="${FIERCOIN_WELCOME:-25}"

say() { printf '\n\033[1;33m==> %s\033[0m\n' "$*"; }
die() { printf '\n\033[1;31mERROR: %s\033[0m\n' "$*" >&2; exit 1; }

[ "$(id -u)" = 0 ] || die "Please run this as root (or put 'sudo' in front)."
[ "$(uname -m)" = x86_64 ] || die "This server is $(uname -m); FierCoin's server files are for x86_64 (Intel/AMD) servers."
. /etc/os-release
case "${ID:-}:${VERSION_ID:-}" in
  ubuntu:24.04 | ubuntu:26.04) ;;
  *) die "Please use Ubuntu 24.04 or 26.04 (this server is ${PRETTY_NAME:-unknown}). Nothing was changed." ;;
esac
[[ "$WELCOME" =~ ^[0-9]+([.][0-9]+)?$ ]] || die "FIERCOIN_WELCOME must be a number of FIRC, like 25."

say "Installing the web server, Tor and the firewall"
export DEBIAN_FRONTEND=noninteractive
# On a brand-new server, Ubuntu's automatic updates may be using apt: wait for them (up to 10 min).
APT="apt-get -o DPkg::Lock::Timeout=600"
$APT update -qq
# FierCoin's programs need no other packages: every library but the C library is built in.
$APT install -y -qq curl ca-certificates ufw caddy tor >/dev/null

say "Downloading FierCoin"
TMP=$(mktemp -d)
trap 'rm -rf "$TMP"' EXIT
for f in fiercoind fiercoin-cli fiercoin-explorer fiercoin-keeper SHA256SUMS; do
  curl -fsSL "$BASE/$f" -o "$TMP/$f" || die "Could not download $f"
done
(cd "$TMP" && sha256sum -c SHA256SUMS >/dev/null) || die "Downloaded files are damaged (checksum mismatch). Try again."

say "Installing"
id fiercoin >/dev/null 2>&1 || useradd --system --home-dir "$DATA" --shell /usr/sbin/nologin fiercoin
mkdir -p "$APP" "$DATA"
systemctl stop fiercoin-keeper 2>/dev/null || true # first, so it can stop any mining it started
systemctl stop fiercoin-explorer 2>/dev/null || true
systemctl stop fiercoind 2>/dev/null || true
install -m 755 "$TMP/fiercoind" "$TMP/fiercoin-cli" "$TMP/fiercoin-explorer" "$TMP/fiercoin-keeper" "$APP/"
ln -sf "$APP/fiercoin-cli" /usr/local/bin/fiercoin-cli

if [ ! -f "$DATA/fiercoin.conf" ]; then
  cat > "$DATA/fiercoin.conf" <<'EOF'
# FierCoin server settings
server=1
txindex=1
listen=1
rpcbind=127.0.0.1
rpcallowip=127.0.0.1
maxconnections=64
dbcache=100
# The fee for the welcome coins (there are too few payments yet for the node to work one out).
fallbackfee=0.0001
EOF
fi
# Servers set up before welcome coins had the node's wallet turned off, and no fee setting.
sed -i '/^disablewallet=1$/d' "$DATA/fiercoin.conf"
grep -q '^fallbackfee=' "$DATA/fiercoin.conf" || printf '\n# The fee for the welcome coins.\nfallbackfee=0.0001\n' >>"$DATA/fiercoin.conf"

# The explorer's Network page counts connected computers by country (never showing their
# addresses), using the free DB-IP country list (CC BY 4.0). Refreshed when over 25 days old.
GEO="$DATA/dbip-country-lite.csv.gz"
if [ -z "$(find "$GEO" -mtime -25 2>/dev/null)" ]; then
  for month in "$(date -u +%Y-%m)" "$(date -u -d "$(date -u +%Y-%m-15) -1 month" +%Y-%m)"; do
    # (This month's file appears a few days into the month; until then last month's is used.)
    if curl -fsL --max-time 180 "https://download.db-ip.com/free/dbip-country-lite-$month.csv.gz" -o "$GEO.tmp" && gzip -t "$GEO.tmp" 2>/dev/null; then
      mv -f "$GEO.tmp" "$GEO"
      break
    fi
  done
  rm -f "$GEO.tmp"
  [ -f "$GEO" ] || echo "The country list for the explorer's map couldn't be downloaded. The map shows totals only."
fi
chown -R fiercoin:fiercoin "$DATA"

cat > /etc/systemd/system/fiercoind.service <<EOF
[Unit]
Description=FierCoin node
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
NoNewPrivileges=true
PrivateTmp=true

[Install]
WantedBy=multi-user.target
EOF

cat > /etc/systemd/system/fiercoin-explorer.service <<EOF
[Unit]
Description=FierCoin Explorer website
After=fiercoind.service
Requires=fiercoind.service

[Service]
User=fiercoin
Group=fiercoin
ExecStart=$APP/fiercoin-explorer -datadir=$DATA -listen 127.0.0.1:8080 -nobrowser -welcome $WELCOME -geoip $DATA/dbip-country-lite.csv.gz
Restart=always
RestartSec=10
NoNewPrivileges=true
PrivateTmp=true

[Install]
WantedBy=multi-user.target
EOF

cat > /etc/systemd/system/fiercoin-keeper.service <<EOF
[Unit]
Description=FierCoin keeper (mines when no new block has come for 10 minutes)
After=fiercoind.service

[Service]
User=fiercoin
Group=fiercoin
ExecStart=$APP/fiercoin-keeper
Restart=always
RestartSec=30
NoNewPrivileges=true
PrivateTmp=true

[Install]
WantedBy=multi-user.target
EOF

IP=$(curl -fsS -4 https://api.ipify.org 2>/dev/null || hostname -I | awk '{print $1}')
HOST="${IP//./-}.sslip.io"

say "Setting up the secure web address https://$HOST"
cat > /etc/caddy/Caddyfile <<EOF
# FierCoin: secure (https) address for the explorer and the iPhone web wallet.
$HOST {
	encode gzip
	reverse_proxy 127.0.0.1:8080
}

# The plain address (http://$IP) keeps working too.
http://$IP {
	encode gzip
	reverse_proxy 127.0.0.1:8080
}
EOF

say "Opening the firewall (SSH, website, FierCoin network)"
ufw allow 22/tcp >/dev/null
ufw allow 80/tcp >/dev/null
ufw allow 443/tcp >/dev/null
ufw allow 29333/tcp >/dev/null
ufw --force enable >/dev/null

say "Setting up Tor (a private .onion address for this node)"
# The node makes its own .onion address through Tor's control port (FierCoin's default
# settings already ask for it). Tor problems never stop the install: the node then just
# runs without an .onion address.
TOR_OK=1
if grep -q '^# >>> FierCoin Tor control' /etc/tor/torrc 2>/dev/null; then
  : # already added on an earlier run
elif grep -Eq '^[[:space:]]*ControlPort' /etc/tor/torrc 2>/dev/null; then
  # A second ControlPort on the same port would stop Tor from starting.
  echo "Tor already has its own ControlPort in /etc/tor/torrc, so it was left alone."
  echo "For a .onion address, the fiercoin user must be able to use it (cookie auth"
  echo "readable by the debian-tor group: CookieAuthFileGroupReadable 1)."
else
  cat >> /etc/tor/torrc <<'EOF' || TOR_OK=0

# >>> FierCoin Tor control (added by the FierCoin installer)
# Lets the FierCoin node create and keep its own .onion address.
ControlPort 9051
CookieAuthentication 1
CookieAuthFileGroupReadable 1
# <<< FierCoin Tor control
EOF
fi
usermod -aG debian-tor fiercoin || TOR_OK=0
systemctl enable tor >/dev/null 2>&1 || true
# On Ubuntu, "tor" is only a wrapper that always succeeds; the real Tor is tor@default.
systemctl restart tor@default || TOR_OK=0
systemctl is-active --quiet tor@default || TOR_OK=0

say "Starting FierCoin"
systemctl daemon-reload
systemctl enable --now fiercoind >/dev/null 2>&1
CLI=("$APP/fiercoin-cli" -datadir="$DATA")
for _ in $(seq 1 90); do # the node reads its blockchain before it answers
  "${CLI[@]}" getblockcount >/dev/null 2>&1 && break
  sleep 2
done

# The welcome wallet: welcome coins are paid from it, and the server's mining fills it.
WELCOME_ADDR=""
if ! "${CLI[@]}" listwallets 2>/dev/null | grep -q '"welcome"'; then
  "${CLI[@]}" loadwallet welcome true >/dev/null 2>&1 ||
    "${CLI[@]}" -named createwallet wallet_name=welcome load_on_startup=true >/dev/null 2>&1 || true
fi
if "${CLI[@]}" listwallets 2>/dev/null | grep -q '"welcome"'; then
  WELCOME_ADDR=$("${CLI[@]}" -rpcwallet=welcome getaddressesbylabel "top up" 2>/dev/null | grep -Eo '"[a-z0-9]{20,}"' | head -1 | tr -d '"' || true)
  [ -n "$WELCOME_ADDR" ] || WELCOME_ADDR=$("${CLI[@]}" -rpcwallet=welcome getnewaddress "top up" bech32 2>/dev/null || true)
fi

systemctl enable --now fiercoin-explorer >/dev/null 2>&1
systemctl enable fiercoin-keeper >/dev/null 2>&1
systemctl restart fiercoin-keeper
systemctl enable caddy >/dev/null 2>&1
systemctl restart caddy || true # if it didn't start, the check below says so and shows why
sleep 5

if systemctl is-active --quiet fiercoind && systemctl is-active --quiet fiercoin-explorer && systemctl is-active --quiet caddy && systemctl is-active --quiet fiercoin-keeper; then
  # Wait up to 60 seconds for the node's .onion address.
  ONION=""
  if [ "$TOR_OK" = 1 ]; then
    for _ in $(seq 1 30); do
      ONION=$("$APP/fiercoin-cli" -datadir="$DATA" getnetworkinfo 2>/dev/null | grep -Eo '[a-z2-7]{56}\.onion' | head -1 || true)
      [ -n "$ONION" ] && break
      sleep 2
    done
  fi
  if [ -n "$ONION" ]; then
    TORLINE="Private (Tor) address: $ONION:29333"
  elif [ "$TOR_OK" = 1 ]; then
    TORLINE="Private (Tor) address: not ready yet. Check in a few minutes with:
    fiercoin-cli -datadir=$DATA getnetworkinfo   (look for .onion)"
  else
    TORLINE="Private (Tor) address: Tor could not be set up. The node works without it."
  fi
  if [ "$WELCOME" = 0 ]; then
    WELCOMELINE="Welcome coins:      off (FIERCOIN_WELCOME=0)"
  elif [ -n "$WELCOME_ADDR" ]; then
    WELCOMELINE="Welcome coins:      $WELCOME FIRC for each new wallet, from this server's
    welcome wallet. Wallets only offer them while it has coins: this
    server's mining fills it, and you can add some yourself.
    To add coins to it, send FIRC to: $WELCOME_ADDR"
  else
    WELCOMELINE="Welcome coins:      the welcome wallet could not be set up, so none are given.
    Run this installer again to retry."
  fi
  if [ -e "$DATA/keeper.off" ]; then
    KEEPERLINE="Keeping blocks coming: off ($DATA/keeper.off is there)."
  else
    KEEPERLINE="Keeping blocks coming: when no new block has come for 10 minutes,
    this server mines with one low-priority thread into the welcome
    wallet, and stops when a block comes in. To turn this off:
      touch $DATA/keeper.off"
  fi
  cat <<EOF

=====================================================
  FierCoin server is running!
=====================================================
  Explorer website:   https://$HOST   (or http://$IP)
  iPhone web wallet:  https://$HOST/wallet/
  Network address:    $IP:29333
  $TORLINE
  $WELCOMELINE
  $KEEPERLINE

  Next steps:
  - Ask friends to run a home node, so the network doesn't depend on
    this server alone: one command on a Raspberry Pi or an old PC.
    See the website's "Run a node at home" page (node.html).
  - There's nothing to set up on the wallets. The PC and Android apps
    find the FierCoin network by themselves through the built-in seed
    node (68.183.155.121:29333), then learn about other computers on
    their own. This server joins the network the same way.
  - Optional: you can also connect a wallet to this server by hand,
    for example if it's an extra server that isn't in the built-in
    seed list yet:
      Android app: More > Connect to other computers,
        type $IP and tap Connect.
      PC wallet: Settings > Options > Open Configuration File, add:
          addnode=$IP:29333
        then restart FierCoin.

  Useful commands on this server:
    fiercoin-cli -datadir=$DATA getblockcount      (how many blocks)
    fiercoin-cli -datadir=$DATA getconnectioncount (how many computers connected)
    fiercoin-cli -datadir=$DATA -rpcwallet=welcome getbalances (coins in the welcome wallet)
    journalctl -u fiercoin-keeper                  (when this server mined)
    systemctl restart fiercoind fiercoin-explorer caddy fiercoin-keeper  (restart everything)
=====================================================
EOF
else
  for unit in fiercoind fiercoin-explorer caddy fiercoin-keeper; do
    systemctl is-active --quiet "$unit" && continue
    echo "--- $unit is not running. Its last messages:"
    journalctl -u "$unit" --no-pager -n 15 2>/dev/null | grep -vE ']: [A-Za-z_][A-Za-z0-9_.]*=' | cut -c1-400 || true
  done
  die "Something did not start. Send a screenshot of the text above."
fi
