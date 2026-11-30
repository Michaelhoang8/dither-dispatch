"""Reconcile real browser downloads with source pixels, GIF bytes and optional SQLite."""

import argparse
import hashlib
import json
from pathlib import Path
import sqlite3

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--gif", type=Path, required=True)
    parser.add_argument("--frame", type=Path, required=True)
    parser.add_argument("--frame-index", type=int, required=True)
    parser.add_argument("--database", type=Path)
    parser.add_argument("--run-id")
    parser.add_argument(
        "--output",
        type=Path,
        default=ROOT / "evidence/browser-export-verification.json",
    )
    args = parser.parse_args()
    report_bytes = args.report.read_bytes()
    report = json.loads(report_bytes)
    gif_bytes = args.gif.read_bytes()
    assert digest(gif_bytes) == report["output"]["sha256"]
    assert len(gif_bytes) == report["output"]["bytes"]
    manifest = json.loads((ROOT / "sources/manifest.json").read_text(encoding="utf-8"))
    source = next(
        source
        for source in manifest["clips"]
        if source["id"] == report["options"]["source"]
    )
    assert (
        digest((ROOT / source["file"]).read_bytes())
        == source["sha256"]
        == report["source"]["sha256"]
    )
    pixels = hashlib.sha256()
    with Image.open(args.gif) as gif:
        assert gif.n_frames == len(report["frames"]) and gif.size == (320, 134)
        for index, frame in enumerate(report["frames"]):
            gif.seek(index)
            raw = gif.convert("RGB").tobytes()
            pixels.update(raw)
            assert digest(raw) == frame["rgb_sha256"]
            assert gif.info["duration"] == frame["delay_cs"] * 10
    assert pixels.hexdigest() == report["quality"]["decoded_rgb_sha256"]
    with Image.open(args.frame) as frame:
        assert frame.size == (320, 134)
        assert (
            digest(frame.convert("RGB").tobytes())
            == report["frames"][args.frame_index]["rgb_sha256"]
        )
    ledger = None
    if args.database or args.run_id:
        assert args.database and args.run_id
        connection = sqlite3.connect(
            args.database.resolve().as_uri() + "?mode=ro", uri=True
        )
        connection.row_factory = sqlite3.Row
        try:
            row = dict(
                connection.execute(
                    "SELECT * FROM runs WHERE id=?", (args.run_id,)
                ).fetchone()
            )
            events = [
                dict(event)
                for event in connection.execute(
                    "SELECT * FROM events WHERE run_id=? ORDER BY revision",
                    (args.run_id,),
                )
            ]
        finally:
            connection.close()
        assert row["status"] == "completed" and row["report_sha"] == digest(
            report_bytes
        )
        payload = json.loads(row["payload"])
        assert payload["options"] == report["options"]
        assert payload["source_sha256"] == source["sha256"]
        assert payload["implementation"] == report["implementation"]
        assert [event["revision"] for event in events] == list(
            range(1, row["revision"] + 1)
        )
        assert events[-1]["status"] == "completed"
        ledger = {
            "run_id": args.run_id,
            "status": row["status"],
            "report_sha256": row["report_sha"],
            "events": events,
        }
    result = {
        "status": "passed",
        "application_imports": False,
        "files": {
            path.name: {
                "bytes": path.stat().st_size,
                "sha256": digest(path.read_bytes()),
            }
            for path in (args.report, args.gif, args.frame)
        },
        "frame_index": args.frame_index,
        "all_gif_frames_and_delays_verified": len(report["frames"]),
        "source_sha256": source["sha256"],
        "sqlite": ledger,
        "scope": "Exact actual download bytes, Pillow-composited output frames/delays, chosen PNG pixels, publisher identity and optional read-only local ledger; no application helpers.",
    }
    args.output.write_text(
        json.dumps(result, indent=2) + "\n", encoding="utf-8", newline="\n"
    )
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
