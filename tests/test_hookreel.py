import os
import re
import subprocess
import sys

import pytest

from hookreel import render
from hookreel.scripts import HOOKS, Product, make_scripts

P = Product(name="ZipCharge", problem="your phone dies before lunch", benefit="it charges two devices at once",
            audience="commuters", price="$19.99")


def test_ten_scripts_with_distinct_hooks():
    s = make_scripts(P)
    assert len(s) == 10 and len({x["hook"] for x in s}) == 10
    assert all("ZipCharge" in x["script"] and "{" not in x["script"] for x in s)


def test_price_hook_skipped_without_price():
    s = make_scripts(Product(name="X", problem="a", benefit="b"))
    assert "price" not in {x["hook"] for x in s} and len(s) == len(HOOKS) - 1


def test_no_first_person_testimonials():
    for x in make_scripts(P):
        assert not re.search(r"\b(I|I'm|I've|my|me)\b", x["script"]), x


def test_disclosure_burned_in(tmp_path):
    src, dst = tmp_path / "in.mp4", tmp_path / "out.mp4"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "color=c=red:s=540x960:d=1",
                    "-f", "lavfi", "-i", "anullsrc", "-shortest", str(src)], check=True)
    render.add_disclosure(str(src), str(dst))
    frame = tmp_path / "f.png"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(dst), "-frames:v", "1", str(frame)], check=True)
    from PIL import Image
    with Image.open(frame) as im:
        assert im.size == (540, 960)
        assert im.getpixel((540 - 40, 40))[1] > 60  # label's white text/box sits in the top-right of a pure red frame
    assert not list(tmp_path.glob("*.label.png"))


@pytest.fixture
def client(monkeypatch, tmp_path):
    from fastapi.testclient import TestClient
    from hookreel import app as appmod
    from hookreel.accounts import Store, Stripe

    monkeypatch.setattr(appmod, "store", Store(tmp_path / "t.db"))
    monkeypatch.setattr(appmod, "stripe", Stripe(tmp_path / "stripe.key"))
    monkeypatch.setattr(appmod, "JOBS", {})
    started = []
    monkeypatch.setattr(appmod, "_run", lambda *a: started.append(a))
    c = TestClient(appmod.app)
    c.mod, c.started = appmod, started
    return c


def _form():
    return {"name": "n", "problem": "p", "benefit": "b", "voice": "en-US-AriaNeural-Female"}


def _jpegs(n=3, fmt="JPEG", size=(40, 40)):
    import io
    from PIL import Image
    buf = io.BytesIO()
    Image.new("RGB", size, "red").save(buf, fmt)
    return [("images", (f"{i}.jpg", buf.getvalue(), "image/jpeg")) for i in range(n)]


def test_jobs_need_an_account(client):
    assert client.post("/jobs", data=_form(), files=_jpegs()).status_code == 403
    assert "Get 3 free videos" in client.get("/").text


def test_free_plan_is_one_watermarked_product_of_three_videos(client):
    client.post("/start", data={"email": "a@b.co"})
    assert client.post("/jobs", data=_form(), files=_jpegs(), follow_redirects=False).status_code == 303
    _, _, scripts, _, _, _, label, watermark, _, motion = client.started[0]
    assert len(scripts) == 3 and watermark is True and label is True and motion is None  # no paid AI on free
    r = client.post("/jobs", data=_form(), files=_jpegs(), follow_redirects=False)
    assert "No%20products%20left" in r.headers["location"] and len(client.started) == 1
    # same email cannot open a second free account
    client.cookies.clear()
    assert "already" in client.post("/start", data={"email": "A@b.co"}).text


def test_paid_session_unlocks_ten_clean_videos(client, monkeypatch):
    client.post("/start", data={"email": "a@b.co"})
    token = client.mod.store.by_email("a@b.co")["token"]
    session = {"status": "complete", "payment_status": "paid", "amount_subtotal": 1900,
               "client_reference_id": token, "subscription": "sub_1", "customer_details": {"email": "a@b.co"}}
    monkeypatch.setattr(client.mod.stripe, "paid_session", lambda **kw: session)
    client.cookies.clear()  # payment can finish on another device
    client.get("/activate?session_id=cs_test_1")
    u = client.mod.store.get(token)
    assert u["plan"] == "creator" and client.mod.store.remaining(u) == 10
    client.post("/jobs", data=_form(), files=_jpegs())
    client.post("/jobs", data={**_form(), "ai_label": "1"}, files=_jpegs())
    _, _, scripts, _, _, _, label, watermark, _, motion = client.started[0]
    assert motion and len(scripts) == 9 and watermark is False and label is False  # paid: visible label is opt-in
    assert client.started[1][6] is True  # 10 hooks minus the price hook (no price given)


