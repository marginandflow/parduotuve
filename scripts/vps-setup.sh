#!/usr/bin/env bash
# Set up HookReel + MoneyPrinterTurbo on a fresh Ubuntu 24.04 VPS, served at https://app.tryhookreel.com.
# Run as root. Safe to run again: it updates the code and restarts the services.
# Needs HOOKREEL_ADMIN_TOKEN on the first run; later runs keep /etc/hookreel.env.
# A timer fetches main every 5 minutes and runs this script again when it changed.
set -euo pipefail
export HOME=${HOME:-/root}  # post-install hooks run without HOME
exec > >(tee -a /var/log/hookreel-setup.log) 2>&1
DOMAIN=${DOMAIN:-app.tryhookreel.com}

export DEBIAN_FRONTEND=noninteractive
apt-get update -q
apt-get install -y -q git python3-venv python3-pip ffmpeg fonts-dejavu-core caddy curl

id hookreel >/dev/null 2>&1 || useradd --system --create-home --home-dir /opt/hookreel hookreel
cd /opt/hookreel
[ -d mpt ] || git clone --depth 1 https://github.com/harry0703/MoneyPrinterTurbo mpt
[ -d app ] || git clone --depth 1 https://github.com/marginandflow/parduotuve app
git config --system --add safe.directory /opt/hookreel/app
git -C app fetch -q origin main && git -C app reset -q --hard origin/main
[ -d venv ] || python3 -m venv venv
venv/bin/pip install -q -r mpt/requirements.txt fastapi uvicorn python-multipart requests
# The MoneyPrinterTurbo API has no password: keep it on localhost.
[ -f mpt/config.toml ] || sed 's/^listen_host = "0.0.0.0"/listen_host = "127.0.0.1"/' mpt/config.example.toml > mpt/config.toml
mkdir -p output
chown -R hookreel:hookreel /opt/hookreel

if [ ! -f /etc/hookreel.env ]; then
  : "${HOOKREEL_ADMIN_TOKEN:?set HOOKREEL_ADMIN_TOKEN on the first run}"
  printf 'HOOKREEL_ADMIN_TOKEN=%s\n' "$HOOKREEL_ADMIN_TOKEN" > /etc/hookreel.env
  chmod 600 /etc/hookreel.env
fi

cat > /etc/systemd/system/mpt.service <<'EOF'
[Unit]
Description=MoneyPrinterTurbo API
After=network-online.target
[Service]
User=hookreel
WorkingDirectory=/opt/hookreel/mpt
ExecStart=/opt/hookreel/venv/bin/python main.py
Restart=always
[Install]
WantedBy=multi-user.target
EOF

cat > /etc/systemd/system/hookreel.service <<'EOF'
[Unit]
Description=HookReel web app
After=mpt.service
[Service]
User=hookreel
WorkingDirectory=/opt/hookreel/app
EnvironmentFile=/etc/hookreel.env
Environment=HOOKREEL_OUT=/opt/hookreel/output MPT_URL=http://127.0.0.1:8080
ExecStart=/opt/hookreel/venv/bin/uvicorn hookreel.app:app --host 127.0.0.1 --port 8000 --proxy-headers
Restart=always
[Install]
WantedBy=multi-user.target
EOF

cat > /etc/caddy/Caddyfile <<EOF
$DOMAIN {
	reverse_proxy 127.0.0.1:8000
}
EOF

cat > /etc/systemd/system/hookreel-update.service <<'EOF'
[Unit]
Description=Deploy new HookReel commits from GitHub
[Service]
Type=oneshot
ExecStart=/bin/bash -c '! curl -s -m 5 127.0.0.1:8000/health | grep -q busy && cd /opt/hookreel/app && git fetch -q origin main && test "$$(git rev-parse HEAD)" != "$$(git rev-parse origin/main)" && git show origin/main:scripts/vps-setup.sh > /root/vps-setup.sh && bash /root/vps-setup.sh || true'
EOF
cat > /etc/systemd/system/hookreel-update.timer <<'EOF'
[Timer]
OnBootSec=2min
OnUnitActiveSec=5min
[Install]
WantedBy=timers.target
EOF

systemctl daemon-reload
systemctl enable --now mpt hookreel caddy hookreel-update.timer
systemctl restart mpt hookreel caddy
echo "HookReel set up for https://$DOMAIN"
