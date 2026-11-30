# Operate and reproduce

Install `requirements-lock.txt` in a local virtual environment, then run `python run.py --port 8916`. The default ledger is `runtime/studio/jobs.sqlite`; outputs are `runtime/studio/runs/<run-id>`. All runtime files are ignored by Git. A second process cannot own that runtime. For an explicitly separate history, use `--runtime runtime/another-study --port 8918`.

## Review an encode

1. Choose Restaurant/Café and an encode. Scrub or click a filmstrip frame.
2. Use Wipe and click a pixel to compare the exact reference/output pair.
3. Inspect Timing for source PTS and GIF delay; inspect Error for frame/clip statistics.
4. Explicitly Play on the source/GIF nominal schedule. Pause before downloading the exact output frame.
5. Open Encode settings and submit bounded palette settings. This creates a new immutable run.
6. Download the completed GIF or evidence JSON; the report binds sources, reference/output frames and artifacts.

The original browser-only still-image upload/quantizer is at `/legacy`.

## Reproduce

```sh
python scripts/acquire_sources.py
python scripts/probe_sources.py --ffprobe /path/to/ffprobe
python scripts/qualify.py
python scripts/reconcile.py
python scripts/verify_lifecycle.py
```

Acquisition verifies existing media without networking. Missing originals are fetched from stable publisher URLs and accepted only if their frozen hashes match. Changed publisher bytes require a provenance review.

`qualify.py` replaces the six authored comparisons. Stop interactive review during regeneration: the catalog publishes after all six reports. Live runs remain a separate ledger. Each platform records its native binary and measured outputs; do not substitute another machine's timings or assume identical encoded bytes.

## Failure behavior

| Condition | Result |
| --- | --- |
| Reused key with changed inputs / stale cancel revision | 409; prior state remains intact |
| Four admitted runs / 32 histories | 429; wait or start a separately named runtime |
| Source/probe/method drift | Refuse acceptance/publication; restore expected files and restart |
| Native error, timeout or decoder disagreement | Failed; owned stage removed; no partial export |
| Cancellation wins final transaction | Cancelled; no partial export |
| Owner dies | Private pipe closes; supervisor stops FFmpeg; restart marks interrupted |
| Report/artifact hash mismatch | Refuse read/export |

Use Ctrl+C for normal shutdown. Do not edit active databases/source/cache files. The lifecycle drill uses a labeled slow black lavfi fixture solely for process observations; it is excluded from footage-quality claims.

## Bounds and checks

Two inputs below 2 MiB each; at most 240 frames of 320 × 134 RGB; 16 MiB inspected GIF; 40 MB native stage output; 60-second default native deadline; one native stage at a time; four admitted jobs; 32 histories; four active HTTP handlers. Two reference caches use about 40.5 MB; retained study artifacts total about 13 MB. These are local bounds, not a production codec sandbox.

The encoder is the binary packaged in pinned imageio-ffmpeg; PATH/`IMAGEIO_FFMPEG_EXE` overrides are ignored. Each report records its identity. ffprobe is independently supplied/versioned. Tests use temporary stores/HTTP servers and owned processes. The independent oracle imports no application modules. Hosted browser automation produces its own evidence/recording, separately from parent CUA screenshots.
