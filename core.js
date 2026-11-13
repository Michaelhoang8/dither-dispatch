export const PALETTES = {
  press: ["#172b45", "#cf6148", "#e6b57b", "#f5ead7"],
  mono: ["#101010", "#f5f5f5"],
  moss: ["#203b32", "#607755", "#a6ad79", "#e8dfb7"],
};
export function palette(hexes) {
  if (!Array.isArray(hexes) || hexes.length < 2 || hexes.length > 16)
    throw Error("Use 2–16 colors.");
  const normalized = hexes.map((x) => {
    if (typeof x !== "string" || !/^#[0-9a-f]{6}$/i.test(x))
      throw Error("Colors must use six-digit #RRGGBB notation.");
    return x.toLowerCase();
  });
  if (new Set(normalized).size !== normalized.length)
    throw Error("Palette colors must be distinct.");
  return normalized.map((x) =>
    [1, 3, 5].map((i) => parseInt(x.slice(i, i + 2), 16)),
  );
}
export function validate(image) {
  if (
    !image ||
    !Number.isInteger(image.width) ||
    !Number.isInteger(image.height) ||
    image.width < 1 ||
    image.height < 1 ||
    image.width > 256 ||
    image.height > 256
  )
    throw Error("Images must be 1–256 pixels on each side.");
  if (!image.rgb || image.rgb.length !== image.width * image.height * 3)
    throw Error("RGB byte length does not match image dimensions.");
  for (const x of image.rgb)
    if (!Number.isInteger(x) || x < 0 || x > 255)
      throw Error("Source RGB values must be bytes.");
  return {
    width: image.width,
    height: image.height,
    rgb: Uint8Array.from(image.rgb),
  };
}
export function bayer(size = 8) {
  if (![2, 4, 8].includes(size)) throw Error("Bayer size must be 2, 4, or 8.");
  let a = [[0]];
  while (a.length < size) {
    const n = a.length,
      b = Array.from({ length: n * 2 }, () => Array(n * 2));
    for (let y = 0; y < n; y++)
      for (let x = 0; x < n; x++) {
        b[y][x] = 4 * a[y][x];
        b[y][x + n] = 4 * a[y][x] + 2;
        b[y + n][x] = 4 * a[y][x] + 3;
        b[y + n][x + n] = 4 * a[y][x] + 1;
      }
    a = b;
  }
  return a;
}
function nearest(values, colors) {
  let best = 0,
    distance = Infinity;
  for (let i = 0; i < colors.length; i++) {
    let d = 0;
    for (let c = 0; c < 3; c++) d += (values[c] - colors[i][c]) ** 2;
    if (d < distance) {
      distance = d;
      best = i;
    }
  }
  return best;
}
export function quantize(input, options = {}) {
  const image = validate(input),
    { width: w, height: h, rgb } = image;
  const hexes = options.palette || PALETTES.press,
    colors = palette(hexes),
    method = options.method || "diffusion",
    size = options.size ?? 8,
    strength = options.strength ?? 128,
    serpentine = options.serpentine ?? true;
  if (
    !["nearest", "ordered", "diffusion"].includes(method) ||
    !Number.isInteger(strength) ||
    strength < 0 ||
    strength > 255 ||
    typeof serpentine !== "boolean"
  )
    throw Error("Invalid quantization settings.");
  const matrix = bayer(size),
    work = Float64Array.from(rgb),
    output = new Uint8Array(rgb.length),
    indices = new Uint8Array(w * h),
    usage = colors.map(() => 0),
    discarded = [0, 0, 0];
  for (let y = 0; y < h; y++) {
    const dir = method === "diffusion" && serpentine && y % 2 ? -1 : 1;
    for (let k = 0; k < w; k++) {
      const x = dir === 1 ? k : w - 1 - k,
        p = y * w + x,
        j = p * 3,
        offset =
          method === "ordered"
            ? strength *
              ((matrix[y % size][x % size] + 0.5) / (size * size) - 0.5)
            : 0;
      const value = [0, 1, 2].map((c) => work[j + c] + offset),
        index = nearest(value, colors);
      indices[p] = index;
      usage[index]++;
      for (let c = 0; c < 3; c++) output[j + c] = colors[index][c];
      if (method === "diffusion") {
        const error = [0, 1, 2].map((c) => work[j + c] - output[j + c]);
        for (const [dx, dy, weight] of [
          [dir, 0, 7],
          [-dir, 1, 3],
          [0, 1, 5],
          [dir, 1, 1],
        ]) {
          const nx = x + dx,
            ny = y + dy;
          for (let c = 0; c < 3; c++) {
            const amount = (error[c] * weight) / 16;
            if (nx >= 0 && nx < w && ny < h)
              work[(ny * w + nx) * 3 + c] += amount;
            else discarded[c] += amount;
          }
        }
      }
    }
  }
  let squared = 0;
  const signed = [0, 0, 0];
  for (let i = 0; i < rgb.length; i++) {
    const e = rgb[i] - output[i];
    squared += e * e;
    signed[i % 3] += e;
  }
  const mse = squared / rgb.length;
  return {
    method,
    options: {
      palette: hexes.map((x) => x.toLowerCase()),
      size,
      strength,
      serpentine,
    },
    width: w,
    height: h,
    rgb: output,
    indices,
    usage,
    metrics: {
      mse,
      psnr: mse === 0 ? null : 10 * Math.log10(255 ** 2 / mse),
      sourceMinusOutput: signed,
      meanBias: signed.map((x) => x / (w * h)),
      discarded: method === "diffusion" ? discarded : null,
      conservationError:
        method === "diffusion" ? signed.map((x, c) => x - discarded[c]) : null,
    },
  };
}
export function session(input) {
  if (
    !input ||
    input.format !== "dither-dispatch-v1" ||
    !["nearest", "ordered", "diffusion"].includes(input.method)
  )
    throw Error("Unknown session format or method.");
  const source = validate(input.source),
    o = input.options;
  if (
    !o ||
    ![2, 4, 8].includes(o.size) ||
    !Number.isInteger(o.strength) ||
    o.strength < 0 ||
    o.strength > 255 ||
    typeof o.serpentine !== "boolean"
  )
    throw Error("Invalid session settings.");
  palette(o.palette);
  return {
    source,
    method: input.method,
    options: {
      palette: o.palette.map((x) => x.toLowerCase()),
      size: o.size,
      strength: o.strength,
      serpentine: o.serpentine,
    },
  };
}
export function example(width = 192, height = 144) {
  const rgb = new Uint8Array(width * height * 3);
  for (let y = 0; y < height; y++)
    for (let x = 0; x < width; x++) {
      const u = x / (width - 1),
        v = y / (height - 1);
      let c = [240 - 60 * v, 211 - 55 * v, 166 - 10 * v];
      if (Math.hypot(u - 0.7, v - 0.28) < 0.13) c = [248, 193, 118];
      const ridge = 0.63 + 0.08 * Math.sin(u * 12) + 0.04 * Math.cos(u * 25);
      if (v > ridge)
        c = [62 + 70 * (1 - v), 82 + 60 * (1 - v), 87 + 30 * (1 - v)];
      if (v > 0.79 + 0.035 * Math.sin(u * 16))
        c = [30 + u * 50, 54 + u * 35, 66 + u * 20];
      for (let k = 0; k < 3; k++)
        rgb[(y * width + x) * 3 + k] = Math.round(c[k]);
    }
  return { width, height, rgb };
}
