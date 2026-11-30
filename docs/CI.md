# Hosted verification and recording

[Run 46329929452](https://github.com/Michaelhoang8/dither-dispatch/actions/runs/46329929452) passed all four jobs at commit `7dde0f755f9077a48aa91cb32c49e6d259b9c3cd`: Linux Python 3.11 and 3.13, Windows Python 3.13, and hosted Chromium. [Run metadata](../evidence/ci/run.json) and the original four artifact directories are retained in this repository.

Each native runner generated six complete encodes and independently checked 958 output frames, source identities, GIF delays, composited pixels and reported numerical errors. The downloaded media from all three runners was independently checked again locally using the original publisher inputs; the three `*-rechecked.json` files preserve those results. These are separate executions of the same six cases, not 18 different algorithms. Their native executable hashes, measured timings and platform-specific results remain in their original reports.

The browser exercised playback and pause, scrubbing, actual JSON/GIF/PNG downloads, a submitted native encode, reload persistence, mobile layout and the preserved still-image lab. [Workflow assertions](../evidence/ci/actual-browser-evidence/ci-browser/workflow.json) describe the scope and report no unexpected console errors.

## Actual recording

[Play the 14.68-second MP4](../evidence/ci/actual-browser-evidence/ci-browser/workflow.mp4) · [Original WebM](../evidence/ci/actual-browser-evidence/ci-browser/video/483878186230b074edcf76a8f31e388a.webm) · [Media and artifact hashes](../evidence/ci/retention.json)

The original recording is hosted Chromium output at 1440 × 1000. The MP4 is a display-compatible H.264 conversion at the same dimensions and duration; no frames were staged or replaced.

![Hosted source/output comparison](../evidence/ci/actual-browser-evidence/ci-browser/overview.png)

![Hosted mobile workflow](../evidence/ci/actual-browser-evidence/ci-browser/mobile.png)

The initial run's `actual-encode.png` was captured after report availability but before its asynchronous canvas decode finished. It is retained unchanged as a capture-timing defect, rather than presented as a finished view. A first follow-up exposed a test assumption that a new encode reset the selected frame; the app intentionally preserves it. The final capture explicitly selects frame 0 and waits for the exact output-canvas RGB digest, enabled PNG download and all twelve decoded filmstrip thumbnails.

## Completed capture follow-up

[Run 46331522246](https://github.com/Michaelhoang8/dither-dispatch/actions/runs/46331522246) passed all four jobs at `072b2c38d902d0716f3a6cf8a399dc5c893d0587`. Its [original browser artifact](../evidence/ci/followup-46331522246/retention.json) is retained with the [run and artifact digests](../evidence/ci/followup-46331522246/run.json). The downloaded GIF's 164 composited frames and delays, source identity and frame-37 PNG were [independently rechecked](../evidence/ci/followup-46331522246/browser-download-rechecked.json).

[Play the corrected 14.72-second workflow](../evidence/ci/followup-46331522246/actual-browser-evidence/ci-browser/workflow.mp4) · [Original WebM](../evidence/ci/followup-46331522246/actual-browser-evidence/ci-browser/video/3f1709c6a4e0f7e1d82dcf34dc735eec.webm) · [Transcode details](../evidence/ci/followup-46331522246/actual-browser-evidence/ci-browser/recording.json)

![Actual submitted encode after matching output pixels and decoded filmstrip are ready](../evidence/ci/followup-46331522246/actual-browser-evidence/ci-browser/actual-encode.png)