def test_mislabelled_webp_becomes_real_jpeg(client):
    from PIL import Image
    client.post("/start", data={"email": "a@b.co"})
    r = client.post("/jobs", data=_form(), files=_jpegs(fmt="WEBP", size=(4000, 3000)), follow_redirects=False)
    assert r.status_code == 303
    for p in client.started[0][3]:
        with Image.open(p) as im:
            assert im.format == "JPEG" and max(im.size) == 1920


def test_non_image_rejected_with_message(client):
    client.post("/start", data={"email": "a@b.co"})
    files = [("images", (f"{i}.jpg", b"not an image", "image/jpeg")) for i in range(3)]
    r = client.post("/jobs", data=_form(), files=files)
    assert r.status_code == 400 and "HEIC" in r.json()["detail"]
    assert client.mod.store.remaining(client.mod.store.by_email("a@b.co")) == 1  # bad upload costs nothing


def test_watermark_burned_in(tmp_path):
    src, dst = tmp_path / "in.mp4", tmp_path / "out.mp4"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "color=c=red:s=540x960:d=1",
                    "-f", "lavfi", "-i", "anullsrc", "-shortest", str(src)], check=True)
    render.add_disclosure(str(src), str(dst), watermark=True)
    frame = tmp_path / "f.png"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(dst), "-frames:v", "1", str(frame)], check=True)
    from PIL import Image
    with Image.open(frame) as im:
        row = [im.getpixel((x, 480)) for x in range(0, 540, 4)]
        assert any(px[1] > 100 for px in row)  # white watermark text across the middle of a red frame
    assert not list(tmp_path.glob("*.png"))[1:]  # only the extracted frame is left


def test_no_visible_label_still_tagged_as_ai(tmp_path):
    src, dst = tmp_path / "in.mp4", tmp_path / "out.mp4"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "color=c=red:s=540x960:d=1",
                    "-f", "lavfi", "-i", "anullsrc", "-shortest", str(src)], check=True)
    render.add_disclosure(str(src), str(dst), label=False)
    tags = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format_tags", "-of", "json", str(dst)],
                          capture_output=True, text=True, check=True).stdout
    assert "AI-generated" in tags
    frame = tmp_path / "f.png"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(dst), "-frames:v", "1", str(frame)], check=True)
    from PIL import Image
    with Image.open(frame) as im:
        assert im.getpixel((540 - 40, 40))[1] < 40  # no label box in the corner


def test_stripe_key_check(monkeypatch):
    from hookreel import accounts

    class R:
        def __init__(self, code): self.status_code = code
    full = {"checkout/sessions?limit=1": 200, "balance": 200}
    scoped = {"checkout/sessions?limit=1": 200, "balance": 403}
    for codes, ok in ((full, False), (scoped, True)):
        monkeypatch.setattr(accounts.requests, "get", lambda url, **kw: R(codes[url.split("/v1/")[1]]))
        assert (accounts.check_key("sk_live_x") == "") is ok
    assert accounts.check_key("pk_live_x")


def test_health_busy_while_rendering(client):
    assert client.get("/health").json() == {"status": "idle"}
    client.post("/start", data={"email": "a@b.co"})
    client.post("/jobs", data=_form(), files=_jpegs())
    assert client.get("/health").json() == {"status": "busy"}


