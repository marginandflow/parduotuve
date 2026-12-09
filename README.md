# HookReel

Product photos in, ten faceless 9:16 videos out, each opening with a different hook.
For TikTok Shop affiliates and small sellers who want to test hooks without filming.

- `hookreel/scripts.py`: ten hook templates. They only restate what the seller typed, and no template
  speaks as a buyer, so nothing becomes a fake review.
- `hookreel/engine.py`: the video engine. Cuts the product out of each photo (rembg), voices the script
  with word timings (edge-tts), then one ffmpeg pass: cuts every ~1.7 s with zooms, a hook title,
  word-by-word captions (libass, Anton font), music ducked under the voice. See `docs/ad-engine.md`.
- `hookreel/render.py`: the optional "AI-generated video" label, the free-plan watermark, AI metadata.
- `hookreel/app.py`: the web app (sign-up, upload form, job page, downloads, Stripe plans).
- `site/index.html`: the sales page. Set `CHECKOUT` in its script to Stripe Payment Links.
- `ads/ads.md`: ten launch ads and voiceover scripts.

## Try it on your computer

Needs Python 3.11+ and ffmpeg (on a Mac: `brew install python@3.12 ffmpeg`).

```bash
./scripts/run-local.sh
```

It opens http://127.0.0.1:8000. Sign up with any email. A video takes well under a minute on a laptop.
Put `.mp3` files in `.local/music` for background music.

## Run on a server

Needs ffmpeg with libass and outbound access to `speech.platform.bing.com` (Edge voices).

```bash
pip install fastapi uvicorn python-multipart requests pillow edge-tts "rembg[cpu]"
```

```bash
HOOKREEL_ADMIN_TOKEN=pick-a-long-secret HOOKREEL_MUSIC=/path/to/mp3s uvicorn hookreel.app:app --port 8000
```

## Test

```bash
python -m pytest -q tests
```

## Production (app.tryhookreel.com)

`scripts/vps-setup.sh` sets up an Ubuntu 24.04 VPS: HookReel, its cut-out model, music and Caddy (HTTPS).
A timer pulls `main` every 5 minutes and redeploys, so a push is a deploy.

Plans: free = 1 product, 3 watermarked videos. Creator/Pro = 10/50 products a month, 10 clean videos each.
Stripe decides the plan. Two one-time settings:

1. Stripe: create a restricted key with **read** access to Checkout Sessions and Subscriptions.
   Paste it at `https://app.tryhookreel.com/admin?t=<HOOKREEL_ADMIN_TOKEN>`.
2. Stripe: in each Payment Link, set "After payment" to redirect to
   `https://app.tryhookreel.com/activate?session_id={CHECKOUT_SESSION_ID}`.
   Without it, customers press "Already paid? Check again" in the app.

## Before launch

- Create a Stripe account and three Payment Links. Paste them into `CHECKOUT` in `site/index.html`.
- Domain: `tryhookreel.com` (hookreel.com belongs to someone else). Host `site/` at `tryhookreel.com`
  and the app at `app.tryhookreel.com` on a small CPU VPS (about 4 vCPU).
- Create the inbox `hello@tryhookreel.com`; the sales page footer already shows it.
- Check that the HookReel name is free as a trademark where you sell.
