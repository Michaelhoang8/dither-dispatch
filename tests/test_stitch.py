"""Read the machine file with a second program, and check it sews what was planned."""

import json
import math
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

from PIL import Image

try:
    import pyembroidery
except ImportError:
    pyembroidery = None

ROOT = Path(__file__).resolve().parents[1]
MAKE = """
import { readFileSync, writeFileSync } from 'node:fs';
import { pathToFileURL } from 'node:url';
const [code, folder, width, height] = process.argv.slice(1);
const s = await import(pathToFileURL(code));
const threads = JSON.parse(readFileSync(new URL('threads.json', pathToFileURL(code)), 'utf8')).map((t) => t[2]);
const small = s.shrink({ data: readFileSync(folder + '/pixels'), width: +width, height: +height }, 60);
small.cells = s.bolder(small.cells, 1.35);
const bare = s.background(small), chosen = s.pickThreads(small.cells.filter((_, i) => !bare[i]), threads, 9);
const raw = s.assign(small, threads, chosen, 0);
bare.forEach((b, i) => b && (raw[i] = -1));
const job = s.plan(s.tidy(raw, 60, 3), 60);
writeFileSync(folder + '/sew.dst', s.dst(job, 60, small.down));
writeFileSync(folder + '/job.json', JSON.stringify({ down: small.down, count: s.count(job), paths: job.map((c) => c.paths) }));
"""


@unittest.skipUnless(
    pyembroidery and shutil.which("node"), "needs pyembroidery and Node"
)
class MachineFile(unittest.TestCase):
    def test_every_photo(self):
        for photo in sorted((ROOT / "stitch/page/photos").glob("*.webp")):
            with self.subTest(photo.name), tempfile.TemporaryDirectory() as folder:
                image = Image.open(photo).convert("RGBA")
                (Path(folder) / "pixels").write_bytes(image.tobytes())
                subprocess.run(
                    ["node", "--input-type=module", "-e", MAKE]
                    + [str(ROOT / "stitch/stitch.js"), folder]
                    + [str(image.width), str(image.height)],
                    check=True,
                )
                job = json.loads((Path(folder) / "job.json").read_text())
                self.compare(pyembroidery.read(f"{folder}/sew.dst"), job)

    def compare(self, pattern, job):
        reels, cuts = [[]], 0
        for x, y, command in pattern.stitches:
            kind = command & pyembroidery.COMMAND_MASK
            if kind == pyembroidery.STITCH:
                reels[-1].append((x, y))
            elif kind == pyembroidery.COLOR_CHANGE:
                reels.append([])
            elif kind == pyembroidery.TRIM:
                cuts += 1
        # Its Y points down the cloth, as the grid does.
        dots = [
            [
                (round((x - 30) * 20), round((y - job["down"] / 2) * 20))
                for path in paths
                for x, y in path
            ]
            for paths in job["paths"]
        ]
        self.assertEqual([len(r) for r in reels], [len(d) for d in dots])
        for reel, planned in zip(reels, dots):
            for a, b in zip(reel, planned):
                self.assertLessEqual(math.dist(a, b), 0.01)
        self.assertEqual(sum(map(len, reels)), job["count"]["stitches"])
        self.assertEqual(cuts, job["count"]["cuts"])


if __name__ == "__main__":
    unittest.main()
