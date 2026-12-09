"""Render hook scripts into videos through a running MoneyPrinterTurbo API."""

import os
import subprocess
import time
from urllib.parse import urljoin

import requests
from PIL import Image, ImageDraw, ImageFont

MPT_URL = os.environ.get("MPT_URL", "http://127.0.0.1:8080")
_FONTS = (
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",  # Debian/Ubuntu
    "/System/Library/Fonts/Supplemental/Arial Bold.ttf",  # macOS
    "C:/Windows/Fonts/arialbd.ttf",  # Windows
)
FONT = os.environ.get("HOOKREEL_FONT") or next((f for f in _FONTS if os.path.exists(f)), _FONTS[0])
DISCLOSURE = "AI-generated video"
WATERMARK = "Made free with tryhookreel.com"


def _api(path: str) -> str:
    return urljoin(MPT_URL.rstrip("/") + "/", "api/v1/" + path)


def upload_image(path: str) -> str:
    with open(path, "rb") as f:
        r = requests.post(_api("video_materials"), files={"file": (os.path.basename(path), f)}, timeout=120)
    if not r.ok:
        raise RuntimeError(f"photo upload failed: {r.json().get('message', r.text) if r.headers.get('content-type', '').startswith('application/json') else r.text}")
    return r.json()["data"]["file"]


def video_payload(script: str, product_name: str, materials: list[str], voice: str) -> dict:
    return {
        "video_subject": product_name,
        "video_script": script,
        "video_terms": [product_name],
        "video_aspect": "9:16",
        "video_source": "local",
        "video_materials": [{"provider": "local", "url": m, "duration": 0} for m in materials],
        "image_motion": "zoom",
        "video_clip_duration": 3,
        "video_count": 1,
        "voice_name": voice,
        "bgm_type": "random",
        "bgm_volume": 0.15,
        "subtitle_enabled": True,
        "subtitle_position": "two_thirds_bottom",
        "font_size": 64,
    }


def start_video(payload: dict) -> str:
    r = requests.post(_api("videos"), json=payload, timeout=60)
    r.raise_for_status()
    return r.json()["data"]["task_id"]


def wait_video(task_id: str, timeout_s: int = 900) -> str:
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        r = requests.get(_api(f"tasks/{task_id}"), timeout=30)
        r.raise_for_status()
        data = r.json()["data"]
        if data.get("state") == -1:
            raise RuntimeError(f"{data.get('failed_stage') or 'render'} step failed: {data.get('error') or 'unknown error'}")
        if data.get("state") == 1 and data.get("videos"):
            return urljoin(MPT_URL.rstrip("/") + "/", data["videos"][0])
        time.sleep(3)
    raise TimeoutError(f"MoneyPrinterTurbo task {task_id} did not finish in {timeout_s}s")


def download(url: str, dest: str) -> str:
    with requests.get(url, stream=True, timeout=300) as r:
        r.raise_for_status()
        with open(dest, "wb") as f:
            for chunk in r.iter_content(1 << 20):
                f.write(chunk)
    return dest


def _label_png(dest: str, text: str, size: int, alpha: int) -> str:
    """Draw a text box with Pillow: Homebrew's ffmpeg ships without the drawtext filter."""
    try:
        font = ImageFont.truetype(FONT, size)
    except OSError:
        font = ImageFont.load_default(size=size)
    l, t, r, b = font.getbbox(text)
    pad = size // 3
    im = Image.new("RGBA", (r - l + 2 * pad, b - t + 2 * pad), (0, 0, 0, alpha // 2))
    ImageDraw.Draw(im).text((pad - l, pad - t), text, font=font, fill=(255, 255, 255, alpha))
    im.save(dest)
    return dest


def add_disclosure(src: str, dest: str, watermark: bool = False) -> str:
    """Burn a visible AI label in: TikTok and the EU AI Act (Art. 50) expect one on synthetic media.
    Free-plan videos also get a large watermark across the middle."""
    width = int(subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width", "-of", "csv=p=0", src],
        capture_output=True, text=True, check=True,
    ).stdout.strip())
    pngs = [_label_png(dest + ".label.png", DISCLOSURE, max(14, width // 27), 220)]  # 40 px on 1080 wide
    graph = "[0][1]overlay=W-w-24:24"
    if watermark:
        pngs.append(_label_png(dest + ".mark.png", WATERMARK, max(20, width // 13), 150))
        graph += "[v];[v][2]overlay=(W-w)/2:(H-h)/2"
    try:
        inputs = [a for p in pngs for a in ("-i", p)]
        r = subprocess.run(
            ["ffmpeg", "-y", "-loglevel", "error", "-i", src, *inputs,
             "-filter_complex", graph, "-c:a", "copy", dest],
            capture_output=True, text=True,
        )
    finally:
        for p in pngs:
            os.remove(p)
    if r.returncode:
        raise RuntimeError(f"adding the AI label failed: {(r.stderr.strip().splitlines() or ['ffmpeg error'])[-1]}")
    return dest
