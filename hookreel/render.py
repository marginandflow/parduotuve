"""Labels burned into finished videos: the AI disclosure, the free-plan watermark, and AI metadata."""

import os
import subprocess

from PIL import Image, ImageDraw, ImageFont

_FONTS = (
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",  # Debian/Ubuntu
    "/System/Library/Fonts/Supplemental/Arial Bold.ttf",  # macOS
    "C:/Windows/Fonts/arialbd.ttf",  # Windows
)
FONT = os.environ.get("HOOKREEL_FONT") or next((f for f in _FONTS if os.path.exists(f)), _FONTS[0])
DISCLOSURE = "AI-generated video"
WATERMARK = ("MADE FREE WITH", "tryhookreel.com")
AI_TAG = "AI-generated video (synthetic voice) made with HookReel, tryhookreel.com"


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
