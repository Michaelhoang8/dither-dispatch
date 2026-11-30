export class Revision {
  constructor() {
    this.value = 0;
  }
  next() {
    return ++this.value;
  }
  current(value) {
    return value === this.value;
  }
}

export function timecode(frame, fps = 24) {
  const seconds = Math.floor(frame / fps);
  return [
    Math.floor(seconds / 3600),
    Math.floor(seconds / 60) % 60,
    seconds % 60,
    frame % fps,
  ]
    .map((value) => String(value).padStart(2, "0"))
    .join(":");
}

export function formatBytes(bytes) {
  return `${(bytes / 1024).toFixed(0)} KiB`;
}

export function scheduledFrame(boundaries, duration, elapsed) {
  if (!boundaries.length || !Number.isFinite(elapsed) || duration <= 0)
    throw new Error("Invalid playback timeline");
  const time = ((elapsed % duration) + duration) % duration;
  let low = 0,
    high = boundaries.length;
  while (low + 1 < high) {
    const middle = (low + high) >> 1;
    if (boundaries[middle] <= time) low = middle;
    else high = middle;
  }
  return low;
}

export async function latest(revision, task, apply, discard = () => {}) {
  const ticket = revision.next();
  const value = await task();
  if (!revision.current(ticket)) {
    discard(value);
    return false;
  }
  apply(value);
  return true;
}

export async function imageResource(
  url,
  request = fetch,
  wait = (ms) => new Promise((resolve) => setTimeout(resolve, ms)),
) {
  for (let attempt = 0; attempt < 3; attempt++) {
    const response = await request(url);
    if (response.ok) return response.blob();
    if (response.status !== 429 || attempt === 2)
      throw new Error("Image request failed; reselect this encode to retry.");
    await wait(150 * (attempt + 1));
  }
}

// Cancellation detaches a consumer, not the underlying HTTP transfer. A server
// cannot cancel its Python decoder just because fetch was aborted. Keep that
// transfer counted until its body drains, and discard obsolete queued work.
export class RequestQueue {
  constructor(limit = 2, backlog = 12) {
    this.limit = limit;
    this.backlog = backlog;
    this.active = 0;
    this.pending = [];
    this.shared = new Map();
  }
  run(key, task, signal) {
    if (signal?.aborted)
      return Promise.reject(new DOMException("Superseded", "AbortError"));
    let job = key ? this.shared.get(key) : null;
    if (!job) {
      if (this.pending.length >= this.backlog)
        return Promise.reject(
          new Error("Request queue is full; retry shortly."),
        );
      job = { key, task, consumers: new Set(), started: false };
      this.pending.push(job);
      if (key) this.shared.set(key, job);
    }
    const result = new Promise((resolve, reject) => {
      const consumer = { resolve, reject, signal };
      consumer.abort = () => {
        job.consumers.delete(consumer);
        signal.removeEventListener("abort", consumer.abort);
        reject(new DOMException("Superseded", "AbortError"));
        if (!job.started && !job.consumers.size) {
          this.pending.splice(this.pending.indexOf(job), 1);
          if (job.key) this.shared.delete(job.key);
        }
      };
      job.consumers.add(consumer);
      signal?.addEventListener("abort", consumer.abort, { once: true });
    });
    this.drain();
    return result;
  }
  drain() {
    while (this.active < this.limit && this.pending.length) {
      const job = this.pending.shift();
      job.started = true;
      this.active++;
      Promise.resolve()
        .then(job.task)
        .then(
          (value) => this.finish(job, null, value),
          (error) => this.finish(job, error),
        );
    }
  }
  finish(job, error, value) {
    this.active--;
    if (job.key) this.shared.delete(job.key);
    for (const consumer of job.consumers) {
      consumer.signal?.removeEventListener("abort", consumer.abort);
      if (error) consumer.reject(error);
      else consumer.resolve(value);
    }
    this.drain();
  }
}

if (typeof document !== "undefined") initialize();

