"""HookReel web app: product photos in, hook-variant TikTok videos out."""

import hashlib
import html
import io
import json
import os
import re
import secrets
import tempfile
import threading
import time
from pathlib import Path
from urllib.parse import quote

import requests
from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse, Response
from PIL import Image, ImageOps

from . import ai, engine, render
from .accounts import EMAIL, VIDEOS, Store, Stripe, check_key, plan_of, refresh
from .scripts import Product, make_scripts

OUT = Path(os.environ.get("HOOKREEL_OUT", "output"))
ADMIN_TOKEN = os.environ.get("HOOKREEL_ADMIN_TOKEN", "")
CHECKOUT = {
    "creator": "https://buy.stripe.com/14A28s6VIgC29NB1Tm6kg00",
    "pro": "https://buy.stripe.com/14A7sMbbYfxY6Bp8hK6kg02",
}
COOKIE = "hr"
VOICES = {
    "en-US-AriaNeural-Female": "US · female",
    "en-US-GuyNeural-Male": "US · male",
    "en-GB-SoniaNeural-Female": "UK · female",
}
MAX_IMAGES, MAX_MB = 8, 15
# shortcut: in-memory job table, lost on restart; move to SQLite when jobs must survive deploys.
JOBS: dict[str, dict] = {}
app = FastAPI(title="HookReel")
store = Store(OUT / "hookreel.db")
stripe = Stripe(OUT / "stripe.key")
fal = ai.Fal(OUT / "fal.key")
# shortcut: one render at a time for every plan (Pro "priority" is not real yet); add a queue at ~10 daily users.
_render_lock = threading.Lock()  # MoneyPrinterTurbo is CPU-bound

