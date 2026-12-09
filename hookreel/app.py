"""HookReel web app: product photos in, ten hook-variant TikTok videos out."""

import html
import io
import os
import secrets
import tempfile
import threading
from pathlib import Path

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse
from PIL import Image, ImageOps

from . import render
from .scripts import Product, make_scripts

OUT = Path(os.environ.get("HOOKREEL_OUT", "output"))
# shortcut: static access codes from env, no usage metering; move to Stripe customer IDs + a DB at ~20 paying users.
CODES = {c.strip() for c in os.environ.get("HOOKREEL_ACCESS_CODES", "").split(",") if c.strip()}
VOICES = {
    "en-US-AriaNeural-Female": "US female",
    "en-US-GuyNeural-Male": "US male",
    "en-GB-SoniaNeural-Female": "UK female",
}
MAX_IMAGES, MAX_MB = 8, 15
# shortcut: in-memory job table, lost on restart; move to SQLite when jobs must survive deploys.
JOBS: dict[str, dict] = {}
app = FastAPI(title="HookReel")
_render_lock = threading.Lock()  # one render at a time: MoneyPrinterTurbo is CPU-bound

PAGE = """<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>HookReel</title>
<style>body{{font:16px/1.5 system-ui,sans-serif;max-width:640px;margin:40px auto;padding:0 16px;color:#111}}
label{{display:block;margin-top:14px;font-weight:600}}input,select{{width:100%;padding:10px;font:inherit;box-sizing:border-box}}
button{{margin-top:20px;padding:12px 20px;font:inherit;font-weight:700;background:#111;color:#fff;border:0;border-radius:8px;cursor:pointer}}
small{{color:#555}}li{{margin:6px 0}}</style></head><body>{body}</body></html>"""

FORM = """<h1>HookReel</h1><p>Upload product photos. Get up to 10 faceless vertical videos, each opening with a different hook.</p>
<form method="post" action="/jobs" enctype="multipart/form-data">
<label for="code">Access code</label><input id="code" name="code" required autocomplete="off">
<label for="name">Product name</label><input id="name" name="name" required maxlength="80">
<label for="problem">Problem it solves <small>(finish: "If ...")</small></label>
<input id="problem" name="problem" required maxlength="140" placeholder="your phone dies before lunch">
<label for="benefit">What it does <small>(only claims the product page makes)</small></label>
<input id="benefit" name="benefit" required maxlength="140" placeholder="it charges two devices at once">
<label for="audience">Who it is for</label><input id="audience" name="audience" maxlength="60" placeholder="busy commuters">
<label for="price">Price <small>(optional)</small></label><input id="price" name="price" maxlength="20" placeholder="$19.99">
<label for="voice">Voice</label><select id="voice" name="voice">{voices}</select>
<label for="images">Product photos <small>(3–8 JPG, PNG or WebP, max {mb} MB each)</small></label>
<input id="images" name="images" type="file" accept="image/jpeg,image/png,image/webp" multiple required>
<button type="submit">Make my videos</button></form>"""


def _page(body: str) -> HTMLResponse:
    return HTMLResponse(PAGE.format(body=body))


@app.get("/", response_class=HTMLResponse)
def index():
    voices = "".join(f'<option value="{k}">{v}</option>' for k, v in VOICES.items())
    return _page(FORM.format(voices=voices, mb=MAX_MB))


