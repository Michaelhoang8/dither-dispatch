"""Hosted-only actual Chromium workflow and recording; not a local browser substitute."""

import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile

from PIL import Image
from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "runtime/ci-browser"


def wait_for_decoded_output(page, run_id, frame, expected_sha):
    """A completed report can arrive before its asynchronous frame pixels."""
    page.locator("#frame").fill(str(frame))
    page.locator('[data-mode="output"]').click()
    expect(page.locator("#pixel")).to_contain_text(f"Frame {frame},")
    expect(page.locator("#frame-export")).to_have_attribute("aria-disabled", "false")
    expect(page.locator("#frame-export")).to_have_attribute(
        "href", f"/api/runs/{run_id}/frame/{frame}?mode=output&download=1"
    )
    page.wait_for_function(
        """async expected => {
          const canvas = document.querySelector('#picture');
          const rgba = canvas.getContext('2d').getImageData(0, 0, canvas.width, canvas.height).data;
          if (canvas.width !== 320 || canvas.height !== 134) return false;
          const rgb = new Uint8Array(canvas.width * canvas.height * 3);
          for (let i = 0, j = 0; i < rgba.length; i += 4) {
            if (rgba[i + 3] !== 255) return false;
            rgb[j++] = rgba[i]; rgb[j++] = rgba[i + 1]; rgb[j++] = rgba[i + 2];
          }
          const hash = await crypto.subtle.digest('SHA-256', rgb);
          return [...new Uint8Array(hash)].map(v => v.toString(16).padStart(2, '0')).join('') === expected;
        }""",
        arg=expected_sha,
        timeout=30000,
    )
    expect(page.locator("#filmstrip")).to_have_attribute("data-ready", "true")
    page.wait_for_function(
        "() => { const images=[...document.querySelectorAll('#filmstrip img')]; return images.length===12 && images.every(image=>image.naturalWidth===1920 && image.naturalHeight===268); }"
    )


