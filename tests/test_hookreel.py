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


MPT = os.environ.get("MPT_REPO", "/home/user/harry0703/moneyprinterturbo")


@pytest.mark.skipif(not os.path.isdir(MPT), reason="MoneyPrinterTurbo checkout not present")
def test_payload_validates_against_moneyprinterturbo_schema(monkeypatch):
    monkeypatch.chdir(MPT)
    sys.path.insert(0, MPT)
    from app.models.schema import TaskVideoRequest

    req = TaskVideoRequest(**render.video_payload("hello", "ZipCharge", ["a.jpg"], "en-US-AriaNeural-Female"))
    assert req.video_source == "local" and req.video_materials[0].url == "a.jpg"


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


def test_bad_access_code_rejected(monkeypatch, tmp_path):
    from fastapi.testclient import TestClient
    from hookreel import app as appmod

    monkeypatch.setattr(appmod, "CODES", {"good"})
    c = TestClient(appmod.app)
    files = [("images", (f"{i}.jpg", b"x", "image/jpeg")) for i in range(3)]
    form = {"code": "bad", "name": "n", "problem": "p", "benefit": "b", "voice": "en-US-AriaNeural-Female"}
    assert c.post("/jobs", data=form, files=files).status_code == 403
    assert c.get("/").status_code == 200


def _form(code="good"):
    return {"code": code, "name": "n", "problem": "p", "benefit": "b", "voice": "en-US-AriaNeural-Female"}


def test_mislabelled_webp_becomes_real_jpeg(monkeypatch, tmp_path):
    import io
    from PIL import Image
    from fastapi.testclient import TestClient
    from hookreel import app as appmod

    started = {}
    monkeypatch.setattr(appmod, "CODES", {"good"})
    monkeypatch.setattr(appmod, "_run", lambda job_id, product, paths, voice: started.setdefault("paths", paths))
    buf = io.BytesIO()
    Image.new("RGB", (4000, 3000), "red").save(buf, "WEBP")
    files = [("images", (f"{i}.jpg", buf.getvalue(), "image/jpeg")) for i in range(3)]
    r = TestClient(appmod.app).post("/jobs", data=_form(), files=files, follow_redirects=False)
    assert r.status_code == 303
    for p in started["paths"]:
        with Image.open(p) as im:
            assert im.format == "JPEG" and max(im.size) == 1920


def test_non_image_rejected_with_message(monkeypatch):
    from fastapi.testclient import TestClient
    from hookreel import app as appmod

    monkeypatch.setattr(appmod, "CODES", {"good"})
    files = [("images", (f"{i}.jpg", b"not an image", "image/jpeg")) for i in range(3)]
    r = TestClient(appmod.app).post("/jobs", data=_form(), files=files)
    assert r.status_code == 400 and "HEIC" in r.json()["detail"]
