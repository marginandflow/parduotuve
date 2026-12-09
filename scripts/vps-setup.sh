#!/usr/bin/env bash
# Set up HookReel on a fresh Ubuntu 24.04 VPS, served at https://app.tryhookreel.com.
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
[ -d app ] || git clone --depth 1 https://github.com/marginandflow/parduotuve app
git config --system --add safe.directory /opt/hookreel/app
git -C app fetch -q origin main && git -C app reset -q --hard origin/main
[ -d venv ] || python3 -m venv venv
venv/bin/pip install -q fastapi uvicorn python-multipart requests pillow edge-tts "rembg[cpu]"
# Background music: the royalty-free tracks MoneyPrinterTurbo ships (MIT repo), fetched once.
if [ ! -d music ]; then
  rm -rf /tmp/mpt-songs
  git clone -q --depth 1 --filter=blob:none --sparse https://github.com/harry0703/MoneyPrinterTurbo /tmp/mpt-songs
  git -C /tmp/mpt-songs sparse-checkout set resource/songs
  mkdir -p music && cp /tmp/mpt-songs/resource/songs/*.mp3 music/ && rm -rf /tmp/mpt-songs
fi
# MoneyPrinterTurbo was the old renderer: stop it if an older setup left it running.
if [ -f /etc/systemd/system/mpt.service ]; then
  systemctl disable --now mpt || true
  rm -f /etc/systemd/system/mpt.service
  rm -rf mpt
fi
mkdir -p output
chown -R hookreel:hookreel /opt/hookreel

if [ ! -f /etc/hookreel.env ]; then
  : "${HOOKREEL_ADMIN_TOKEN:?set HOOKREEL_ADMIN_TOKEN on the first run}"
  printf 'HOOKREEL_ADMIN_TOKEN=%s\n' "$HOOKREEL_ADMIN_TOKEN" > /etc/hookreel.env
  chmod 600 /etc/hookreel.env
fi

cat > /etc/systemd/system/hookreel.service <<'EOF'
[Unit]
Description=HookReel web app
After=network-online.target
[Service]
User=hookreel
WorkingDirectory=/opt/hookreel/app
EnvironmentFile=/etc/hookreel.env
Environment=HOOKREEL_OUT=/opt/hookreel/output HOOKREEL_MUSIC=/opt/hookreel/music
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
# Fetch the cut-out model now, not on a customer's first job.
sudo -u hookreel HOME=/opt/hookreel venv/bin/python -c "from rembg import new_session; new_session('isnet-general-use')"
systemctl enable --now hookreel caddy hookreel-update.timer
systemctl restart hookreel caddy
echo "HookReel set up for https://$DOMAIN"
