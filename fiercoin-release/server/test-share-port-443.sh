#!/bin/bash
# For the server test on GitHub's machines only; install.sh never uses this.
# Some of those machines run GitHub's own "outbound-proxy" on 127.0.0.2:443. Caddy listens on
# port 443 of every address, so there it can't start ("address already in use"). A normal
# server doesn't have that program. Where port 443 is taken on a 127.x address, this makes Caddy
# listen on the machine's main address only, so both can run. Otherwise it changes nothing.
set -euo pipefail
if ! ss -Hlnt 'sport = :443' | awk '{print $4}' | grep -q '^127\.'; then
  echo "Port 443 is free: nothing to do."
  exit 0
fi
ip=$(ip -4 route get 1.1.1.1 | grep -oP 'src \K\S+')
echo "Port 443 is taken on a 127.x address: the test's Caddy will listen on $ip only."
mkdir -p /etc/systemd/system/caddy.service.d
cat > /etc/systemd/system/caddy.service.d/test-share-port-443.conf <<EOF
[Service]
ExecStartPre=+/bin/sh -c 'grep -q default_bind /etc/caddy/Caddyfile || sed -i "1i {\\\\n\\\\tdefault_bind $ip\\\\n}" /etc/caddy/Caddyfile'
EOF
systemctl daemon-reload