def test_engine_renders_a_full_ad_offline(tmp_path, monkeypatch):
    """Cut-out cards, shots, captions and audio mix, with the network voice swapped for a tone."""
    from PIL import Image, ImageDraw
    from hookreel import engine

    photos = []
    for i in range(3):
        im = Image.new("RGB", (900, 1200), (150 + 30 * i, 120, 90))
        ImageDraw.Draw(im).rounded_rectangle((330, 300, 570, 900), radius=50, fill="white")
        photos.append(tmp_path / f"p{i}.jpg")
        im.save(photos[-1])
    monkeypatch.setattr(engine, "cutout", lambda im: im.convert("RGBA").crop((330, 300, 570, 900)))
    cards = engine.build_cards(photos, tmp_path / "cards", "ZipCharge", "$19.99")
    assert len(cards["product"]) == 3 and cards["end"].endswith("end.jpg")

    def fake_speak(text, voice, mp3):
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "sine=d=6", str(mp3)], check=True)
        words = text.split()
        return [(0.1 + i * 0.4, 0.4 + i * 0.4, w.strip(".,")) for i, w in enumerate(words)]
    monkeypatch.setattr(engine, "speak", fake_speak)
    out = engine.render("Guess how much this costs. This is ZipCharge, and it charges fast.", "price",
                        cards, "en-US-AriaNeural", tmp_path / "ad.mp4", seed=1)
    probe = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_type,width,height",
                            "-of", "csv=p=0", str(out)], capture_output=True, text=True, check=True).stdout
    assert "video,1080,1920" in probe and "audio" in probe
    assert 6 < engine.duration(out) < 7.5
    assert not (tmp_path / "ad.work").exists()

    # Paid plan: a short landscape AI clip is looped and cropped under the full voiceover.
    clip = tmp_path / "motion.mp4"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc=d=2:s=640x360", str(clip)],
                   check=True)
    out = engine.render("Guess how much this costs. This is ZipCharge, and it charges fast.", "price",
                        dict(cards, clip=str(clip)), "en-US-AriaNeural", tmp_path / "ai.mp4", seed=1)
    probe = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_type,width,height",
                            "-of", "csv=p=0", str(out)], capture_output=True, text=True, check=True).stdout
    assert "video,1080,1920" in probe and 6 < engine.duration(out) < 7.5


def test_fal_skipped_without_key_and_finds_video_url(tmp_path, monkeypatch):
    from hookreel import ai

    monkeypatch.delenv("FAL_KEY", raising=False)
    assert ai.motion_clip(ai.Fal(tmp_path / "none.key"), tmp_path / "p.jpg", "x", tmp_path / "m.mp4") is None
    assert ai._find_url({"video": {"url": "https://v.fal.media/a.mp4", "content_type": "video/mp4"}}) \
        == "https://v.fal.media/a.mp4"
    assert ai._find_url({"images": [{"url": "https://x/a.png"}]}) is None


def test_caption_chunks_break_on_punctuation():
    from hookreel import engine
    words = [(i, i + 0.5, w) for i, w in enumerate("Stop scrolling This is ZipCharge and it charges".split())]
    groups = engine.chunks(words, "Stop scrolling. This is ZipCharge, and it charges.")
    assert [[w[2] for w in g] for g in groups] == [["Stop", "scrolling"], ["This", "is", "ZipCharge"], ["and", "it", "charges"]]


def test_admin_stats_needs_bearer_token(client, monkeypatch):
    monkeypatch.setattr(client.mod, "ADMIN_TOKEN", "tok")
    assert client.get("/admin/stats").status_code == 404
    assert client.get("/admin/stats", headers={"Authorization": "Bearer bad"}).status_code == 404
    client.post("/start", data={"email": "a@b.co"})
    r = client.get("/admin/stats", headers={"Authorization": "Bearer tok"}).json()
    assert r["accounts"] == {"free": 1} and r["stripe_key"] is False
    assert list(r["traffic"]["days"].values())[0]["signups"] == 1


def test_hit_counts_views_cta_and_skips_bots(client):
    ua = {"User-Agent": "Mozilla/5.0 (iPhone)"}
    for _ in range(2):
        assert client.post("/hit", content='{"e":"view","p":"/","s":"meta"}', headers=ua).status_code == 204
    client.post("/hit", content='{"e":"cta"}', headers=ua)
    client.post("/hit", content='{"e":"view"}', headers={"User-Agent": "facebookexternalhit/1.1"})
    client.post("/hit", content='not json', headers=ua)
    client.post("/hit", content='{"e":"evil"}', headers=ua)
    t = client.mod.store.traffic()
    (day,) = t["days"].values()
    assert (day["views"], day["visitors"], day["cta"]) == (2, 1, 1)
    assert t["sources"] == {"meta": 1}
