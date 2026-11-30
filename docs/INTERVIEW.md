# Explain it conversationally

“I built a media-processing workbench around real FFmpeg encodes. I used two licensed Blender production previews, kept the complete originals, and compared whole-clip versus per-frame palettes and dither modes. Every frame has its original timestamp, GIF delay, pixel hash, palette information and measured error.”

## Why is it more than a filter demo?

“GIF stores centisecond delays, while the inputs are 24 fps. I defined integer rounding and checked every delay, including the last frame. I decoded every GIF with both Pillow and FFmpeg and required the fully composited RGB bytes to agree, including transparency and changed rectangles.”

## Where did the data come from?

“Blender Studio's Coffee Run production assets. Both individual pages state CC BY 4.0. I downloaded the complete 164-frame and 151-frame lighting previews, kept exact hashes/attribution, and included the originals. They are not synthetic data or screenshots I invented.”

## What did you learn?

“For Restaurant, the per-frame 32-entry Bayer palette reduced RGB MSE from about 103.7 to 57.3 compared with whole-clip Bayer, but grew the file from about 1.46 MB to 1.77 MB. For Café, the retained whole-clip Bayer example was smaller and lower-error than the per-frame/no-dither example. That comparison changes more than one factor, so it is not evidence that one palette scope always wins.”

“Dithering does not guarantee lower pixel MSE. It trades spatial noise for a different appearance. MSE, PSNR and temporal residuals are useful diagnostics, but I do not call them human perceptual quality or flicker scores.”

## How did you test it?

“An independent script imports no application code. It reconstructs the documented transform, decodes the GIFs, checks all 958 frame identities and recalculates the metrics. Mutation tests update wrapper hashes after corrupting a metric or GIF delay and still require semantic rejection. Original PTS were separately checked with ffprobe.”

## How does recovery work?

“Requests freeze inputs and carry idempotency keys. One worker owns SQLite state. Only a verified report can complete, and the final transaction decides whether completion or cancellation wins. I killed a controlled owner process, verified its FFmpeg child stopped through the owner pipe, then restarted and verified interruption with no partial export.”

## What comes next?

“I would expand the evaluation corpus before drawing broader conclusions, then choose a perceptual metric with explicit assumptions. Accepting arbitrary files or multiple users would require proper codec sandboxing and access controls. Live streaming, CEF and network latency are outside this project.”

The role is an experienced reference, not employment or an eligibility claim. Describe actual work/results; do not imply original authorship of Blender footage, a production deployment, or unimplemented job requirements.