PAGE = """<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><link rel="icon" href="https://tryhookreel.com/favicon.svg" type="image/svg+xml"><link rel="apple-touch-icon" href="https://tryhookreel.com/apple-touch-icon.png"><title>{title} · HookReel</title>
<meta name="robots" content="noindex">{head}
<link rel="preconnect" href="https://fonts.googleapis.com"><link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Inter+Tight:wght@400;500;600;700&family=Instrument+Serif:ital@1&display=swap" rel="stylesheet">
<style>
:root{{--bg:#f7f6f2;--panel:#fff;--line:rgba(13,13,16,.09);--line2:rgba(13,13,16,.16);
--text:#17171c;--mute:#5d5d68;--accent:#c8ff2e;--ink:#0d0d10;--bad:#c62828;--r:20px;--shadow:0 1px 2px rgba(13,13,16,.04),0 12px 40px rgba(13,13,16,.07)}}
*{{box-sizing:border-box}}html{{background:var(--bg)}}
body{{margin:0;color:var(--text);font:16px/1.55 "Inter Tight",system-ui,sans-serif;-webkit-font-smoothing:antialiased;
background:radial-gradient(700px 420px at 90% -10%,rgba(200,255,46,.35),transparent 65%),var(--bg);min-height:100vh}}
a{{color:inherit}}.wrap{{max-width:720px;margin:0 auto;padding:0 20px}}
header{{display:flex;justify-content:space-between;align-items:center;padding:22px 0}}
.logo{{font-weight:700;letter-spacing:-.02em;text-decoration:none;font-size:18px;display:flex;gap:8px;align-items:center;color:var(--ink)}}
.logo i{{width:24px;height:24px;border-radius:8px;background:var(--ink);display:inline-block;position:relative}}
.logo i:after{{content:"";position:absolute;left:9px;top:7px;border-left:8px solid var(--accent);border-top:5px solid transparent;border-bottom:5px solid transparent}}
.badge{{font-size:13px;color:var(--mute);background:#fff;box-shadow:var(--shadow);border-radius:99px;padding:6px 12px}}
.badge b{{color:var(--ink);font-weight:600;background:var(--accent);border-radius:99px;padding:1px 7px}}
h1{{font-size:clamp(34px,6vw,52px);line-height:1.02;letter-spacing:-.04em;margin:28px 0 12px;font-weight:600;color:var(--ink)}}
h1 em,h2 em{{font-family:"Instrument Serif",serif;font-weight:400;background:linear-gradient(transparent 58%,var(--accent) 58%,var(--accent) 92%,transparent 92%);padding:0 .06em}}
h2{{font-size:24px;letter-spacing:-.02em;margin:0 0 6px;font-weight:600;color:var(--ink)}}
.lede{{color:var(--mute);font-size:18px;margin:0 0 28px}}
.card{{background:var(--panel);border-radius:var(--r);padding:26px;margin:0 0 18px;box-shadow:var(--shadow)}}
label{{display:block;margin:16px 0 6px;font-weight:500;font-size:14px}}label small{{color:var(--mute);font-weight:400}}
input,select{{width:100%;padding:13px 14px;font:inherit;color:var(--text);background:#fbfbf9;border:1px solid var(--line2);border-radius:12px;outline:none;transition:border-color .2s,box-shadow .2s}}
input:focus,select:focus{{border-color:var(--ink);box-shadow:0 0 0 3px rgba(200,255,46,.6)}}input[type=file]{{padding:11px}}
input::file-selector-button{{font:inherit;font-weight:600;color:var(--ink);background:#fff;border:1px solid var(--line2);border-radius:8px;padding:6px 12px;margin-right:12px;cursor:pointer}}
.check{{display:flex;gap:12px;align-items:flex-start;margin-top:18px;font-weight:500;cursor:pointer}}
.check input{{width:20px;height:20px;margin:2px 0 0;accent-color:var(--ink);flex:none}}
.row{{display:grid;grid-template-columns:1fr 1fr;gap:0 14px}}@media(max-width:560px){{.row{{grid-template-columns:1fr}}}}
.btn{{display:inline-flex;align-items:center;justify-content:center;gap:8px;margin-top:22px;padding:14px 22px;font:inherit;font-weight:600;
background:var(--ink);color:#fff;border:0;border-radius:999px;cursor:pointer;text-decoration:none;transition:transform .15s,box-shadow .2s}}
.btn:hover{{transform:translateY(-1px);box-shadow:0 12px 28px rgba(13,13,16,.18)}}.btn.ghost{{background:transparent;color:var(--ink);box-shadow:inset 0 0 0 1px var(--line2)}}
.btn.wide{{width:100%}}.muted{{color:var(--mute)}}small{{color:var(--mute)}}
.plans{{display:grid;grid-template-columns:1fr 1fr;gap:14px}}@media(max-width:560px){{.plans{{grid-template-columns:1fr}}}}
.plans .card{{margin:0}}.price{{font-size:34px;font-weight:600;letter-spacing:-.03em;color:var(--ink)}}.price small{{font-size:14px}}
.alert{{box-shadow:inset 0 0 0 1px rgba(198,40,40,.35),var(--shadow);color:var(--bad)}}.ok{{box-shadow:inset 0 0 0 2px var(--accent),var(--shadow)}}
.bar{{height:6px;background:#ecebe6;border-radius:99px;overflow:hidden;margin:14px 0 6px}}.bar i{{display:block;height:100%;background:var(--ink);border-radius:99px;transition:width .4s}}
.vids{{display:grid;grid-template-columns:repeat(auto-fill,minmax(150px,1fr));gap:12px;margin-top:18px}}
.vids figure{{margin:0}}.vids video{{width:100%;aspect-ratio:9/16;border-radius:14px;background:#000;box-shadow:var(--shadow)}}
.vids figcaption{{display:flex;justify-content:space-between;font-size:13px;color:var(--mute);margin-top:6px}}
code{{background:#f1f0eb;border:1px solid var(--line);padding:2px 6px;border-radius:6px;font-size:13px;word-break:break-all}}
footer{{color:var(--mute);font-size:13px;padding:40px 0;display:flex;gap:18px;flex-wrap:wrap}}
</style></head><body><div class="wrap">
<header><a class="logo" href="/"><i></i>HookReel</a>{badge}</header>
{body}
<footer><a href="https://tryhookreel.com">tryhookreel.com</a><a href="https://tryhookreel.com/terms.html">Terms</a>
<a href="https://tryhookreel.com/refunds.html">Refunds</a><a href="mailto:hello@tryhookreel.com">hello@tryhookreel.com</a></footer>
</div></body></html>"""