def main():
    OUTPUT.mkdir(parents=True, exist_ok=True)
    checks = []
    network = []
    with tempfile.TemporaryDirectory(prefix="dither-browser-") as temporary:
        process = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "studio.server",
                "--port",
                "0",
                "--runtime",
                temporary,
            ],
            cwd=ROOT,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
        )
        try:
            line = process.stdout.readline().strip()
            if not line.startswith("Not many colours: "):
                raise RuntimeError("Preview failed to start: " + line)
            base = line.split(": ", 1)[1].rstrip("/")
            with sync_playwright() as playwright:
                browser = playwright.chromium.launch()
                context = browser.new_context(
                    viewport={"width": 1440, "height": 1000},
                    reduced_motion="reduce",
                    record_video_dir=str(OUTPUT / "video"),
                    record_video_size={"width": 1440, "height": 1000},
                )
                page = context.new_page()
                # Retain request identity even if a later assertion fails. A
                # console-only resource error does not identify the offending URL.
                context.on(
                    "response",
                    lambda response: network.append(
                        {
                            "event": "response",
                            "url": response.url,
                            "status": response.status,
                            "method": response.request.method,
                            "resource_type": response.request.resource_type,
                        }
                    ),
                )
                context.on(
                    "requestfailed",
                    lambda request: network.append(
                        {
                            "event": "requestfailed",
                            "url": request.url,
                            "method": request.method,
                            "failure": request.failure,
                        }
                    ),
                )
                errors = []
                page.on("pageerror", lambda error: errors.append(str(error)))
                page.on(
                    "console",
                    lambda message: errors.append(message.text)
                    if message.type == "error"
                    else None,
                )
                page.goto(base)
                page.evaluate("document.fonts.ready")
                expect(page.locator("#pixel")).to_contain_text("Frame 0")
                expect(page.locator("#filmstrip")).to_have_attribute(
                    "data-ready", "true"
                )
                page.wait_for_function(
                    "() => [...document.querySelectorAll('#filmstrip img')].length===12 && [...document.querySelectorAll('#filmstrip img')].every(image=>image.naturalWidth===1920 && image.naturalHeight===268)"
                )
                assert page.evaluate(
                    "document.fonts.check('16px Hind') && document.fonts.check('16px Pixelify')"
                )
                checks.append(
                    "Actual retained source, frame and both local fonts loaded"
                )
                # Exercise replacement faster than native frame generation;
                # latest-only rendering must not create a network admission burst.
                page.evaluate("""() => {
                    const frame = document.querySelector('#frame');
                    for (let i = 1; i <= 60; i++) {
                        frame.value = String(i);
                        frame.dispatchEvent(new Event('input', {bubbles:true}));
                    }
                }""")
                expect(page.locator("#pixel")).to_contain_text("Frame 60,")
                expect(page.locator("#frame-export")).to_have_attribute(
                    "href",
                    "/api/runs/restaurant-global32-bayer/frame/60?mode=output&download=1",
                )
                checks.append(
                    "Sixty rapid scrub inputs settle on the last frame without stale output or HTTP errors"
                )
                page.locator("#frame").fill("59")
                expect(page.locator("#pixel")).to_contain_text("Frame 59")
                page.locator('[data-mode="wipe"]').click()
                page.screenshot(path=str(OUTPUT / "overview.png"))
                page.locator("#play").click()
                expect(page.locator("#play")).to_have_text("Pause", timeout=30000)
                initial = page.locator("#frame").input_value()
                page.wait_for_function(
                    "previous => document.querySelector('#frame').value !== previous",
                    arg=initial,
                )
                page.locator("#play").click()
                frame = int(page.locator("#frame").input_value())
                expect(page.locator("#pixel")).to_contain_text(f"Frame {frame},")
                expect(page.locator("#frame-export")).to_have_attribute(
                    "href",
                    f"/api/runs/restaurant-global32-bayer/frame/{frame}?mode=output&download=1",
                )
                checks.append(
                    "Explicit playback advances; pause refreshes pixel/frame/export identity"
                )
                page.locator("#play-clock").select_option("source")
                page.locator("#play").click()
                expect(page.locator("#play")).to_have_text("Pause")
                page.locator("#frame").fill("37")
                expect(page.locator("#play")).to_have_text("Play")
                expect(page.locator("#pixel")).to_contain_text("Frame 37")
                checks.append("Source-clock playback is cancelled by an explicit scrub")
                with page.expect_download() as download:
                    page.locator("#report-export").click()
                path = OUTPUT / "report.json"
                download.value.save_as(path)
                report = json.loads(path.read_text(encoding="utf-8"))
                assert (
                    report
                    == page.request.get(
                        base + "/api/runs/restaurant-global32-bayer/report"
                    ).json()
                )
                with page.expect_download() as download:
                    page.locator("#gif-export").click()
                gif = OUTPUT / "animation.gif"
                download.value.save_as(gif)
                assert (
                    hashlib.sha256(gif.read_bytes()).hexdigest()
                    == report["output"]["sha256"]
                )
                with page.expect_download() as download:
                    page.locator("#frame-export").click()
                image = OUTPUT / "frame.png"
                download.value.save_as(image)
                with Image.open(image) as png:
                    assert png.size == (320, 134)
                    assert (
                        hashlib.sha256(png.convert("RGB").tobytes()).hexdigest()
                        == report["frames"][37]["rgb_sha256"]
                    )
                checks.append(
                    "Actual native JSON/GIF/PNG downloads match exact report and decoded frame"
                )
                page.locator("#new-run").click()
                page.locator("#colors").select_option("16")
                page.locator('input[name="palette"][value="per-frame"]').check()
                page.locator("#dither").select_option("sierra2_4a")
                page.locator("#encode-submit").click()
                expect(page.locator("#settings")).not_to_be_visible()
                page.wait_for_function(
                    "() => { const a=document.querySelector('#report-export'); return a.getAttribute('aria-disabled')==='false' && !a.href.includes('restaurant-global32-bayer'); }",
                    timeout=60000,
                )
                current = (
                    page.locator("#report-export").get_attribute("href").split("/")[3]
                )
                actual = page.request.get(base + f"/api/runs/{current}/report").json()
                assert actual["options"] == {
                    "source": "restaurant",
                    "colors": 16,
                    "palette": "per-frame",
                    "dither": "sierra2_4a",
                    "bayer_scale": 3,
                }
                assert actual["quality"]["pillow_ffmpeg_exact_pixels"] is True
                status = page.request.get(base + f"/api/runs/{current}").json()
                assert (
                    status["status"] == "completed"
                    and status["events"][-1]["phase"] == "completed"
                )
                wait_for_decoded_output(
                    page, current, 0, actual["frames"][0]["rgb_sha256"]
                )
                page.screenshot(path=str(OUTPUT / "actual-encode.png"))
                checks.append(
                    "Actual form submitted immutable settings; native verification completed, selected output canvas RGB exactly matches frame 0 digest, PNG export is enabled and all 12 thumbnails decoded before capture"
                )
                page.reload()
                expect(page.locator("#pixel")).to_contain_text("Frame 0")
                assert any(
                    run["id"] == current and run["status"] == "completed"
                    for run in page.request.get(base + "/api/runs").json()
                )
                checks.append("Completed local run survives page reload")
                page.set_viewport_size({"width": 390, "height": 844})
                page.reload()
                page.evaluate("document.fonts.ready")
                expect(page.locator("#pixel")).to_contain_text("Frame 0")
                wait_for_decoded_output(
                    page,
                    "restaurant-global32-bayer",
                    0,
                    report["frames"][0]["rgb_sha256"],
                )
                geometry = page.evaluate("""() => {
                  const root=document.documentElement, main=document.querySelector('main').getBoundingClientRect();
                  const visible=[...document.querySelectorAll('.masthead,main,.editing-room,.picture-column,.viewer,.inspector')].map(n=>({name:n.className||n.tagName,left:n.getBoundingClientRect().left,right:n.getBoundingClientRect().right}));
                  return {width:root.clientWidth,scroll:root.scrollWidth,main:{left:main.left,right:main.right},visible};
                }""")
                assert geometry["scroll"] <= geometry["width"], geometry
                for name in ("viewer", "inspector"):
                    item = next(
                        item for item in geometry["visible"] if item["name"] == name
                    )
                    assert (
                        item["left"] >= 15 and item["right"] <= geometry["width"] - 15
                    ), geometry
                page.screenshot(path=str(OUTPUT / "mobile.png"))
                checks.append(
                    "Settled390px viewport has no horizontal overflow and both16px content gutters"
                )
                page.goto(base + "/legacy")
                page.evaluate("document.fonts.ready")
                expect(page.locator("#status")).not_to_be_empty()
                assert "Hind" in page.locator("body").evaluate(
                    "node=>getComputedStyle(node).fontFamily"
                )
                checks.append(
                    "The single-picture page draws with its own fonts"
                )
                page.goto(base + "/stitch")
                expect(page.locator("#facts")).to_contain_text("metres of thread")
                with page.expect_download() as download:
                    page.locator("#file").click()
                download.value.save_as(OUTPUT / "sew.dst")
                raw = (OUTPUT / "sew.dst").read_bytes()
                assert raw[:3] == b"LA:" and raw[-3:] == b"\x00\x00\xf3"
                assert page.evaluate(
                    "document.documentElement.scrollWidth <= innerWidth"
                )
                page.screenshot(path=str(OUTPUT / "stitch-phone.png"))
                checks.append("The stitching page fits a phone and saves a machine file")
                assert not errors, {
                    "console": errors,
                    "failed_responses": [
                        r for r in network if r.get("status", 0) >= 400
                    ],
                }
                assert not [r for r in network if r.get("status", 0) >= 400], network
                checks.append("No unexpected browser JavaScript or console errors")
                context.close()
                browser.close()
                result = {
                    "status": "passed",
                    "checks": checks,
                    "browser": "Actual hosted Chromium through Playwright1.58.0",
                    "viewport_geometry": geometry,
                    "encoding_run_id": current,
                    "console_errors": errors,
                    "scope": "Full-source media workflows. These captures/recording are separate from browser screenshots; no network streaming or browser timing guarantee is asserted.",
                }
                (OUTPUT / "workflow.json").write_text(
                    json.dumps(result, indent=2) + "\n", encoding="utf-8", newline="\n"
                )
                print(json.dumps(result, indent=2))
        finally:
            (OUTPUT / "network.json").write_text(
                json.dumps(network, indent=2) + "\n", encoding="utf-8", newline="\n"
            )
            process.terminate()
            try:
                process.wait(timeout=20)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=5)


if __name__ == "__main__":
    main()
