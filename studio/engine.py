"""Serial worker and immutable, hash-checked result access."""

from collections import OrderedDict
import io
import json
import os
from pathlib import Path
import shutil
import threading

import numpy as np
from PIL import Image

from .media import ROOT, FRAME_BYTES, HEIGHT, WIDTH, Cancelled, reference, sha, sources
from .pipeline import code_identity, encode
from .store import Conflict, Missing, Store


class OwnerLock:
    def __init__(self, path):
        self.file = Path(path).open("a+b")
        self.file.seek(0)
        self.file.write(b"0")
        self.file.flush()
        self.file.seek(0)
        try:
            if os.name == "nt":
                import msvcrt

                msvcrt.locking(self.file.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(self.file.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            self.file.close()
            raise Conflict("Another process owns this runtime directory") from None

    def close(self):
        self.file.close()


class Engine:
    def __init__(self, directory=ROOT / "runtime/studio", start_worker=True):
        self.directory = Path(directory).resolve()
        self.directory.mkdir(parents=True, exist_ok=True)
        self.lock = OwnerLock(self.directory / "owner.lock")
        self.store = Store(self.directory / "jobs.sqlite")
        self.store.recover()
        # Recover only paths named by this ledger. No orphan scan or unrelated cleanup.
        for row in self.store.list():
            directory = self.directory / "runs" / row["id"]
            if row["status"] in ("interrupted", "cancelled", "failed"):
                self.cleanup(directory)
            elif row["status"] == "completed":
                for name in (
                    "reference.rgb",
                    "decoded.rgb",
                    "native.log",
                    "guard-state.json",
                ):
                    (directory / name).unlink(missing_ok=True)
        self.manifest = sources()
        self.sources = {s["id"]: s for s in self.manifest["clips"]}
        self.samples = {}
        catalog = ROOT / "evidence/catalog.json"
        if catalog.exists():
            for item in json.loads(catalog.read_text(encoding="utf-8"))["runs"]:
                self.samples[item["id"]] = item
        self.stop = threading.Event()
        self.wake = threading.Event()
        self.image_lock = threading.Lock()
        self.requests = threading.BoundedSemaphore(4)
        self.cache = OrderedDict()
        self.worker = threading.Thread(
            target=self.work, daemon=True, name="palette-worker"
        )
        if start_worker:
            self.worker.start()

    def close(self):
        self.stop.set()
        self.wake.set()
        if self.worker.is_alive():
            self.worker.join(timeout=15)
        if self.worker.is_alive():
            raise RuntimeError("Owned worker did not stop; keep process ownership lock")
        self.lock.close()

    def submit(self, key, value, source_sha):
        source = (
            self.sources.get(value.get("source"))
            if isinstance(value, dict) and isinstance(value.get("source"), str)
            else None
        )
        if not source or source["sha256"] != source_sha:
            raise Conflict(
                "Source identity changed or is invalid; refresh the source catalog"
            )
        row, created = self.store.create(key, value, source_sha, code_identity())
        self.wake.set()
        return self.summary(row), created

    def summary(self, row):
        result = {
            k: row[k]
            for k in (
                "id",
                "status",
                "phase",
                "revision",
                "created",
                "updated",
                "error",
            )
        }
        result["options"] = json.loads(row["payload"])["options"]
        result["retained"] = False
        return result

    def work(self):
        while not self.stop.is_set():
            row = self.store.next()
            if row is None:
                self.wake.wait(0.5)
                self.wake.clear()
                continue
            directory = self.directory / "runs" / row["id"]
            directory.mkdir(parents=True, exist_ok=True)
            try:
                payload = json.loads(row["payload"])
                if payload["implementation"] != code_identity():
                    raise ValueError(
                        "Queued implementation differs from the current worker"
                    )
                source = self.sources[payload["options"]["source"]]
                if (
                    source["sha256"] != payload["source_sha256"]
                    or sha((ROOT / source["file"]).read_bytes()) != source["sha256"]
                ):
                    raise ValueError("Source bytes changed after admission")

                def cancelled():
                    return self.stop.is_set() or bool(
                        self.store.get(row["id"])["cancel"]
                    )

                report = encode(
                    payload["options"],
                    source,
                    directory,
                    cancelled,
                    lambda p: self.store.phase(row["id"], p),
                    payload["implementation"],
                )
                if (
                    report["implementation"] != payload["implementation"]
                    or code_identity() != payload["implementation"]
                ):
                    raise ValueError(
                        "Admitted implementation changed before publication"
                    )
                finished = self.store.finish(
                    row["id"],
                    "completed",
                    sha((directory / "report.json").read_bytes()),
                )
                if finished["status"] != "completed":
                    self.cleanup(directory)
            except Cancelled:
                self.store.finish(row["id"], "cancelled")
                self.cleanup(directory)
            except Exception as error:
                self.store.finish(row["id"], "failed", error=str(error)[:1500])
                self.cleanup(directory)
            finally:
                for name in (
                    "reference.rgb",
                    "decoded.rgb",
                    "native.log",
                    "guard-state.json",
                ):
                    (directory / name).unlink(missing_ok=True)

    def cleanup(self, directory):
        directory = directory.resolve()
        expected = (self.directory / "runs").resolve()
        if directory.parent != expected:
            raise ValueError("Refusing cleanup outside the owned run directory")
        if directory.exists():
            shutil.rmtree(directory)

    def location(self, run_id):
        if run_id in self.samples:
            item = self.samples[run_id]
            return ROOT / item["directory"], item["report_sha256"]
        row = self.store.get(run_id)
        if row["status"] != "completed":
            raise Conflict(
                "Only fully verified, completed runs have exportable results"
            )
        return self.directory / "runs" / row["id"], row["report_sha"]

    def report(self, run_id):
        directory, expected = self.location(run_id)
        raw = (directory / "report.json").read_bytes()
        if sha(raw) != expected:
            raise ValueError("Stored report integrity check failed")
        report = json.loads(raw)
        source = self.sources.get(report["options"]["source"])
        if not source or source["sha256"] != report["source"]["sha256"]:
            raise ValueError("Report source identity does not match the source catalog")
        return report

    def artifact(self, run_id, name):
        report = self.report(run_id)
        if name not in ("animation.gif", "poster.png", "filmstrip.png"):
            raise Missing("Unknown artifact")
        directory, _ = self.location(run_id)
        raw = (directory / name).read_bytes()
        expected = report["artifacts"][name]
        if len(raw) != expected["bytes"] or sha(raw) != expected["sha256"]:
            raise ValueError("Stored artifact integrity check failed")
        return raw

    def listing(self):
        result = []
        for run_id in self.samples:
            report = self.report(run_id)
            result.append(
                {
                    "id": run_id,
                    "status": "completed",
                    "phase": "completed",
                    "revision": 1,
                    "options": report["options"],
                    "retained": True,
                    "quality": report["quality"],
                    "bytes": report["output"]["bytes"],
                    "created": report["started_utc"],
                }
            )
        return result + [self.summary(row) for row in self.store.list()]

    def frame(self, run_id, index, mode):
        report = self.report(run_id)
        if (
            type(index) is not int
            or not 0 <= index < len(report["frames"])
            or mode not in ("source", "output", "difference")
        ):
            raise ValueError("Unknown frame index or display mode")
        with self.image_lock:
            key = (run_id, index, mode)
            raw = self.artifact(run_id, "animation.gif")
            if key in self.cache:
                self.cache.move_to_end(key)
                return self.cache[key]
            with Image.open(io.BytesIO(raw)) as gif:
                gif.seek(index)
                output = gif.convert("RGB")
            if sha(output.tobytes()) != report["frames"][index]["rgb_sha256"]:
                raise ValueError(
                    "Decoded frame does not match the retained frame digest"
                )
            if mode != "output":
                source = self.sources[report["options"]["source"]]
                cache = self.directory / "references" / source["id"]
                cache.mkdir(parents=True, exist_ok=True)
                path = cache / "reference.rgb"
                if not path.exists():
                    reference(source, cache)
                # Validate exact full content, even after an external cache mutation.
                reference_bytes = path.read_bytes()
                if sha(reference_bytes) != report["reference"]["sha256"]:
                    raise ValueError(
                        "Reconstructed reference differs from the retained run; reproduce with its recorded toolchain"
                    )
                original = Image.frombytes(
                    "RGB",
                    (WIDTH, HEIGHT),
                    reference_bytes[index * FRAME_BYTES : (index + 1) * FRAME_BYTES],
                )
                output = (
                    original
                    if mode == "source"
                    else Image.fromarray(
                        np.clip(
                            np.abs(
                                np.asarray(output).astype(np.int16)
                                - np.asarray(original).astype(np.int16)
                            )
                            * 4,
                            0,
                            255,
                        ).astype(np.uint8)
                    )
                )
            buffer = io.BytesIO()
            output.save(buffer, format="PNG")
            self.cache[key] = buffer.getvalue()
            while len(self.cache) > 16:
                self.cache.popitem(last=False)
            return self.cache[key]

    def sequence(self, run_id, mode):
        """At most 240 RGB frames; allow browser playback without per-frame network races."""
        report = self.report(run_id)
        if mode not in ("source", "output"):
            raise ValueError("Choose source or output sequence")
        with self.image_lock:
            if mode == "source":
                source = self.sources[report["options"]["source"]]
                cache = self.directory / "references" / source["id"]
                cache.mkdir(parents=True, exist_ok=True)
                path = cache / "reference.rgb"
                if not path.exists():
                    reference(source, cache)
                raw = path.read_bytes()
                if sha(raw) != report["reference"]["sha256"]:
                    raise ValueError(
                        "Reference sequence differs from retained toolchain output"
                    )
                return raw
            result = bytearray()
            raw = self.artifact(run_id, "animation.gif")
            with Image.open(io.BytesIO(raw)) as gif:
                for frame in report["frames"]:
                    gif.seek(frame["index"])
                    pixels = gif.convert("RGB").tobytes()
                    if sha(pixels) != frame["rgb_sha256"]:
                        raise ValueError(
                            "Sequence frame differs from its retained digest"
                        )
                    result.extend(pixels)
            if (
                len(result) != len(report["frames"]) * FRAME_BYTES
                or sha(result) != report["quality"]["decoded_rgb_sha256"]
            ):
                raise ValueError("Full decoded sequence identity mismatch")
            return bytes(result)