SIGNUP = """<h1>Ten hooks.<br><em>One upload.</em></h1>
<p class="lede">Start free: 3 videos for one product, no card. Free videos carry a HookReel watermark; paid plans remove it.</p>
{msg}<form class="card" method="post" action="/start">
<label for="email">Email</label><input id="email" name="email" type="email" required autocomplete="email" placeholder="you@example.com">
<button class="btn wide" type="submit">Get 3 free videos</button>
<p><small>By continuing you accept the <a href="https://tryhookreel.com/terms.html">terms</a>.
Already paid? Open the login link from your account page, or write to hello@tryhookreel.com.</small></p></form>"""

FORM = """<form class="card" method="post" action="/jobs" enctype="multipart/form-data">
<h2>New product</h2><p class="muted" style="margin:0">{videos} videos, each opening with a different hook.{mark}</p>
<label for="name">Product name</label><input id="name" name="name" required maxlength="80" placeholder="ZipCharge power bank">
<label for="problem">Problem it solves <small>(finish: "If …")</small></label>
<input id="problem" name="problem" required maxlength="140" placeholder="your phone dies before lunch">
<label for="benefit">What it does <small>(only claims the product page makes)</small></label>
<input id="benefit" name="benefit" required maxlength="140" placeholder="it charges two devices at once">
<div class="row"><div><label for="audience">Who it is for</label><input id="audience" name="audience" maxlength="60" placeholder="busy commuters"></div>
<div><label for="price">Price <small>(optional)</small></label><input id="price" name="price" maxlength="20" placeholder="$19.99"></div></div>
<label for="voice">Voice</label><select id="voice" name="voice">{voices}</select>
<label for="images">Product photos <small>(3–8 JPG, PNG or WebP, up to {mb} MB each)</small></label>
<input id="images" name="images" type="file" accept="image/jpeg,image/png,image/webp" multiple required>
{label}<button class="btn wide" type="submit">Make my videos</button></form>"""


LABEL_OPTION = """<label class="check"><input type="checkbox" name="ai_label" value="1">
<span>Show an “AI-generated video” label on the video <small>(the file is always tagged as AI-made in its metadata;
if you leave this off, turn on TikTok’s AI-generated content setting when you post)</small></span></label>"""


def _page(title: str, body: str, user=None, head: str = "") -> HTMLResponse:
    badge = ""
    if user:
        left = store.remaining(user)
        badge = f'<span class="badge"><b>{user["plan"].title()}</b> · {left} product{"s" * (left != 1)} left</span>'
    return HTMLResponse(PAGE.format(title=html.escape(title), body=body, badge=badge, head=head))


def _user(request: Request):
    u = store.get(request.cookies.get(COOKIE))
    if u:
        refresh(store, stripe, u)
        u = store.get(u["token"])
    return u


def _login(resp, request: Request, token: str):
    resp.set_cookie(COOKIE, token, max_age=365 * 86400, httponly=True, samesite="lax",
                    secure=request.url.scheme == "https")
    return resp


def _upgrade(user) -> str:
    q = f"?client_reference_id={user['token']}&prefilled_email={quote(user['email'])}"
    return f"""<div class="plans">
<div class="card"><h2>Creator</h2><div class="price">$19<small class="muted"> / month</small></div>
<p class="muted">10 products a month · 10 hooks each · no watermark</p><a class="btn wide" href="{CHECKOUT['creator']}{q}">Get Creator</a></div>
<div class="card"><h2>Pro</h2><div class="price">$49<small class="muted"> / month</small></div>
<p class="muted">50 products a month · 10 hooks each · no watermark</p><a class="btn ghost wide" href="{CHECKOUT['pro']}{q}">Get Pro</a></div></div>
<form method="post" action="/check-payment"><button class="btn ghost" type="submit">Already paid? Check again</button></form>"""


