"""Corrupt a self-consistently rehashed wrapper; independent semantics must reject it."""

import importlib.util
import json
from pathlib import Path
import shutil
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "dither_oracle", ROOT / "scripts/reconcile.py"
)
ORACLE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(ORACLE)


class ReconciliationMutations(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        shutil.copytree(ROOT / "sources", self.root / "sources")
        shutil.copytree(ROOT / "evidence/runs", self.root / "evidence/runs")
        shutil.copyfile(
            ROOT / "evidence/catalog.json", self.root / "evidence/catalog.json"
        )
        self.catalog = json.loads(
            (self.root / "evidence/catalog.json").read_text(encoding="utf-8")
        )
        self.first = self.catalog["runs"][0]
        self.directory = self.root / self.first["directory"]
        self.report = json.loads(
            (self.directory / "report.json").read_text(encoding="utf-8")
        )

    def save(self):
        raw = (json.dumps(self.report, indent=2) + "\n").encode()
        (self.directory / "report.json").write_bytes(raw)
        self.first["report_sha256"] = ORACLE.sha(raw)
        (self.root / "evidence/catalog.json").write_text(
            json.dumps(self.catalog), encoding="utf-8"
        )

    def test_empty_inventory(self):
        self.catalog["runs"] = []
        (self.root / "evidence/catalog.json").write_text(
            json.dumps(self.catalog), encoding="utf-8"
        )
        with self.assertRaisesRegex(ValueError, "inventory"):
            ORACLE.verify(self.root)

    def test_mixed_source_identity(self):
        self.report["source"]["sha256"] = "0" * 64
        self.save()
        with self.assertRaisesRegex(ValueError, "Mixed source"):
            ORACLE.verify(self.root)

    def test_wrong_per_frame_metric_despite_updated_wrapper(self):
        self.report["frames"][5]["rgb_mse"] += 1
        self.save()
        with self.assertRaisesRegex(ValueError, "per-frame RGB MSE"):
            ORACLE.verify(self.root)

    def test_missing_frame_record(self):
        self.report["frames"].pop()
        self.save()
        with self.assertRaisesRegex(ValueError, "frame inventory"):
            ORACLE.verify(self.root)

    def test_changed_gif_delay_with_updated_all_file_digests(self):
        path = self.directory / "animation.gif"
        raw = bytearray(path.read_bytes())
        control = self.report["output"]["frames"][0]["control_offset"]
        raw[control + 4] = 10
        path.write_bytes(raw)
        digest = ORACLE.sha(raw)
        self.report["output"]["sha256"] = digest
        self.report["artifacts"]["animation.gif"]["sha256"] = digest
        self.first["output_sha256"] = digest
        self.save()
        with self.assertRaisesRegex(ValueError, "Pillow delay"):
            ORACLE.verify(self.root)

    def test_missing_artifact_inventory(self):
        self.report["artifacts"] = {}
        self.save()
        with self.assertRaisesRegex(ValueError, "Artifact inventory"):
            ORACLE.verify(self.root)


if __name__ == "__main__":
    unittest.main()
