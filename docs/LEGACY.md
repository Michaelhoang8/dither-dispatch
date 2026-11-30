This document preserves the original still-image algorithm scope. Its older screenshots predate the dark theme; the current running interface is available at `/legacy`.

# Dither Dispatch

A small local print studio for palette quantization, ordered dithering, and Floyd–Steinberg error diffusion. Compare the same source across all three methods, inspect individual pixels, and export exact-resolution prints and reproducible sessions.

The output sits on a paper-like canvas beside a compact source preview and persistent ink controls. A crosshair links pointer and keyboard selection to the pixel loupe. Method changes fade in briefly; reduced-motion settings disable the transition.

![The print studio](workbench.png)

## Run

Python 3.10+ serves the app. Node 22+ runs development checks. No packages, build step, accounts, or external services.

```sh
python run.py --port 8000
```

Open http://127.0.0.1:8000. The default landscape is generated locally. Choose an image or one of three ink sets, edit a custom 2–16-color palette, and compare the print methods. Click the output or use arrow keys to inspect its pixels and a magnified 9 × 9 neighborhood.

## Processing

- **Nearest:** choose the palette color with minimum squared Euclidean RGB distance; equal distances choose the first palette entry.
- **Ordered:** add `spread × ((Bayer[y,x] + 0.5) / size² − 0.5)` to each source channel before nearest-color selection. Patterns are 2 × 2, 4 × 4, or 8 × 8; spread is an integer 0–255. This is a configurable color perturbation, not an unbiased palette estimator.
- **Diffusion:** distribute the selected-color error with Floyd–Steinberg weights 7/16, 3/16, 5/16, and 1/16. Optional alternating row direction mirrors the kernel. Working channel values are floating point and are **not clipped**. Contributions beyond the image boundary are recorded, not redistributed.

The diffusion accounting check compares the total source-minus-output error with discarded boundary error for each channel. All three outputs contain only exact palette colors. RGB MSE, PSNR, per-channel mean bias, and ink usage are available for every method. Exact reproduction has zero MSE and an `Exact` display; JSON uses null for its infinite PSNR.

These calculations use encoded RGB bytes, not linear light or a perceptual color space. Nearest minimizes raw MSE among palette choices; diffusion can have higher pixel error while producing useful texture. Metrics do not measure subjective visual quality.

![Default diffusion print at its native resolution](example-print.png)

## Files and boundaries

PNG, JPEG, and WebP uploads are limited to 8 MiB and 16 decoded megapixels. Images are proportionally reduced to at most 256 pixels per side and alpha-composited onto white. Sessions preserve the resulting RGB source, rather than the original file or its metadata. Custom palette values use six-digit `#RRGGBB` notation. Session imports are limited to 3 MB and strictly validate options before assigning browser controls.

PNG downloads preserve the processing dimensions. Browser previews use nearest-neighbor display scaling, which may still look different at different display zoom levels. Session JSON contains source RGB bytes, palette, options, and selected method. Evidence JSON includes all three outputs, palette-index arrays, usage counts, metrics, and SHA-256 hashes of raw RGB bytes. Hashes identify pixels; they are not authentication signatures.

Processing runs in a module worker. Stale worker responses are ignored and invalid palette drafts disable exports. There is no server-side image storage, external upload, persistence without a download, color-profile workflow, or physical printer integration.

## Verification

```sh
npm test
npm run check
python -m unittest discover -s tests -v
```

Eight Node tests cover Bayer thresholds, balanced monochrome patterns, nearest-color ties, 200 generated-image diffusion accounting cases in both row directions, an independent scalar diffusion recurrence, exact palette identity, error comparisons, strict sessions, and malformed inputs. A Python HTTP test covers the static server boundary. CI uses Node 22/24 on Ubuntu and Node 24 on Windows.

Browser checks exercised zero-spread equivalence, keyboard inspection, invalid palettes, PNG import, session restoration, and exports. An independent Python implementation reproduced all 82,944 output pixels across the three default methods, including threshold ordering, palette choices, hashes, MSE, and boundary accounting. The exported PNG matched those pixels; restoring the saved session produced a byte-identical PNG. Importing that print yielded zero error for nearest and diffusion.

Implementation background: [Tanner Helland's dithering algorithms and source code](https://tannerhelland.com/2012/12/28/dithering-eleven-algorithms-source-code.html).
