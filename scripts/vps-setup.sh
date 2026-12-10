#!/usr/bin/env bash
# Removes the retired HookReel app from the VPS. The update timer runs this once when it sees this commit.
# Leaves the OS, installed packages and anything else on the server untouched.
set -uo pipefail
exec > >(tee -a /var/log/hookreel-teardown.log) 2>&1
systemctl disable --now hookreel.service hookreel-update.timer || true
rm -f /etc/systemd/system/hookreel.service /etc/systemd/system/hookreel-update.timer /etc/systemd/system/hookreel-update.service
systemctl daemon-reload
# Caddy served only app.tryhookreel.com: leave it installed with an empty config.
printf '# app.tryhookreel.com retired\n' > /etc/caddy/Caddyfile
systemctl reload caddy 2>/dev/null || systemctl restart caddy || true
rm -rf /opt/hookreel /etc/hookreel.env /root/vps-setup.sh
userdel hookreel 2>/dev/null || true
echo "HookReel removed $(date -Is)"
