#!/bin/bash
# wFIER reserves reporter: installs or updates it on a home computer that already runs the FierCoin home node.
# It never goes on the bridge server. Safe to run again: it keeps the key, the settings and the saved state.
#   curl -fsSL https://raw.githubusercontent.com/NEST4FIER/gittest/claude/salon-work-website-95l1m7/fiercoin-release/reserves-reporter/install.sh | sudo bash
# From a copy of this folder:  sudo bash install.sh
# To remove it, add --uninstall (after a pipe: "sudo bash -s -- --uninstall"). The key file is kept, because it may still
# hold a little ETH.
set -euo pipefail

BASE="${WFIER_REPORTER_BASE:-https://raw.githubusercontent.com/NEST4FIER/gittest/claude/salon-work-website-95l1m7/fiercoin-release/reserves-reporter}"
FILES=(reporter.py requirements.lock rpc-allowed.txt)
APP=/opt/wfier-reporter
ETC=/etc/wfier-reporter
DATA=/var/lib/wfier-reporter
USR=wfier-reporter
NODE_DATA=/var/lib/fiercoin
CONF=$NODE_DATA/fiercoin.conf
UNIT=/etc/systemd/system/wfier-reporter.service
AS_NODE=(runuser -u fiercoin --) # the node's own folder is only ever touched as its own user

say() { printf '\n\033[1;33m==> %s\033[0m\n' "$*"; }
die() { printf '\n\033[1;31mERROR: %s\033[0m\n' "$*" >&2; exit 1; }

[ "$(id -u)" = 0 ] || die "Please put 'sudo' in front of 'bash'."
for unit in fiercoin-explorer fiercoin-bridge; do
  [ ! -e "/etc/systemd/system/$unit.service" ] ||
    die "This is the bridge server. The reporter must live on a different computer, so one break-in can't do both jobs."
done

drop_node_login() { "${AS_NODE[@]}" sed -i '/^# >>> wFIER reporter/,/^# <<< wFIER reporter/d' "$CONF"; }

if [ "${1:-}" = --uninstall ]; then
  say "Removing the reserves reporter"
  systemctl disable --now wfier-reporter 2>/dev/null || true
  rm -f "$UNIT" /usr/local/bin/wfier-report
  systemctl daemon-reload
  rm -rf "$APP" "$ETC"
  if [ -f "$CONF" ]; then drop_node_login; systemctl restart fiercoind || true; fi
  echo "Done. The key is kept in $DATA/key."
  echo "Also take its job away: on BaseScan, from your CoolWallet, revokeRole for this computer's address."
  exit 0
fi

[ -x /opt/fiercoin/fiercoind ] && [ -f "$CONF" ] ||
  die "The FierCoin home node isn't on this computer yet. Install that first; the reporter counts coins with it."
case "$(dpkg --print-architecture)" in
  arm64 | amd64) ;;
  *) die "This is a 32-bit system. The reporter needs a 64-bit one ('Raspberry Pi OS (64-bit)')." ;;
esac

say "Installing what it needs"
export DEBIAN_FRONTEND=noninteractive
apt-get -o DPkg::Lock::Timeout=600 update -qq || true
apt-get -o DPkg::Lock::Timeout=600 install -y -qq python3 python3-venv ca-certificates curl >/dev/null
# Beside this script when it was started from a copy of the folder; downloaded when it came through a pipe.
SELF="${BASH_SOURCE[0]:-}"
if [ -n "$SELF" ] && [ -f "$SELF" ]; then
  HERE=$(cd "$(dirname "$SELF")" && pwd)
else
  HERE=$(mktemp -d)
  trap 'rm -rf "$HERE"' EXIT
  for f in "${FILES[@]}" SHA256SUMS; do
    curl -fsSL "$BASE/$f" -o "$HERE/$f" || die "Could not download $f. Check the internet connection and try again."
  done
fi
(cd "$HERE" && sha256sum -c --quiet SHA256SUMS) || die "The files are damaged or don't belong together. Nothing was installed."
id "$USR" >/dev/null 2>&1 || useradd --system --home-dir "$DATA" --shell /usr/sbin/nologin "$USR"
install -d -m 755 "$APP"
install -d -m 750 -o root -g "$USR" "$ETC"
install -d -m 700 -o "$USR" -g "$USR" "$DATA"
systemctl stop wfier-reporter 2>/dev/null || true
install -m 644 "$HERE/reporter.py" "$HERE/requirements.lock" "$APP/"
rm -rf "$APP/venv"
python3 -m venv "$APP/venv"
# Every package must match the fingerprint written down when this was tested.
"$APP/venv/bin/pip" install -q --disable-pip-version-check --require-hashes --only-binary=:all: -r "$APP/requirements.lock"

