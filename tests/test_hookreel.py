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
    assert dst.stat().st_size > 0


def test_bad_access_code_rejected(monkeypatch, tmp_path):
    from fastapi.testclient import TestClient
    from hookreel import app as appmod

    monkeypatch.setattr(appmod, "CODES", {"good"})
    c = TestClient(appmod.app)
    files = [("images", (f"{i}.jpg", b"x", "image/jpeg")) for i in range(3)]
    form = {"code": "bad", "name": "n", "problem": "p", "benefit": "b", "voice": "en-US-AriaNeural-Female"}
    assert c.post("/jobs", data=form, files=files).status_code == 403
    assert c.get("/").status_code == 200
