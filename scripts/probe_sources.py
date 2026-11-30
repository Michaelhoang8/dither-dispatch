"""Independent ffprobe observation of original frame clocks; no app imports."""

import argparse
import hashlib
import json
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ffprobe", default="ffprobe")
    args = parser.parse_args()
    manifest_path = ROOT / "sources/manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    checks = []
    for item in manifest["clips"]:
        raw = (ROOT / item["file"]).read_bytes()
        if hashlib.sha256(raw).hexdigest() != item["sha256"]:
            raise ValueError("Publisher source identity mismatch")
        command = [
            args.ffprobe,
            "-v",
            "error",
            "-select_streams",
            "v:0",
            "-show_streams",
            "-show_frames",
            "-of",
            "json",
            str(ROOT / item["file"]),
        ]
        actual = json.loads(subprocess.check_output(command, timeout=30))
        retained_path = ROOT / f"sources/{item['id']}.probe.json"
        retained_raw = retained_path.read_bytes().replace(b"\r\n", b"\n")
        retained = json.loads(retained_raw)
        digest = hashlib.sha256(retained_raw).hexdigest()
        if item.get("probe_sha256", digest) != digest:
            raise ValueError("Retained source metadata changed")
        item["probe_sha256"] = digest
        keys = (
            "width",
            "height",
            "r_frame_rate",
            "avg_frame_rate",
            "time_base",
            "nb_frames",
            "color_range",
            "color_space",
            "color_transfer",
            "color_primaries",
        )
        for key in keys:
            if retained["streams"][0].get(key) != actual["streams"][0].get(key):
                raise ValueError("Source stream metadata disagreement: " + key)
        expected_pts = [f["best_effort_timestamp"] for f in retained["frames"]]
        actual_pts = [f["best_effort_timestamp"] for f in actual["frames"]]
        if expected_pts != actual_pts or actual_pts != list(range(len(actual_pts))):
            raise ValueError("Original frame PTS disagreement")
        checks.append(
            {
                "source": item["id"],
                "source_sha256": item["sha256"],
                "metadata_sha256": digest,
                "frames": len(actual_pts),
                "all_pts_exact": True,
                "stream_fields": list(keys),
            }
        )
    manifest_path.write_text(
        json.dumps(manifest, indent=2) + "\n", encoding="utf-8", newline="\n"
    )
    report = {
        "status": "passed",
        "oracle": "Actual independent ffprobe on complete publisher inputs; no application imports",
        "version": subprocess.check_output(
            [args.ffprobe, "-version"], text=True
        ).splitlines()[0],
        "checks": checks,
    }
    (ROOT / "evidence/source-probe-verification.json").write_text(
        json.dumps(report, indent=2) + "\n", encoding="utf-8", newline="\n"
    )
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
