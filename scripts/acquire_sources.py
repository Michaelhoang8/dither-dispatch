"""Fetch two small, public CC BY 4.0 Coffee Run lighting previews."""

import hashlib
import json
from pathlib import Path
import urllib.request
from datetime import datetime, timezone

ROOT = Path(__file__).resolve().parents[1]
SOURCES = ROOT / "sources"
LICENSE_URL = "https://studio.blender.org/projects/coffee-run/pages/licensing/"
ASSETS = [
    (
        3300,
        "restaurant",
        "04-restaurant_15",
        "54/54d81d3d833b4d33987e7e20579a24b9/54d81d3d833b4d33987e7e20579a24b9-800p.mp4",
    ),
    (
        3318,
        "cafe",
        "08-cafe_10",
        "9c/9c006cd67ad249bfabb028a112f2aed8/9c006cd67ad249bfabb028a112f2aed8-800p.mp4",
    ),
]


def fetch(url, limit):
    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": "PortfolioMediaResearch/1.0 (https://github.com/Michaelhoang8)"
        },
    )
    with urllib.request.urlopen(request, timeout=45) as response:
        raw = response.read(limit + 1)
    if len(raw) > limit:
        raise ValueError("Publisher response exceeds the acquisition budget")
    return raw


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def main():
    SOURCES.mkdir(exist_ok=True)
    previous_path = SOURCES / "manifest.json"
    if previous_path.exists():
        previous = json.loads(previous_path.read_text(encoding="utf-8"))
        for item in previous["clips"]:
            path = ROOT / item["file"]
            if not path.exists():
                raw = fetch(item["download_url"], 8 * 1024 * 1024)
                if digest(raw) != item["sha256"]:
                    raise ValueError(
                        "Publisher file changed; do not silently replace a frozen source"
                    )
                path.write_bytes(raw)
            if digest(path.read_bytes()) != item["sha256"]:
                raise ValueError(
                    "Local source content does not match its frozen identity"
                )
        print("Verified both unchanged publisher files")
        return
    license_raw = fetch(LICENSE_URL, 500_000)
    if b"creativecommons.org/licenses/by/4.0" not in license_raw:
        raise ValueError("Publisher license notice requires manual review")
    items = []
    for asset, slug, title, suffix in ASSETS:
        page = f"https://studio.blender.org/projects/api/assets/{asset}/?site_context=featured_artwork"
        metadata = fetch(page, 500_000)
        if b"creativecommons.org/licenses/by/4.0" not in metadata:
            raise ValueError(
                "This individual asset does not assert the expected license"
            )
        url = "https://studio.blender.org/download-source/files/" + suffix
        raw = fetch(url, 8 * 1024 * 1024)
        if raw[4:8] != b"ftyp":
            raise ValueError("Expected an MP4 response")
        path = SOURCES / f"{slug}.mp4"
        path.write_bytes(raw)
        items.append(
            {
                "id": slug,
                "publisher_asset_id": asset,
                "title": title,
                "file": path.relative_to(ROOT).as_posix(),
                "bytes": len(raw),
                "sha256": digest(raw),
                "asset_page": page,
                "download_url": url,
                "publisher_metadata_response_sha256": digest(metadata),
                "license": "CC-BY-4.0",
                "kind": "Complete production lighting preview; not a final-film excerpt",
            }
        )
    record = {
        "schema": "dither-sources/v1",
        "acquired_utc": datetime.now(timezone.utc).isoformat(),
        "project": "Coffee Run",
        "publisher": "Blender Studio / Blender Foundation",
        "attribution": "(CC) Blender Foundation | studio.blender.org",
        "license_url": "https://creativecommons.org/licenses/by/4.0/",
        "publisher_license_url": LICENSE_URL,
        "publisher_license_response_sha256": digest(license_raw),
        "license_scope": "Both asset responses explicitly link CC BY 4.0. Project-wide notice separately confirms this license; logos and non-project materials are excluded.",
        "metadata_hash_note": "Hashes bind the public HTML responses observed at acquisition. Ephemeral signed download queries are not retained. Stable publisher download URLs and exact media hashes are retained.",
        "clips": items,
    }
    previous_path.write_text(
        json.dumps(record, indent=2) + "\n", encoding="utf-8", newline="\n"
    )
    print(json.dumps(items, indent=2))


if __name__ == "__main__":
    main()
