"""Loopback HTTP workbench; no URL ingestion, custom FFmpeg flags or filesystem paths."""

import argparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import re
import threading
from urllib.parse import parse_qs, unquote, urlsplit

from .engine import Engine
from .media import ROOT, json_bytes
from .pipeline import DEFAULTS
from .store import Busy, Conflict, Missing


def strict_object(raw):
    def pairs(values):
        result = {}
        for key, value in values:
            if key in result:
                raise ValueError("Duplicate JSON property")
            result[key] = value
        return result

    def constant(value):
        raise ValueError("Non-finite JSON numbers are unsupported")

    value = json.loads(
        raw.decode("utf-8"), object_pairs_hook=pairs, parse_constant=constant
    )
    if not isinstance(value, dict):
        raise ValueError("Expected a JSON object")
    return value


APP_RULES = (
    "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' blob: data:; font-src 'self'; "
    "connect-src 'self'; worker-src 'self'; object-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
)
# The stitching page is one closed file: everything it needs is inside it, and it can't fetch anything.
PAGE_RULES = (
    "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data: blob:; "
    "font-src data:; frame-ancestors 'none'; base-uri 'none'"
)


class Server(ThreadingHTTPServer):
    daemon_threads = True
    request_queue_size = 8
    admission_timeout = 10

    def __init__(self, address, engine):
        self.engine = engine
        # Navigation can abandon an old document while its decoder still runs.
        # Keep four executing requests, with four bounded waiting handlers. This
        # is not an increase in active decoding capacity or an unbounded wait.
        self.waiters = threading.BoundedSemaphore(4)
        super().__init__(address, Handler)


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def setup(self):
        super().setup()
        self.connection.settimeout(20)

    def log_message(self, *_):
        pass

    def send(self, body, content_type="application/json", status=200, filename=None, rules=APP_RULES):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header(
            "Content-Security-Policy",
            rules,
        )
        if filename:
            self.send_header(
                "Content-Disposition", f'attachment; filename="{filename}"'
            )
        self.send_header("Connection", "close")
        self.end_headers()
        self.close_connection = True
        if self.command != "HEAD":
            self.wfile.write(body)

    def host(self):
        hosts = self.headers.get_all("Host", [])
        allowed = {
            f"127.0.0.1:{self.server.server_port}",
            f"localhost:{self.server.server_port}",
        }
        if len(hosts) != 1 or hosts[0] not in allowed:
            raise ValueError("Use this server's exact loopback Host and port")
        return hosts[0]

    def body(self):
        host = self.host()
        origins = self.headers.get_all("Origin", [])
        if origins and origins != [f"http://{host}"]:
            raise ValueError("Cross-origin requests are not accepted")
        if self.headers.get_all("X-Dither-Request", []) != ["1"]:
            raise ValueError("Missing workbench request header")
        if self.headers.get_all("Content-Type", []) != ["application/json"]:
            raise ValueError("Expected application/json")
        lengths = self.headers.get_all("Content-Length", [])
        if (
            self.headers.get("Transfer-Encoding")
            or len(lengths) != 1
            or not re.fullmatch(r"[0-9]{1,5}", lengths[0])
        ):
            raise ValueError("Expected one bounded Content-Length")
        length = int(lengths[0])
        if not 1 <= length <= 16384:
            raise ValueError("JSON request exceeds 16 KiB budget")
        raw = self.rfile.read(length)
        if len(raw) != length:
            raise ValueError("Truncated request body")
        return strict_object(raw)

    def do_GET(self):
        self.dispatch(False)

    def do_HEAD(self):
        self.dispatch(False)

    def do_POST(self):
        self.dispatch(True)

    def dispatch(self, mutate):
        acquired = self.server.engine.requests.acquire(blocking=False)
        if not acquired and self.server.waiters.acquire(blocking=False):
            try:
                acquired = self.server.engine.requests.acquire(
                    timeout=self.server.admission_timeout
                )
            finally:
                self.server.waiters.release()
        if not acquired:
            return self.send(
                json_bytes({"error": "Bounded request admission is full or timed out"}),
                status=429,
            )
        try:
            self.host()
            target = urlsplit(self.path)
            if target.scheme or target.netloc:
                raise ValueError("Absolute request targets are unsupported")
            path = unquote(target.path)
            if ".." in path.split("/") or "\\" in path or "\x00" in path:
                raise ValueError("Invalid resource path")
            engine = self.server.engine
            if mutate:
                value = self.body()
                if path == "/api/runs":
                    if set(value) != {"request_id", "options", "source_sha256"}:
                        raise ValueError("Unexpected submission properties")
                    row, created = engine.submit(
                        value["request_id"], value["options"], value["source_sha256"]
                    )
                    return self.send(json_bytes(row), status=201 if created else 200)
                match = re.fullmatch(r"/api/runs/([a-z0-9-]{1,64})/cancel", path)
                if match and set(value) == {"revision"}:
                    return self.send(
                        json_bytes(
                            engine.summary(
                                engine.store.cancel(match[1], value["revision"])
                            )
                        )
                    )
                raise Missing("Unknown action")
            if path == "/api/catalog":
                return self.send(
                    json_bytes(
                        {
                            "sources": engine.manifest,
                            "defaults": DEFAULTS,
                            "runs": engine.listing(),
                        }
                    )
                )
            if path == "/api/runs":
                return self.send(json_bytes(engine.listing()))
            match = re.fullmatch(
                r"/api/runs/([a-z0-9-]{1,64})(?:/(report|export|animation|poster|filmstrip|sequence)|/frame/(\d{1,3}))?",
                path,
            )
            if match:
                run_id, action = (
                    match[1],
                    match[2] or ("frame" if match[3] is not None else None),
                )
                if action in ("report", "export"):
                    return self.send(
                        json_bytes(engine.report(run_id)),
                        filename=f"dither-{run_id}.json"
                        if action == "export"
                        else None,
                    )
                if action in ("animation", "poster", "filmstrip"):
                    name = "animation.gif" if action == "animation" else action + ".png"
                    return self.send(
                        engine.artifact(run_id, name),
                        "image/gif" if action == "animation" else "image/png",
                        filename=f"dither-{run_id}.gif"
                        if action == "animation"
                        else None,
                    )
                if action == "sequence":
                    query = parse_qs(target.query, strict_parsing=True)
                    if set(query) != {"mode"} or len(query["mode"]) != 1:
                        raise ValueError("Expected one sequence mode")
                    return self.send(
                        engine.sequence(run_id, query["mode"][0]),
                        "application/octet-stream",
                    )
                if action == "frame" and match[3] is not None:
                    query = parse_qs(target.query, strict_parsing=True)
                    if set(query) - {"mode", "download"} or any(
                        len(v) != 1 for v in query.values()
                    ):
                        raise ValueError("Invalid frame query")
                    index = int(match[3])
                    mode = query.get("mode", ["output"])[0]
                    return self.send(
                        engine.frame(run_id, index, mode),
                        "image/png",
                        filename=f"dither-{run_id}-{mode}-{index}.png"
                        if query.get("download") == ["1"]
                        else None,
                    )
                if action is None:
                    if run_id in engine.samples:
                        return self.send(
                            json_bytes(
                                next(r for r in engine.listing() if r["id"] == run_id)
                            )
                        )
                    row = engine.store.get(run_id)
                    return self.send(
                        json_bytes({**engine.summary(row), "events": row["events"]})
                    )
            assets = {
                "/": ("studio/index.html", "text/html"),
                "/legacy": ("index.html", "text/html"),
                "/stitch": ("stitch/index.html", "text/html"),
            }
            for name in ("app.js", "worker.js", "core.js"):
                assets["/" + name] = (name, "text/javascript")
            assets["/style.css"] = ("style.css", "text/css")
            for name, mime in (
                ("app.js", "text/javascript"),
                ("style.css", "text/css"),
            ):
                assets["/studio/" + name] = ("studio/" + name, mime)
            for font in (ROOT / "studio/fonts").glob("*.woff2"):
                assets["/studio/fonts/" + font.name] = (
                    font.relative_to(ROOT).as_posix(),
                    "font/woff2",
                )
            for source in engine.sources.values():
                assets["/" + source["file"]] = (source["file"], "video/mp4")
            if path not in assets:
                raise Missing("Unknown resource")
            name, mime = assets[path]
            return self.send(
                (ROOT / name).read_bytes(),
                mime,
                rules=PAGE_RULES if path == "/stitch" else APP_RULES,
            )
        except Missing as error:
            self.send(json_bytes({"error": str(error)}), status=404)
        except (Conflict, Busy) as error:
            self.send(
                json_bytes({"error": str(error)}),
                status=429 if isinstance(error, Busy) else 409,
            )
        except (ValueError, UnicodeError, KeyError) as error:
            self.send(json_bytes({"error": str(error)}), status=400)
        except (ConnectionError, TimeoutError):
            self.close_connection = True
        except Exception:
            self.send(
                json_bytes(
                    {"error": "Unexpected server failure; inspect the local process"}
                ),
                status=500,
            )
        finally:
            self.server.engine.requests.release()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8916)
    parser.add_argument("--runtime", type=Path, default=ROOT / "runtime/studio")
    args = parser.parse_args()
    engine = Engine(args.runtime)
    server = Server(("127.0.0.1", args.port), engine)
    print(f"Not many colours: http://127.0.0.1:{server.server_port}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
        engine.close()


if __name__ == "__main__":
    main()
