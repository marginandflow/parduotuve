#!/usr/bin/env bash
# Run HookReel on this computer, then open http://127.0.0.1:8000.
# Sign up with any email in the form (stored in .local/output/hookreel.db).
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
[ -d "$LOCAL/venv" ] || "$PY" -m venv "$LOCAL/venv"
echo "Installing packages (first run takes a few minutes)..."
"$LOCAL/venv/bin/pip" install -q fastapi uvicorn python-multipart requests pillow edge-tts "rembg[cpu]"

echo "HookReel: http://127.0.0.1:8000   (Ctrl+C to stop)"
(sleep 3; command -v open >/dev/null && open http://127.0.0.1:8000 || true) &
HOOKREEL_OUT="$LOCAL/output" HOOKREEL_MUSIC="$LOCAL/music" \
  "$LOCAL/venv/bin/uvicorn" hookreel.app:app --host 127.0.0.1 --port 8000
