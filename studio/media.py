"""Known-source media contract and one owned, bounded native subprocess at a time."""

from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time

import imageio_ffmpeg

ROOT = Path(__file__).resolve().parents[1]
WIDTH, HEIGHT, FPS = 320, 134, 24
FRAME_BYTES = WIDTH * HEIGHT * 3
SCALE = "scale=320:134:flags=lanczos:in_range=tv:out_range=pc:in_color_matrix=bt709,format=rgb24"


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def json_bytes(value):
    return (
        json.dumps(value, indent=2, allow_nan=False, ensure_ascii=False) + "\n"
    ).encode("utf-8")


def now():
    return datetime.now(timezone.utc).isoformat()


def sources():
    manifest = json.loads((ROOT / "sources/manifest.json").read_text(encoding="utf-8"))
    for source in manifest["clips"]:
        raw = (ROOT / source["file"]).read_bytes()
        if len(raw) != source["bytes"] or sha(raw) != source["sha256"]:
            raise ValueError("Frozen publisher source changed")
        probe_path = ROOT / f"sources/{source['id']}.probe.json"
        probe_raw = probe_path.read_bytes()
        if sha(probe_raw.replace(b"\r\n", b"\n")) != source["probe_sha256"]:
            raise ValueError("Frozen source probe changed")
        probe = json.loads(probe_raw)
        stream, frames = probe["streams"][0], probe["frames"]
        if (
            stream["width"],
            stream["height"],
            stream["time_base"],
            stream["r_frame_rate"],
        ) != (1910, 800, "1/24", "24/1"):
            raise ValueError("Source no longer fits the fixed clock/dimension contract")
        if not 1 <= len(frames) <= 240 or len(frames) != int(stream["nb_frames"]):
            raise ValueError("Source frame budget/count mismatch")
        if [f["best_effort_timestamp"] for f in frames] != list(range(len(frames))):
            raise ValueError(
                "Source frame timestamps are not the expected contiguous 24 Hz sequence"
            )
        source.update(
            frame_count=len(frames),
            fps=FPS,
            width=WIDTH,
            height=HEIGHT,
            source_width=1910,
            source_height=800,
            probe_sha256=sha(probe_raw.replace(b"\r\n", b"\n")),
            source_duration_seconds=len(frames) / FPS,
            color_assumption="Source tags are absent; explicitly interpret limited-range BT.709 YUV and convert to full-range encoded RGB. No colorimetric ground-truth claim.",
        )
    return manifest


def executable():
    # Ignore PATH/environment overrides without mutating process-wide environment.
    package = Path(imageio_ffmpeg.__file__).resolve().parent
    candidates = [p for p in (package / "binaries").glob("ffmpeg-*") if p.is_file()]
    if len(candidates) != 1:
        raise ValueError(
            "Expected exactly one pinned imageio-ffmpeg packaged executable"
        )
    return candidates[0].resolve()


def tool_record():
    path = executable()
    version = subprocess.check_output(
        [str(path), "-version"], timeout=10, text=True
    ).splitlines()[0]
    return {
        "package": f"imageio-ffmpeg {imageio_ffmpeg.__version__}",
        "version": version,
        "binary_name": path.name,
        "binary_sha256": sha(path.read_bytes()),
    }


class Cancelled(Exception):
    pass


def native(
    arguments, directory, cancelled=lambda: False, timeout=60, expected_output=None
):
    """Kill/reap only this owned child on cancellation, budget failure or timeout."""
    if cancelled():
        raise Cancelled("Cancelled before native process start")
    directory = Path(directory)
    log = directory / "native.log"
    command = [
        str(executable()),
        "-hide_banner",
        "-loglevel",
        "error",
        "-nostdin",
        "-y",
        *map(str, arguments),
    ]
    start = time.perf_counter()
    with log.open("wb") as stderr:
        child = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "studio.native_guard",
                "--owned",
                str(directory / "guard-state.json"),
                *command,
            ],
            cwd=ROOT,
            stdin=subprocess.PIPE,
            stdout=subprocess.DEVNULL,
            stderr=stderr,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
        )
        try:
            while child.poll() is None:
                if cancelled():
                    raise Cancelled("Cancelled during native processing")
                if time.perf_counter() - start > timeout:
                    raise TimeoutError(
                        "Native processing exceeded the 60-second stage budget"
                    )
                if log.stat().st_size > 1_000_000:
                    raise ValueError("Native error log exceeded its byte budget")
                if (
                    expected_output
                    and Path(expected_output).exists()
                    and Path(expected_output).stat().st_size > 40_000_000
                ):
                    raise ValueError("Native output exceeded its byte budget")
                time.sleep(0.02)
            if child.returncode:
                raise ValueError(
                    "Native media process failed: "
                    + log.read_text(encoding="utf-8", errors="replace")[-1500:]
                )
            if cancelled():
                raise Cancelled("Cancelled after native process exit")
            if expected_output and Path(expected_output).stat().st_size > 40_000_000:
                raise ValueError("Native output exceeded its byte budget")
        finally:
            child.stdin.close()
            if child.poll() is None:
                try:
                    child.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    child.kill()
                    child.wait(timeout=5)
                    raise RuntimeError(
                        "Native supervisor did not acknowledge owner-pipe closure"
                    )
            child.wait(timeout=5)
    return {
        "seconds": time.perf_counter() - start,
        "exit_code": child.returncode,
        "arguments": [
            str(a)
            .replace(str(ROOT), "<repository>")
            .replace(str(directory), "<run-stage>")
            for a in arguments
        ],
    }


def reference(source, directory, cancelled=lambda: False):
    path = Path(directory) / "reference.rgb"
    invocation = native(
        [
            "-threads",
            "1",
            "-i",
            ROOT / source["file"],
            "-an",
            "-vf",
            SCALE,
            "-fps_mode",
            "passthrough",
            "-threads",
            "1",
            "-f",
            "rawvideo",
            path,
        ],
        directory,
        cancelled,
        expected_output=path,
    )
    raw = path.read_bytes()
    if len(raw) != source["frame_count"] * FRAME_BYTES:
        raise ValueError(
            "Native decoded reference frame count differs from source probe"
        )
    return path, {
        "sha256": sha(raw),
        "bytes": len(raw),
        "frame_sha256": [
            sha(raw[i : i + FRAME_BYTES]) for i in range(0, len(raw), FRAME_BYTES)
        ],
        "invocation": invocation,
    }


def centisecond_boundary(index):
    # Exact half-up rounding for nonnegative n/24 seconds. No binary float clock.
    return (index * 100 * 2 + FPS) // (2 * FPS)
