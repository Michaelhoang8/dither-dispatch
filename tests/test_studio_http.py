"""Actual loopback HTTP requests against an isolated ledger; no preview mutation."""

from http.client import HTTPConnection
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import tempfile
import threading
import time
import unittest

from studio.engine import Engine
from studio.media import sha
from studio.pipeline import DEFAULTS
from studio.server import Server
from unittest.mock import patch


class WorkbenchHTTPTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.engine = Engine(Path(self.temp.name), start_worker=False)
        self.server = Server(("127.0.0.1", 0), self.engine)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self.cleanup)

    def cleanup(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()
        self.engine.close()
        self.temp.cleanup()

    def call(self, method, path, value=None, headers=None, raw=None):
        connection = HTTPConnection(*self.server.server_address, timeout=10)
        body = (
            raw
            if raw is not None
            else json.dumps(value).encode()
            if value is not None
            else None
        )
        defaults = (
            {"Content-Type": "application/json", "X-Dither-Request": "1"}
            if method == "POST"
            else {}
        )
        connection.request(
            method, path, body=body, headers={**defaults, **(headers or {})}
        )
        response = connection.getresponse()
        content = response.read()
        status, response_headers = response.status, dict(response.headers)
        connection.close()
        return status, content, response_headers

    def payload(self, key="request-http-1"):
        return {
            "request_id": key,
            "options": DEFAULTS,
            "source_sha256": self.engine.sources["restaurant"]["sha256"],
        }

    def test_catalog_real_sources_and_unknown_routes(self):
        status, raw, _ = self.call("GET", "/api/catalog")
        self.assertEqual(status, 200)
        self.assertEqual(len(json.loads(raw)["sources"]["clips"]), 2)
        for path in (
            "/.git/config",
            "/runtime/studio/jobs.sqlite",
            "/studio/server.py",
            "/api/runs/unknown",
            "/api/runs/restaurant-global32-bayer/report/4",
        ):
            self.assertEqual(self.call("GET", path)[0], 404)
        self.assertEqual(self.call("GET", "/%2e%2e/run.py")[0], 400)

    def test_host_origin_custom_header_and_json_boundaries(self):
        self.assertEqual(
            self.call("GET", "/", headers={"Host": "example.invalid"})[0], 400
        )
        for headers in (
            {"Origin": "https://example.invalid"},
            {"X-Dither-Request": "0"},
            {"Content-Type": "text/plain"},
        ):
            self.assertEqual(
                self.call("POST", "/api/runs", self.payload(), headers=headers)[0], 400
            )
        for raw in (
            b"{}{}",
            b'{"options":{},"options":{}}',
            b"[]",
            b'{"x":NaN}',
            b" " * 16385,
        ):
            self.assertEqual(self.call("POST", "/api/runs", raw=raw)[0], 400)
        huge = self.payload()
        huge["options"] = {**DEFAULTS, "colors": 10**1000}
        self.assertEqual(self.call("POST", "/api/runs", huge)[0], 400)

    def test_idempotent_submission_conflict_and_cancel_reload(self):
        status, raw, _ = self.call("POST", "/api/runs", self.payload())
        self.assertEqual(status, 201)
        row = json.loads(raw)
        self.assertEqual(self.call("POST", "/api/runs", self.payload())[0], 200)
        value = self.payload()
        value["options"] = {**DEFAULTS, "colors": 64}
        self.assertEqual(self.call("POST", "/api/runs", value)[0], 409)
        path = f"/api/runs/{row['id']}"
        self.assertEqual(self.call("GET", path + "/export")[0], 409)
        self.assertEqual(self.call("POST", path + "/cancel", {"revision": 99})[0], 409)
        self.assertEqual(self.call("POST", path + "/cancel", {"revision": 1})[0], 200)
        reloaded = json.loads(self.call("GET", path)[1])
        self.assertEqual(reloaded["status"], "cancelled")
        self.assertEqual([e["revision"] for e in reloaded["events"]], [1, 2])
        self.assertEqual(self.call("POST", path + "/cancel", {"revision": 2})[0], 409)

    def test_source_mismatch_and_queue_limit(self):
        value = self.payload()
        value["source_sha256"] = "0" * 64
        self.assertEqual(self.call("POST", "/api/runs", value)[0], 409)
        for index in range(4):
            self.assertEqual(
                self.call("POST", "/api/runs", self.payload(f"request-http-{index}"))[
                    0
                ],
                201,
            )
        self.assertEqual(
            self.call("POST", "/api/runs", self.payload("request-http-last"))[0], 429
        )

    def test_actual_export_header_body_and_frame_binding(self):
        base = "/api/runs/restaurant-global32-bayer"
        status, raw, headers = self.call("GET", base + "/export")
        self.assertEqual(status, 200)
        self.assertIn("attachment", headers["Content-Disposition"])
        report = json.loads(raw)
        self.assertEqual(report, json.loads(self.call("GET", base + "/report")[1]))
        status, raw, headers = self.call("GET", base + "/animation")
        self.assertEqual(status, 200)
        self.assertEqual(sha(raw), report["output"]["sha256"])
        self.assertEqual(headers["Content-Type"], "image/gif")
        status, raw, headers = self.call("HEAD", base + "/export")
        self.assertEqual(status, 200)
        self.assertEqual(raw, b"")
        self.assertGreater(int(headers["Content-Length"]), 100)
        for path in (
            base + "/frame/999?mode=output",
            base + "/frame/0?mode=evil",
            base + "/frame/0?mode=source&mode=output",
            base + "/sequence?mode=evil",
        ):
            self.assertEqual(self.call("GET", path)[0], 400)

    def test_source_and_output_sequence_exact_byte_identity(self):
        base = "/api/runs/restaurant-global32-bayer"
        report = self.engine.report("restaurant-global32-bayer")
        for mode, expected in (
            ("source", report["reference"]["sha256"]),
            ("output", report["quality"]["decoded_rgb_sha256"]),
        ):
            status, raw, headers = self.call("GET", base + "/sequence?mode=" + mode)
            self.assertEqual(status, 200)
            self.assertEqual(sha(raw), expected)
            self.assertEqual(len(raw), 164 * 320 * 134 * 3)

    def test_navigation_waits_for_abandoned_handlers_without_increasing_active_limit(
        self,
    ):
        entered = threading.Barrier(5)
        release = threading.Event()
        original = self.engine.artifact

        def slow_artifact(*args):
            entered.wait(timeout=5)
            if not release.wait(timeout=5):
                raise AssertionError("Test did not release abandoned requests")
            return original(*args)

        # Closing a browser connection does not interrupt its decoder. Four
        # real HTTP handlers remain active, then new-document resources wait.
        with patch.object(self.engine, "artifact", side_effect=slow_artifact):
            connections = []
            try:
                for _ in range(4):
                    connection = HTTPConnection(*self.server.server_address, timeout=5)
                    connection.request(
                        "GET", "/api/runs/restaurant-global32-bayer/poster"
                    )
                    connections.append(connection)
                entered.wait(timeout=5)
                for connection in connections:
                    connection.close()
                with ThreadPoolExecutor(max_workers=3) as pool:
                    new_page = [
                        pool.submit(self.call, "GET", path)
                        for path in ("/", "/studio/app.js", "/api/catalog")
                    ]
                    time.sleep(0.05)
                    self.assertTrue(all(not future.done() for future in new_page))
                    self.assertFalse(self.engine.requests.acquire(blocking=False))
                    release.set()
                    self.assertEqual(
                        [future.result()[0] for future in new_page], [200, 200, 200]
                    )
            finally:
                release.set()
                for connection in connections:
                    connection.close()

    def test_request_admission_backlog_and_timeout_remain_bounded(self):
        # Capacity is still four active handlers. An explicitly full waiting
        # budget rejects immediately; a free waiting slot has a finite deadline.
        for _ in range(4):
            self.assertTrue(self.engine.requests.acquire(blocking=False))
            self.assertTrue(self.server.waiters.acquire(blocking=False))
        try:
            self.assertEqual(self.call("GET", "/api/catalog")[0], 429)
            self.server.waiters.release()
            self.server.admission_timeout = 0.05
            started = time.monotonic()
            self.assertEqual(self.call("GET", "/api/catalog")[0], 429)
            self.assertGreaterEqual(time.monotonic() - started, 0.04)
            self.assertTrue(self.server.waiters.acquire(blocking=False))
        finally:
            for _ in range(4):
                self.engine.requests.release()
                self.server.waiters.release()
        self.assertEqual(self.call("GET", "/api/catalog")[0], 200)


if __name__ == "__main__":
    unittest.main()
