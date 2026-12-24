"""Bind actual screenshots and repository files; never invent a capture state."""

import hashlib
import json
from pathlib import Path
import re
import subprocess

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
CAPTURES = {
    "overview.jpg": "Actual Restaurant reference/output wipe with palette inspector and complete-clip encode list.",
    "timing.jpg": "Actual source PTS, GIF centisecond timing and frame boundary error inspection.",
    "error.jpg": "Actual encoded-RGB frame/clip error and temporal residual inspection.",
    "source.jpg": "Actual source reference frame and conversion/source provenance.",
    "encode-settings.jpg": "Reopened settings drawer configured for Café, 16 colors, per-frame palettes and Sierra; not the initial submission instant.",
    "browser-encode.jpg": "Actual browser-created Café 16-color, per-frame Sierra encode after native verification completed, showing frame 68.",
    "cancellation.jpg": "Actual cancelled local encode; no partial export is exposed.",
    "mobile.jpg": "Actual narrow viewport of the animation workbench after data/fonts settled.",
    "legacy.jpg": "Actual preserved still-image quantizer with dark styling and bundled fonts.",
}


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def main():
    directory = ROOT / "docs/screenshots"
    directory.mkdir(exist_ok=True)
    captures = []
    for path in sorted(directory.glob("*.jpg")):
        if path.name not in CAPTURES:
            raise ValueError("Add an observed description for " + path.name)
        with Image.open(path) as image:
            assert image.format == "JPEG"
            size = image.size
        captures.append(
            {
                "file": path.name,
                "description": CAPTURES[path.name],
                "width": size[0],
                "height": size[1],
                "bytes": path.stat().st_size,
                "sha256": digest(path.read_bytes()),
            }
        )
    (directory / "manifest.json").write_text(
        json.dumps(
            {
                "method": "Actual running application captured in a local browser; image dimensions below are decoded bytes, not assumed viewport requests",
                "screenshots": captures,
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
        newline="\n",
    )
    broken = []
    for path in [ROOT / "README.md", *sorted((ROOT / "docs").glob("*.md"))]:
        for target in re.findall(r"\]\(([^)]+)\)", path.read_text(encoding="utf-8")):
            if "://" in target or target.startswith("#"):
                continue
            if not (path.parent / target.split("#")[0]).exists():
                broken.append(f"{path.relative_to(ROOT)} -> {target}")
    if broken:
        raise ValueError("Broken links: " + repr(broken))
    names = (
        subprocess.check_output(
            ["git", "ls-files", "--cached", "--others", "--exclude-standard", "-z"],
            cwd=ROOT,
        )
        .decode()
        .split("\0")
    )
    files = []
    for name in sorted(set(names)):
        if not name or name == "evidence/file-inventory.json":
            continue
        path = ROOT / name
        if not path.is_file():
            continue
        raw = path.read_bytes()
        binary = (
            path.suffix.lower() in {".png", ".jpg", ".gif", ".mp4", ".webm", ".ttf"}
            or name.startswith("evidence/ci/")
            or name.endswith("OFL.txt")
            or name == "sources/CC-BY-4.0.txt"
        )
        value = raw if binary else raw.replace(b"\r\n", b"\n")
        files.append(
            {
                "file": name,
                "bytes": len(value),
                "sha256": digest(value),
                "encoding": "exact bytes" if binary else "UTF-8 text normalized to LF",
            }
        )
    (ROOT / "evidence/file-inventory.json").write_text(
        json.dumps(
            {
                "schema": "dither-inventory/v1",
                "excludes": [
                    "this inventory",
                    "ignored runtime/cache/virtual environment",
                ],
                "files": files,
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
        newline="\n",
    )
    print(
        f"Bound {len(captures)} actual screenshots and {len(files)} files; documentation links resolve"
    )


if __name__ == "__main__":
    main()
