"""HookReel video engine: product photos + a script in, a finished 9:16 ad out.

Per job: cut each product out of its photo once (rembg) and build still "cards".
Per video: voice with word timings (edge-tts), then one ffmpeg pass that cuts between the cards
every ~1.7 s with zooms and punch-ins, burns in a hook title and word-by-word captions (libass),
and mixes the voice over ducked music with a whoosh on the first cut.
"""

import asyncio
import os
import random
import re
import subprocess
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageOps

W, H, FPS = 1080, 1920, 30
HERE = Path(__file__).parent
FONTS = HERE / "fonts"
FONT_FILE = FONTS / "Anton-Regular.ttf"
MUSIC = Path(os.environ.get("HOOKREEL_MUSIC", "/opt/hookreel/music"))
ACCENT = (200, 255, 46)
SHOT = 1.7  # seconds per cut after the hook shot
ZOOM = 1.18  # cards are drawn this much larger than the frame, so zooms never show an edge

_session = None


def _rembg():
    global _session
    if _session is None:
        from rembg import new_session  # heavy import: only when a job runs
        _session = new_session(os.environ.get("HOOKREEL_CUTOUT_MODEL", "isnet-general-use"))
    return _session


# ---------- stills ----------

def _cover(im: Image.Image, w: int, h: int) -> Image.Image:
    return ImageOps.fit(im, (w, h), Image.LANCZOS, centering=(0.5, 0.45))


def cutout(photo: Image.Image) -> Image.Image | None:
    """The product alone on transparency, or None when the cut-out looks wrong (empty or the whole frame)."""
    from rembg import remove
    cut = remove(photo, session=_rembg())
    alpha = cut.getchannel("A")
    box = alpha.point(lambda a: 255 if a > 40 else 0).getbbox()
    if not box:
        return None
    covered = sum(alpha.point(lambda a: 1 if a > 40 else 0).getdata()) / (photo.width * photo.height)
    if not 0.03 < covered < 0.92:
        return None
    return cut.crop(box)


# Soft studio backdrops (wall, table) for products whose own colour is too neutral to tint from.
BACKDROPS = [((236, 228, 216), (214, 200, 182)), ((222, 231, 222), (196, 208, 194)),
             ((238, 225, 224), (216, 196, 192)), ((222, 230, 238), (194, 206, 218))]


def _backdrop(cut: Image.Image, seed: int) -> tuple[tuple, tuple]:
    """Wall and table colours: a pale tint of the product's own hue, or a stock pastel for neutral products."""
    import colorsys
    small = cut.resize((48, 48))
    px = [p[:3] for p in small.getdata() if p[3] > 200]
    if px:
        r, g, b = (sum(c[i] for c in px) / len(px) / 255 for i in range(3))
        h, sat, _ = colorsys.rgb_to_hsv(r, g, b)
        if sat > 0.2:
            wall = colorsys.hsv_to_rgb(h, 0.16, 0.93)
            table = colorsys.hsv_to_rgb(h, 0.2, 0.8)
            return tuple(int(c * 255) for c in wall), tuple(int(c * 255) for c in table)
    return BACKDROPS[seed % len(BACKDROPS)]


