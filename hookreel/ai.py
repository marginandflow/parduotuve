"""Paid-plan motion clip: the product photo animated by an image-to-video model on fal.ai.

Billing is per generation on fal, so the app only calls it for paying users. Any failure (no key,
empty fal balance, timeout, schema change) returns None and the job falls back to the still-card video.
"""

import base64
import os
import time
from pathlib import Path

import requests

MODEL = os.environ.get("HOOKREEL_FAL_MODEL", "minimax/h3-max/image-to-video")
QUEUE = "https://queue.fal.run"
SECONDS = 15  # covers a 12-14 s voiceover; the end card takes the last 1.6 s


class Fal:
    def __init__(self, key_file: Path):
        self.key_file = key_file

    @property
    def key(self) -> str:
        if os.environ.get("FAL_KEY"):
            return os.environ["FAL_KEY"]
        return self.key_file.read_text().strip() if self.key_file.exists() else ""

    def save_key(self, key: str) -> None:
        self.key_file.parent.mkdir(parents=True, exist_ok=True)
        self.key_file.write_text(key.strip())
        self.key_file.chmod(0o600)


def prompt_for(name: str, benefit: str, audience: str) -> str:
    who = f" for {audience}" if audience else ""
    return (f"Vertical product ad shot{who}. The {name} from the supplied first frame stays exactly the same: "
            f"same shape, colours, materials, label and proportions in every frame. It is shown in a fitting, "
            f"bright real-life setting that suggests: {benefit}. One continuous shot with a slow, straight push-in, "
            f"soft natural light moving across the product, gentle background motion. "
            f"No text, captions, logos, extra products, hands, cuts or product deformation.")


def _find_url(obj) -> str | None:
    """The first .mp4 URL in fal's response, wherever the model puts it (usually video.url)."""
    if isinstance(obj, dict):
        url = obj.get("url")
        if isinstance(url, str) and ".mp4" in url:
            return url
        obj = list(obj.values())
    if isinstance(obj, list):
        for v in obj:
            if (u := _find_url(v)):
                return u
    return None


def motion_clip(fal: Fal, photo: Path, prompt: str, dest: Path, timeout: float = 600) -> Path | None:
    if not fal.key:
        return None
    head = {"Authorization": f"Key {fal.key}"}
    image = "data:image/jpeg;base64," + base64.b64encode(photo.read_bytes()).decode()
    try:
        r = requests.post(f"{QUEUE}/{MODEL}", headers=head, timeout=60,
                          json={"prompt": prompt, "image_url": image, "duration": SECONDS})
        r.raise_for_status()
        job = r.json()
        end = time.time() + timeout
        while time.time() < end:
            s = requests.get(job["status_url"], headers=head, timeout=30).json()
            if s.get("status") == "COMPLETED":
                break
            time.sleep(5)
        else:
            return None
        url = _find_url(requests.get(job["response_url"], headers=head, timeout=30).json())
        if not url:
            return None
        v = requests.get(url, timeout=120)
        v.raise_for_status()
        dest.write_bytes(v.content)
        return dest
    except (requests.RequestException, KeyError, ValueError) as exc:
        print(f"fal motion clip skipped: {exc}", flush=True)  # journalctl shows why paid users got the still version
        return None
