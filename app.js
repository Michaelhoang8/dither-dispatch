import { example, PALETTES, palette, session } from "./core.js";
const $ = (id) => document.getElementById(id),
  worker = new Worker("./worker.js", { type: "module" });
let source = example(),
  results = null,
  method = "diffusion",
  id = 0,
  pixel = { x: 96, y: 72 },
  name = "PROCEDURAL LANDSCAPE",
  busy = false;
function options() {
  return {
    palette: $("colors").value.trim().split(/\s+/),
    size: Number($("size").value),
    strength: Number($("strength").value),
    serpentine: $("serpentine").checked,
  };
}
function controls() {
  for (const key of ["png", "evidence", "save"])
    $(key).disabled = busy || !results;
}
function paint(canvas, image) {
  canvas.width = image.width;
  canvas.height = image.height;
  const ctx = canvas.getContext("2d"),
    data = ctx.createImageData(image.width, image.height);
  for (let p = 0; p < image.width * image.height; p++) {
    data.data.set(image.rgb.slice(p * 3, p * 3 + 3), p * 4);
    data.data[p * 4 + 3] = 255;
  }
  ctx.putImageData(data, 0, 0);
}
function run() {
  try {
    const o = options();
    palette(o.palette);
    busy = true;
    results = null;
    controls();
    $("error").textContent = "";
    $("status").textContent = "Processing image…";
    $("spread-label").textContent = o.strength;
    worker.postMessage({ id: ++id, image: source, options: o });
  } catch (e) {
    id++;
    results = null;
    busy = false;
    controls();
    $("error").textContent = e.message;
    $("status").textContent =
      "Settings need attention. Previous preview is not exportable.";
  }
}
worker.onmessage = ({ data }) => {
  if (data.id !== id) return;
  busy = false;
  if (data.error) {
    results = null;
    $("error").textContent = data.error;
  } else {
    results = data.results;
    $("status").textContent =
      "Three methods ready. Exports preserve the exact processing pixels.";
    render();
  }
  controls();
};
worker.onerror = () => {
  busy = false;
  results = null;
  $("error").textContent =
    "The processing worker failed. Reload to start a new worker.";
  controls();
};
function render() {
  if (!results) return;
  const result = results.find((r) => r.method === method);
  paint($("source"), source);
  paint($("output"), result);
  document.querySelector(".output-image").style.width =
    `${(source.width / source.height) * 430}px`;
  if (!matchMedia("(prefers-reduced-motion: reduce)").matches)
    $("output").animate([{ opacity: 0.55 }, { opacity: 1 }], {
      duration: 350,
      easing: "ease-out",
    });
  $("source-label").textContent = name;
  $("dimensions").textContent = `${source.width} × ${source.height} PIXELS`;
  $("output-label").textContent = "02 / " + method.toUpperCase();
  for (const b of document.querySelectorAll("[data-method]"))
    b.setAttribute("aria-pressed", b.dataset.method === method);
  $("swatches").replaceChildren(
    ...result.options.palette.map((hex, i) => {
      const s = document.createElement("span");
      s.className = "swatch";
      s.style.backgroundColor = hex;
      s.title = `${hex}: ${result.usage[i]} pixels`;
      s.setAttribute("aria-label", s.title);
      return s;
    }),
  );
  $("metrics").replaceChildren(
    ...results.map((r) => {
      const tr = document.createElement("tr");
      if (r.method === method) tr.className = "active";
      for (const text of [
        r.method,
        r.metrics.mse.toFixed(2),
        r.metrics.psnr === null ? "Exact" : r.metrics.psnr.toFixed(2) + " dB",
        r.metrics.meanBias.map((x) => x.toFixed(2)).join(", "),
      ]) {
        const td = document.createElement("td");
        td.textContent = text;
        tr.append(td);
      }
      return tr;
    }),
  );
  const diffusion = results.find((r) => r.method === "diffusion");
  $("balance").textContent =
    `Diffusion accounting residual: ${Math.max(...diffusion.metrics.conservationError.map(Math.abs)).toExponential(2)} byte-units. Boundary losses are included, with no working-value clipping.`;
  inspect();
}
function inspect() {
  if (!results) return;
  const r = results.find((r) => r.method === method);
  pixel.x = Math.max(0, Math.min(source.width - 1, pixel.x));
  pixel.y = Math.max(0, Math.min(source.height - 1, pixel.y));
  $("pixel-marker").style.left = `${(100 * (pixel.x + 0.5)) / source.width}%`;
  $("pixel-marker").style.top = `${(100 * (pixel.y + 0.5)) / source.height}%`;
  const p = pixel.y * source.width + pixel.x;
  $("pixel-position").textContent = `(${pixel.x}, ${pixel.y})`;
  $("pixel-values").textContent =
    `Source ${[...source.rgb.slice(p * 3, p * 3 + 3)].join(", ")}\nPrint  ${[...r.rgb.slice(p * 3, p * 3 + 3)].join(", ")}\nInk ${r.options.palette[r.indices[p]]}`;
  const ctx = $("loupe").getContext("2d");
  ctx.clearRect(0, 0, 144, 144);
  for (let y = 0; y < 9; y++)
    for (let x = 0; x < 9; x++) {
      const sx = pixel.x + x - 4,
        sy = pixel.y + y - 4;
      ctx.fillStyle =
        sx < 0 || sy < 0 || sx >= source.width || sy >= source.height
          ? "#ded8cd"
          : r.options.palette[r.indices[sy * source.width + sx]];
      ctx.fillRect(x * 16, y * 16, 16, 16);
    }
  ctx.strokeStyle = "#ff477b";
  ctx.lineWidth = 2;
  ctx.strokeRect(65, 65, 14, 14);
}
for (const b of document.querySelectorAll("[data-method]"))
  b.onclick = () => {
    method = b.dataset.method;
    render();
  };