def product_card(photo: Image.Image, cut: Image.Image, title: str = "", sub: str = "", seed: int = 0) -> Image.Image:
    """Product standing on a table in a bright studio: window light on the wall, contact and cast shadows."""
    import numpy as np
    cw, ch = int(W * ZOOM), int(H * ZOOM)
    wall, table = _backdrop(cut, seed)
    horizon = int(ch * 0.6)
    bg = Image.new("RGB", (cw, ch), wall)
    bg.paste(Image.new("RGB", (cw, ch - horizon), table), (0, horizon))
    bg = bg.filter(ImageFilter.GaussianBlur(10))  # soft table edge
    # window light: a warm glow behind the product and two soft diagonal beams across the wall
    light = Image.new("L", (cw, ch), 0)
    d = ImageDraw.Draw(light)
    d.ellipse((cw * 0.05, ch * 0.12, cw * 0.95, ch * 0.72), fill=120)
    for i in range(2):
        x0 = cw * (0.15 + 0.32 * i)
        d.polygon([(x0, 0), (x0 + cw * 0.16, 0), (x0 + cw * 0.5, horizon), (x0 + cw * 0.34, horizon)], fill=70)
    bg.paste((255, 250, 240), mask=light.filter(ImageFilter.GaussianBlur(90)))
    # darker corners and floor front, so the eye goes to the product
    vig = Image.radial_gradient("L").resize((cw, ch)).point(lambda v: int(max(0, v - 120) * 0.35))
    bg.paste((40, 34, 30), mask=vig)
    scale = min(cw * 0.62 / cut.width, ch * 0.34 / cut.height)
    prod = cut.resize((max(1, int(cut.width * scale)), max(1, int(cut.height * scale))), Image.LANCZOS)
    alpha = prod.getchannel("A")
    x, y = (cw - prod.width) // 2, horizon + int(ch * 0.05) - prod.height  # base rests on the table
    # cast shadow: the silhouette flattened and leaned back from a light at front left
    cast = alpha.resize((prod.width, max(1, prod.height // 4)))
    cast = cast.transform(cast.size, Image.AFFINE, (1, 0.9, -cast.height * 0.9, 0, 1, 0), Image.BILINEAR, fillcolor=0)
    sh = Image.new("L", (cw, ch), 0)
    sh.paste(cast, (x + int(prod.width * 0.08), y + prod.height - cast.height))
    sh = sh.filter(ImageFilter.GaussianBlur(26)).point(lambda a: int(a * 0.35))
    bg.paste((30, 24, 20), mask=sh)
    contact = Image.new("L", (cw, ch), 0)
    ImageDraw.Draw(contact).ellipse((x + prod.width * 0.08, y + prod.height - 22, x + prod.width * 0.92, y + prod.height + 22), fill=170)
    bg.paste((25, 20, 18), mask=contact.filter(ImageFilter.GaussianBlur(16)))
    bg.paste(prod, (x, y), prod)
    # fine grain, so it reads as a photo rather than a flat render
    arr = np.asarray(bg).astype(np.int16)
    arr += np.random.default_rng(seed).normal(0, 3.5, arr.shape[:2])[..., None].astype(np.int16)
    bg = Image.fromarray(arr.clip(0, 255).astype(np.uint8))
    if title:
        d = ImageDraw.Draw(bg)
        size = 150
        font = ImageFont.truetype(str(FONT_FILE), size)
        while size > 60 and d.textlength(title.upper(), font=font) > cw * 0.8:
            size -= 6
            font = ImageFont.truetype(str(FONT_FILE), size)
        ty = y + prod.height + 90
        d.text((cw / 2, ty), title.upper(), font=font, fill="white", anchor="ma", stroke_width=5, stroke_fill="black")
        if sub:
            f2 = ImageFont.truetype(str(FONT_FILE), 84)
            d.text((cw / 2, ty + size + 30), sub.upper(), font=f2, fill=ACCENT, anchor="ma", stroke_width=4, stroke_fill="black")
    return bg


def photo_card(photo: Image.Image) -> Image.Image:
    return _cover(photo.convert("RGB"), int(W * ZOOM), int(H * ZOOM))


def build_cards(photos: list[Path], out: Path, name: str, price: str) -> dict:
    """Stills for one job: product cards (cut-outs), full-photo cards, and an end card."""
    out.mkdir(parents=True, exist_ok=True)
    product, full = [], []
    end = None
    for i, p in enumerate(photos):
        with Image.open(p) as im:
            im = ImageOps.exif_transpose(im).convert("RGB")
            cut = cutout(im)
            full.append(_save(photo_card(im), out / f"photo{i}.jpg"))
            if cut is not None:
                product.append(_save(product_card(im, cut, seed=i + len(name)), out / f"card{i}.jpg"))
                if end is None:
                    end = _save(product_card(im, cut, name, price, seed=i + len(name)), out / "end.jpg")
    return {"product": product, "photo": full, "end": end or full[0]}


def _save(im: Image.Image, path: Path) -> str:
    im.save(path, "JPEG", quality=90)
    return str(path)


# ---------- voice ----------

def speak(text: str, voice: str, mp3: Path) -> list[tuple[float, float, str]]:
    """Edge neural voice to mp3; returns (start, end, word) for every spoken word."""
    import edge_tts

    async def run():
        words = []
        comm = edge_tts.Communicate(text, voice, boundary="WordBoundary", rate="+8%")
        with open(mp3, "wb") as f:
            async for chunk in comm.stream():
                if chunk["type"] == "audio":
                    f.write(chunk["data"])
                elif chunk["type"] == "WordBoundary":
                    s = chunk["offset"] / 1e7
                    words.append((s, s + chunk["duration"] / 1e7, chunk["text"]))
        return words

    words = asyncio.run(run())
    if not words:
        raise RuntimeError("voiceover failed: no words came back from the voice service")
    return words


def duration(path: Path) -> float:
    return float(subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
        capture_output=True, text=True, check=True).stdout.strip())


# ---------- captions ----------

def _ass_time(t: float) -> str:
    t = max(0.0, t)
    return f"{int(t // 3600)}:{int(t % 3600 // 60):02d}:{t % 60:05.2f}"


def _clean(s: str) -> str:
    return s.replace("{", "(").replace("}", ")").replace("\\", "/")


def chunks(words: list[tuple[float, float, str]], text: str, size: int = 3) -> list[list[tuple[float, float, str]]]:
    """Caption groups of up to `size` words, breaking after punctuation in the script."""
    ends = {m.group(1).lower() for m in re.finditer(r"(\w[\w'’]*)[.,!?:;]", text)}
    groups, cur = [], []
    for w in words:
        cur.append(w)
        if len(cur) == size or re.sub(r"\W", "", w[2]).lower() in ends:
            groups.append(cur)
            cur = []
    if cur:
        groups.append(cur)
    return groups


def captions_ass(words, text: str, hook: str, hook_end: float, path: Path) -> None:
    """Hook title in the top third for the first seconds; then word-by-word captions, active word in accent."""
    acc = "&H00%02X%02X%02X&" % (ACCENT[2], ACCENT[1], ACCENT[0])
    head = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {W}
PlayResY: {H}
WrapStyle: 0

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Cap,Anton,124,&H00FFFFFF,&H00FFFFFF,&H00000000,&H96000000,0,0,0,0,100,100,1,0,1,8,4,5,70,70,0,1
Style: Hook,Anton,132,&H000B0B0D,&H000B0B0D,&H00FFFFFF,&H00FFFFFF,0,0,0,0,100,100,1,0,3,22,0,8,110,110,260,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    lines = [f"Dialogue: 1,{_ass_time(0)},{_ass_time(hook_end)},Hook,,0,0,0,,"
             r"{\fad(0,150)\fscx70\fscy70\t(0,160,\fscx104\fscy104)\t(160,260,\fscx100\fscy100)}"
             + _clean(hook.upper())]
    groups = chunks(words, text)
    for gi, g in enumerate(groups):
        g_end = groups[gi + 1][0][0] if gi + 1 < len(groups) else g[-1][1] + 0.4
        if g_end <= hook_end:
            continue  # the hook title already shows these words
        for wi, (s, e, _) in enumerate(g):
            end = g[wi + 1][0] if wi + 1 < len(g) else g_end
            s = max(s, hook_end)
            if end <= s:
                continue
            parts = []
            for wj, (_, _, word) in enumerate(g):
                word = _clean(word.upper())
                parts.append(rf"{{\c{acc}\fscx112\fscy112}}{word}{{\c&H00FFFFFF&\fscx100\fscy100}}" if wj == wi else word)
            pop = r"{\pos(540,1430)\fscx88\fscy88\t(0,90,\fscx100\fscy100)}" if wi == 0 else r"{\pos(540,1430)}"
            lines.append(f"Dialogue: 0,{_ass_time(s)},{_ass_time(end)},Cap,,0,0,0,,{pop}" + " ".join(parts))
    path.write_text(head + "\n".join(lines) + "\n", encoding="utf-8")


# ---------- shots ----------

MOTIONS = ("in", "punch", "out", "pan", "in", "punch_out")


def _motion(kind: str, d: float) -> str:
    """ffmpeg filter that turns a still card (ZOOM x frame size) into a moving shot of d seconds."""
    z = {
        "in": f"(1+0.10*t/{d:.3f})",
        "out": f"(1.10-0.10*t/{d:.3f})",
        "punch": f"(1+0.09*min(t/0.18,1)+0.03*t/{d:.3f})",
        "punch_out": f"(1.12-0.10*min(t/0.25,1))",
        "pan": "1.06",
    }[kind]
    scale = f"scale=w='trunc({W}*{z}/2)*2':h=-2:eval=frame:flags=bicubic"
    if kind == "pan":
        return f"{scale},crop={W}:{H}:x='(iw-{W})*t/{d:.3f}':y='(ih-{H})/2'"
    return f"{scale},crop={W}:{H}"


def plan_shots(cards: dict, total: float, hook_end: float, seed: int) -> list[tuple[str, float, str]]:
    """(card, seconds, motion) list: product card with a punch-in for the hook, mixed cuts, end card last."""
    rnd = random.Random(seed)
    product, photo = cards["product"] or cards["photo"], cards["photo"]
    body = []
    for i in range(max(len(product), len(photo))):
        if i < len(product):
            body.append(product[i])
        if i < len(photo) and photo[i] not in body:
            body.append(photo[i])
    rnd.shuffle(body)
    end_len = 1.6
    shots = [(product[0], hook_end, "punch")]
    t, k = hook_end, 0
    while t < total - end_len - 0.4:
        d = min(SHOT + rnd.uniform(-0.25, 0.25), total - end_len - t)
        shots.append((body[k % len(body)], d, MOTIONS[(k + seed) % len(MOTIONS)]))
        t, k = t + d, k + 1
    shots.append((cards["end"], total - t, "in"))
    return shots


def _music(seed: int) -> Path | None:
    songs = sorted(MUSIC.glob("*.mp3")) if MUSIC.is_dir() else []
    return random.Random(seed).choice(songs) if songs else None


def render(script: str, hook: str, cards: dict, voice: str, dest: Path, seed: int = 0) -> Path:
    """One finished ad (before labels/watermark) at dest."""
    work = dest.parent / (dest.stem + ".work")
    work.mkdir(parents=True, exist_ok=True)
    mp3 = work / "voice.mp3"
    words = speak(script, voice, mp3)
    total = duration(mp3) + 0.7
    first = re.split(r"(?<=[.!?])\s", script, maxsplit=1)[0]
    n_first = len(first.split())
    hook_end = min(max(words[min(n_first, len(words)) - 1][1] + 0.15, 1.6), 3.0)
    ass = work / "captions.ass"
    captions_ass(words, script, first.rstrip(".!?"), hook_end, ass)
    shots = plan_shots(cards, total, hook_end, seed)

    args = ["ffmpeg", "-y", "-loglevel", "error"]
    graph = []
    for i, (card, d, kind) in enumerate(shots):
        args += ["-loop", "1", "-framerate", str(FPS), "-t", f"{d:.3f}", "-i", card]
        graph.append(f"[{i}:v]{_motion(kind, d)},setsar=1,fps={FPS},format=yuv420p[s{i}]")
    n = len(shots)
    graph.append("".join(f"[s{i}]" for i in range(n)) + f"concat=n={n}:v=1:a=0[cat]")
    graph.append(f"[cat]ass='{ass}':fontsdir='{FONTS}'[v]")

    args += ["-i", str(mp3)]
    vi = n
    audio = [f"[{vi}:a]aresample=44100,apad=pad_dur=0.7,volume=1.15,asplit=2[vo][key]"]
    mix = ["[vo]"]
    song = _music(seed)
    if song:
        args += ["-stream_loop", "-1", "-i", str(song)]
        audio.append(f"[{vi + 1}:a]aresample=44100,volume=0.30,atrim=0:{total:.2f}[bg]")
        audio.append("[bg][key]sidechaincompress=threshold=0.03:ratio=8:attack=15:release=350[duck]")
        mix.append("[duck]")
    else:
        audio.append("[key]anullsink")
    # Whoosh on the first cut: filtered pink noise, no sample licence needed.
    audio.append(f"anoisesrc=d=0.45:c=pink:a=0.6,highpass=f=600,lowpass=f=7000,afade=t=in:d=0.3,afade=t=out:st=0.3:d=0.15,"
                 f"aresample=44100,adelay={int((hook_end - 0.3) * 1000)}|{int((hook_end - 0.3) * 1000)},volume=0.35[wh]")
    mix.append("[wh]")
    audio.append("".join(mix) + f"amix=inputs={len(mix)}:duration=first:normalize=0,alimiter=limit=0.95[a]")

    args += ["-filter_complex", ";".join(graph + audio), "-map", "[v]", "-map", "[a]",
             "-t", f"{total:.2f}", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p",
             "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", str(dest)]
    r = subprocess.run(args, capture_output=True, text=True)
    if r.returncode:
        raise RuntimeError(f"video render failed: {(r.stderr.strip().splitlines() or ['ffmpeg error'])[-1]}")
    for p in work.iterdir():
        p.unlink()
    work.rmdir()
    return dest
