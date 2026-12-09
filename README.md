# HookReel

Product photos in, ten faceless 9:16 videos out, each opening with a different hook.
For TikTok Shop affiliates and small sellers who want to test hooks without filming.

- `hookreel/scripts.py`: ten hook templates. They only restate what the seller typed, and no template
  speaks as a buyer, so nothing becomes a fake review.
- `hookreel/render.py`: drives a running [MoneyPrinterTurbo](https://github.com/harry0703/MoneyPrinterTurbo)
  API (MIT) with the photos as local materials, then burns in an "AI-generated video" label.
- `hookreel/app.py`: the web app (upload form, job page, downloads), gated by access codes.
- `site/index.html`: the sales page. Set `CHECKOUT` in its script to Stripe Payment Links.
- `ads/ads.md`: ten launch ads and voiceover scripts.

## Try it on your computer

Needs Python 3.11+ and ffmpeg (on a Mac: `brew install python@3.12 ffmpeg`).

```bash
./scripts/run-local.sh
```

It opens http://127.0.0.1:8000. The access code is `demo`. Ten videos take roughly 5–15 minutes on a laptop.

## Run on a server

1. Start MoneyPrinterTurbo's API (default `http://127.0.0.1:8080`). It needs outbound access to
   `speech.platform.bing.com` for the free Edge voices. No LLM key is needed: HookReel sends finished scripts.
2. Start HookReel:

```bash
pip install fastapi uvicorn python-multipart requests pillow
```

```bash
MPT_URL=http://127.0.0.1:8080 HOOKREEL_ACCESS_CODES=code1,code2 uvicorn hookreel.app:app --port 8000
```

`ffmpeg` and a TTF font (`HOOKREEL_FONT`, default DejaVu Sans Bold) must be installed.

## Test

```bash
python -m pytest -q tests
```

## Before launch

- Create a Stripe account and three Payment Links. Paste them into `CHECKOUT` in `site/index.html`.
- Domain: `tryhookreel.com` (hookreel.com belongs to someone else). Host `site/` at `tryhookreel.com`
  and the app at `app.tryhookreel.com` on a small CPU VPS (about 4 vCPU).
- Create the inbox `hello@tryhookreel.com`; the sales page footer already shows it.
- Check that the HookReel name is free as a trademark where you sell.
