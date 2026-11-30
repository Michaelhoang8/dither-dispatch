import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import vm from "node:vm";
import {
  Revision,
  imageResource,
  latest,
  scheduledFrame,
  timecode,
} from "../studio/app.js";

test("24 fps frame timecodes preserve frame position across minute boundaries", () => {
  assert.equal(timecode(0), "00:00:00:00");
  assert.equal(timecode(23), "00:00:00:23");
  assert.equal(timecode(24), "00:00:01:00");
  assert.equal(timecode(1441), "00:01:00:01");
});

test("nominal playback uses exact boundary ownership and wraps the full duration", () => {
  const boundaries = [0, 40, 80, 130, 170];
  for (const [elapsed, index] of [
    [0, 0],
    [39.999, 0],
    [40, 1],
    [79.999, 1],
    [80, 2],
    [129.9, 2],
    [130, 3],
    [209.999, 4],
    [210, 0],
    [250, 1],
    [-1, 4],
  ]) {
    assert.equal(scheduledFrame(boundaries, 210, elapsed), index);
  }
});

test("older asynchronous result is discarded after a newer selection", async () => {
  const revision = new Revision();
  let resolveFirst,
    output = null,
    discarded = null;
  const first = latest(
    revision,
    () =>
      new Promise((resolve) => {
        resolveFirst = resolve;
      }),
    (value) => {
      output = value;
    },
    (value) => {
      discarded = value;
    },
  );
  await latest(
    revision,
    async () => "new",
    (value) => {
      output = value;
    },
  );
  resolveFirst("old");
  assert.equal(await first, false);
  assert.equal(output, "new");
  assert.equal(discarded, "old");
});

test("explicit invalidation fences an in-flight frame load", async () => {
  const revision = new Revision();
  let resolve,
    applied = false;
  const pending = latest(
    revision,
    () =>
      new Promise((done) => {
        resolve = done;
      }),
    () => {
      applied = true;
    },
  );
  revision.next();
  resolve({});
  await pending;
  assert.equal(applied, false);
});

test("actual pause handler refreshes the inspected pixel from the paused frame", () => {
  const source = readFileSync(
    new URL("../studio/app.js", import.meta.url),
    "utf8",
  );
  const beginning = source.indexOf("  function pause()");
  const end = source.indexOf("  async function play()", beginning);
  assert.ok(beginning >= 0 && end > beginning);
  const nodes = new Map();
  const node = (id) => {
    if (!nodes.has(id)) nodes.set(id, { setAttribute() {} });
    return nodes.get(id);
  };
  let inspected = null;
  const state = { report: {}, frame: 36, pixel: [160, 67], playing: true };
  const context = {
    state,
    $: node,
    playRevision: new Revision(),
    playbackAbort: { abort() {} },
    animationFrame: 5,
    cancelAnimationFrame() {},
    renderInspector() {},
    setExports() {},
    inspectPixel(x, y) {
      inspected = { frame: state.frame, x, y };
    },
  };
  vm.runInNewContext(source.slice(beginning, end) + "\npause();", context);
  assert.deepEqual(inspected, { frame: 36, x: 160, y: 67 });
  assert.equal(state.playing, false);
  assert.equal(node("play").textContent, "Play");
});

test("filmstrip resource retries transient admission rejection without publishing broken images", async () => {
  let calls = 0;
  const delays = [];
  const blob = { type: "image/png" };
  const result = await imageResource(
    "/filmstrip",
    async () => {
      calls++;
      return calls < 3
        ? { ok: false, status: 429 }
        : { ok: true, blob: async () => blob };
    },
    async (ms) => delays.push(ms),
  );
  assert.equal(result, blob);
  assert.equal(calls, 3);
  assert.deepEqual(delays, [150, 300]);
});

test("filmstrip retries remain bounded and do not retry integrity failures", async () => {
  let calls = 0;
  await assert.rejects(
    imageResource(
      "/filmstrip",
      async () => {
        calls++;
        return { ok: false, status: 429 };
      },
      async () => {},
    ),
  );
  assert.equal(calls, 3);
  calls = 0;
  await assert.rejects(
    imageResource(
      "/filmstrip",
      async () => {
        calls++;
        return { ok: false, status: 400 };
      },
      async () => {},
    ),
  );
  assert.equal(calls, 1);
});

test("actual pending-selection handler clears old chart descriptions and frame controls", async () => {
  const source = readFileSync(
    new URL("../studio/app.js", import.meta.url),
    "utf8",
  );
  const beginning = source.indexOf("  async function selectRun(id)");
  const end = source.indexOf("  function closeBitmaps()", beginning);
  assert.ok(beginning >= 0 && end > beginning);
  const nodes = new Map();
  const node = (id) => {
    if (!nodes.has(id))
      nodes.set(id, {
        textContent: "old frame68",
        dataset: {},
        disabled: false,
        attributes: { "aria-label": "old frame68 error" },
        replaceChildren() {
          this.cleared = true;
        },
        setAttribute(key, value) {
          this.attributes[key] = value;
        },
      });
    return nodes.get(id);
  };
  const state = {
    report: { old: true },
    runs: [{ id: "pending", status: "queued", phase: "queued" }],
    run: "old",
    sequence: {},
  };
  const context = {
    state,
    $: node,
    selection: new Revision(),
    imageRevision: new Revision(),
    filmstripURL: null,
    pause() {},
    closeBitmaps() {},
    clearExports() {},
    notice() {},
    renderRuns() {},
    context: { clearRect() {} },
    canvas: { width: 320, height: 134 },
  };
  await vm.runInNewContext(
    source.slice(beginning, end) + '\nselectRun("pending");',
    context,
  );
  assert.equal(state.report, null);
  for (const name of ["timing", "error-chart"]) {
    assert.equal(node(name).cleared, true);
    assert.equal(
      node(name).attributes["aria-label"],
      "No verified output selected",
    );
  }
  for (const name of ["frame", "previous", "next", "play"])
    assert.equal(node(name).disabled, true);
  assert.equal(node("timecode").textContent, "—");
});