function initialize() {
  const $ = (id) => document.getElementById(id);
  const state = {
    source: "restaurant",
    run: null,
    report: null,
    frame: 0,
    mode: "output",
    catalog: null,
    runs: [],
    bitmap: null,
    original: null,
    pixel: [160, 67],
    pendingKey: null,
    playing: false,
    sequence: null,
  };
  const selection = new Revision(),
    imageRevision = new Revision(),
    listingRevision = new Revision();
  const playRevision = new Revision();
  let playbackAbort, imageAbort, selectionAbort, animationFrame, filmstripURL;
  const network = new RequestQueue();
  const canvas = $("picture"),
    context = canvas.getContext("2d", { willReadFrequently: true });

  function element(tag, text, className) {
    const node = document.createElement(tag);
    if (text !== undefined) node.textContent = text;
    if (className) node.className = className;
    return node;
  }
  function notice(text) {
    $("notice").textContent = text;
    $("notice").hidden = !text;
  }
  async function bufferedFetch(path, options = {}) {
    const { signal, ...transport } = options;
    const key = !transport.method || transport.method === "GET" ? path : null;
    const value = await network.run(
      key,
      async () => {
        const response = await fetch(path, transport);
        const bytes = await response.arrayBuffer();
        return { bytes, status: response.status, headers: response.headers };
      },
      signal,
    );
    return new Response(value.bytes, {
      status: value.status,
      headers: value.headers,
    });
  }
  async function request(path, options) {
    const response = await bufferedFetch(path, options);
    const value = await response.json();
    if (!response.ok)
      throw new Error(value.error || `Request failed (${response.status})`);
    return value;
  }
  function post(path, value) {
    return request(path, {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-Dither-Request": "1" },
      body: JSON.stringify(value),
    });
  }
  function exportLink(id, href) {
    const node = $(id);
    node.setAttribute("aria-disabled", href ? "false" : "true");
    if (href) {
      node.href = href;
      node.setAttribute("download", "");
    } else {
      node.removeAttribute("href");
      node.removeAttribute("download");
    }
  }
  function clearExports() {
    for (const id of ["gif-export", "frame-export", "report-export"])
      exportLink(id, null);
  }
  function setExports() {
    if (!state.report) return;
    const base = `/api/runs/${state.run}`;
    exportLink("gif-export", `${base}/animation`);
    exportLink("report-export", `${base}/export`);
    exportLink(
      "frame-export",
      state.bitmap
        ? `${base}/frame/${state.frame}?mode=output&download=1`
        : null,
    );
  }
  function sourceRecord() {
    return state.catalog.sources.clips.find(
      (source) => source.id === state.source,
    );
  }
  function renderSources() {
    // Poster nodes are immutable within a loaded catalog. Rebuilding them on
    // every selection causes duplicate no-store image transfers outside fetch.
    if (!$("sources").children.length)
      for (const source of state.catalog.sources.clips) {
        const button = element("button");
        button.dataset.source = source.id;
        button.setAttribute("aria-pressed", String(source.id === state.source));
        const image = element("img");
        image.src = `/api/runs/${source.id}-global32-bayer/poster`;
        image.alt = "";
        button.append(
          image,
          element(
            "span",
            source.id === "cafe" ? "Café / 08" : "Restaurant / 04",
          ),
        );
        button.addEventListener("click", () => {
          if (source.id === state.source) return;
          state.source = source.id;
          $("source-option").value = source.id;
          const candidate = state.runs.find(
            (run) =>
              run.options.source === source.id && run.status === "completed",
          );
          if (candidate) selectRun(candidate.id);
        });
        $("sources").append(button);
      }
    for (const button of $("sources").children)
      button.setAttribute(
        "aria-pressed",
        String(button.dataset.source === state.source),
      );
    const source = sourceRecord();
    $("source-facts").textContent =
      `${source.frame_count} frames · 24 fps · ${source.source_duration_seconds.toFixed(3)} s · complete lighting preview`;
    $("conversion").textContent =
      `${source.title}. ${source.color_assumption} Lanczos scale:1910 ×800 →320 ×134.`;
    $("identity").textContent = `Publisher SHA256 ${source.sha256}`;
    $("original-link").href = `/${source.file}`;
  }
  function renderRuns() {
    $("runs").replaceChildren();
    const selected = state.runs.filter(
      (run) => run.options.source === state.source,
    );
    $("run-count").textContent =
      `${selected.length} ${selected.length === 1 ? "result" : "results"}`;
    for (const run of selected) {
      const row = element("div", undefined, "run-row");
      const button = element(
        "button",
        undefined,
        `run-select${run.id === state.run ? " current" : ""}`,
      );
      button.setAttribute("aria-pressed", String(run.id === state.run));
      const label = element(
        "span",
        `${run.options.colors} colors / ${run.options.dither === "sierra2_4a" ? "Sierra" : run.options.dither === "bayer" ? "Bayer" : "No dither"}`,
      );
      label.append(
        element(
          "small",
          `${run.options.palette === "global" ? "Whole-clip" : "Per-frame"} palette · ${run.retained ? "retained study" : run.status === "completed" ? "local run" : run.phase}`,
        ),
      );
      button.append(
        label,
        element(
          "span",
          run.bytes ? formatBytes(run.bytes) : run.status,
          "result-value",
        ),
        element(
          "span",
          run.quality ? `${run.quality.rgb_mse.toFixed(2)} MSE` : "—",
          "result-value",
        ),
      );
      button.addEventListener("click", () => selectRun(run.id));
      row.append(button);
      if (
        ["queued", "running"].includes(run.status) &&
        run.phase !== "cancelling"
      ) {
        const cancel = element("button", "Cancel", "cancel");
        cancel.addEventListener("click", async () => {
          cancel.disabled = true;
          try {
            const fresh = await request(`/api/runs/${run.id}`);
            await post(`/api/runs/${run.id}/cancel`, {
              revision: fresh.revision,
            });
            notice(
              "Cancellation requested. Only the owned local encode is stopped.",
            );
            await refresh();
          } catch (error) {
            notice(error.message);
            cancel.disabled = false;
          }
        });
        row.append(cancel);
      }
      $("runs").append(row);
    }
  }
  async function selectRun(id) {
    pause();
    selectionAbort?.abort();
    imageAbort?.abort();
    selectionAbort = new AbortController();
    state.sequence = null;
    const ticket = selection.next();
    imageRevision.next();
    state.run = id;
    state.report = null;
    closeBitmaps();
    clearExports();
    notice("");
    $("verification").textContent = "Loading";
    context.clearRect(0, 0, canvas.width, canvas.height);
    $("filmstrip").replaceChildren();
    $("filmstrip").dataset.ready = "false";
    if (filmstripURL) {
      URL.revokeObjectURL(filmstripURL);
      filmstripURL = null;
    }
    $("palette-grid").replaceChildren();
    for (const name of [
      "palette-details",
      "timing-details",
      "quality-details",
      "timing",
      "error-chart",
    ])
      $(name).replaceChildren();
    for (const name of ["timing", "error-chart"])
      $(name).setAttribute("aria-label", "No verified output selected");
    for (const name of ["frame", "previous", "next", "play"])
      $(name).disabled = true;
    $("timecode").textContent = "—";
    $("frame-position").textContent = "—";
    $("palette-label").textContent = "No verified frame";
    $("frame-source").textContent = "—";
    $("frame-clock").textContent = "—";
    $("pixel").textContent = "No decoded frame selected.";
    renderRuns();
    try {
      const row = state.runs.find((run) => run.id === id);
      if (!row || row.status !== "completed") {
        $("verification").textContent = row?.phase || "Unavailable";
        notice(
          row?.error ||
            "This run has no verified output yet. Export links remain disabled.",
        );
        return;
      }
      const report = await request(`/api/runs/${id}/report`, {
        signal: selectionAbort.signal,
      });
      if (!selection.current(ticket)) return;
      state.report = report;
      state.source = report.options.source;
      state.frame = Math.min(state.frame, report.frames.length - 1);
      renderSources();
      renderRuns();
      renderFilmstrip();
      $("verification").textContent = "Pixels verified";
      $("frame").max = report.frames.length - 1;
      for (const name of ["frame", "previous", "next", "play"])
        $(name).disabled = false;
      $("colors").value = report.options.colors;
      $("source-option").value = state.source;
      $("dither").value = report.options.dither;
      $("bayer-scale").value = report.options.bayer_scale;
      document.querySelector(
        `input[name="palette"][value="${report.options.palette}"]`,
      ).checked = true;
      syncSettings();
      setExports();
      await renderFrame();
    } catch (error) {
      if (selection.current(ticket)) notice(error.message);
    }
  }
  function closeBitmaps() {
    state.bitmap?.close?.();
    state.original?.close?.();
    state.bitmap = null;
    state.original = null;
  }
  async function renderFilmstrip() {
    $("filmstrip").replaceChildren();
    $("filmstrip").dataset.ready = "false";
    const run = state.run,
      ticket = selection.value;
    const count = state.report.frames.length;
    let url;
    try {
      const signal = selectionAbort.signal;
      const blob = await imageResource(`/api/runs/${run}/filmstrip`, (path) =>
        bufferedFetch(path, { signal }),
      );
      const bitmap = await createImageBitmap(blob);
      const valid = bitmap.width === 1920 && bitmap.height === 268;
      bitmap.close();
      if (!valid)
        throw new Error(
          "Filmstrip dimensions differ from the retained layout.",
        );
      if (!selection.current(ticket) || state.run !== run) return;
      url = URL.createObjectURL(blob);
      if (filmstripURL) URL.revokeObjectURL(filmstripURL);
      filmstripURL = url;
    } catch (error) {
      if (selection.current(ticket))
        notice(`Filmstrip unavailable. ${error.message}`);
      return;
    }
    for (let slot = 0; slot < 12; slot++) {
      const index = Math.round((slot * (count - 1)) / 11);
      const button = element("button");
      button.dataset.frame = index;
      button.setAttribute(
        "aria-label",
        `Inspect source frame ${index}, ${timecode(index)}`,
      );
      const thumbnail = element("div", undefined, "thumbnail"),
        image = element("img");
      image.src = url;
      image.alt = "";
      image.style.left = `${-(slot % 6) * 100}%`;
      image.style.top = `${-Math.floor(slot / 6) * 100}%`;
      thumbnail.append(image);
      button.append(thumbnail, element("span", timecode(index).slice(3)));
      button.addEventListener("click", () => changeFrame(index));
      $("filmstrip").append(button);
    }
    $("filmstrip").dataset.ready = "true";
  }
  function changeFrame(value) {
    if (!state.report) return;
    pause();
    state.frame = Math.max(
      0,
      Math.min(state.report.frames.length - 1, Number(value)),
    );
    exportLink("frame-export", null);
    renderFrame();
  }
  async function bitmap(mode, run, index, signal) {
    const response = await bufferedFetch(
      `/api/runs/${run}/frame/${index}?mode=${mode}`,
      { signal },
    );
    if (!response.ok) throw new Error((await response.json()).error);
    return createImageBitmap(await response.blob());
  }
  async function renderFrame() {
    if (!state.report) return;
    imageAbort?.abort();
    imageAbort = new AbortController();
    const ticket = imageRevision.next(),
      run = state.run,
      index = state.frame;
    $("frame").value = index;
    $("timecode").textContent = timecode(index);
    $("frame-position").textContent =
      `${index + 1} / ${state.report.frames.length}`;
    $("frame-source").textContent =
      `FRAME ${String(index).padStart(3, "0")} / SOURCE ${index}/24 s`;
    $("frame-clock").textContent =
      `GIF ${state.report.frames[index].delay_cs * 10} ms`;
    for (const node of $("filmstrip").children)
      node.classList.toggle("active", Number(node.dataset.frame) === index);
    renderInspector();
    try {
      const values = await Promise.allSettled([
        bitmap("output", run, index, imageAbort.signal),
        bitmap("source", run, index, imageAbort.signal),
      ]);
      if (values.some((value) => value.status === "rejected")) {
        for (const value of values)
          if (value.status === "fulfilled") value.value.close();
        throw values.find((value) => value.status === "rejected").reason;
      }
      const [output, original] = values.map((value) => value.value);
      if (!imageRevision.current(ticket)) {
        output.close();
        original.close();
        return;
      }
      closeBitmaps();
      state.bitmap = output;
      state.original = original;
      draw();
      setExports();
      inspectPixel(...state.pixel);
    } catch (error) {
      if (imageRevision.current(ticket) && error.name !== "AbortError") {
        closeBitmaps();
        context.clearRect(0, 0, 320, 134);
        notice(error.message);
      }
    }
  }

  function pause() {
    playRevision.next();
    playbackAbort?.abort();
    cancelAnimationFrame(animationFrame);
    state.playing = false;
    $("play").disabled = !state.report;
    $("play").textContent = "Play";
    $("play").setAttribute("aria-pressed", "false");
    $("playback-status").textContent = "Paused · no autoplay";
    if (state.report) {
      renderInspector();
      setExports();
      inspectPixel(...state.pixel);
    }
  }

  async function play() {
    if (state.playing) {
      pause();
      return;
    }
    if (!state.report) {
      notice("Choose a completed encode before playing.");
      return;
    }
    const ticket = playRevision.next(),
      run = state.run,
      report = state.report;
    playbackAbort?.abort();
    playbackAbort = new AbortController();
    $("play").disabled = true;
    $("playback-status").textContent = "Preloading verified frames…";
    try {
      if (!state.sequence || state.sequence.run !== run) {
        const load = async (mode) => {
          const response = await bufferedFetch(
            `/api/runs/${run}/sequence?mode=${mode}`,
            { signal: playbackAbort.signal },
          );
          if (!response.ok) throw new Error((await response.json()).error);
          const buffer = await response.arrayBuffer();
          if (
            buffer.byteLength !== report.frames.length * 320 * 134 * 3 ||
            buffer.byteLength > 240 * 320 * 134 * 3
          )
            throw new Error("Playback frame byte budget mismatch");
          const hash = Array.from(
            new Uint8Array(await crypto.subtle.digest("SHA-256", buffer)),
          )
            .map((value) => value.toString(16).padStart(2, "0"))
            .join("");
          const expected =
            mode === "source"
              ? report.reference.sha256
              : report.quality.decoded_rgb_sha256;
          if (hash !== expected)
            throw new Error("Playback sequence identity mismatch");
          return new Uint8Array(buffer);
        };
        const buffers = await Promise.all([load("source"), load("output")]);
        if (!playRevision.current(ticket) || state.run !== run) return;
        state.sequence = { run, original: buffers[0], output: buffers[1] };
      }
      if (!playRevision.current(ticket) || document.hidden) return;
      imageRevision.next();
      imageAbort?.abort();
      closeBitmaps();
      const surfaces = [
        document.createElement("canvas"),
        document.createElement("canvas"),
      ];
      for (const surface of surfaces) {
        surface.width = 320;
        surface.height = 134;
      }
      const images = surfaces.map((surface) => ({
        context: surface.getContext("2d"),
        image: new ImageData(320, 134),
      }));
      for (const entry of images)
        for (let i = 3; i < entry.image.data.length; i += 4)
          entry.image.data[i] = 255;
      state.original = surfaces[0];
      state.bitmap = surfaces[1];
      state.playing = true;
      $("play").disabled = false;
      $("play").textContent = "Pause";
      $("play").setAttribute("aria-pressed", "true");
      const gifClock = $("play-clock").value === "gif";
      const boundaries = report.frames.map((frame) =>
        gifClock ? frame.gif_start_cs * 10 : (frame.index * 1000) / 24,
      );
      const duration = gifClock
        ? report.output.duration_cs * 10
        : (report.frames.length * 1000) / 24;
      const start = performance.now() - boundaries[state.frame];
      let previous = -1,
        lastInspector = -Infinity;
      $("playback-status").textContent =
        `${gifClock ? "GIF delays" : "24 fps source"} · nominal preview clock`;
      const tick = (now) => {
        if (!playRevision.current(ticket) || !state.playing || document.hidden)
          return;
        const index = scheduledFrame(boundaries, duration, now - start);
        if (index !== previous) {
          previous = index;
          state.frame = index;
          const offset = index * 320 * 134 * 3;
          for (const [channel, key] of ["original", "output"].entries()) {
            const rgb = state.sequence[key],
              image = images[channel].image;
            for (
              let pixel = 0, byte = offset;
              pixel < image.data.length;
              pixel += 4, byte += 3
            ) {
              image.data[pixel] = rgb[byte];
              image.data[pixel + 1] = rgb[byte + 1];
              image.data[pixel + 2] = rgb[byte + 2];
            }
            images[channel].context.putImageData(image, 0, 0);
          }
          draw();
          $("frame").value = index;
          $("timecode").textContent = timecode(index);
          $("frame-position").textContent =
            `${index + 1} / ${report.frames.length}`;
          $("frame-source").textContent =
            `FRAME ${String(index).padStart(3, "0")} / SOURCE ${index}/24 s`;
          $("frame-clock").textContent =
            `GIF ${report.frames[index].delay_cs * 10} ms`;
          exportLink("frame-export", null);
          if (now - lastInspector >= 250) {
            renderInspector();
            inspectPixel(...state.pixel);
            lastInspector = now;
          }
        }
        animationFrame = requestAnimationFrame(tick);
      };
      animationFrame = requestAnimationFrame(tick);
    } catch (error) {
      if (playRevision.current(ticket)) {
        pause();
        if (error.name !== "AbortError") notice(error.message);
      }
    }
  }
  function imagePixels(image) {
    const temporary = document.createElement("canvas");
    temporary.width = 320;
    temporary.height = 134;
    const ctx = temporary.getContext("2d", { willReadFrequently: true });
    ctx.drawImage(image, 0, 0);
    return ctx.getImageData(0, 0, 320, 134);
  }
  function draw() {
    if (!state.bitmap || !state.original) return;
    context.imageSmoothingEnabled = false;
    context.drawImage(
      state.mode === "source" ? state.original : state.bitmap,
      0,
      0,
    );
    if (state.mode === "wipe") {
      const edge = (320 * Number($("wipe").value)) / 100;
      context.save();
      context.beginPath();
      context.rect(0, 0, edge, 134);
      context.clip();
      context.drawImage(state.original, 0, 0);
      context.restore();
      context.strokeStyle = "#f4a67e";
      context.lineWidth = 1;
      context.beginPath();
      context.moveTo(edge, 0);
      context.lineTo(edge, 134);
      context.stroke();
    } else if (state.mode === "difference") {
      const output = imagePixels(state.bitmap),
        source = imagePixels(state.original);
      for (let i = 0; i < output.data.length; i += 4)
        for (let c = 0; c < 3; c++)
          output.data[i + c] = Math.min(
            255,
            4 * Math.abs(output.data[i + c] - source.data[i + c]),
          );
      context.putImageData(output, 0, 0);
    }
  }
  function inspectPixel(x, y) {
    if (!state.bitmap || !state.original) return;
    state.pixel = [
      Math.max(0, Math.min(319, x)),
      Math.max(0, Math.min(133, y)),
    ];
    const offset = (state.pixel[1] * 320 + state.pixel[0]) * 4;
    const source = Array.from(
      imagePixels(state.original).data.slice(offset, offset + 3),
    );
    const output = Array.from(
      imagePixels(state.bitmap).data.slice(offset, offset + 3),
    );
    $("pixel").textContent =
      `Frame ${state.frame} · ${state.pixel.join(", ")} · Reference ${source.join(" / ")} → Output ${output.join(" / ")} · Δ ${output.map((v, c) => v - source[c]).join(" / ")}`;
  }
  function rows(id, pairs) {
    $(id).replaceChildren(
      ...pairs.map(([label, value]) => {
        const row = element("div");
        row.append(element("dt", label), element("dd", value));
        return row;
      }),
    );
  }
  function chart(id, values, label, selected, signed = false) {
    const svg = $(id),
      ns = "http://www.w3.org/2000/svg";
    svg.replaceChildren();
    const max = Math.max(...values.map(Math.abs), 1),
      min = signed ? -max : 0;
    function node(tag, attributes) {
      const result = document.createElementNS(ns, tag);
      for (const [key, value] of Object.entries(attributes))
        result.setAttribute(key, value);
      svg.append(result);
      return result;
    }
    const x = (index) => 14 + (index / Math.max(1, values.length - 1)) * 252;
    const y = (value) => 100 - ((value - min) / (max - min)) * 82;
    node("line", { x1: 14, x2: 266, y1: y(0), y2: y(0), stroke: "#505747" });
    node("polyline", {
      points: values.map((value, index) => `${x(index)},${y(value)}`).join(" "),
      fill: "none",
      stroke: "#cad887",
      "stroke-width": 1.4,
    });
    node("circle", {
      cx: x(selected),
      cy: y(values[selected]),
      r: 3.5,
      fill: "#f4a67e",
    });
    node("text", { x: 14, y: 122 }).textContent = `0`;
    node("text", { x: 266, y: 122, "text-anchor": "end" }).textContent =
      `Frame ${values.length - 1}`;
    svg.setAttribute(
      "aria-label",
      `${label}; selected frame ${selected}, value ${values[selected].toFixed(3)}; range ${min.toFixed(3)} to ${max.toFixed(3)}`,
    );
  }
  function renderInspector() {
    const report = state.report,
      frame = report.frames[state.frame],
      block = report.output.frames[state.frame];
    const colors = report.palettes[block.palette_sha256];
    const unique = [
      ...new Map(
        colors.map((color, index) => [color.join(","), { color, index }]),
      ).values(),
    ];
    $("palette-label").textContent =
      `Frame ${state.frame} · ${unique.length} distinct entries / ${colors.length} slots`;
    $("palette-grid").replaceChildren(
      ...unique.map(({ color, index }) => {
        const swatch = element("button");
        swatch.style.backgroundColor = `rgb(${color.join(",")})`;
        const hex =
          "#" +
          color.map((value) => value.toString(16).padStart(2, "0")).join("");
        swatch.title = `Table entry ${index}: ${hex}, RGB ${color.join(" / ")}`;
        swatch.setAttribute("aria-label", swatch.title);
        swatch.addEventListener("click", () => {
          $("pixel").textContent = swatch.title;
        });
        return swatch;
      }),
    );
    rows("palette-details", [
      [
        "Scope",
        report.options.palette === "global" ? "Whole clip" : "Per frame",
      ],
      ["Visible colors", frame.visible_colors],
      ["Local table", block.local_palette ? "Yes" : "Uses global table"],
      ["Transparent index", block.transparent_index ?? "None"],
      ["Disposal", `${block.disposal} / keep canvas`],
      ["Image rectangle", block.rectangle.join(" / ")],
      ["Encoded bytes", formatBytes(report.output.bytes)],
    ]);
    rows("timing-details", [
      ["Source PTS", `${frame.source_pts} × 1/24 s`],
      ["GIF boundary", `${frame.gif_start_cs * 10} ms`],
      ["Boundary error", `${frame.boundary_error_ms.toFixed(3)} ms`],
      ["Frame delay", `${frame.delay_cs * 10} ms`],
      ["Total duration", `${(report.output.duration_cs / 100).toFixed(3)} s`],
      ["Total error", `${report.quality.duration_error_ms.toFixed(3)} ms`],
      ["Loop extension", "Infinite (0)"],
    ]);
    rows("quality-details", [
      ["This frame MSE", frame.rgb_mse.toFixed(3)],
      ["Whole clip MSE", report.quality.rgb_mse.toFixed(3)],
      [
        "RGB PSNR",
        `${report.quality.rgb_psnr_db?.toFixed(3) ?? "Lossless"} dB`,
      ],
      [
        "Temporal residual MSE",
        report.quality.temporal_residual_mse.toFixed(3),
      ],
      [
        "R / G / B bias",
        report.quality.rgb_bias.map((value) => value.toFixed(2)).join(" / "),
      ],
      ["Pillow ↔ FFmpeg", "Every pixel equal"],
      ["Native encode", `${report.invocations.encode.seconds.toFixed(3)} s`],
    ]);
    chart(
      "timing",
      report.frames.map((f) => f.boundary_error_ms),
      "GIF boundary error in milliseconds",
      state.frame,
      true,
    );
    chart(
      "error-chart",
      report.frames.map((f) => f.rgb_mse),
      "Encoded-RGB mean squared error",
      state.frame,
    );
  }
  async function refresh() {
    const current = state.run,
      ticket = selection.value;
    const updated = await latest(
      listingRevision,
      () => request("/api/runs"),
      (runs) => {
        state.runs = runs;
        renderRuns();
      },
    );
    if (!updated) return;
    if (selection.current(ticket) && current && !state.report) {
      const row = state.runs.find((run) => run.id === current);
      if (row?.status === "completed") await selectRun(current);
      else if (row) {
        $("verification").textContent = row.phase;
        if (["cancelled", "failed", "interrupted"].includes(row.status))
          notice(row.error || "Run cancelled. No partial output is exported.");
      }
    }
  }
  function openSettings() {
    $("settings").showModal();
    document.body.classList.add("modal-open");
  }
  function closeSettings() {
    $("settings").close();
    document.body.classList.remove("modal-open");
  }
  function syncSettings() {
    $("bayer-value").textContent = $("bayer-scale").value;
    $("bayer-field").hidden = $("dither").value !== "bayer";
  }
  $("settings-open").addEventListener("click", openSettings);
  $("new-run").addEventListener("click", openSettings);
  $("settings-close").addEventListener("click", closeSettings);
  $("settings").addEventListener("close", () =>
    document.body.classList.remove("modal-open"),
  );
  $("encode-form").addEventListener("input", () => {
    state.pendingKey = null;
    $("form-status").textContent = "";
    syncSettings();
  });
  $("encode-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    const options = {
      source: $("source-option").value,
      colors: Number($("colors").value),
      palette: document.querySelector('input[name="palette"]:checked').value,
      dither: $("dither").value,
      bayer_scale: Number($("bayer-scale").value),
    };
    const source = state.catalog.sources.clips.find(
      (value) => value.id === options.source,
    );
    const ticket = selection.value;
    state.pendingKey ??= crypto.randomUUID();
    $("encode-submit").disabled = true;
    $("form-status").textContent = "Submitting frozen settings…";
    try {
      const run = await post("/api/runs", {
        request_id: state.pendingKey,
        options,
        source_sha256: source.sha256,
      });
      state.pendingKey = null;
      closeSettings();
      await refresh();
      if (selection.current(ticket)) {
        state.source = source.id;
        renderSources();
        await selectRun(run.id);
      }
    } catch (error) {
      $("form-status").textContent = error.message;
    } finally {
      $("encode-submit").disabled = false;
    }
  });
  $("frame").addEventListener("input", (event) =>
    changeFrame(event.target.value),
  );
  $("play").addEventListener("click", play);
  $("play-clock").addEventListener("change", pause);
  document.addEventListener("visibilitychange", () => {
    if (document.hidden) pause();
  });
  matchMedia("(prefers-reduced-motion: reduce)").addEventListener(
    "change",
    (event) => {
      if (event.matches) pause();
    },
  );
  $("previous").addEventListener("click", () => changeFrame(state.frame - 1));
  $("next").addEventListener("click", () => changeFrame(state.frame + 1));
  $("wipe").addEventListener("input", draw);
  canvas.addEventListener("click", (event) => {
    const rect = canvas.getBoundingClientRect();
    inspectPixel(
      Math.floor(((event.clientX - rect.left) / rect.width) * 320),
      Math.floor(((event.clientY - rect.top) / rect.height) * 134),
    );
  });
  canvas.addEventListener("keydown", (event) => {
    const moves = {
      ArrowLeft: [-1, 0],
      ArrowRight: [1, 0],
      ArrowUp: [0, -1],
      ArrowDown: [0, 1],
    };
    if (moves[event.key]) {
      event.preventDefault();
      const [x, y] = moves[event.key];
      inspectPixel(state.pixel[0] + x, state.pixel[1] + y);
    }
  });
  for (const button of document.querySelectorAll("[data-mode]"))
    button.addEventListener("click", () => {
      state.mode = button.dataset.mode;
      for (const other of document.querySelectorAll("[data-mode]"))
        other.setAttribute("aria-pressed", String(other === button));
      $("wipe-control").hidden = state.mode !== "wipe";
      draw();
    });
  for (const button of document.querySelectorAll("[data-tab]"))
    button.addEventListener("click", () => {
      for (const other of document.querySelectorAll("[data-tab]")) {
        const selected = other === button;
        other.setAttribute("aria-selected", String(selected));
        $("panel-" + other.dataset.tab).hidden = !selected;
      }
    });
  request("/api/catalog")
    .then(async (catalog) => {
      state.catalog = catalog;
      state.runs = catalog.runs;
      renderSources();
      renderRuns();
      const candidate = state.runs.find(
        (run) =>
          run.options.source === state.source && run.status === "completed",
      );
      if (candidate) await selectRun(candidate.id);
      else
        notice(
          "No retained results yet. Run scripts/qualify.py, or encode a source clip.",
        );
      setInterval(() => {
        if (
          state.runs.some((run) => ["queued", "running"].includes(run.status))
        )
          refresh().catch((error) => notice(error.message));
      }, 750);
    })
    .catch((error) => notice(error.message));
}