@app.post("/jobs")
async def create_job(
    code: str = Form(...), name: str = Form(...), problem: str = Form(...), benefit: str = Form(...),
    audience: str = Form(""), price: str = Form(""), voice: str = Form(...),
    images: list[UploadFile] = File(...),
):
    if not any(secrets.compare_digest(code.strip(), c) for c in CODES):
        raise HTTPException(403, "Unknown access code")
    if voice not in VOICES:
        raise HTTPException(400, "Unknown voice")
    if not 3 <= len(images) <= MAX_IMAGES:
        raise HTTPException(400, f"Upload 3 to {MAX_IMAGES} photos")
    tmp = Path(tempfile.mkdtemp(prefix="hookreel-"))
    paths = []
    for i, img in enumerate(images):
        data = await img.read(MAX_MB * 1024 * 1024 + 1)
        if len(data) > MAX_MB * 1024 * 1024:
            raise HTTPException(400, f"Each photo must be under {MAX_MB} MB")
        p = tmp / f"{i}.jpg"
        try:
            _to_jpeg(data, p)
        except (OSError, ValueError, Image.DecompressionBombError):
            raise HTTPException(400, f"{img.filename}: not a JPG, PNG or WebP photo (export iPhone HEIC photos as JPG)")
        paths.append(str(p))
    product = Product(name=name, problem=problem, benefit=benefit, audience=audience, price=price)
    job_id = secrets.token_urlsafe(12)
    JOBS[job_id] = {"status": "queued", "videos": [], "error": "", "total": len(make_scripts(product))}
    threading.Thread(target=_run, args=(job_id, product, paths, voice), daemon=True).start()
    return RedirectResponse(f"/jobs/{job_id}", status_code=303)


def _to_jpeg(data: bytes, dest: Path) -> None:
    """Re-encode as a real JPEG: browsers label files by name, and MoneyPrinterTurbo rejects content that doesn't match."""
    with Image.open(io.BytesIO(data)) as im:
        im = ImageOps.exif_transpose(im).convert("RGB")  # keep phone photos upright
        im.thumbnail((1920, 1920))  # smaller frames render faster; 9:16 output is 1080x1920
        im.save(dest, "JPEG", quality=92)


def _run(job_id: str, product: Product, image_paths: list[str], voice: str) -> None:
    job = JOBS[job_id]
    out = OUT / job_id
    out.mkdir(parents=True, exist_ok=True)
    try:
        with _render_lock:
            job["status"] = "rendering"
            materials = [render.upload_image(p) for p in image_paths]
            for item in make_scripts(product):
                payload = render.video_payload(item["script"], product.name, materials, voice)
                url = render.wait_video(render.start_video(payload))
                raw = render.download(url, str(out / f"{item['hook']}.raw.mp4"))
                render.add_disclosure(raw, str(out / f"{item['hook']}.mp4"))
                os.remove(raw)
                job["videos"].append(item["hook"])
        job["status"] = "done"
    except Exception as exc:  # surfaced on the job page; finished videos stay downloadable
        job["status"], job["error"] = "failed", str(exc)


@app.get("/jobs/{job_id}", response_class=HTMLResponse)
def job_page(job_id: str):
    job = JOBS.get(job_id)
    if not job:
        raise HTTPException(404, "Job not found")
    links = "".join(
        f'<li><a href="/jobs/{job_id}/{h}.mp4" download>{html.escape(h)}.mp4</a></li>' for h in job["videos"]
    )
    refresh = '<meta http-equiv="refresh" content="10">' if job["status"] in ("queued", "rendering") else ""
    err = f"<p role='alert'>Error: {html.escape(job['error'])}</p>" if job["error"] else ""
    return _page(
        f"{refresh}<h1>Your videos</h1><p>Status: <b>{job['status']}</b> — "
        f"{len(job['videos'])}/{job['total']} ready.</p>{err}<ul>{links}</ul>"
        "<p><small>Each video carries an “AI-generated video” label. Keep it, and turn on "
        "TikTok's AI-generated content setting when you post.</small></p>"
    )


@app.get("/jobs/{job_id}/{hook}.mp4")
def job_file(job_id: str, hook: str):
    job = JOBS.get(job_id)
    if not job or hook not in job["videos"]:
        raise HTTPException(404, "Video not found")
    return FileResponse(OUT / job_id / f"{hook}.mp4", media_type="video/mp4", filename=f"{hook}.mp4")
