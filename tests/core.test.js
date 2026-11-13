import test from "node:test";
import assert from "node:assert/strict";
import {
  palette,
  bayer,
  quantize,
  example,
  validate,
  session,
} from "../core.js";
const mono = ["#000000", "#ffffff"];
test("sessions reject settings that HTML controls would silently coerce", () => {
  const s = {
    format: "dither-dispatch-v1",
    source: { width: 1, height: 1, rgb: [12, 34, 56] },
    method: "diffusion",
    options: { palette: mono, size: 8, strength: 128, serpentine: true },
  };
  assert.equal(session(s).source.width, 1);
  for (const o of [
    { size: 3 },
    { strength: 999 },
    { strength: "128" },
    { serpentine: "false" },
    { palette: ["#fff", "#000"] },
  ])
    assert.throws(() => session({ ...s, options: { ...s.options, ...o } }));
});
test("Bayer matrices contain each threshold once with balanced subdivisions", () => {
  assert.deepEqual(bayer(2), [
    [0, 2],
    [3, 1],
  ]);
  for (const n of [2, 4, 8]) {
    const a = bayer(n);
    assert.deepEqual(
      a.flat().toSorted((a, b) => a - b),
      Array.from({ length: n * n }, (_, i) => i),
    );
    for (let y = 0; y < n / 2; y++)
      for (let x = 0; x < n / 2; x++) assert.equal(a[y][x] % 4, 0);
  }
  const r = quantize(
    { width: 8, height: 8, rgb: Array(192).fill(128) },
    { palette: mono, method: "ordered", strength: 255 },
  );
  assert.deepEqual(r.usage, [32, 32]);
});
test("nearest palette minimizes each pixel squared error with stable first-color ties", () => {
  const colors = ["#000000", "#808080", "#ffffff"];
  const r = quantize(
    { width: 3, height: 1, rgb: [64, 64, 64, 190, 190, 190, 240, 240, 240] },
    { palette: colors, method: "nearest" },
  );
  assert.deepEqual([...r.indices], [0, 1, 2]);
});
test("diffusion boundary losses account for every signed color error over 200 images", () => {
  let state = 73;
  const rand = () => {
    state = (Math.imul(state, 1664525) + 1013904223) >>> 0;
    return state >>> 24;
  };
  for (let k = 0; k < 200; k++) {
    const width = 1 + (rand() % 30),
      height = 1 + (rand() % 30),
      img = {
        width,
        height,
        rgb: Array.from({ length: width * height * 3 }, rand),
      };
    for (const serpentine of [true, false]) {
      const r = quantize(img, { method: "diffusion", serpentine });
      assert.equal(
        r.usage.reduce((a, b) => a + b),
        width * height,
      );
      for (const e of r.metrics.conservationError)
        assert.ok(Math.abs(e) < 1e-8);
      const colors = palette(r.options.palette);
      for (let p = 0; p < width * height; p++)
        assert.deepEqual(
          [...r.rgb.slice(p * 3, p * 3 + 3)],
          colors[r.indices[p]],
        );
    }
  }
});
test("one-row Floyd diffusion agrees with an independent scalar carry recurrence", () => {
  for (const v of [1, 32, 64, 127, 128, 180, 254]) {
    const r = quantize(
      { width: 256, height: 1, rgb: Array(768).fill(v) },
      { method: "diffusion", palette: mono },
    );
    let carry = 0;
    for (let x = 0; x < 256; x++) {
      const current = v + carry,
        out = current > 127.5 ? 255 : 0;
      assert.equal(r.rgb[x * 3], out);
      carry = ((current - out) * 7) / 16;
    }
  }
});
test("exact palette inputs have zero error and zero-strength ordered equals nearest", () => {
  const img = { width: 3, height: 1, rgb: [0, 0, 0, 255, 255, 255, 0, 0, 0] };
  for (const method of ["nearest", "ordered", "diffusion"]) {
    const r = quantize(img, { method, palette: mono, strength: 0 });
    assert.equal(r.metrics.mse, 0);
    assert.equal(r.metrics.psnr, null);
    assert.deepEqual([...r.rgb], img.rgb);
  }
  const a = example();
  assert.deepEqual(
    quantize(a, { method: "nearest" }).rgb,
    quantize(a, { method: "ordered", strength: 0 }).rgb,
  );
});
test("nearest minimizes raw MSE among palette-constrained outputs; inputs stay untouched", () => {
  const a = example(80, 60),
    copy = [...a.rgb],
    base = quantize(a, { method: "nearest" });
  for (const method of ["ordered", "diffusion"])
    assert.ok(quantize(a, { method }).metrics.mse >= base.metrics.mse);
  assert.deepEqual([...a.rgb], copy);
});
test("reject bad sizes, colors, samples, and option values", () => {
  for (const p of [[], ["#ffffff"], ["#ffffff", "#FFFFFF"], ["red", "blue"]])
    assert.throws(() => palette(p));
  for (const image of [
    { width: 257, height: 1, rgb: [] },
    { width: 1, height: 1, rgb: [0, 0, 256] },
    { width: 1, height: 1, rgb: [0, 0, NaN] },
  ])
    assert.throws(() => validate(image));
  for (const options of [
    { size: 3 },
    { strength: 256 },
    { serpentine: 1 },
    { method: "fake" },
  ])
    assert.throws(() => quantize(example(2, 2), options));
});
