"""Produce actual retained comparisons from both complete publisher clips."""

from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from studio.media import json_bytes, sha, sources
from studio.pipeline import DEFAULTS, encode

CASES = [
    ("restaurant-global32-bayer", {}),
    ("restaurant-global32-none", {"dither": "none"}),
    ("restaurant-frame32-bayer", {"palette": "per-frame"}),
    ("restaurant-global64-sierra", {"colors": 64, "dither": "sierra2_4a"}),
    ("cafe-global32-bayer", {"source": "cafe"}),
    ("cafe-frame32-none", {"source": "cafe", "palette": "per-frame", "dither": "none"}),
]


def main():
    clips = {s["id"]: s for s in sources()["clips"]}
    runs = []
    for name, override in CASES:
        directory = ROOT / "evidence/runs" / name
        value = {**DEFAULTS, **override}
        report = encode(value, clips[value["source"]], directory)
        runs.append(
            {
                "id": name,
                "directory": directory.relative_to(ROOT).as_posix(),
                "report_sha256": sha((directory / "report.json").read_bytes()),
                "output_sha256": report["output"]["sha256"],
            }
        )
        for filename in (
            "reference.rgb",
            "decoded.rgb",
            "native.log",
            "guard-state.json",
        ):
            (directory / filename).unlink(missing_ok=True)
        print(
            name,
            "bytes",
            report["output"]["bytes"],
            "RGB MSE",
            round(report["quality"]["rgb_mse"], 6),
            "seconds",
            round(report["total_seconds"], 3),
            flush=True,
        )
    (ROOT / "evidence/catalog.json").write_bytes(
        json_bytes({"schema": "dither-catalog/v1", "runs": runs})
    )


if __name__ == "__main__":
    main()
