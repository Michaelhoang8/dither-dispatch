"""Read-only verification of an actual browser-cancelled local encode."""

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import sqlite3
import subprocess
from urllib.error import HTTPError
from urllib.request import urlopen


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", type=Path, required=True)
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--server-pid", type=int, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    database = args.database.resolve()
    with sqlite3.connect(database.as_uri() + "?mode=ro", uri=True) as db:
        db.row_factory = sqlite3.Row
        row = dict(
            db.execute("SELECT * FROM runs WHERE id=?", (args.run_id,)).fetchone()
        )
        events = [
            dict(event)
            for event in db.execute(
                "SELECT * FROM events WHERE run_id=? ORDER BY revision", (args.run_id,)
            )
        ]
    payload = json.loads(row["payload"])
    assert row["status"] == row["phase"] == "cancelled"
    assert row["cancel"] == 1 and row["report_sha"] is None
    assert [event["revision"] for event in events] == list(
        range(1, row["revision"] + 1)
    )
    requests = [event for event in events if event["phase"] == "cancelling"]
    assert len(requests) == 1 and events[-1]["phase"] == "cancelled"
    stage = database.parent / "runs" / args.run_id
    assert not stage.exists()
    responses = {}
    for endpoint in ("export", "animation", "frame/0"):
        try:
            with urlopen(
                f"http://127.0.0.1:8916/api/runs/{args.run_id}/{endpoint}", timeout=5
            ):
                raise AssertionError("Cancelled run exposed an export")
        except HTTPError as error:
            assert error.code == 409
            responses[endpoint] = {
                "status": error.code,
                "body": json.loads(error.read()),
            }
    # Windows-only local observation. This is not a trace of the historical child PID.
    raw = subprocess.check_output(
        [
            "powershell",
            "-NoProfile",
            "-Command",
            "Get-CimInstance Win32_Process | Select-Object ProcessId,ParentProcessId,CommandLine | ConvertTo-Json -Compress",
        ],
        text=True,
    )
    processes = json.loads(raw)
    owner = next(item for item in processes if item["ProcessId"] == args.server_pid)
    assert str(root).lower() in owner["CommandLine"].lower()
    assert "-m studio.server --port 8916" in owner["CommandLine"]
    descendants = {args.server_pid}
    while True:
        expanded = descendants | {
            item["ProcessId"]
            for item in processes
            if item["ParentProcessId"] in descendants
        }
        if expanded == descendants:
            break
        descendants = expanded
    assert descendants == {args.server_pid}, "Owned server still has child processes"
    result = {
        "status": "passed",
        "checked_utc": datetime.now(timezone.utc).isoformat(),
        "application_imports": False,
        "run_id": args.run_id,
        "payload": payload,
        "events": events,
        "report_sha256": None,
        "owned_stage_exists": False,
        "export_rejections": responses,
        "process_observation": {
            "server_pid": args.server_pid,
            "verified_command": "Repository virtual-environment Python, -m studio.server --port 8916",
            "surviving_descendants": [],
            "limits": "A post-cancellation process snapshot, not a historical child-PID trace or kill-latency measurement. The separate owner-loss drill retains that controlled process evidence.",
        },
        "scope": "Actual read-only SQLite events, absent owned staging directory, live HTTP export rejection and verified server descendant snapshot. No mutation or cancellation was performed by this verifier.",
    }
    args.output.write_text(
        json.dumps(result, indent=2) + "\n", encoding="utf-8", newline="\n"
    )
    print(
        f"Verified cancelled run {args.run_id}, {len(events)} events, no stage/exports/child processes"
    )


if __name__ == "__main__":
    main()
