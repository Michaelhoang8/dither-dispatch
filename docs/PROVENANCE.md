# Sources and licenses

## Footage

| Publisher asset | Complete original | Bytes | SHA256 |
| --- | --- | ---: | --- |
| 3300 | 04-restaurant_15 | 1,857,535 | b8b0162f6a377eaf4d689ec3485ec3e8b3a4fc6d034c7980f2823c1fada25092 |
| 3318 | 08-cafe_10 | 1,406,848 | dcfb36f21f32ff16c4917aed26cabec63ab9d87a38fb39b63d285164b4faeb3a |

[Asset metadata, stable download URLs, response hashes and acquisition time](../sources/manifest.json) are retained. Both asset responses explicitly linked CC BY 4.0; the [Coffee Run licensing page](https://studio.blender.org/projects/coffee-run/pages/licensing/) separately confirms the project policy. Public metadata was readable with ordinary urllib even though the web reader returned an access error. Ephemeral signed URL queries are not retained.

Attribution: **(CC) Blender Foundation | studio.blender.org**. Derived GIFs, PNGs, filmstrips and screenshots change scaling, color interpretation, palette/dithering, timing and interface composition. They remain attributed CC BY 4.0 media. These are production lighting previews, not finished-film excerpts or original artwork authored by this project. No logos or unrelated material were imported.

The exact [CC BY 4.0 legal-code bytes](../sources/CC-BY-4.0.txt) were reused from a previously verified local public-license copy; its hash is in the manifest. Per-asset license verification is separate.

## Tools and transforms

`sources/*.probe.json` records original MP4 observations with LF-normalized hashes. Original frame PTS were independently rechecked with ffprobe `2024-01-04-git-33698ef891-full_build-www.gyan.dev`. Both sources have integer 1/24-second PTS and no declared color metadata.

Encoding pins imageio-ffmpeg 0.8.2, Pillow 12.0.0 and NumPy 2.3.5. The observed Windows FFmpeg is 9.0.2, binary SHA256 `3256173f3f8bffd7df12227c68adf68025edb1832273a9530688a7bb1ed8edec`. Reports bind actual binaries and exact arguments. [Package](https://pypi.org/project/imageio-ffmpeg/0.8.2/) · [Palette filters](https://ffmpeg.org/ffmpeg-filters.html#palettegen-1) · [GIF timing](https://ffmpeg.org/ffmpeg-formats.html#gif)

FFmpeg's native implementation/license and imageio's wrapper/license remain third-party work. No executable is committed or relicensed as MIT. Python orchestration is not claimed as authored C++ codec work.

## Fonts and results

Pixelify Sans and Hind are bundled under the SIL Open Font License, with their licence files beside them. Nothing is fetched while it runs.

The six comparisons include every frame of the two clips. Their media/reports are actual native output. The independent oracle reconstructs references and statistics without application imports, while still using FFmpeg for the declared transform and Pillow/NumPy for decoding/arithmetic.

The owner-loss drill uses an explicitly authored slow black fixture solely to observe lifetime/recovery. Small unit GIF fixtures exercise malformed structures. Neither is included in real-footage quality results.

## The stitching page

Photos: The Metropolitan Museum of Art, Open Access (CC0), objects 186177, 205482, 14344 and 186683. Thread colours are the Janome chart in [pyembroidery](https://github.com/EmbroidePy/pyembroidery) 1.5.1 (MIT). The Tajima DST bit layout follows the same project's documentation; the writer here is new, and pyembroidery is used in the tests to read its files back.
