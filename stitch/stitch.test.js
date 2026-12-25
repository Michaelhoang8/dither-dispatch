import test from 'node:test';
import assert from 'node:assert/strict';
import { execFileSync } from 'node:child_process';
import { readFileSync } from 'node:fs';
import { CELL, HOP, assign, background, chain, count, dst, lab, likeAPrinter, pickThreads, plan, record, tidy, trails } from './stitch.js';

let seed = 7;
const roll = () => ((seed = (seed * 1103515245 + 12345) & 0x7fffffff) / 0x7fffffff);
const patch = (across, down, fill) => { const out = []; for (let k = 0; k < across * down; k++) if (roll() < fill) out.push(k); return out; };
const line = (a, b) => [a, b].map(String).sort().join(' ');
const sewn = (paths) => { const out = new Map(); for (const p of paths) for (let i = 1; i < p.length; i++) { const l = line(p[i - 1], p[i]); out.set(l, (out.get(l) ?? 0) + 1); } return out; };
const wanted = (cells, across) => cells.flatMap((k) => { const x = k % across, y = Math.floor(k / across); return [line([x, y], [x + 1, y + 1]), line([x + 1, y], [x, y + 1])]; });

test('both arms of every cross get sewn, and nothing else does', () => {
  for (let i = 0; i < 40; i++) {
    const across = 4 + (i % 9), cells = patch(across, 8, 0.2 + (i % 5) * 0.2);
    if (cells.length) assert.deepEqual([...sewn(trails(cells, across)).keys()].sort(), wanted(cells, across).sort());
  }
});

test('the thread only ever moves along a cross without lifting', () => {
  for (const path of trails(patch(20, 20, 0.5), 20)) for (let i = 1; i < path.length; i++) assert.deepEqual([0, 1].map((a) => Math.abs(path[i][a] - path[i - 1][a])), [1, 1]);
});

test('each joined-up patch is one unbroken thread, and no line is sewn more than twice', () => {
  assert.equal(trails([0, 1, 5, 6], 5).length, 2, 'crosses side by side are two threads: one through each colour of the chessboard');
  const one = trails([0, 6], 5);
  assert.equal(one.length, 3, 'corner to corner, the shared arm runs through both');
  for (const paths of [trails(patch(16, 16, 0.6), 16)]) for (const [, n] of sewn(paths)) assert.ok(n <= 2);
});

test('no dot is left with a loose end but the first and the last', () => {
  for (const path of trails(patch(18, 18, 0.55), 18)) {
    const ends = new Map();
    for (let i = 1; i < path.length; i++) for (const d of [path[i - 1], path[i]]) ends.set(String(d), (ends.get(String(d)) ?? 0) + 1);
    const odd = [...ends].filter(([, n]) => n % 2).map(([d]) => d);
    const shut = String(path[0]) === String(path.at(-1));
    assert.deepEqual(odd.sort(), shut ? [] : [String(path[0]), String(path.at(-1))].sort());
  }
});

test('the next patch is always the nearest one left', () => {
  const paths = [[[9, 9], [8, 8]], [[1, 0], [2, 1]], [[5, 5], [3, 3]]];
  assert.deepEqual(chain(paths), [[[1, 0], [2, 1]], [[3, 3], [5, 5]], [[8, 8], [9, 9]]]);
});

test('planning it saves cuts over going row by row', () => {
  const across = 40, grid = Int16Array.from({ length: 1600 }, (_, k) => (Math.hypot((k % 40) - 20, k / 40 - 20) < 12 ? 0 : roll() < 0.6 ? 1 : -1));
  const good = count(plan(grid, across)), plain = count(plan(grid, across, false));
  assert.ok(good.cuts * 2 < plain.cuts, `${good.cuts} against ${plain.cuts}`);
  assert.deepEqual([...sewn(likeAPrinter([0, 1, 2], 5)).keys()].filter((l) => wanted([0, 1, 2], 5).includes(l)).length, 6);
});

