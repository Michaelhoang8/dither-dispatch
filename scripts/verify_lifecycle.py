"""Actual owner-process kill and restart against an isolated, labeled slow fixture."""

import argparse
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from studio.engine import Engine
from studio.media import json_bytes, native, now
from studio.pipeline import DEFAULTS
from studio.store import Conflict


def running(pid):
    if os.name == "nt":
        import ctypes
        from ctypes import wintypes

        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        kernel.OpenProcess.restype = wintypes.HANDLE
        kernel.GetExitCodeProcess.argtypes = [
            wintypes.HANDLE,
            ctypes.POINTER(wintypes.DWORD),
        ]
        kernel.CloseHandle.argtypes = [wintypes.HANDLE]
        handle = kernel.OpenProcess(0x1000, False, pid)
        if not handle:
            return False
        try:
            code = wintypes.DWORD()
            return (
                bool(kernel.GetExitCodeProcess(handle, ctypes.byref(code)))
                and code.value == 259
            )
        finally:
            kernel.CloseHandle(handle)
    try:
        stat = Path(f"/proc/{pid}/stat").read_text()
        return stat.split(") ", 1)[1][0] != "Z"
    except FileNotFoundError:
        return False


def child(directory):
    engine = Engine(directory, start_worker=False)
    row, _ = engine.submit(
        "controlled-owner-loss", DEFAULTS, engine.sources["restaurant"]["sha256"]
    )
    engine.store.next()
    folder = directory / "runs" / row["id"]
    folder.mkdir(parents=True)
    (directory / "child.json").write_bytes(
        json_bytes({"pid": os.getpid(), "run_id": row["id"]})
    )
    # Labeled timing fixture only: this deliberately slow lavfi source is not part
    # of the six publisher-source quality comparisons.
    native(
        [
            "-re",
            "-f",
            "lavfi",
            "-i",
            "color=black:s=32x32:r=24",
            "-t",
            "30",
            "-f",
            "null",
            "-",
        ],
        folder,
    )
    engine.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--child", type=Path)
    args = parser.parse_args()
    if args.child:
        child(args.child)
        return
    with tempfile.TemporaryDirectory(prefix="dither-owner-loss-") as temporary:
        directory = Path(temporary)
        log = (directory / "owner.log").open("wb")
        process = subprocess.Popen(
            [sys.executable, str(Path(__file__).resolve()), "--child", str(directory)],
            stdout=log,
            stderr=subprocess.STDOUT,
            cwd=ROOT,
        )
        actual = None
        try:
            deadline = time.monotonic() + 15
            while time.monotonic() < deadline:
                identity = directory / "child.json"
                if identity.exists():
                    actual = json.loads(identity.read_bytes())
                    guard_path = (
                        directory / "runs" / actual["run_id"] / "guard-state.json"
                    )
                    if guard_path.exists():
                        try:
                            owned = json.loads(guard_path.read_bytes())
                            if running(owned["native_pid"]):
                                break
                        except json.JSONDecodeError:
                            pass
                time.sleep(0.02)
            else:
                raise RuntimeError("Owned native fixture did not start")
            killed_at = time.monotonic()
            os.kill(actual["pid"], signal.SIGTERM)
            process.wait(timeout=10)
            while time.monotonic() - killed_at < 10 and any(
                running(owned[key]) for key in ("guard_pid", "native_pid")
            ):
                time.sleep(0.02)
            stopped = {
                key: not running(owned[key]) for key in ("guard_pid", "native_pid")
            }
            if not all(stopped.values()):
                raise RuntimeError("A confirmed owned process outlived its owner")
            engine = Engine(directory, start_worker=False)
            try:
                row = engine.store.get(actual["run_id"])
                assert row["status"] == "interrupted" and row["report_sha"] is None
                try:
                    engine.report(actual["run_id"])
                    raise AssertionError("Interrupted result was exportable")
                except Conflict:
                    pass
                assert not (directory / "runs" / actual["run_id"]).exists()
            finally:
                engine.close()
            report = {
                "checked_utc": now(),
                "status": "passed",
                "fixture": "Controlled 30-second realtime black lavfi input; not publisher footage and not included in quality claims",
                "owner_pid": actual["pid"],
                **owned,
                "children_stopped": stopped,
                "owner_loss_to_cleanup_seconds": time.monotonic() - killed_at,
                "restarted_status": row["status"],
                "partial_export_rejected": True,
                "owned_staging_removed": True,
                "events": [
                    {
                        key: event[key]
                        for key in ("revision", "status", "phase", "detail")
                    }
                    for event in row["events"]
                ],
            }
            (ROOT / "evidence/owner-loss.json").write_bytes(json_bytes(report))
            print(json.dumps(report, indent=2))
        finally:
            if actual and running(actual["pid"]):
                os.kill(actual["pid"], signal.SIGTERM)
            if process.poll() is None:
                process.kill()
            process.wait(timeout=10)
            log.close()


if __name__ == "__main__":
    main()
