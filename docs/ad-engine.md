# Ad engine v2: what to use from GitHub

Goal: videos that look like a paid editor made them, not a slideshow. Must run on the 1-vCPU / 4 GB VPS,
cost nothing per video, and carry licences safe for a paid SaaS.

## Picked

| Repo | Licence | What it gives HookReel |
|---|---|---|
| danielgatis/rembg (26k★) | MIT | Cuts the product out of each photo, so it can sit on a clean animated backdrop with a real drop shadow. CPU, ~1–3 s per photo. |
| rany2/edge-tts (12.7k★) | LGPL-3.0 (library use) | Already used through MoneyPrinterTurbo. Its word-boundary events give exact word timings, so captions can highlight word by word without Whisper. |
| hexgrad/kokoro (10.7k★) | Apache-2.0 | 82M-parameter offline voice, more natural than Edge voices, no Microsoft dependency. CPU is slower than real time on 1 vCPU, so this is a second step. |
| libass (inside ffmpeg) | ISC | Animated "CapCut-style" captions from an .ass file: pop-in, active word in brand colour, big hook title. Renders in one ffmpeg pass. |

## Looked at, not used

| Repo | Why not |
|---|---|
| remotion-dev/remotion (78k★) | Best-looking output, but renders through headless Chrome: too slow on 1 vCPU, and companies above 3 people need a paid licence. Revisit on a bigger server. |
| remotion-dev/template-tiktok | Same Remotion cost; we get word timings from edge-tts instead of Whisper. |
| xixihhhh/clipforge, charliewwdev/OpenMontage, omnimux-ai/omnimux-client, openclaw-easy/ViralMint | AGPL-3.0: running them behind a paid web app obliges us to publish changes, and they depend on paid video-generation APIs. Ideas only. |
| Anil-matcha/Open-AI-UGC, charlesdove977/UGC-Factory, creatify-ai/video-ad-generator | Talking AI avatars via paid APIs (Seedance, Higgsfield, Creatify). Costs per video and invites fake-testimonial ads. |
| Anil-matcha/AI-Youtube-Shorts-Generator | Clips long videos into shorts: a different job. |
| ZhengPeng7/BiRefNet | Sharper cut-outs than rembg but needs a GPU to be fast. rembg can load it later as a model. |

## Plan (each step ships on its own)

1. **Captions:** word-timed karaoke captions + a large hook title in the first 2 seconds (edge-tts timings + ASS via ffmpeg).
2. **Product cut-out:** rembg on upload; product on a brand gradient with shadow, punch-in zoom on each beat.
3. **Pacing:** a cut or zoom every 1.5–2 s, a whoosh on the hook, music ducked under the voice.
4. **Voice:** Kokoro as a premium voice for paid plans, once render time allows.