if [ ! -e "$ETC/settings" ]; then
  PASS=$(python3 -c 'import secrets; print(secrets.token_hex(32))')
  (umask 027; cat >"$ETC/settings" <<EOF
# wFIER reserves reporter settings
CUSTODY_ADDRESS=firc1qr59zyxgxd3kujd3k4qcrxyfayvwjc99k46f8u5
TOKEN_ADDRESS=0xBd450459D86bACC61D590EAbfa025A592E7a29c8
EXPLORER_URL=https://68-183-155-121.sslip.io
BASE_RPC_URL=https://mainnet.base.org
KEY_FILE=$DATA/key
STATE_FILE=$DATA/state.json
FIERCOIN_RPC_USER=wfier-reporter
FIERCOIN_RPC_PASS=$PASS
# The most the reported number may go up in 24 hours, in FIRC. Past this, report by hand from the CoolWallet.
# The rise is counted in total: while a bigger deposit waits for a report by hand, smaller ones wait too.
MAX_RISE_PER_DAY=1,000
EOF
  )
  chown "root:$USR" "$ETC/settings"
fi

say "Letting it read the FierCoin node (looking only)"
AUTH=$(python3 - "$ETC/settings" <<'EOF'
import hashlib, hmac, re, secrets, sys
password = re.search(r"^FIERCOIN_RPC_PASS=(\S+)$", open(sys.argv[1]).read(), re.M).group(1)
salt = secrets.token_hex(16)
print(f"wfier-reporter:{salt}${hmac.new(salt.encode(), password.encode(), hashlib.sha256).hexdigest()}")
EOF
)
[ ! -L "$CONF" ] || die "$CONF is a link, not a file."
drop_node_login
OLD=$("${AS_NODE[@]}" cat "$CONF")
# Goes first in the file, so it can't end up inside a section for another network.
{
  echo "# >>> wFIER reporter (a login that can only look; added by its installer)"
  echo "rpcauth=$AUTH"
  echo "rpcwhitelist=wfier-reporter:$(cat "$HERE/rpc-allowed.txt")"
  echo "rpcwhitelistdefault=0"
  echo "# <<< wFIER reporter"
  printf '%s\n' "$OLD"
} | "${AS_NODE[@]}" tee "$CONF.new" >/dev/null
"${AS_NODE[@]}" chmod 600 "$CONF.new"
"${AS_NODE[@]}" mv "$CONF.new" "$CONF"
systemctl restart fiercoind

RUN=(runuser -u "$USR" -- "$APP/venv/bin/python" "$APP/reporter.py" --settings "$ETC/settings")
if [ ! -e "$DATA/key" ]; then
  say "Making this computer's own key"
  "${RUN[@]}" new-key >/dev/null
fi

cat >"$UNIT" <<EOF
[Unit]
Description=wFIER reserves reporter
After=network-online.target fiercoind.service
Wants=network-online.target

[Service]
User=$USR
Group=$USR
ExecStart=$APP/venv/bin/python $APP/reporter.py --settings $ETC/settings run
Restart=always
RestartSec=60
NoNewPrivileges=true
PrivateTmp=true
PrivateDevices=true
ProtectHome=true
ProtectSystem=strict
ReadWritePaths=$DATA
MemoryMax=400M

[Install]
WantedBy=multi-user.target
EOF
cat >/usr/local/bin/wfier-report <<EOF
#!/bin/sh
# Shows what the reserves reporter sees. Sends nothing.
[ "\$(id -u)" = 0 ] || exec sudo "\$0"
exec runuser -u $USR -- $APP/venv/bin/python $APP/reporter.py --settings $ETC/settings check
EOF
chmod 755 /usr/local/bin/wfier-report
systemctl daemon-reload
systemctl enable wfier-reporter >/dev/null 2>&1
systemctl restart wfier-reporter

ADDRESS=$("$APP/venv/bin/python" -c 'import sys; from eth_account import Account; print(Account.from_key(open(sys.argv[1]).read().strip()).address)' "$DATA/key")
cat <<EOF

=====================================================
  The reserves reporter is installed.
=====================================================
  This computer's address (public, safe to share):

      $ADDRESS

  It can't report yet. It waits until your CoolWallet gives
  that address the reporter job and a little ETH on Base.

  See what it sees, any time:   wfier-report
  Its diary:                    journalctl -u wfier-reporter -n 30
=====================================================
EOF
