"""Independent retained-result reconciliation; imports no studio implementation."""

import argparse
import hashlib
import io
import json
import math
from pathlib import Path
import subprocess
import tempfile

import imageio_ffmpeg
import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
REQUIRED = {
    "restaurant-global32-bayer",
    "restaurant-global32-none",
    "restaurant-frame32-bayer",
    "restaurant-global64-sierra",
    "cafe-global32-bayer",
    "cafe-frame32-none",
}


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def close(actual, expected, label):
    if (
        not isinstance(actual, (int, float))
        or isinstance(actual, bool)
        or not math.isfinite(actual)
        or not math.isclose(actual, expected, rel_tol=1e-11, abs_tol=1e-9)
    ):
        raise ValueError(f"Numerical mismatch: {label}: {actual!r} != {expected!r}")


def verify(root=ROOT, additional_report=None):
    root = Path(root)
    manifest = json.loads((root / "sources/manifest.json").read_text(encoding="utf-8"))
    sources = {source["id"]: source for source in manifest["clips"]}
    if set(sources) != {"restaurant", "cafe"}:
        raise ValueError("Source inventory is incomplete")
    catalog = json.loads((root / "evidence/catalog.json").read_text(encoding="utf-8"))
    if {run["id"] for run in catalog["runs"]} != REQUIRED or len(
        catalog["runs"]
    ) != len(REQUIRED):
        raise ValueError("Retained six-run inventory is incomplete or duplicated")
    if additional_report is not None:
        path = Path(additional_report).resolve()
        if path.name != "report.json":
            raise ValueError(
                "Additional report must be the immutable run's report.json"
            )
        raw = path.read_bytes().replace(b"\r\n", b"\n")
        additional = json.loads(raw)
        catalog["runs"].append(
            {
                "id": path.parent.name,
                "directory": str(path.parent),
                "report_sha256": sha(raw),
                "output_sha256": additional["output"]["sha256"],
            }
        )
    ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
    references, bindings = {}, {}
    with tempfile.TemporaryDirectory() as temporary:
        for name, source in sources.items():
            source_path = root / source["file"]
            if sha(source_path.read_bytes()) != source["sha256"]:
                raise ValueError("Publisher byte identity mismatch")
            probe_raw = (
                (root / f"sources/{name}.probe.json")
                .read_bytes()
                .replace(b"\r\n", b"\n")
            )
            if sha(probe_raw) != source["probe_sha256"]:
                raise ValueError("Publisher probe identity mismatch")
            probe = json.loads(probe_raw)
            count = int(probe["streams"][0]["nb_frames"])
            if probe["streams"][0]["time_base"] != "1/24" or [
                frame["best_effort_timestamp"] for frame in probe["frames"]
            ] != list(range(count)):
                raise ValueError("Original source clock mismatch")
            target = Path(temporary) / (name + ".rgb")
            subprocess.run(
                [
                    ffmpeg,
                    "-hide_banner",
                    "-loglevel",
                    "error",
                    "-y",
                    "-threads",
                    "1",
                    "-i",
                    str(source_path),
                    "-an",
                    "-vf",
                    "scale=320:134:flags=lanczos:in_range=tv:out_range=pc:in_color_matrix=bt709,format=rgb24",
                    "-fps_mode",
                    "passthrough",
                    "-threads",
                    "1",
                    "-f",
                    "rawvideo",
                    str(target),
                ],
                check=True,
                timeout=60,
            )
            raw = target.read_bytes()
            if len(raw) != count * 320 * 134 * 3:
                raise ValueError("Independent reference count mismatch")
            references[name] = np.frombuffer(raw, dtype=np.uint8).reshape(
                count, 134, 320, 3
            )
            bindings[name] = {
                "rgb_sha256": sha(raw),
                "frames": count,
                "frame_sha256": [
                    sha(raw[i : i + 128640]) for i in range(0, len(raw), 128640)
                ],
            }
    checked = []
    for item in catalog["runs"]:
        directory = root / item["directory"]
        raw = (directory / "report.json").read_bytes().replace(b"\r\n", b"\n")
        if sha(raw) != item["report_sha256"]:
            raise ValueError("Report digest mismatch")
        report = json.loads(raw)
        name = report["options"]["source"]
        source, reference = sources[name], references[name]
        if (
            report["source"]["sha256"] != source["sha256"]
            or report["source"]["probe_sha256"] != source["probe_sha256"]
        ):
            raise ValueError("Mixed source/probe report")
        if (
            report["reference"]["sha256"] != bindings[name]["rgb_sha256"]
            or report["reference"]["frame_sha256"] != bindings[name]["frame_sha256"]
        ):
            raise ValueError("Reference frame identity mismatch")
        if set(report["artifacts"]) != {"animation.gif", "poster.png", "filmstrip.png"}:
            raise ValueError("Artifact inventory mismatch")
        for filename, expected in report["artifacts"].items():
            artifact = (directory / filename).read_bytes()
            if (
                sha(artifact) != expected["sha256"]
                or len(artifact) != expected["bytes"]
            ):
                raise ValueError("Artifact bytes changed")
        gif_raw = (directory / "animation.gif").read_bytes()
        if (
            sha(gif_raw) != report["output"]["sha256"]
            or sha(gif_raw) != item["output_sha256"]
        ):
            raise ValueError("GIF report/catalog identity mismatch")
        count = len(reference)
        if len(report["frames"]) != count or len(report["output"]["frames"]) != count:
            raise ValueError("Retained frame inventory mismatch")
        outputs = []
        position = 0
        with Image.open(io.BytesIO(gif_raw)) as image:
            if (
                image.n_frames != count
                or image.size != (320, 134)
                or image.info.get("loop") != 0
            ):
                raise ValueError("Pillow count/dimensions/loop mismatch")
            for index in range(count):
                image.seek(index)
                pixels = np.array(image.convert("RGB"))
                frame = report["frames"][index]
                start = (index * 100 + 12) // 24
                end = ((index + 1) * 100 + 12) // 24
                if (
                    frame["index"] != index
                    or frame["source_pts"] != index
                    or frame["source_time_base"] != "1/24"
                    or frame["gif_start_cs"] != start
                    or frame["delay_cs"] != end - start
                ):
                    raise ValueError("Stored source/GIF timeline mismatch")
                if (
                    image.info.get("duration") != (end - start) * 10
                    or position != start
                ):
                    raise ValueError("Pillow delay clock mismatch")
                if (
                    image.disposal_method
                    != report["output"]["frames"][index]["disposal"]
                ):
                    raise ValueError("Disposal method mismatch")
                if sha(pixels.tobytes()) != frame["rgb_sha256"]:
                    raise ValueError("Pillow decoded frame digest mismatch")
                close(
                    frame["boundary_error_ms"],
                    (start / 100 - index / 24) * 1000,
                    "frame clock error",
                )
                close(frame["source_seconds"], index / 24, "source seconds")
                position = end
                outputs.append(pixels)
        output = np.stack(outputs)
        errors = output.astype(np.int32) - reference.astype(np.int32)
        per_frame = np.mean(errors.astype(np.int64) ** 2, axis=(1, 2, 3))
        residual = np.diff(errors, axis=0).astype(np.int64)
        temporal = np.mean(residual * residual, axis=(1, 2, 3))
        for index, frame in enumerate(report["frames"]):
            close(frame["rgb_mse"], float(per_frame[index]), "per-frame RGB MSE")
            if index == 0:
                if frame["temporal_residual_mse"] is not None:
                    raise ValueError("First frame has no temporal predecessor")
            else:
                close(
                    frame["temporal_residual_mse"],
                    float(temporal[index - 1]),
                    "temporal residual",
                )
            if frame["visible_colors"] != len(
                np.unique(output[index].reshape(-1, 3), axis=0)
            ):
                raise ValueError("Composited visible-color count mismatch")
        quality = report["quality"]
        mse = float(np.mean(per_frame))
        close(quality["rgb_mse"], mse, "aggregate RGB MSE")
        close(quality["rgb_psnr_db"], 10 * math.log10(65025 / mse), "PSNR")
        close(
            quality["temporal_residual_mse"],
            float(np.mean(temporal)),
            "aggregate temporal residual",
        )
        for actual, expected in zip(
            quality["rgb_bias"], np.mean(errors, axis=(0, 1, 2)), strict=True
        ):
            close(actual, float(expected), "channel bias")
        close(
            quality["duration_error_ms"],
            (position / 100 - count / 24) * 1000,
            "clip duration",
        )
        if (
            report["output"]["duration_cs"] != position
            or sha(output.tobytes()) != quality["decoded_rgb_sha256"]
        ):
            raise ValueError("Full output duration/digest mismatch")
        checked.append(
            {
                "id": item["id"],
                "frames": count,
                "decoded_rgb_bytes": output.nbytes,
                "output_sha256": sha(gif_raw),
                "rgb_mse": mse,
                "pillow_composition_reconciled": True,
                "all_per_frame_metrics_and_delays_reconciled": True,
                "pixel_68_160_67": {
                    "reference": reference[68, 67, 160].tolist(),
                    "output": output[68, 67, 160].tolist(),
                },
            }
        )
    return {
        "status": "passed",
        "application_imports": False,
        "scope": "Independently decoded source references using the documented FFmpeg transform, Pillow GIF compositing/delays/disposal, every stored frame/aggregate metric and source/artifact identity. Does not independently implement FFmpeg's scaling or palette quantizer, or claim human perceptual quality.",
        "ffmpeg": subprocess.check_output([ffmpeg, "-version"], text=True).splitlines()[
            0
        ],
        "runs": checked,
        "frames_checked": sum(run["frames"] for run in checked),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--additional-report", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    result = verify(args.root, args.additional_report)
    (args.output or args.root / "evidence/independent-reconciliation.json").write_text(
        json.dumps(result, indent=2) + "\n", encoding="utf-8", newline="\n"
    )
    print(
        f"Reconciled {len(result['runs'])} full-source encodes / {result['frames_checked']} frames"
    )


if __name__ == "__main__":
    main()