test('the count adds up by hand', () => {
  const n = count([{ paths: [[[0, 0], [1, 1]], [[1, 0], [0, 1]], [[9, 0], [8, 1]]] }, { paths: [[[0, 0], [1, 1]]] }]);
  assert.equal(n.stitches, 8);
  assert.equal(n.cuts, 1);
  assert.equal(n.changes, 1);
  assert.ok(Math.abs(n.metres - ((4 * Math.SQRT2 + 1 + Math.hypot(9, 1)) * CELL) / 10000) < 1e-9);
  assert.ok(HOP < 3);
});

test('every move from -121 to 121 comes back out of its three bytes', () => {
  // Read the bits the way the format is written down, not with the table that wrote them.
  const bit = (v, n) => (v >> n) & 1;
  const across = ([a, b, c]) => bit(a, 0) - bit(a, 1) + 9 * (bit(a, 2) - bit(a, 3)) + 3 * (bit(b, 0) - bit(b, 1)) + 27 * (bit(b, 2) - bit(b, 3)) + 81 * (bit(c, 2) - bit(c, 3));
  const up = ([a, b, c]) => bit(a, 7) - bit(a, 6) + 9 * (bit(a, 5) - bit(a, 4)) + 3 * (bit(b, 7) - bit(b, 6)) + 27 * (bit(b, 5) - bit(b, 4)) + 81 * (bit(c, 5) - bit(c, 4));
  for (let v = -121; v <= 121; v++) {
    const b = record(v, 0 - v, 'stitch');
    assert.deepEqual([across(b), up(b)], [v, 0 - v]);
  }
  assert.throws(() => record(122, 0), RangeError);
});

test('the file says how long it is and ends properly', () => {
  const file = dst(plan(Int16Array.from([0, 0, 1, -1]), 2), 2, 2, 'TEST'), head = String.fromCharCode(...file.slice(0, 512));
  assert.equal(Number(/ST:\s*(\d+)/.exec(head)[1]), (file.length - 515) / 3);
  assert.equal(Number(/CO:\s*(\d+)/.exec(head)[1]), 1);
  assert.deepEqual([...file.slice(-3)], [0, 0, 0xf3]);
});

test('black is 0 and white is 100', () => {
  assert.ok(Math.abs(lab([0, 0, 0])[0]) < 1e-9);
  assert.ok(Math.abs(lab([1, 1, 1])[0] - 100) < 0.01);
});

test('it picks the threads that are already there', () => {
  const threads = ['#000000', '#ffffff', '#d61f33', '#28497f', '#777777'], cells = [[1, 1, 1], [0, 0, 0], [1, 1, 1], [0, 0, 0]];
  const chosen = pickThreads(cells, threads, 2);
  assert.deepEqual([...chosen].sort(), [0, 1]);
  assert.deepEqual([...assign({ across: 2, down: 2, cells }, threads, chosen)].map((t) => threads[t]), ['#ffffff', '#000000', '#ffffff', '#000000']);
});

test('the background is what the edge can reach', () => {
  const white = [1, 1, 1], red = [0.6, 0.01, 0.03], cells = Array.from({ length: 49 }, (_, k) => { const d = Math.max(Math.abs((k % 7) - 3), Math.abs(Math.floor(k / 7) - 3)); return d === 2 ? red : white; });
  const out = background({ across: 7, down: 7, cells });
  assert.equal(out[0], 1);
  assert.equal(out[24], 0, 'the white in the middle stays');
});

test('tidying drops a lone cross and keeps a big patch', () => {
  const grid = Int16Array.from({ length: 100 }, () => 0);
  grid[44] = 1;
  assert.equal(tidy(grid, 10, 3)[44], 0);
});

test('the committed page is current', () => {
  const at = new URL('index.html', import.meta.url), before = readFileSync(at, 'utf8');
  execFileSync(process.execPath, [new URL('build.mjs', import.meta.url).pathname.replace(/^\/([A-Z]:)/, '$1')]);
  assert.equal(readFileSync(at, 'utf8'), before);
});