@app.get("/", response_class=HTMLResponse)
def index(request: Request, msg: str = ""):
    user = _user(request)
    note = f'<div class="card alert" role="alert">{html.escape(msg)}</div>' if msg else ""
    if not user:
        return _page("Start free", SIGNUP.format(msg=note))
    voices = "".join(f'<option value="{k}">{v}</option>' for k, v in VOICES.items())
    free = user["plan"] == "free"
    body = '<h1>Make <em>scroll-stopping</em> videos.</h1>' + note
    if store.remaining(user):
        mark = " Free videos carry a watermark." if free else ""
        label = "" if free else LABEL_OPTION
        body += FORM.format(voices=voices, mb=MAX_MB, videos=VIDEOS[user["plan"]], mark=mark, label=label)
    else:
        body += ('<div class="card ok"><h2>You have used this month’s products.</h2><p class="muted">'
                 + ("Upgrade for 10 hooks per product and no watermark." if free else
                    "Your allowance resets on the 1st. Need more now? Upgrade to Pro or email us.") + "</p></div>")
    if free or user["plan"] == "creator":
        body += "<h2 style='margin-top:34px'>Upgrade</h2><p class='muted'>Cancel any time. 14-day refund.</p>" + _upgrade(user)
    link = f"{request.base_url}login/{user['token']}"
    body += (f'<div class="card" style="margin-top:18px"><h2>Your login link</h2><p class="muted">Keep it private. '
             f'Open it on another device to use this account.</p><code>{html.escape(link)}</code></div>')
    return _page("Studio", body, user)


@app.post("/start")
def start(request: Request, email: str = Form(...)):
    email = email.strip()
    if not EMAIL.match(email) or len(email) > 200:
        return RedirectResponse("/?msg=" + quote("Enter a valid email."), status_code=303)
    token = store.create(email)
    if not token:
        return RedirectResponse("/?msg=" + quote(
            "This email already has an account. Open your login link, or email hello@tryhookreel.com."), status_code=303)
    return _login(RedirectResponse("/", status_code=303), request, token)


@app.get("/login/{token}")
def login(request: Request, token: str):
    if not store.get(token):
        raise HTTPException(404, "Unknown login link")
    return _login(RedirectResponse("/", status_code=303), request, token)


def _activate(request: Request, session: dict | None, fallback_token: str | None):
    if not session:
        return None
    token = session.get("client_reference_id") or fallback_token
    if not store.get(token):
        email = (session.get("customer_details") or {}).get("email") or ""
        if not EMAIL.match(email):
            return None
        u = store.by_email(email)
        token = u["token"] if u else store.create(email)
    if not token:
        return None
    store.set_plan(token, plan_of(session), session.get("subscription"))
    return token


@app.get("/activate")
def activate(request: Request, session_id: str = ""):
    """Stripe Payment Links redirect here after payment with ?session_id={CHECKOUT_SESSION_ID}."""
    try:
        token = _activate(request, stripe.paid_session(session_id=session_id) if session_id.startswith("cs_") else None,
                          request.cookies.get(COOKIE))
    except requests.RequestException:
        token = None
    if not token:
        return _page("Payment", '<h1>Thanks for your payment.</h1><div class="card"><p>We could not switch your plan on '
                     'automatically. Email hello@tryhookreel.com and we will do it within a few hours.</p></div>')
    return _login(RedirectResponse("/", status_code=303), request, token)


@app.post("/check-payment")
def check_payment(request: Request):
    user = _user(request)
    if not user:
        return RedirectResponse("/", status_code=303)
    try:
        token = _activate(request, stripe.paid_session(email=user["email"]), user["token"])
    except requests.RequestException:
        token = None
    msg = "" if token else "No payment found for this email yet. It can take a minute after checkout."
    return RedirectResponse("/" + ("?msg=" + quote(msg) if msg else ""), status_code=303)


@app.post("/jobs")
async def create_job(
    request: Request, name: str = Form(...), problem: str = Form(...), benefit: str = Form(...),
    audience: str = Form(""), price: str = Form(""), voice: str = Form(...), ai_label: str = Form(""),
    images: list[UploadFile] = File(...),
):
    user = _user(request)
    if not user:
        raise HTTPException(403, "Start a free account first")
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
    if not store.take(user["token"]):
        return RedirectResponse("/?msg=" + quote("No products left on your plan this month."), status_code=303)
    product = Product(name=name, problem=problem, benefit=benefit, audience=audience, price=price)
    scripts = make_scripts(product, limit=VIDEOS[user["plan"]])
    job_id = secrets.token_urlsafe(12)
    JOBS[job_id] = {"status": "queued", "videos": [], "error": "", "total": len(scripts), "name": name}
    free = user["plan"] == "free"
    # AI motion only for paying plans: fal bills per clip, so spend follows revenue.
    motion = None if free else ai.prompt_for(name, benefit, audience)
    threading.Thread(target=_run, args=(job_id, user["token"], scripts, paths, voice, name,
                                        free or bool(ai_label), free, price, motion), daemon=True).start()
    return RedirectResponse(f"/jobs/{job_id}", status_code=303)


