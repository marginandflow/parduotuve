#!/usr/bin/env bash
# Run HookReel and MoneyPrinterTurbo on this computer, then open http://127.0.0.1:8000.
# Access code for the form: demo
set -euo pipefail
cd "$(dirname "$0")/.."
LOCAL=.local

PY=""
for c in python3.13 python3.12 python3.11 python3; do
  if command -v "$c" >/dev/null && "$c" -c 'import sys; sys.exit(sys.version_info < (3, 11))'; then PY=$c; break; fi
done
[ -n "$PY" ] || { echo "Need Python 3.11+. On a Mac: brew install python@3.12"; exit 1; }
command -v ffmpeg >/dev/null || { echo "Need ffmpeg. On a Mac: brew install ffmpeg"; exit 1; }

mkdir -p "$LOCAL"
[ -d "$LOCAL/mpt" ] || git clone --depth 1 https://github.com/harry0703/MoneyPrinterTurbo "$LOCAL/mpt"
[ -d "$LOCAL/venv" ] || "$PY" -m venv "$LOCAL/venv"
echo "Installing packages (first run takes a few minutes)..."
"$LOCAL/venv/bin/pip" install -q -r "$LOCAL/mpt/requirements.txt" fastapi uvicorn python-multipart requests
if [ ! -f "$LOCAL/mpt/config.toml" ]; then
  # Listen on this computer only: the MoneyPrinterTurbo API has no password.
  sed 's/^listen_host = "0.0.0.0"/listen_host = "127.0.0.1"/' "$LOCAL/mpt/config.example.toml" > "$LOCAL/mpt/config.toml"
fi

(cd "$LOCAL/mpt" && exec ../venv/bin/python main.py > ../mpt.log 2>&1) &
MPT_PID=$!
trap 'kill $MPT_PID 2>/dev/null' EXIT
echo "Starting MoneyPrinterTurbo..."
for _ in $(seq 1 60); do
  curl -s --noproxy '*' http://127.0.0.1:8080/ping >/dev/null && break
  kill -0 $MPT_PID 2>/dev/null || { echo "MoneyPrinterTurbo stopped. See $LOCAL/mpt.log"; exit 1; }
  sleep 2
done

echo "HookReel: http://127.0.0.1:8000   access code: demo   (Ctrl+C to stop)"
(sleep 3; command -v open >/dev/null && open http://127.0.0.1:8000 || true) &
HOOKREEL_ACCESS_CODES=demo HOOKREEL_OUT="$LOCAL/output" MPT_URL=http://127.0.0.1:8080 \
  "$LOCAL/venv/bin/uvicorn" hookreel.app:app --host 127.0.0.1 --port 8000
