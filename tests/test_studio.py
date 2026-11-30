"""Container, time, state, concurrency, and actual owned-native-process boundaries."""

from concurrent.futures import ThreadPoolExecutor
import io
from pathlib import Path
import struct
import subprocess
import tempfile
import time
import unittest
from unittest.mock import patch

from PIL import Image

from studio.engine import OwnerLock
from studio.gif import inspect_gif
from studio.media import Cancelled, centisecond_boundary, native
from studio.pipeline import DEFAULTS, LOADED_IDENTITY, encode, options
from studio.media import sources
from studio.server import strict_object
from studio.store import Busy, Conflict, Missing, Store


def fixture(disposal=1):
    images = [Image.new("RGB", (4, 3), color) for color in ("red", "green", "blue")]
    buffer = io.BytesIO()
    images[0].save(
        buffer,
        format="GIF",
        save_all=True,
        append_images=images[1:],
        duration=[40, 40, 50],
        loop=0,
        disposal=disposal,
    )
    return buffer.getvalue()


class ContainerTests(unittest.TestCase):
    def test_exact_clock_all_240_boundaries(self):
        for index in range(241):
            # Independent rational nearest integer, with ties upward.
            quotient, remainder = divmod(index * 100, 24)
            expected = quotient + (2 * remainder >= 24)
            self.assertEqual(centisecond_boundary(index), expected)
            self.assertLessEqual(abs(expected * 24 - index * 100), 12)

    def test_pillow_controls_and_local_palette(self):
        result = inspect_gif(fixture())
        self.assertEqual((result["width"], result["height"], result["loop"]), (4, 3, 0))
        self.assertEqual([f["delay_cs"] for f in result["frames"]], [4, 4, 5])
        self.assertTrue(any(f["local_palette"] for f in result["frames"][1:]))
        self.assertEqual(result["duration_cs"], 13)

    def test_disposal_two_and_three_are_described_not_silently_relabelled(self):
        for value in (2, 3):
            result = inspect_gif(fixture(value))
            self.assertEqual({f["disposal"] for f in result["frames"]}, {value})

    def test_every_truncated_fixture_prefix_rejected(self):
        raw = fixture()
        for count in range(len(raw)):
            with self.subTest(count=count), self.assertRaises(ValueError):
                inspect_gif(raw[:count])

    def test_trailer_and_dimension_bounds(self):
        raw = fixture()
        for invalid in (
            raw + b"trailing",
            b"GIF89a" + struct.pack("<HH", 513, 3) + raw[10:],
            raw[:-1] + b"\x00",
        ):
            with self.assertRaises(ValueError):
                inspect_gif(invalid)

    def test_control_index_disposal_and_rectangle_mutations(self):
        original = fixture()
        parsed = inspect_gif(original)
        control, image = (
            parsed["frames"][0]["control_offset"],
            parsed["frames"][0]["offset"],
        )
        mutations = [(control + 3, 0x1C), (control + 3, 0xE0), (image + 1, 4)]
        for index, value in mutations:
            raw = bytearray(original)
            raw[index] = value
            with self.assertRaises(ValueError):
                inspect_gif(bytes(raw))
        raw = bytearray(original)
        raw[control + 3] |= 1
        raw[control + 6] = 255
        with self.assertRaises(ValueError):
            inspect_gif(bytes(raw))

    def test_plain_text_extension_is_explicitly_outside_contract(self):
        raw = fixture()
        with self.assertRaises(ValueError):
            inspect_gif(raw[:-1] + b"\x21\x01\x00\x3b")

    def test_option_types_and_unknown_fields(self):
        self.assertEqual(options(DEFAULTS), DEFAULTS)
        for value in (
            None,
            [],
            {**DEFAULTS, "extra": 1},
            {**DEFAULTS, "colors": True},
            {**DEFAULTS, "colors": 10**1000},
            {**DEFAULTS, "source": "../../secret"},
            {**DEFAULTS, "bayer_scale": float("nan")},
            {**DEFAULTS, "dither": []},
        ):
            with self.assertRaises(ValueError):
                options(value)

    def test_strict_json_duplicates_tail_nonfinite_and_root(self):
        for value in (
            b'{"x":1,"x":2}',
            b"{}{}",
            b"{} garbage",
            b"[]",
            b'{"x":NaN}',
            b"\xff",
        ):
            with self.assertRaises((ValueError, UnicodeError)):
                strict_object(value)


class StoreTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.store = Store(Path(self.temp.name) / "jobs.db")

    def create(self, key="request-0001", value=None):
        return self.store.create(key, value or DEFAULTS, "a" * 64, {"method": "test"})[
            0
        ]

    def test_idempotency_same_inputs_and_changed_content(self):
        first = self.create()
        same, created = self.store.create(
            "request-0001", DEFAULTS, "a" * 64, {"method": "test"}
        )
        self.assertFalse(created)
        self.assertEqual(first["id"], same["id"])
        with self.assertRaises(Conflict):
            self.create(value={**DEFAULTS, "colors": 64})

    def test_concurrent_admission_one_identity(self):
        with ThreadPoolExecutor(max_workers=8) as pool:
            rows = list(pool.map(lambda _: self.create(), range(20)))
        self.assertEqual(len({r["id"] for r in rows}), 1)
        self.assertEqual(len(self.store.list()), 1)

    def test_four_run_admission_bound(self):
        for i in range(4):
            self.create(f"request-{i:04d}")
        with self.assertRaises(Busy):
            self.create("request-fifth")

    def test_revision_conflict_and_duplicate_cancel_are_noops(self):
        row = self.create()
        self.store.next()
        with self.assertRaises(Conflict):
            self.store.cancel(row["id"], 1)
        row = self.store.get(row["id"])
        changed = self.store.cancel(row["id"], row["revision"])
        with self.assertRaises(Conflict):
            self.store.cancel(row["id"], changed["revision"])
        self.assertEqual(len(self.store.get(row["id"])["events"]), 3)

    def test_cancel_wins_publication_race(self):
        row = self.create()
        self.store.next()
        self.store.cancel(row["id"], 2)
        result = self.store.finish(row["id"], "completed", "b" * 64)
        self.assertEqual(result["status"], "cancelled")
        self.assertIsNone(result["report_sha"])

    def test_queued_cancel_never_claimed(self):
        row = self.create()
        self.store.cancel(row["id"], 1)
        self.assertIsNone(self.store.next())

    def test_unknown_ids_invalid_revisions_and_transitions(self):
        with self.assertRaises(Missing):
            self.store.get("unknown")
        row = self.create()
        for revision in (True, [], 0):
            with self.assertRaises(ValueError):
                self.store.cancel(row["id"], revision)
        with self.assertRaises(Conflict):
            self.store.finish(row["id"], "completed", "a" * 64)

    def test_persisted_restart_interruption_and_queue(self):
        first = self.create()
        self.store.next()
        second = self.create("request-next")
        restarted = Store(self.store.path)
        restarted.recover()
        self.assertEqual(restarted.get(first["id"])["status"], "interrupted")
        self.assertIsNone(restarted.get(first["id"])["report_sha"])
        self.assertEqual(restarted.next()["id"], second["id"])
        self.assertEqual(
            [e["revision"] for e in restarted.get(first["id"])["events"]], [1, 2, 3]
        )

    def test_owner_lock_excludes_second_process_handle(self):
        path = Path(self.temp.name) / "owner.lock"
        first = OwnerLock(path)
        try:
            with self.assertRaises((Conflict, PermissionError)):
                OwnerLock(path)
        finally:
            first.close()
        second = OwnerLock(path)
        second.close()


class NativeLifecycleTests(unittest.TestCase):
    def test_normal_supervisor_exit_does_not_abort_on_buffered_stdin(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "frame.rgb"
            result = native(
                [
                    "-f",
                    "lavfi",
                    "-i",
                    "color=red:s=32x32",
                    "-frames:v",
                    "1",
                    "-pix_fmt",
                    "rgb24",
                    "-f",
                    "rawvideo",
                    output,
                ],
                directory,
                expected_output=output,
            )
            self.assertEqual(result["exit_code"], 0)
            self.assertEqual(output.stat().st_size, 32 * 32 * 3)

    def test_actual_native_cancellation_kills_and_reaps_only_owned_child(self):
        children = []
        original = subprocess.Popen

        def record(*args, **kwargs):
            child = original(*args, **kwargs)
            children.append(child)
            return child

        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "long.rgb"
            start = time.monotonic()
            with patch("studio.media.subprocess.Popen", side_effect=record):
                with self.assertRaises(Cancelled):
                    native(
                        [
                            "-re",
                            "-f",
                            "lavfi",
                            "-i",
                            "color=black:s=32x32:r=24",
                            "-t",
                            "30",
                            "-pix_fmt",
                            "rgb24",
                            "-f",
                            "rawvideo",
                            output,
                        ],
                        directory,
                        cancelled=lambda: time.monotonic() - start > 0.3,
                        expected_output=output,
                    )
            self.assertEqual(len(children), 1)
            self.assertIsNotNone(children[0].returncode)
            self.assertLess(time.monotonic() - start, 5)

    def test_actual_native_timeout_is_bounded(self):
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaises(TimeoutError):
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
                    directory,
                    timeout=0.15,
                )

    def test_implementation_drift_rejects_publication_after_actual_encode(self):
        changed = {**LOADED_IDENTITY, "sha256": "0" * 64}
        with tempfile.TemporaryDirectory() as directory:
            with patch(
                "studio.pipeline.code_identity", side_effect=[LOADED_IDENTITY, changed]
            ):
                with self.assertRaisesRegex(ValueError, "changed during encoding"):
                    encode(DEFAULTS, sources()["clips"][0], directory)
            self.assertFalse((Path(directory) / "report.json").exists())

    def test_admitted_identity_mismatch_rejects_before_native_work(self):
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaisesRegex(ValueError, "Implementation changed"):
                encode(DEFAULTS, sources()["clips"][0], directory, expected_identity={})
            self.assertEqual(list(Path(directory).iterdir()), [])


if __name__ == "__main__":
    unittest.main()
