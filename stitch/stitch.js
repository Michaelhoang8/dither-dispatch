// Turn a photo into cross-stitch a machine can sew. Nothing here needs a browser.
export const CELL = 20; // one cross is 2 mm across, and the machine counts in tenths of a millimetre

const linear = Float64Array.from({ length: 256 }, (_, v) => ((v /= 255) <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4));
const f = (t) => (t > 216 / 24389 ? Math.cbrt(t) : ((24389 / 27) * t + 16) / 116);
/** Light to CIELAB, where equal distances look about equally different. */
export function lab([r, g, b]) {
  const x = f((0.4124564 * r + 0.3575761 * g + 0.1804375 * b) / 0.95047), y = f(0.2126729 * r + 0.7151522 * g + 0.072175 * b), z = f((0.0193339 * r + 0.119192 * g + 0.9503041 * b) / 1.08883);
  return [116 * y - 16, 500 * (x - y), 200 * (y - z)];
}
export const light = (hex) => [1, 3, 5].map((i) => linear[parseInt(hex.slice(i, i + 2), 16)]);
const apart = (a, b) => (a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2 + (a[2] - b[2]) ** 2;

/** Average the photo down to one colour for each cross. Averaging has to happen in light, not in screen numbers. */
export function shrink({ data, width, height }, across) {
  const down = Math.max(1, Math.round((across * height) / width)), cells = [];
  for (let j = 0; j < down; j++) for (let i = 0; i < across; i++) {
    const sum = [0, 0, 0];
    let weight = 0;
    const x0 = (i * width) / across, x1 = ((i + 1) * width) / across, y0 = (j * height) / down, y1 = ((j + 1) * height) / down;
    for (let y = Math.floor(y0); y < Math.min(height, Math.ceil(y1)); y++) for (let x = Math.floor(x0); x < Math.min(width, Math.ceil(x1)); x++) {
      const w = (Math.min(x + 1, x1) - Math.max(x, x0)) * (Math.min(y + 1, y1) - Math.max(y, y0)), k = 4 * (y * width + x);
      for (let c = 0; c < 3; c++) sum[c] += w * linear[data[k + c]];
      weight += w;
    }
    cells.push(sum.map((v) => v / weight));
  }
  return { across, down, cells };
}

/** Push colours away from grey. Thread is duller than paint, so photos need a little help. */
export const bolder = (cells, by) => cells.map(([r, g, b]) => {
  const grey = 0.2126729 * r + 0.7151522 * g + 0.072175 * b;
  return [r, g, b].map((v) => Math.max(0, Math.min(1, grey + (v - grey) * by)));
});

/** Find the plain background by creeping in from the edges, so it can be left as bare cloth. */
export function background({ across, down, cells }, loose = 1) {
  const shades = cells.map(lab), out = new Uint8Array(cells.length), start = new Map(), queue = [];
  for (let k = 0; k < cells.length; k++) {
    const x = k % across, y = (k - x) / across;
    if (!x || !y || x === across - 1 || y === down - 1) { out[k] = 1; start.set(k, k); queue.push(k); }
  }
  for (let i = 0; i < queue.length; i++) for (const k of beside(queue[i], across, down)) {
    const from = start.get(queue[i]);
    if (out[k] || apart(shades[k], shades[queue[i]]) > (5 * loose) ** 2 || apart(shades[k], shades[from]) > (17 * loose) ** 2) continue;
    out[k] = 1;
    start.set(k, from);
    queue.push(k);
  }
  return out;
}

/**
 * Pick which reels to buy. Add the thread that helps the most, over and over, then keep swapping one for another
 * while that helps. Every colour in the photo has to make do with its nearest reel.
 */
export function pickThreads(cells, threads, many) {
  const shades = threads.map((hex) => lab(light(hex))), seen = new Map();
  for (const c of cells) {
    const l = lab(c), key = l.map((v) => Math.round(v / 3)).join();
    const e = seen.get(key) ?? [0, 0, 0, 0];
    l.forEach((v, i) => (e[i] += v));
    e[3]++;
    seen.set(key, e);
  }
  const colours = [...seen.values()].map(([a, b, c, n]) => ({ lab: [a / n, b / n, c / n], n }));
  const cost = colours.map(({ lab: l, n }) => Float64Array.from(shades, (s) => n * apart(l, s)));
  const total = (set) => cost.reduce((sum, row) => sum + Math.min(...set.map((t) => row[t])), 0);
  const chosen = [];
  while (chosen.length < Math.min(many, threads.length)) {
    const near = cost.map((row) => (chosen.length ? Math.min(...chosen.map((t) => row[t])) : Infinity));
    let best = -1, least = Infinity;
    shades.forEach((_, t) => {
      if (chosen.includes(t)) return;
      const sum = cost.reduce((s, row, i) => s + Math.min(near[i], row[t]), 0);
      if (sum < least) [best, least] = [t, sum];
    });
    chosen.push(best);
  }
  let now = total(chosen);
  for (let better = true; better;) {
    better = false;
    for (let i = 0; i < chosen.length; i++) {
      const rest = chosen.filter((_, j) => j !== i), near = cost.map((row) => (rest.length ? Math.min(...rest.map((t) => row[t])) : Infinity));
      let best = chosen[i], least = now - 1e-9;
      shades.forEach((_, t) => {
        if (chosen.includes(t)) return;
        const sum = cost.reduce((s, row, k) => s + Math.min(near[k], row[t]), 0);
        if (sum < least) [best, least] = [t, sum];
      });
      if (best !== chosen[i]) { chosen[i] = best; now = least; better = true; }
    }
  }
  return chosen;
}

/** Give every cross a thread. Mixing hands each cross's mistake on to its neighbours, so two threads can fake a third. */
export function assign({ across, down, cells }, threads, chosen, mix = 0) {
  const lights = chosen.map((t) => light(threads[t])), shades = lights.map(lab), out = new Int16Array(cells.length), owed = cells.map(() => [0, 0, 0]);
  for (let j = 0; j < down; j++) {
    const back = j % 2;
    for (let n = 0; n < across; n++) {
      const i = back ? across - 1 - n : n, k = j * across + i, want = cells[k].map((v, c) => Math.max(0, Math.min(1, v + mix * owed[k][c]))), l = lab(want);
      let best = 0;
      shades.forEach((s, t) => { if (apart(l, s) < apart(l, shades[best])) best = t; });
      out[k] = chosen[best];
      if (!mix) continue;
      const wrong = want.map((v, c) => v - lights[best][c]), ahead = back ? -1 : 1;
      for (const [dx, dy, share] of [[ahead, 0, 7 / 16], [-ahead, 1, 3 / 16], [0, 1, 5 / 16], [ahead, 1, 1 / 16]]) {
        const x = i + dx, y = j + dy;
        if (x >= 0 && x < across && y < down) wrong.forEach((v, c) => (owed[y * across + x][c] += v * share));
      }
    }
  }
  return out;
}

/** A cross all on its own means a new thread for one stitch. Give small patches to whoever surrounds them. */
export function tidy(grid, across, least) {
  const out = Int16Array.from(grid), down = out.length / across;
  for (let round = 0; round < 6; round++) {
    let changed = 0;
    const seen = new Uint8Array(out.length);
    for (let s = 0; s < out.length; s++) {
      if (seen[s]) continue;
      const patch = [s], round_ = new Map();
      seen[s] = 1;
      for (let q = 0; q < patch.length; q++) for (const k of beside(patch[q], across, down)) {
        if (out[k] !== out[s]) round_.set(out[k], (round_.get(out[k]) ?? 0) + 1);
        else if (!seen[k]) { seen[k] = 1; patch.push(k); }
      }
      if (patch.length < least && round_.size) {
        const [to] = [...round_].sort((a, b) => b[1] - a[1] || a[0] - b[0])[0];
        for (const k of patch) out[k] = to;
        changed++;
      }
    }
    if (!changed) break;
  }
  return out;
}
function beside(k, across, down) {
  const x = k % across, y = (k - x) / across, out = [];
  if (x) out.push(k - 1);
  if (x < across - 1) out.push(k + 1);
  if (y) out.push(k - across);
  if (y < down - 1) out.push(k + across);
  return out;
}

/**
 * Work out the needle's path for one thread.
 *
 * Holes in the cloth are dots and each half of a cross is a line between two of them. Going along every line once
 * without lifting the thread is the bridges of Koenigsberg puzzle: it works if no more than two dots have an odd
 * number of lines. So odd dots get paired up, and the short way between each pair is sewn twice.
 */
export function trails(cellsOfThread, across) {
  const wide = across + 1, lines = new Map();
  const join = (a, b) => {
    for (const [p, q] of [[a, b], [b, a]]) {
      if (!lines.has(p)) lines.set(p, []);
      lines.get(p).push({ to: q, id: a < b ? `${a},${b}` : `${b},${a}` });
    }
  };
  for (const k of cellsOfThread) {
    const x = k % across, y = (k - x) / across, a = y * wide + x;
    join(a, a + wide + 1);
    join(a + 1, a + wide);
  }
  const extra = [], group = new Map();
  let groups = 0;
  for (const start of lines.keys()) {
    if (group.has(start)) continue;
    const dots = [start];
    group.set(start, groups);
    for (let i = 0; i < dots.length; i++) for (const { to } of lines.get(dots[i])) if (!group.has(to)) { group.set(to, groups); dots.push(to); }
    const odd = new Set(dots.filter((d) => lines.get(d).length % 2));
    // Nearest first. All but one pair gets joined, because a path may start and end at different dots.
    while (odd.size > 2) {
      const [from] = odd, before = new Map([[from, -1]]), queue = [from];
      let to = -1;
      for (let i = 0; i < queue.length && to < 0; i++) for (const next of lines.get(queue[i])) if (!before.has(next.to)) {
        before.set(next.to, queue[i]);
        if (odd.has(next.to)) { to = next.to; break; }
        queue.push(next.to);
      }
      for (let d = to; before.get(d) !== -1; d = before.get(d)) extra.push([before.get(d), d]);
      odd.delete(from);
      odd.delete(to);
    }
    groups++;
  }
  // Two trips along the same line cancel out: every dot still has an even number of ends without them.
  const spare = new Map();
  for (const [a, b] of extra) { const id = a < b ? `${a},${b}` : `${b},${a}`; if (!spare.delete(id)) spare.set(id, [a, b]); }
  [...spare.values()].forEach(([a, b], i) => { lines.get(a).push({ to: b, id: `again${i}` }); lines.get(b).push({ to: a, id: `again${i}` }); });
  // Hierholzer: walk until stuck, then splice in the loops that were missed.
  const used = new Set(), at = new Map(), out = [];
  const walk = (start) => {
    const stack = [start], path = [];
    while (stack.length) {
      const d = stack.at(-1), all = lines.get(d);
      let i = at.get(d) ?? 0;
      while (i < all.length && used.has(all[i].id)) i++;
      at.set(d, i);
      if (i === all.length) path.push(stack.pop());
      else { used.add(all[i].id); stack.push(all[i].to); }
    }
    return path;
  };
  const starts = Array(groups).fill(-1);
  for (const [d, g] of group) if (starts[g] < 0 || lines.get(d).length % 2) starts[g] = d;
  for (const start of starts) out.push(walk(start).map((d) => [d % wide, Math.floor(d / wide)]));
  return out;
}

const gap = ([a, b], [c, d]) => Math.hypot(a - c, b - d);
/** Put the trails in an order that wastes little thread between them: always go to the nearest end next. */
export function chain(paths, from = [0, 0]) {
  const left = [...paths], out = [];
  let here = from;
  while (left.length) {
    let best = 0, flip = false, least = Infinity;
    left.forEach((p, i) => {
      const a = gap(here, p[0]), b = gap(here, p.at(-1));
      if (a < least) [best, flip, least] = [i, false, a];
      if (b < least) [best, flip, least] = [i, true, b];
    });
    const [p] = left.splice(best, 1);
    if (flip) p.reverse();
    out.push(p);
    here = p.at(-1);
  }
  return out;
}

/** The whole job: for every thread, its trails in order. Biggest colours first, so small ones sit on top. */
export function plan(grid, across, careful = true) {
  const cells = new Map();
  grid.forEach((t, k) => { if (t >= 0) (cells.get(t) ?? cells.set(t, []).get(t)).push(k); });
  let here = [0, 0];
  return [...cells].sort((a, b) => b[1].length - a[1].length || a[0] - b[0]).map(([thread, mine]) => {
    const paths = careful ? chain(trails(mine, across), here) : likeAPrinter(mine, across);
    here = paths.at(-1).at(-1);
    return { thread, crosses: mine.length, paths };
  });
}
/** For comparison: row by row, one cross at a time, lifting between any that don't touch. */
export function likeAPrinter(mine, across) {
  const out = [];
  let last = -9;
  for (const k of mine) {
    const x = k % across, y = (k - x) / across, cross = [[x, y], [x + 1, y + 1], [x + 1, y], [x, y + 1]];
    if (k === last + 1 && x) out.at(-1).push([x, y], ...cross.slice(1));
    else out.push(cross);
    last = k;
  }
  return out;
}

/** Hops shorter than this drag the thread along the back. Longer ones cut it. */
export const HOP = 2.2;
export function count(job) {
  let stitches = 0, cuts = 0, thread = 0, last = null;
  for (const { paths } of job) {
    last = null;
    for (const p of paths) {
      if (last && gap(last, p[0]) > HOP) cuts++;
      if (last) thread += gap(last, p[0]);
      for (let i = 1; i < p.length; i++) thread += gap(p[i - 1], p[i]);
      stitches += p.length;
      last = p.at(-1);
    }
  }
  const changes = job.length - 1;
  // 700 stitches a minute, 6 seconds to cut and move, a minute and a half to change the reel by hand.
  return { stitches, cuts, changes, metres: (thread * CELL) / 10000, minutes: stitches / 700 + cuts / 10 + changes * 1.5 };
}

// ---- the file ----
const PLACES = [81, 27, 9, 3, 1];
const BITS = { x: [[2, 2, 2, 3], [1, 2, 1, 3], [0, 2, 0, 3], [1, 0, 1, 1], [0, 0, 0, 1]], y: [[2, 5, 2, 4], [1, 5, 1, 4], [0, 5, 0, 4], [1, 7, 1, 6], [0, 7, 0, 6]] };
/** One move in Tajima's three bytes: each way is written with threes, where a digit can be minus one. */
export function record(dx, dy, kind) {
  const b = [0, 0, 3];
  for (const [v, bits] of [[dx, BITS.x], [dy, BITS.y]]) {
    let left = v;
    PLACES.forEach((place, i) => {
      const most = (place - 1) / 2, [plus, pb, minus, mb] = bits[i];
      if (left > most) { left -= place; b[plus] |= 1 << pb; }
      else if (left < -most) { left += place; b[minus] |= 1 << mb; }
    });
    if (left) throw new RangeError(`${v} is too far for one move`);
  }
  if (kind === 'jump') b[2] |= 0x80;
  if (kind === 'stop') b[2] = 0xc3;
  return b;
}
/** Write a DST file, the kind nearly every embroidery machine can read. */
export function dst(job, across, down, name = 'STITCH') {
  const body = [];
  let x = 0, y = 0, records = 0, low = [0, 0], high = [0, 0];
  const place = ([i, j]) => [Math.round((i - across / 2) * CELL), Math.round((down / 2 - j) * CELL)];
  const go = ([tx, ty], kind) => {
    const steps = Math.max(1, Math.ceil(Math.max(Math.abs(tx - x), Math.abs(ty - y)) / 121)), sx = x, sy = y;
    for (let s = 1; s <= steps; s++) {
      const nx = Math.round(sx + ((tx - sx) * s) / steps), ny = Math.round(sy + ((ty - sy) * s) / steps);
      body.push(...record(nx - x, ny - y, s < steps ? 'jump' : kind));
      records++;
      [x, y] = [nx, ny];
    }
    low = [Math.min(low[0], x), Math.min(low[1], y)];
    high = [Math.max(high[0], x), Math.max(high[1], y)];
  };
  job.forEach(({ paths }, c) => {
    if (c) { body.push(...record(0, 0, 'stop')); records++; }
    paths.forEach((p, n) => {
      const far = n && gap(paths[n - 1].at(-1), p[0]) > HOP;
      // Three hops on the spot tell the machine to cut.
      if (far) for (const [dx, dy] of [[2, 2], [-4, -4], [2, 2]]) { body.push(...record(dx, dy, 'jump')); records++; }
      go(place(p[0]), 'jump');
      for (const dot of p) go(place(dot), 'stitch');
    });
  });
  const pad = (v, n) => String(v).padStart(n), sign = (v) => (v < 0 ? '-' : '+') + String(Math.abs(v)).padStart(5);
  const head = [`LA:${name.slice(0, 16).padEnd(16)}`, `ST:${pad(records, 7)}`, `CO:${pad(job.length - 1, 3)}`, `+X:${pad(high[0], 5)}`, `-X:${pad(-low[0], 5)}`, `+Y:${pad(high[1], 5)}`, `-Y:${pad(-low[1], 5)}`, `AX:${sign(x)}`, `AY:${sign(y)}`, 'MX:+    0', 'MY:+    0', 'PD:******'].join('\r') + '\r\x1a';
  const out = new Uint8Array(512 + body.length + 3).fill(32);
  out.set([...head].map((ch) => ch.charCodeAt(0)));
  out.set(body, 512);
  out.set([0, 0, 0xf3], 512 + body.length);
  return out;
}
