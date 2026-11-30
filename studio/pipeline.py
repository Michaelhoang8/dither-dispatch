"""Encode a full source clip, verify timing/composition, and measure pixel error."""

import hashlib
import math
from pathlib import Path
import time

import numpy as np
from PIL import Image
import PIL

from .gif import inspect_gif
from .media import (
    ROOT,
    WIDTH,
    HEIGHT,
    FPS,
    FRAME_BYTES,
    Cancelled,
    centisecond_boundary,
    json_bytes,
    native,
    now,
    reference,
    sha,
    tool_record,
)

METHOD_VERSION = "palette-animation/v1"
DEFAULTS = {
    "source": "restaurant",
    "colors": 32,
    "palette": "global",
    "dither": "bayer",
    "bayer_scale": 3,
}


def options(value):
    if not isinstance(value, dict) or set(value) != set(DEFAULTS):
        raise ValueError(
            "Specify exactly source, colors, palette, dither and bayer_scale"
        )
    if value["source"] not in ("restaurant", "cafe"):
        raise ValueError("Choose one of the two frozen publisher clips")
    if type(value["colors"]) is not int or value["colors"] not in (
        16,
        32,
        64,
        128,
        256,
    ):
        raise ValueError("Palette budget must be 16, 32, 64, 128 or 256")
    if value["palette"] not in ("global", "per-frame") or value["dither"] not in (
        "none",
        "bayer",
        "sierra2_4a",
    ):
        raise ValueError("Unsupported palette or dither mode")
    if type(value["bayer_scale"]) is not int or not 0 <= value["bayer_scale"] <= 5:
        raise ValueError("Bayer scale must be an integer from 0 through 5")
    return dict(value)


def code_identity():
    files = [
        "studio/media.py",
        "studio/pipeline.py",
        "studio/gif.py",
        "studio/native_guard.py",
    ]
    inventory = {
        name: sha((ROOT / name).read_bytes().replace(b"\r\n", b"\n")) for name in files
    }
    return {
        "method": METHOD_VERSION,
        "files": inventory,
        "sha256": sha(json_bytes(inventory)),
    }


LOADED_IDENTITY = code_identity()


