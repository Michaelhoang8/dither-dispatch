# Dither Dispatch

A palette-animation workbench that encodes real Blender Studio footage with FFmpeg, checks every composited frame with a second decoder, and exposes the trade-offs between palette scope, dithering, file size and timing.

The interface centers a frame viewer, horizontal filmstrip and contextual palette/timing/error inspection. It supports reference/output wipes, a pixel inspector, explicit playback on either the source or GIF timeline, immutable local encodes, cancellation, and GIF/PNG/evidence downloads. The original still-image quantizer remains at `/legacy` with its existing mathematical tests.

![Restaurant frame 59, reference/output wipe and palette inspection](docs/screenshots/overview.jpg)

## Actual sources and measured results

Two complete **Coffee Run production lighting previews**, `04-restaurant_15` and `08-cafe_10`, are included with their original bytes. They are not final-film excerpts. They total **3,264,383 bytes**, contain **164 and 151 frames** at **24 fps**, and are licensed **CC BY 4.0**. Attribution: **(CC) Blender Foundation | studio.blender.org**. [Source manifest](sources/manifest.json) · [Publisher license](https://studio.blender.org/projects/coffee-run/pages/licensing/)

All six retained exports use 320 × 134 encoded-RGB references. One palette entry is reserved for transparency, so a budget of 32 permits at most 31 quantized opaque colors. These are measured comparisons, not a universal ranking of dithering methods.

| Clip / palette / dither | GIF bytes | RGB MSE | PSNR dB | Temporal residual MSE |
| --- | ---: | ---: | ---: | ---: |
| Restaurant / whole clip, 32 / Bayer | 1,460,623 | 103.696 | 27.973 | 75.955 |
| Restaurant / whole clip, 32 / none | 1,238,193 | 99.816 | 28.139 | 75.518 |
| Restaurant / per frame, 32 / Bayer | 1,766,146 | 57.348 | 30.546 | 60.840 |
| Restaurant / whole clip, 64 / Sierra | 2,845,748 | 95.373 | 28.337 | 151.284 |
| Café / whole clip, 32 / Bayer | 876,941 | 91.383 | 28.522 | 46.424 |
| Café / per frame, 32 / none | 1,633,300 | 111.998 | 27.639 | 99.156 |

Pillow and FFmpeg agree on **every decoded RGB byte in all 958 output frames**. An [independent reconciliation](evidence/independent-reconciliation.json), which imports no application modules, reconstructs source references and verifies every frame hash, delay, per-frame metric and aggregate metric. Original source timestamps were separately checked with [ffprobe](evidence/source-probe-verification.json).

Neither source declares color metadata. The project explicitly assumes limited-range BT.709 YUV and converts to full-range encoded RGB; it does not claim knowledge of the original artistic color pipeline. RGB MSE/PSNR are not perceptual scores. Temporal residual error measures changes in quantization error, not human flicker perception.

## Run locally

Python 3.11+ and Node 22+ are covered by the authored CI configuration. No account, API key, Docker or cloud service is needed.

```sh
python -m venv .venv
# Activate .venv for your shell.
python -m pip install -r requirements-lock.txt
python run.py --port 8916
```

Open <http://127.0.0.1:8916/>. Select an encode, scrub a frame, inspect its palette or timing, then open **Encode settings** to run a native encode. Playback starts only after an explicit click and verified preload. Its clock is a nominal schedule; browser refresh can skip frames. Scrubbing, selection changes and hidden tabs pause it.

One worker owns one local SQLite ledger. Requests freeze source bytes, options and implementation identity. A result is exportable only after validation and its report digest commits to the ledger. Cancelled, failed and interrupted work has no partial export. A real [owner-loss drill](evidence/owner-loss.json) kills a controlled process, confirms its FFmpeg child stops, then checks recovery and export rejection.

## Reproduce and verify

```sh
python scripts/acquire_sources.py
python scripts/qualify.py
python scripts/reconcile.py
python scripts/verify_lifecycle.py
python -m unittest discover -s tests -v
node --test
npm run check
```

`qualify.py` regenerates the six comparisons. Each report records the actual executable hash, version, arguments and measured times. Timings are single local observations; no speedup or platform-independent byte identity is claimed. CI regenerates and reconciles outputs separately on each runner.

Local verification passed **36 Python tests and 16 Node tests**, including preserved legacy tests, actual HTTP downloads/sequence bytes, concurrent admission/idempotency, cancellation/publication races, implementation drift, six rehashed corruption mutations, and stale async UI results. [Validation record](evidence/local-validation.json). A separate [numerical source review](evidence/numerical-review.json) documents its narrower, source-only scope. Hosted browser automation is authored separately; execution and recordings are reported only after an actual run.

A subsequent request-admission fix passed **38 Python tests and 19 Node tests**, including rapid selection replacement and real HTTP connections abandoned during decoding. It bounds active transfers, discards obsolete queued frames, and retains request-level diagnostics in hosted checks. [Follow-up evidence and attribution limits](evidence/request-admission-review.json).

## Running application evidence

The [browser session](evidence/browser-session.json) records actual playback, frame inspection, a newly submitted Café encode, cancellation and mobile/legacy checks. These are screenshots of the running application. Their [manifest](docs/screenshots/manifest.json) records decoded dimensions and exact hashes; the session distinguishes captures before and after two UI-only corrections.

The browser-created 16-color, per-frame Sierra encode completed all 151 Café frames. Its downloaded [GIF](evidence/browser-animation.gif), [frame 68 PNG](evidence/browser-frame-68.png) and [JSON report](evidence/browser-encode.json) match the live SQLite record and every composited frame. [Download verification](evidence/browser-export-verification.json) · [Independent source/quality reconciliation, 1,109 total frames](evidence/browser-native-reconciliation.json). At pixel (160, 67), frame 68 changes from RGB (179, 107, 138) to (137, 115, 128), matching the inspector.

![Actual browser-created Café encode, frame 68](docs/screenshots/browser-encode.jpg)

![Source PTS and GIF centisecond timing inspection](docs/screenshots/timing.jpg)

![Encoded RGB error and temporal residual inspection](docs/screenshots/error.jpg)

![Source frame and declared color conversion](docs/screenshots/source.jpg)

The settings capture shows the reopened drawer configured for Café, 16 colors, per-frame palettes and Sierra. It is not a capture of the original submission instant.

![Reopened encode settings](docs/screenshots/encode-settings.jpg)

A separate Restaurant 256-color encode was cancelled during validation. Its seven ledger events, absent staging directory, HTTP export rejection and post-cancellation absence of child processes were [independently checked](evidence/browser-cancellation-verification.json). This snapshot does not establish the historical child PID or a kill-latency guarantee.

![Actual terminal cancellation, with no verified output or exports](docs/screenshots/cancellation.jpg)

![Mobile workbench with loaded filmstrip and no page overflow](docs/screenshots/mobile.jpg)

![Preserved still-image diffusion workflow](docs/screenshots/legacy.jpg)

## Job mapping and limits

The rebuild maps to FFmpeg/media-processing, video-quality troubleshooting and documentation responsibilities in Xsolla's Canadian **Video Streaming Engineer** posting. Its official Lever API was verified; it is an **experienced stretch reference**, not a junior eligibility claim. [Primary role and restricted scope](docs/job-source.json).

There is no live streaming, CDN, CEF, GStreamer, DRM, adaptive-bitrate delivery, production authentication, or claimed Rust/C++ implementation. Native codec work is FFmpeg's; the authored pipeline, validation, ledger and service are Python, with a JavaScript browser instrument.

[Architecture and math](docs/ARCHITECTURE.md) · [Runbook](docs/RUNBOOK.md) · [Threat model](docs/THREAT_MODEL.md) · [Provenance and licenses](docs/PROVENANCE.md) · [Interview walkthrough](docs/INTERVIEW.md) · [Preserved still-image scope](docs/LEGACY.md)

Original code is [MIT](LICENSE). Footage and derived media retain [CC BY 4.0](sources/CC-BY-4.0.txt). Anybody and Commissioner retain their bundled SIL Open Font License notices. FFmpeg is installed through a pinned third-party package and retains its own license; no native executable is committed.

## Hosted execution and recording

Hosted checks passed Linux Python 3.11/3.13, Windows Python 3.13 and Chromium. [Retained results and capture provenance](docs/CI.md) include the three independently rechecked native media sets and the corrected capture workflow. [Watch the actual 14.72-second workflow](evidence/ci/followup-46331522246/actual-browser-evidence/ci-browser/workflow.mp4).

The later [request-admission follow-up](docs/CI.md#request-admission-follow-up) also passed all four jobs, including 60 rapid scrubs and 82 recorded network responses without HTTP errors. Its [15.48-second recording](evidence/ci/request-admission-46334553797/actual-browser-evidence/ci-browser/workflow.mp4) and independently rechecked media are retained separately.