$("output").onclick = (e) => {
  const box = e.currentTarget.getBoundingClientRect();
  pixel = {
    x: Math.floor(((e.clientX - box.left) / box.width) * source.width),
    y: Math.floor(((e.clientY - box.top) / box.height) * source.height),
  };
  inspect();
};
$("output").onkeydown = (e) => {
  const move = {
    ArrowLeft: [-1, 0],
    ArrowRight: [1, 0],
    ArrowUp: [0, -1],
    ArrowDown: [0, 1],
  }[e.key];
  if (move) {
    e.preventDefault();
    pixel.x += move[0];
    pixel.y += move[1];
    inspect();
  }
};
$("palette").onchange = () => {
  if ($("palette").value !== "custom") {
    $("colors").value = PALETTES[$("palette").value].join(" ");
    run();
  }
};
$("colors").oninput = () => {
  $("palette").value = "custom";
  id++;
  results = null;
  busy = false;
  controls();
  $("status").textContent = "Ink draft · choose Set inks to apply.";
};
$("apply-colors").onclick = run;
for (const key of ["size", "strength", "serpentine"]) $(key).onchange = run;
$("example").onclick = () => {
  source = example();
  name = "PROCEDURAL LANDSCAPE";
  pixel = { x: 96, y: 72 };
  run();
};
$("upload").onclick = () => $("image-file").click();
$("image-file").onchange = async () => {
  const file = $("image-file").files[0];
  $("image-file").value = "";
  if (!file) return;
  const ticket = ++id;
  busy = true;
  results = null;
  controls();
  let bitmap;
  try {
    if (
      file.size > 8 * 1024 * 1024 ||
      !["image/png", "image/jpeg", "image/webp"].includes(file.type)
    )
      throw Error("Use PNG, JPEG, or WebP up to 8 MiB.");
    bitmap = await createImageBitmap(file);
    if (bitmap.width * bitmap.height > 16000000)
      throw Error("Decoded images must be at most 16 megapixels.");
    const scale = Math.min(1, 256 / Math.max(bitmap.width, bitmap.height)),
      canvas = document.createElement("canvas");
    canvas.width = Math.max(1, Math.round(bitmap.width * scale));
    canvas.height = Math.max(1, Math.round(bitmap.height * scale));
    const ctx = canvas.getContext("2d");
    ctx.fillStyle = "white";
    ctx.fillRect(0, 0, canvas.width, canvas.height);
    ctx.drawImage(bitmap, 0, 0, canvas.width, canvas.height);
    const rgba = ctx.getImageData(0, 0, canvas.width, canvas.height).data,
      rgb = new Uint8Array(canvas.width * canvas.height * 3);
    for (let p = 0; p < rgb.length / 3; p++)
      rgb.set(rgba.slice(p * 4, p * 4 + 3), p * 3);
    if (ticket !== id) return;
    source = { width: canvas.width, height: canvas.height, rgb };
    name = "IMPORTED IMAGE";
    pixel = { x: 0, y: 0 };
    run();
  } catch (e) {
    if (ticket === id) {
      busy = false;
      $("error").textContent = e.message;
      controls();
    }
  } finally {
    bitmap?.close();
  }
};
function save(name, blob) {
  const url = URL.createObjectURL(blob),
    a = document.createElement("a");
  a.href = url;
  a.download = name;
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
function json(name, value) {
  save(
    name,
    new Blob([JSON.stringify(value, null, 2)], { type: "application/json" }),
  );
}
$("png").onclick = () => {
  if (results && !busy)
    $("output").toBlob((blob) => {
      if (blob) save("dither-dispatch-" + method + ".png", blob);
    }, "image/png");
};
$("save").onclick = () => {
  if (results && !busy)
    json("dither-dispatch-session.json", {
      format: "dither-dispatch-v1",
      source: { ...source, rgb: [...source.rgb] },
      options: results[0].options,
      method,
    });
};
async function hash(bytes) {
  return [...new Uint8Array(await crypto.subtle.digest("SHA-256", bytes))]
    .map((x) => x.toString(16).padStart(2, "0"))
    .join("");
}
$("evidence").onclick = async () => {
  if (!results || busy) return;
  const captured = results,
    capturedSource = source,
    selected = method;
  const outputs = await Promise.all(
    captured.map(async (r) => ({
      ...r,
      rgb: [...r.rgb],
      indices: [...r.indices],
      sha256: await hash(r.rgb),
    })),
  );
  json("dither-dispatch-evidence.json", {
    format: "dither-dispatch-evidence-v1",
    source: {
      ...capturedSource,
      rgb: [...capturedSource.rgb],
      sha256: await hash(capturedSource.rgb),
    },
    selected,
    outputs,
  });
};
$("open").onclick = () => $("session-file").click();
$("session-file").onchange = async () => {
  const file = $("session-file").files[0];
  $("session-file").value = "";
  if (!file) return;
  const ticket = ++id;
  try {
    if (file.size > 3000000) throw Error("Sessions must be at most 3 MB.");
    const s = session(JSON.parse(await file.text()));
    if (ticket !== id) return;
    source = s.source;
    method = s.method;
    name = "SAVED SESSION";
    $("colors").value = s.options.palette.join(" ");
    $("palette").value = "custom";
    $("size").value = s.options.size;
    $("strength").value = s.options.strength;
    $("serpentine").checked = s.options.serpentine;
    run();
  } catch (e) {
    if (ticket === id) {
      busy = false;
      controls();
      $("error").textContent = e.message;
    }
  }
};
run();