def _to_jpeg(data: bytes, dest: Path) -> None:
    """Re-encode as a real JPEG: browsers label files by name, and MoneyPrinterTurbo rejects content that doesn't match."""
    with Image.open(io.BytesIO(data)) as im:
        im = ImageOps.exif_transpose(im).convert("RGB")  # keep phone photos upright
        im.thumbnail((1920, 1920))  # smaller frames render faster; 9:16 output is 1080x1920
        im.save(dest, "JPEG", quality=92)


def _run(job_id: str, token: str, scripts: list[dict], image_paths: list[str], voice: str, name: str,
         label: bool, watermark: bool, price: str = "", motion: str | None = None) -> None:
    job = JOBS[job_id]
    out = OUT / "jobs" / job_id
    out.mkdir(parents=True, exist_ok=True)
    try:
        with _render_lock:
            job["status"] = "rendering"
            cards = engine.build_cards([Path(p) for p in image_paths], out / "cards", name, price)
            if motion:
                job["status"] = "animating"
                cards["clip"] = ai.motion_clip(fal, Path(image_paths[0]), motion, out / "motion.mp4")
                job["status"] = "rendering"
            for n, item in enumerate(scripts):
                raw = out / f"{item['hook']}.raw.mp4"
                engine.render(item["script"], item["hook"], cards, voice.rsplit("-", 1)[0], raw, seed=n)
                render.add_disclosure(str(raw), str(out / f"{item['hook']}.mp4"), watermark=watermark, label=label)
                raw.unlink()
                job["videos"].append(item["hook"])
        job["status"] = "done"
    except Exception as exc:  # surfaced on the job page; finished videos stay downloadable
        job["status"], job["error"] = "failed", str(exc)
        if not job["videos"]:
            store.give_back(token)  # nothing delivered: don't charge the allowance


@app.get("/jobs/{job_id}", response_class=HTMLResponse)
def job_page(request: Request, job_id: str):
    job = JOBS.get(job_id)
    if not job:
        raise HTTPException(404, "Job not found")
    vids = "".join(
        f'<figure><video src="/jobs/{job_id}/{h}.mp4" controls playsinline preload="metadata"></video>'
        f'<figcaption><span>{html.escape(h.replace("_", " "))}</span>'
        f'<a href="/jobs/{job_id}/{h}.mp4" download>Download</a></figcaption></figure>' for h in job["videos"]
    )
    busy = job["status"] in ("queued", "animating", "rendering")
    head = '<meta http-equiv="refresh" content="10">' if busy else ""
    done, total = len(job["videos"]), job["total"]
    err = f'<div class="card alert" role="alert">Error: {html.escape(job["error"])}</div>' if job["error"] else ""
    state = {"queued": "Waiting for a free renderer…", "animating": "Animating your product with AI — a few minutes.",
             "rendering": "Rendering — about a minute per video.",
             "done": "All done.", "failed": "Stopped."}[job["status"]]
    body = (f'<h1>{html.escape(job["name"])}</h1><div class="card"><b>{state}</b>'
            f'<div class="bar"><i style="width:{100 * done // max(total, 1)}%"></i></div>'
            f'<small>{done}/{total} videos ready. This page refreshes itself.</small>{vids and f"<div class=vids>{vids}</div>"}</div>'
            f'{err}<p><small>Each file is tagged as AI-made in its metadata. When you post, turn on TikTok’s '
            f'AI-generated content setting.</small></p><a class="btn ghost" href="/">New product</a>')
    return _page(job["name"], body, _user(request), head)