def encode(
    arguments,
    source,
    directory,
    cancelled=lambda: False,
    progress=lambda phase: None,
    expected_identity=None,
):
    identity = code_identity()
    if identity != LOADED_IDENTITY or (
        expected_identity is not None and identity != expected_identity
    ):
        raise ValueError("Implementation changed; restart the worker before encoding")
    frozen_tool = tool_record()
    arguments = options(arguments)
    if arguments["source"] != source["id"]:
        raise ValueError("Options/source binding mismatch")
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    started, clock = now(), time.perf_counter()
    progress("decoding")
    reference_path, reference_record = reference(source, directory, cancelled)
    count = source["frame_count"]
    final_delay = centisecond_boundary(count) - centisecond_boundary(count - 1)
    mode = "full" if arguments["palette"] == "global" else "single"
    fresh = 0 if mode == "full" else 1
    filter_graph = (
        f"[0:v]split[a][b];[a]palettegen=max_colors={arguments['colors']}:"
        f"reserve_transparent=1:stats_mode={mode}[p];[b][p]paletteuse="
        f"dither={arguments['dither']}:bayer_scale={arguments['bayer_scale']}:"
        f"diff_mode=rectangle:new={fresh}"
    )
    output = directory / "animation.gif"
    progress("encoding")
    encoding = native(
        [
            "-threads",
            "1",
            "-f",
            "rawvideo",
            "-pixel_format",
            "rgb24",
            "-video_size",
            f"{WIDTH}x{HEIGHT}",
            "-framerate",
            str(FPS),
            "-i",
            reference_path,
            "-filter_complex_threads",
            "1",
            "-filter_complex",
            filter_graph,
            "-fps_mode",
            "passthrough",
            "-loop",
            "0",
            "-final_delay",
            str(final_delay),
            output,
        ],
        directory,
        cancelled,
        expected_output=output,
    )
    progress("validating")
    structure = inspect_gif(output.read_bytes())
    if (
        structure["width"],
        structure["height"],
        len(structure["frames"]),
        structure["loop"],
    ) != (WIDTH, HEIGHT, count, 0):
        raise ValueError("GIF canvas/count/loop does not match the source contract")
    expected_delays = [
        centisecond_boundary(i + 1) - centisecond_boundary(i) for i in range(count)
    ]
    if [f["delay_cs"] for f in structure["frames"]] != expected_delays:
        raise ValueError(
            "GIF frame delays do not match the exact quantized source timeline"
        )
    if any(f["user_input"] or f["disposal"] not in (0, 1) for f in structure["frames"]):
        raise ValueError("Encoder generated unsupported user-input/disposal behavior")
    decoded = directory / "decoded.rgb"
    decoding = native(
        [
            "-threads",
            "1",
            "-i",
            output,
            "-fps_mode",
            "passthrough",
            "-pix_fmt",
            "rgb24",
            "-threads",
            "1",
            "-f",
            "rawvideo",
            decoded,
        ],
        directory,
        cancelled,
        expected_output=decoded,
    )
    if decoded.stat().st_size != count * FRAME_BYTES:
        raise ValueError("FFmpeg GIF decoder frame count mismatch")
    # Bounded by two <=240-frame,320x134 RGB arrays. File handles are closed before
    # analysis so cancellation can immediately remove owned staging files on Windows.
    original = np.fromfile(reference_path, dtype=np.uint8).reshape(
        count, HEIGHT, WIDTH, 3
    )
    native_pixels = np.fromfile(decoded, dtype=np.uint8).reshape(original.shape)
    records, palettes = [], {}
    error_sum = np.zeros(3, dtype=np.float64)
    square_sum, temporal_sum = 0.0, 0.0
    previous_error = None
    pillow_digest = hashlib.sha256()
    strip = Image.new("RGB", (WIDTH * 6, HEIGHT * 2))
    strip_indices = [round(i * (count - 1) / 11) for i in range(12)]
    with Image.open(output) as gif:
        if gif.n_frames != count or gif.size != (WIDTH, HEIGHT):
            raise ValueError("Pillow GIF dimensions/count mismatch")
        for index in range(count):
            if cancelled():
                raise Cancelled("Cancelled during decoded-frame qualification")
            gif.seek(index)
            image = gif.convert("RGB")
            pixels = np.asarray(image)
            if gif.info.get("duration") != expected_delays[index] * 10:
                raise ValueError("Pillow/container delay disagreement")
            if not np.array_equal(pixels, native_pixels[index]):
                raise ValueError(
                    f"Pillow/FFmpeg composited pixels disagree at frame {index}"
                )
            pixel_bytes = pixels.tobytes()
            pillow_digest.update(pixel_bytes)
            error = pixels.astype(np.float64) - original[index].astype(np.float64)
            squared = float(np.sum(error * error))
            square_sum += squared
            error_sum += error.sum(axis=(0, 1))
            temporal = (
                None
                if previous_error is None
                else float(np.mean((error - previous_error) ** 2))
            )
            if temporal is not None:
                temporal_sum += temporal
            previous_error = error
            block = structure["frames"][index]
            palette = block.pop("palette")
            palette_key = sha(bytes(v for color in palette for v in color))
            palettes[palette_key] = palette
            block["palette_sha256"] = palette_key
            colors = np.unique(pixels.reshape(-1, 3), axis=0)
            records.append(
                {
                    "index": index,
                    "source_pts": index,
                    "source_time_base": "1/24",
                    "source_seconds": index / FPS,
                    "gif_start_cs": centisecond_boundary(index),
                    "delay_cs": expected_delays[index],
                    "boundary_error_ms": (
                        centisecond_boundary(index) / 100 - index / FPS
                    )
                    * 1000,
                    "rgb_sha256": sha(pixel_bytes),
                    "rgb_mse": squared / FRAME_BYTES,
                    "temporal_residual_mse": temporal,
                    "visible_colors": len(colors),
                }
            )
            if index in strip_indices:
                slot = strip_indices.index(index)
                strip.paste(image, ((slot % 6) * WIDTH, (slot // 6) * HEIGHT))
            if index == 0:
                image.save(directory / "poster.png")
    del original, native_pixels
    strip.save(directory / "filmstrip.png")
    structure.pop("global_palette")
    mse = square_sum / (count * FRAME_BYTES)
    report = {
        "schema": "dither-run/v1",
        "started_utc": started,
        "completed_utc": now(),
        "implementation": identity,
        "options": arguments,
        "source": source,
        "tools": {
            "ffmpeg": frozen_tool,
            "pillow": PIL.__version__,
            "numpy": np.__version__,
        },
        "reference": reference_record,
        "output": structure,
        "palettes": palettes,
        "frames": records,
        "quality": {
            "rgb_mse": mse,
            "rgb_psnr_db": None if mse == 0 else 10 * math.log10(255**2 / mse),
            "rgb_bias": (error_sum / (count * WIDTH * HEIGHT)).tolist(),
            "temporal_residual_mse": temporal_sum / (count - 1) if count > 1 else None,
            "duration_error_ms": (structure["duration_cs"] / 100 - count / FPS) * 1000,
            "pillow_ffmpeg_exact_pixels": True,
            "decoded_rgb_sha256": pillow_digest.hexdigest(),
            "limits": "Encoded-RGB error against the explicit scaled reference; not perceptual quality. Temporal residual changes combine quantization error and motion, not human flicker judgments.",
        },
        "invocations": {"encode": encoding, "decode_check": decoding},
        "total_seconds": time.perf_counter() - clock,
    }
    report["artifacts"] = {
        p.name: {"sha256": sha(p.read_bytes()), "bytes": p.stat().st_size}
        for p in [output, directory / "poster.png", directory / "filmstrip.png"]
    }
    if code_identity() != identity:
        raise ValueError(
            "Implementation changed during encoding; result publication withheld"
        )
    if (
        tool_record() != frozen_tool
        or sha((ROOT / source["file"]).read_bytes()) != source["sha256"]
    ):
        raise ValueError(
            "Tool or publisher bytes changed during encoding; publication withheld"
        )
    (directory / "report.json").write_bytes(json_bytes(report))
    return report
