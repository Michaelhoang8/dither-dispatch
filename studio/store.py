"""SQLite job admission and revisioned state transitions; one process owns workers."""

from contextlib import contextmanager
from pathlib import Path
import re
import sqlite3
import uuid

from .media import json_bytes, now, sha
from .pipeline import options

TERMINAL = {"completed", "failed", "cancelled", "interrupted"}
KEY = re.compile(r"[A-Za-z0-9_-]{8,64}\Z")


class Conflict(ValueError):
    pass


class Missing(ValueError):
    pass


class Busy(ValueError):
    pass


class Store:
    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.connection() as db:
            db.executescript(
                """
                PRAGMA journal_mode=WAL;
                CREATE TABLE IF NOT EXISTS runs (
                    id TEXT PRIMARY KEY, request_key TEXT UNIQUE NOT NULL,
                    payload TEXT NOT NULL, payload_sha TEXT NOT NULL,
                    status TEXT NOT NULL, phase TEXT NOT NULL, revision INTEGER NOT NULL,
                    created TEXT NOT NULL, updated TEXT NOT NULL, cancel INTEGER NOT NULL DEFAULT0,
                    report_sha TEXT, error TEXT);
                CREATE TABLE IF NOT EXISTS events (
                    run_id TEXT NOT NULL REFERENCES runs(id), revision INTEGER NOT NULL,
                    at TEXT NOT NULL, status TEXT NOT NULL, phase TEXT NOT NULL, detail TEXT NOT NULL,
                    PRIMARY KEY(run_id, revision));
            """.replace("DEFAULT0", "DEFAULT 0")
            )

    @contextmanager
    def connection(self):
        db = sqlite3.connect(self.path, timeout=10, isolation_level=None)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("PRAGMA busy_timeout=10000")
        try:
            yield db
        finally:
            db.close()

    @contextmanager
    def transaction(self):
        with self.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                yield db
                db.commit()
            except BaseException:
                db.rollback()
                raise

    def row(self, db, run_id):
        row = db.execute("SELECT * FROM runs WHERE id=?", (run_id,)).fetchone()
        if row is None:
            raise Missing("Unknown run")
        return dict(row)

    def append(self, db, row, status, phase, detail, **updates):
        revision, timestamp = row["revision"] + 1, now()
        fields = {
            "status": status,
            "phase": phase,
            "revision": revision,
            "updated": timestamp,
            **updates,
        }
        db.execute(
            "UPDATE runs SET " + ",".join(f"{key}=?" for key in fields) + " WHERE id=?",
            (*fields.values(), row["id"]),
        )
        db.execute(
            "INSERT INTO events VALUES(?,?,?,?,?,?)",
            (row["id"], revision, timestamp, status, phase, detail),
        )

    def create(self, key, value, source, implementation):
        if not isinstance(key, str) or not KEY.fullmatch(key):
            raise ValueError(
                "Request key must contain 8–64 ASCII letters, digits, underscores or hyphens"
            )
        value = options(value)
        payload = {
            "options": value,
            "source_sha256": source,
            "implementation": implementation,
        }
        text = json_bytes(payload).decode("utf-8")
        digest = sha(text.encode("utf-8"))
        with self.transaction() as db:
            found = db.execute(
                "SELECT * FROM runs WHERE request_key=?", (key,)
            ).fetchone()
            if found:
                if found["payload_sha"] != digest:
                    raise Conflict("This request key already binds different inputs")
                return dict(found), False
            if db.execute("SELECT count(*) FROM runs").fetchone()[0] >= 32:
                raise Busy(
                    "Local history limit reached (32 runs); start a fresh named runtime directory to continue"
                )
            if (
                db.execute(
                    "SELECT count(*) FROM runs WHERE status NOT IN ('completed','failed','cancelled','interrupted')"
                ).fetchone()[0]
                >= 4
            ):
                raise Busy("Queue is full (four admitted runs)")
            run_id, timestamp = str(uuid.uuid4()), now()
            db.execute(
                "INSERT INTO runs(id,request_key,payload,payload_sha,status,phase,revision,created,updated) VALUES(?,?,?,?,?,?,?,?,?)",
                (
                    run_id,
                    key,
                    text,
                    digest,
                    "queued",
                    "queued",
                    1,
                    timestamp,
                    timestamp,
                ),
            )
            db.execute(
                "INSERT INTO events VALUES(?,?,?,?,?,?)",
                (
                    run_id,
                    1,
                    timestamp,
                    "queued",
                    "queued",
                    "Inputs accepted and frozen",
                ),
            )
            return self.row(db, run_id), True

    def list(self):
        with self.connection() as db:
            return [
                dict(r) for r in db.execute("SELECT * FROM runs ORDER BY created DESC")
            ]

    def get(self, run_id):
        with self.connection() as db:
            row = self.row(db, run_id)
            row["events"] = [
                dict(e)
                for e in db.execute(
                    "SELECT * FROM events WHERE run_id=? ORDER BY revision", (run_id,)
                )
            ]
            return row

    def next(self):
        with self.transaction() as db:
            item = db.execute(
                "SELECT * FROM runs WHERE status='queued' ORDER BY created LIMIT1".replace(
                    "LIMIT1", "LIMIT 1"
                )
            ).fetchone()
            if not item:
                return None
            row = dict(item)
            self.append(db, row, "running", "starting", "Worker claimed queued run")
            return self.row(db, row["id"])

    def phase(self, run_id, phase):
        with self.transaction() as db:
            row = self.row(db, run_id)
            if row["status"] != "running" or row["cancel"]:
                return False
            self.append(db, row, "running", phase, "Stage entered")
            return True

    def cancel(self, run_id, revision):
        if type(revision) is not int or revision < 1:
            raise ValueError("Expected a positive integer revision")
        with self.transaction() as db:
            row = self.row(db, run_id)
            if row["revision"] != revision:
                raise Conflict("Run changed; refresh before cancelling")
            if row["status"] in TERMINAL or row["cancel"]:
                raise Conflict("Run is terminal or cancellation is already requested")
            queued = row["status"] == "queued"
            self.append(
                db,
                row,
                "cancelled" if queued else "running",
                "cancelled" if queued else "cancelling",
                "Cancellation requested",
                cancel=1,
            )
            return self.row(db, run_id)

    def finish(self, run_id, status, report_sha=None, error=None):
        if status not in TERMINAL:
            raise ValueError("Invalid final status")
        with self.transaction() as db:
            row = self.row(db, run_id)
            if row["status"] != "running":
                raise Conflict("Only an active worker may finish a run")
            if row["cancel"]:
                status, report_sha, error = "cancelled", None, None
            if status == "completed" and not report_sha:
                raise ValueError("Completed runs require an immutable report digest")
            self.append(
                db,
                row,
                status,
                status,
                error or "Worker reached terminal state",
                report_sha=report_sha,
                error=error,
            )
            return self.row(db, run_id)

    def recover(self):
        with self.transaction() as db:
            for item in db.execute(
                "SELECT * FROM runs WHERE status='running'"
            ).fetchall():
                self.append(
                    db,
                    dict(item),
                    "interrupted",
                    "interrupted",
                    "Previous process ended before verified publication; no export exposed",
                    error="Interrupted process; submit a new request to rerun",
                )