@app.get("/jobs/{job_id}/{hook}.mp4")
def job_file(job_id: str, hook: str):
    job = JOBS.get(job_id)
    if not job or hook not in job["videos"]:
        raise HTTPException(404, "Video not found")
    return FileResponse(OUT / "jobs" / job_id / f"{hook}.mp4", media_type="video/mp4", filename=f"{hook}.mp4")


BOT = re.compile(r"bot|crawl|spider|slurp|headless|lighthouse|facebookexternalhit|preview|curl|python|wget", re.I)


@app.post("/hit")
async def hit(request: Request):
    """Cookieless visit counter for tryhookreel.com, sent with navigator.sendBeacon (text/plain, so no CORS preflight)."""
    ua = request.headers.get("user-agent", "")
    try:
        d = json.loads((await request.body())[:2000])
        ev = d.get("e") if d.get("e") in ("view", "cta", "checkout") else None
    except (ValueError, AttributeError):
        ev = None
    if ev and ua and not BOT.search(ua):
        ip = (request.headers.get("x-forwarded-for") or (request.client.host if request.client else "")).split(",")[0].strip()
        day = time.strftime("%Y-%m-%d", time.gmtime())
        vid = hashlib.sha256(f"{ADMIN_TOKEN}|{day}|{ip}|{ua}".encode()).hexdigest()[:16]
        store.hit(day, vid, str(d.get("p") or "/")[:80], str(d.get("s") or "")[:40].lower(), ev)
    return Response(status_code=204)


@app.get("/health")
def health():
    """The deploy timer waits for "idle" so a redeploy never kills a render in progress."""
    busy = any(j["status"] in ("queued", "animating", "rendering") for j in JOBS.values())
    return {"status": "busy" if busy else "idle"}


def _admin_ok(t: str) -> bool:
    return bool(ADMIN_TOKEN) and secrets.compare_digest(t, ADMIN_TOKEN)


@app.get("/admin", response_class=HTMLResponse)
def admin(t: str = ""):
    if not _admin_ok(t):
        raise HTTPException(404)
    s = store.stats()
    key = "set" if stripe.key else "missing"
    return _page("Admin", f"""<h1>Admin</h1><div class="card"><p>Accounts: {html.escape(str(s))}</p>
<p>Stripe key: <b>{key}</b> · fal key: <b>{"set" if fal.key else "missing"}</b></p></div>
<form class="card" method="post" action="/admin"><input type="hidden" name="t" value="{html.escape(t)}">
<label for="k">Stripe restricted key <small>(read: Checkout Sessions, Subscriptions)</small></label>
<input id="k" name="key" required autocomplete="off" placeholder="rk_live_... or sk_live_...">
<button class="btn" type="submit">Save key</button></form>
<form class="card" method="post" action="/admin/fal"><input type="hidden" name="t" value="{html.escape(t)}">
<label for="f">fal.ai API key <small>(AI motion for paid plans)</small></label>
<input id="f" name="key" required autocomplete="off" placeholder="key_id:key_secret">
<button class="btn" type="submit">Save fal key</button></form>""")


@app.get("/admin/stats")
def admin_stats(request: Request):
    """Same numbers as /admin as JSON, token in an Authorization: Bearer header (for monitoring)."""
    if not _admin_ok(request.headers.get("authorization", "").removeprefix("Bearer ")):
        raise HTTPException(404)
    return {"accounts": store.stats(), "stripe_key": bool(stripe.key), "fal_key": bool(fal.key), "traffic": store.traffic()}


@app.post("/admin")
def admin_save(t: str = Form(...), key: str = Form(...)):
    if not _admin_ok(t):
        raise HTTPException(404)
    problem = check_key(key.strip())
    if problem:
        raise HTTPException(400, problem)
    stripe.save_key(key)
    return RedirectResponse(f"/admin?t={quote(t)}", status_code=303)


@app.post("/admin/fal")
def admin_fal(t: str = Form(...), key: str = Form(...)):
    if not _admin_ok(t):
        raise HTTPException(404)
    if ":" not in key.strip():
        raise HTTPException(400, "A fal key looks like key_id:key_secret")
    fal.save_key(key)
    return RedirectResponse(f"/admin?t={quote(t)}", status_code=303)
