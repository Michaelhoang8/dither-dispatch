# Pipeline and publication boundary

The two fixed publisher MP4s and retained source probes must match their frozen hashes. The accepted profile is 1910 × 800, exactly 24 Hz, contiguous integer presentation timestamps and at most 240 frames. Source-probe files are derived observations, not publisher-authored metadata.

```text
Source/options/method digests → SQLite queued request
    → one owned worker → private supervisor → FFmpeg
    → RGB reference → palettegen/paletteuse → GIF
    → bounded container inspection → exact clock gates
    → Pillow composition == FFmpeg composition
    → frame error statistics → immutable files/report
    → SQLite completed state + audit event
```

## Reference and palette

Every source frame is decoded without rate resampling:

```text
scale=320:134:flags=lanczos:in_range=tv:out_range=pc:in_color_matrix=bt709,format=rgb24
```

The source has no color tags. Limited-range BT.709 is an explicit working assumption. Height 134 is a declared integer scaling choice, with a small aspect-ratio difference from 1910/800. This scaled encoded-RGB reference is the analysis target.

Palette generation uses `full` or `single` histogram scope with corresponding palette reuse/new behavior. One entry is reserved for transparency. Dithering is none, Bayer 8 × 8 with scale 0–5, or Sierra two-row lite. All arguments come from fixed templates; arbitrary filter text is not accepted.

## Exact clock

Source frame `i` begins at `i/24` seconds. GIF boundary `b(i)` is nearest-integer half-up rounding of `100i/24`, computed exactly as `floor((200i + 24)/48)`. Delay is `b(i+1) − b(i)`. Every delay, including the final one, is checked. Both clips use 4/5-centisecond delays.

Restaurant totals 683 centiseconds versus 164/24 seconds: −3.333333 ms. Café totals 629 centiseconds versus 151/24 seconds: −1.666667 ms. Nonzero duration error is expected from the container's coarser resolution.

The structural parser bounds bytes, dimensions, frame count, palettes, rectangles and subblocks. It records disposal, transparency, table use, compressed lengths and offsets; it does not implement LZW. Generated outputs require keep-canvas disposal and no user-input waits. Pillow and FFmpeg separately decode every fully composited frame, including transparent changed rectangles.

## Error measures

For reference `R` and output `Q`, let `E = Q − R`. MSE averages `E²` across all channels/pixels/frames; PSNR is `10 log10(255²/MSE)`. Bias is the signed mean per channel. Temporal residual MSE averages `(E_t − E_(t−1))²` across pixels/channels and all frames after the first. The first frame has no predecessor and reports null.

These are reproducible pixel statistics, not artistic fidelity, human preference or perceived flicker. File-size comparisons concern the exact configurations and two clips, not a general codec benchmark.

## State and failure

Idempotency keys bind options, source and implementation. Same key/same input returns the existing run; changed input conflicts. SQLite `BEGIN IMMEDIATE` serializes admission/transitions. An OS lock owns one runtime directory; one worker handles at most four admitted runs and 32 total local histories.

States are `queued → running → completed/failed/cancelled`. Abrupt owner loss leaves running work, which becomes `interrupted` on restart. Events and revision updates share the transaction. Cancellation requires the current revision. If it commits before publication, cancellation wins and no report digest is exposed.

Loaded, admitted and encoding-entry method identities must agree. Code/native-tool/source drift observed before publication rejects the run. A private supervisor watches its owner pipe and kills/reaps its FFmpeg child on EOF. Native stages have time/output/log bounds.

Files precede the final ledger commit. A crash in that gap can leave private staging, but no exportable completed record. Restart removes only terminal staging directories named by that ledger. This is one local publication protocol, not distributed consensus or an atomic filesystem transaction.

## Browser state

Separate revisions fence detail, frame and list requests. Old bitmaps are closed; exports clear before a new selection. Playback verifies full source/output RGB sequence digests and holds at most two 240-frame arrays. It renders preloaded bytes on a chosen nominal source/GIF schedule. Inspector/pixel updates are throttled while moving and refreshed on Pause; PNG export is disabled while moving.

Scripted HTTP transfers share a two-active, 12-queued scheduler. Identical GETs share a transfer; superseded queued work is removed. Cancelling a consumer does not abort an active transport: its body drains before the slot is reused, because disconnecting fetch does not stop a Python decoder. Source poster nodes persist instead of issuing new no-store image requests on every selection. These are per-document controls, not cross-tab coordination.

For navigation across documents, the server retains four active requests and allows four additional waiting handlers, each for at most ten seconds. Further overload or expiration returns 429. This does not increase native decoding concurrency. Actual loopback tests exercise abandoned connections followed by new-document resources, overload rejection and timeout. Hosted browser checks retain URL/status diagnostics and still reject every unexpected HTTP or console error. See [request admission evidence](../evidence/request-admission-review.json) for the reproduced boundary and the limits of attributing the earlier CI failure.

No autoplay. Hidden tabs, scrubbing, source/run changes and a reduced-motion preference change pause playback. Preview timing is not a measured browser-presentation guarantee.
