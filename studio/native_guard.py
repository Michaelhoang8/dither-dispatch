"""Private child supervisor: EOF from the owning process kills/reaps FFmpeg."""

import json
import os
from pathlib import Path
import subprocess
import sys
import threading


def main():
    if len(sys.argv) < 4 or sys.argv[1] != "--owned":
        raise SystemExit("This private helper requires an owner pipe and state path")
    state = Path(sys.argv[2])
    child = subprocess.Popen(
        sys.argv[3:],
        stdin=subprocess.DEVNULL,
        creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
    )
    state.write_text(
        json.dumps({"guard_pid": os.getpid(), "native_pid": child.pid}) + "\n",
        encoding="utf-8",
    )
    finished = threading.Event()

    def watch_owner():
        # Do not hold Python's buffered-stdin lock in a daemon at interpreter exit.
        while os.read(sys.stdin.fileno(), 1):
            pass
        if not finished.is_set() and child.poll() is None:
            child.kill()
            child.wait(timeout=5)

    watcher = threading.Thread(target=watch_owner, daemon=True)
    watcher.start()
    try:
        return child.wait()
    finally:
        finished.set()
        if child.poll() is None:
            child.kill()
        child.wait(timeout=5)


if __name__ == "__main__":
    raise SystemExit(main())
