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
WATERMARK = ("MADE FREE WITH", "tryhookreel.com")
AI_TAG = "AI-generated video (synthetic voice) made with HookReel, tryhookreel.com"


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


def _watermark_png(dest: str, video_width: int) -> str:
    """Two centred lines, no box, sized to 80% of the frame so it never gets cut off."""
    small, big = WATERMARK
    size = video_width // 8
    font = lambda n: ImageFont.truetype(FONT, n) if os.path.exists(FONT) else ImageFont.load_default(size=n)
    while size > 12 and font(size).getlength(big) > video_width * 0.8:
        size -= 2
    fb, fs = font(size), font(max(10, size // 3))
    w = int(max(fb.getlength(big), fs.getlength(small))) + 16
    h = size * 2
    im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    for dx, dy, fill in ((3, 3, (0, 0, 0, 90)), (0, 0, (255, 255, 255, 150))):  # soft shadow, then text
        d.text(((w - fs.getlength(small)) / 2 + dx, dy), small, font=fs, fill=fill)
        d.text(((w - fb.getlength(big)) / 2 + dx, size // 2 + dy), big, font=fb, fill=fill)
    im.save(dest)
    return dest


def add_disclosure(src: str, dest: str, watermark: bool = False, label: bool = True) -> str:
    """Tag the file as AI-made in its metadata (EU AI Act Art. 50(2) asks for machine-readable marking),
    optionally burn in a visible "AI-generated video" label, and on the free plan a large watermark."""
    width = int(subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width", "-of", "csv=p=0", src],
        capture_output=True, text=True, check=True,
    ).stdout.strip())
    pngs, steps = [], []
    if label:
        pngs.append(_label_png(dest + ".label.png", DISCLOSURE, max(14, width // 27), 220))  # 40 px on 1080 wide
        steps.append("overlay=W-w-24:24")
    if watermark:
        pngs.append(_watermark_png(dest + ".mark.png", width))
        steps.append("overlay=(W-w)/2:(H-h)/2")
    graph = ";".join(f"[{'0' if i == 0 else f'v{i}'}][{i + 1}]{st}" + (f"[v{i + 1}]" if i + 1 < len(steps) else "")
                     for i, st in enumerate(steps))
    video = ["-filter_complex", graph] if steps else ["-c:v", "copy"]
    try:
        inputs = [a for p in pngs for a in ("-i", p)]
        r = subprocess.run(
            ["ffmpeg", "-y", "-loglevel", "error", "-i", src, *inputs, *video, "-c:a", "copy",
             "-metadata", f"comment={AI_TAG}", "-metadata", f"description={AI_TAG}", dest],
            capture_output=True, text=True,
        )
    finally:
        for p in pngs:
            os.remove(p)
    if r.returncode:
        raise RuntimeError(f"adding the AI label failed: {(r.stderr.strip().splitlines() or ['ffmpeg error'])[-1]}")
    return dest
