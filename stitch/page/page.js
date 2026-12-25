const $ = (id) => document.getElementById(id);
const THREADS = DATA.threads, HEX = THREADS.map((t) => t[2]);
const calm = matchMedia('(prefers-reduced-motion: reduce)').matches;
const count_ = (n) => Math.round(n).toLocaleString('en-CA');
const time = (m) => (m < 60 ? `${Math.round(m)} min` : `${Math.floor(m / 60)} h ${String(Math.round(m % 60)).padStart(2, '0')}`);

const NAMES = { plate: 'Striped bowl', vase: 'Green vase', flask: 'Blue flask', picture: 'Painted bowl' };
let name = 'plate', photo = null, small = null, grid = null, across = 90, down = 0, job = [], chosen = [], moving = 0;

const shade = (hex, by) => `rgb(${[1, 3, 5].map((i) => {
  const v = parseInt(hex.slice(i, i + 2), 16);
  return Math.round(by < 0 ? v * (1 + by) : v + (255 - v) * by);
}).join(' ')})`;

async function open(url) {
  const image = new Image();
  image.src = url;
  await image.decode();
  const most = 900, by = Math.min(1, most / Math.max(image.naturalWidth, image.naturalHeight));
  const canvas = Object.assign(document.createElement('canvas'), { width: Math.round(image.naturalWidth * by), height: Math.round(image.naturalHeight * by) }), pen = canvas.getContext('2d');
  pen.fillStyle = '#fff';
  pen.fillRect(0, 0, canvas.width, canvas.height);
  pen.drawImage(image, 0, 0, canvas.width, canvas.height);
  photo = pen.getImageData(0, 0, canvas.width, canvas.height);
}

function design() {
  across = +$('across').value;
  // A tall photo gets narrower, so it still fits in a hoop.
  if (photo.height > photo.width * 1.1) across = Math.round((across * photo.width) / photo.height);
  $('acrosso').value = across;
  $('manyo').value = $('many').value;
  small = shrink(photo, across);
  small.cells = bolder(small.cells, 1.35);
  down = small.down;
  const bare = $('bare').checked ? background(small) : new Uint8Array(small.cells.length);
  const inside = small.cells.filter((_, i) => !bare[i]);
  if (inside.length < 30) bare.fill(0);
  chosen = pickThreads(inside.length < 30 ? small.cells : inside, HEX, +$('many').value);
  const raw = assign(small, HEX, chosen, $('mix').checked ? 0.85 : 0);
  bare.forEach((b, i) => b && (raw[i] = -1));
  grid = tidy(raw, across, $('mix').checked ? 1 : 3);
  job = plan(grid, across);
  facts();
  reels(inside.length < 30 ? small.cells : inside);
  compare();
  sew(false);
}

// ---- the cloth ----
let unit = 8;
function weave() {
  const canvas = $('cloth'), edge = 5;
  unit = Math.max(6, Math.floor(1000 / (across + 2 * edge)));
  canvas.width = (across + 2 * edge) * unit;
  canvas.height = (down + 2 * edge) * unit;
  const pen = canvas.getContext('2d');
  pen.fillStyle = '#fbfaf6';
  pen.fillRect(0, 0, canvas.width, canvas.height);
  pen.fillStyle = '#d9d6cb';
  for (let y = 0; y <= down + 2 * edge; y++) for (let x = 0; x <= across + 2 * edge; x++) pen.fillRect(x * unit - 1, y * unit - 1, 2, 2);
  pen.translate(edge * unit, edge * unit);
  pen.lineCap = 'round';
  canvas.setAttribute('aria-label', `${NAMES[name] ?? 'Your photo'} in cross-stitch, ${across} by ${down} crosses`);
  return pen;
}
function stitch(pen, [x0, y0], [x1, y1], hex) {
  if (Math.hypot(x1 - x0, y1 - y0) > 1.6) return;
  // Pull the ends in, so each line looks like it goes down a hole.
  const a = 0.1, u = unit, p = [(x0 + (x1 - x0) * a) * u, (y0 + (y1 - y0) * a) * u], q = [(x1 - (x1 - x0) * a) * u, (y1 - (y1 - y0) * a) * u];
  for (const [colour, wide, off] of [[shade(hex, -0.42), 0.5, 0.05], [hex, 0.4, 0], [shade(hex, 0.3), 0.12, -0.07]]) {
    pen.strokeStyle = colour;
    pen.lineWidth = wide * u;
    pen.beginPath();
    pen.moveTo(p[0] + off * u, p[1] + off * u);
    pen.lineTo(q[0] + off * u, q[1] + off * u);
    pen.stroke();
  }
}
function sew(slowly) {
  const pen = weave(), turn = ++moving, all = job.flatMap(({ thread, paths }) => paths.flatMap((p) => p.slice(1).map((q, i) => [p[i], q, HEX[thread]])));
  if (!slowly) { for (const s of all) stitch(pen, ...s); return; }
  let at = 0;
  const step = Math.ceil(all.length / 700);
  (function go() {
    if (turn !== moving) return;
    for (const end = Math.min(all.length, at + step); at < end; at++) stitch(pen, ...all[at]);
    if (at < all.length) requestAnimationFrame(go);
  })();
}

// ---- what it takes ----
function facts() {
  const n = count(job), old = count(plan(grid, across, false));
  $('facts').innerHTML = [
    [`${((across * CELL) / 100).toFixed(0)} × ${((down * CELL) / 100).toFixed(0)} cm`, 'when it’s done'],
    [count_(n.stitches), 'times the needle goes down'],
    [count_(n.metres), 'metres of thread'],
    [count_(n.cuts), `cuts, not ${count_(old.cuts)}`],
    [time(n.minutes), `at the machine, not ${time(old.minutes)}`],
  ].map(([a, b]) => `<div><b>${a}</b>${b}</div>`).join('');
}
const reel = (hex) => `<svg viewBox="0 0 52 60" aria-hidden="true"><path d="M6 4h40v8H6zM6 48h40v8H6z" fill="#c98f4c" stroke="#14213a" stroke-width="3" stroke-linejoin="round"/><path d="M11 12h30v36H11z" fill="${hex}" stroke="#14213a" stroke-width="3"/><path d="M12 19l28-3M12 26l28-3M12 33l28-3M12 40l28-3M12 47l28-3" stroke="${shade(hex, -0.3)}" stroke-width="2"/></svg>`;
function reels(cells) {
  $('reelsh').textContent = `${job.length} reels out of 78`;
  $('list').innerHTML = job.map((part) => {
    const { metres } = count([part]), [code, title, hex] = THREADS[part.thread];
    return `<li>${reel(hex)}<span><b>${title}</b>Janome ${code}<br>${metres < 1 ? 'under 1 m' : `${metres.toFixed(0)} m`}</span></li>`;
  }).join('');
  // How close the best set gets, for every number of reels.
  const shades = HEX.map((h) => lab(light(h))), some = cells.filter((_, i) => i % Math.ceil(cells.length / 500) === 0), looks = some.map(lab);
  const miss = [1, 2, 3, 4, 6, 8, 10, 12, 14, 16, 20, 24].map((n) => {
    const set = pickThreads(some, HEX, n).map((t) => shades[t]);
    return [n, looks.reduce((s, l) => s + Math.min(...set.map((c) => Math.hypot(l[0] - c[0], l[1] - c[1], l[2] - c[2]))), 0) / looks.length];
  });
  const top = Math.ceil(miss[0][1] / 10) * 10, x = (n) => 60 + ((n - 1) / 23) * 840, y = (m) => 262 - (m / top) * 232, mine = +$('many').value;
  const here = miss.reduce((a, b) => (Math.abs(b[0] - mine) < Math.abs(a[0] - mine) ? b : a));
  $('enough').innerHTML = [0, top / 2, top].map((m) => `<path d="M60 ${y(m)}H900" stroke="#14213a" stroke-opacity=".2" stroke-width="2"/><text x="48" y="${y(m) + 6}" text-anchor="end">${m}</text>`).join('') +
    `<path d="M${miss.map(([n, m]) => `${x(n).toFixed(1)} ${y(m).toFixed(1)}`).join('L')}" fill="none" stroke="#28497f" stroke-width="7" stroke-linejoin="round" stroke-linecap="round"/>` +
    miss.map(([n, m]) => `<path d="M${x(n) - 8} ${y(m) - 8}l16 16m0-16l-16 16" stroke="${n === here[0] ? '#d61f33' : '#28497f'}" stroke-width="${n === here[0] ? 8 : 6}" stroke-linecap="round"/>`).join('') +
    [1, 4, 8, 12, 16, 20, 24].map((n) => `<text x="${x(n)}" y="290" text-anchor="middle">${n}</text>`).join('') + '<text x="480" y="322" text-anchor="middle">Reels of thread</text>';
  const at = (n) => miss.find(([k]) => k === n)[1];
  $('enough').setAttribute('aria-label', `How far the average colour is off: ${at(1).toFixed(0)} with one reel, ${at(4).toFixed(0)} with 4, ${at(12).toFixed(0)} with 12 and ${at(24).toFixed(0)} with 24`);
  $('enoughp').textContent = `How far off the average colour is, for every number of reels. Four reels get it from ${at(1).toFixed(0)} down to ${at(4).toFixed(0)}. Going from 12 to 24 only gets from ${at(12).toFixed(1)} to ${at(24).toFixed(1)}, and that’s twelve more stops to change the thread.`;
}

// ---- the needle's way round ----
function compare() {
  // The busiest 28 by 20 patch, and the thread there with the most to sew.
  const wide = Math.min(28, across), tall = Math.min(20, down);
  let best = [0, 0, 0, -1];
  for (let y = 0; y + tall <= down; y += 4) for (let x = 0; x + wide <= across; x += 4) {
    const tally = new Map();
    for (let j = 0; j < tall; j++) for (let i = 0; i < wide; i++) { const t = grid[(y + j) * across + x + i]; if (t >= 0) tally.set(t, (tally.get(t) ?? 0) + 1); }
    for (const [t, n] of tally) { const worth = Math.min(n, 150) + tally.size * 6; if (worth > best[0]) best = [worth, x, y, t]; }
  }
  const [, x0, y0, thread] = best, mine = [];
  for (let j = 0; j < tall; j++) for (let i = 0; i < wide; i++) if (grid[(y0 + j) * across + x0 + i] === thread) mine.push(j * wide + i);
  const hex = lab(light(HEX[thread]))[0] > 70 ? shade(HEX[thread], -0.3) : HEX[thread], ways = { dull: likeAPrinter(mine, wide), smart: chain(trails(mine, wide)) };
  for (const [id, paths] of Object.entries(ways)) {
    const canvas = $(id), pen = canvas.getContext('2d'), u = Math.min(canvas.width / (wide + 2), canvas.height / (tall + 2));
    pen.setTransform(1, 0, 0, 1, 0, 0);
    pen.clearRect(0, 0, canvas.width, canvas.height);
    pen.translate((canvas.width - wide * u) / 2, (canvas.height - tall * u) / 2);
    pen.lineCap = 'round';
    pen.strokeStyle = shade(hex, 0.25);
    pen.lineWidth = u * 0.24;
    for (const p of paths) { pen.beginPath(); p.forEach(([x, y], i) => pen[i ? 'lineTo' : 'moveTo'](x * u, y * u)); pen.stroke(); }
    pen.strokeStyle = '#d61f33';
    pen.lineWidth = u * 0.17;
    let cuts = 0;
    paths.forEach((p, i) => {
      if (!i || gap(paths[i - 1].at(-1), p[0]) <= HOP) return;
      const [a, b] = [paths[i - 1].at(-1), p[0]];
      cuts++;
      pen.setLineDash([u * 0.35, u * 0.35]);
      pen.beginPath(); pen.moveTo(a[0] * u, a[1] * u); pen.lineTo(b[0] * u, b[1] * u); pen.stroke();
      pen.setLineDash([]);
      pen.beginPath(); pen.arc(a[0] * u, a[1] * u, u * 0.28, 0, 7); pen.fillStyle = '#d61f33'; pen.fill();
    });
    canvas.setAttribute('role', 'img');
    canvas.setAttribute('aria-label', `One patch in ${THREADS[thread][1]}, with ${cuts} cuts`);
    $(`${id}p`).textContent = `${cuts === 1 ? '1 cut' : `${cuts || 'No'} cuts`} in this patch of ${THREADS[thread][1].toLowerCase()}.`;
  }
}

// ---- things to take away ----
function save(data, type, file) {
  const url = URL.createObjectURL(new Blob([data], { type })), a = Object.assign(document.createElement('a'), { href: url, download: file });
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 5000);
}
$('file').addEventListener('click', () => save(dst(job, across, down, name.toUpperCase()), 'application/octet-stream', `${name}.dst`));
const MARKS = '■●▲◆★♥✚✖♣♠○△◇☆♡□▼◀▶◐◑◒◓♦';
$('chart').addEventListener('click', () => {
  const u = 12, foot = 60 + Math.ceil(job.length / 3) * 26, mark = new Map(job.map(({ thread }, i) => [thread, MARKS[i]])), dark = (hex) => lab(light(hex))[0] < 55;
  const cells = [...grid].map((t, k) => (t < 0 ? '' : `<rect x="${(k % across) * u}" y="${Math.floor(k / across) * u}" width="${u}" height="${u}" fill="${HEX[t]}"/><text x="${(k % across) * u + u / 2}" y="${Math.floor(k / across) * u + u * 0.78}" fill="${dark(HEX[t]) ? '#fff' : '#000'}">${mark.get(t)}</text>`)).join('');
  const lines = [...Array(across + 1).keys()].map((x) => `<path d="M${x * u} 0V${down * u}" stroke-width="${x % 10 ? 0.4 : 1.6}"/>`).join('') + [...Array(down + 1).keys()].map((y) => `<path d="M0 ${y * u}H${across * u}" stroke-width="${y % 10 ? 0.4 : 1.6}"/>`).join('');
  const key = job.map(({ thread, crosses }, i) => `<g transform="translate(${(i % 3) * (across * u) / 3} ${down * u + 34 + Math.floor(i / 3) * 26})"><rect width="18" height="18" fill="${HEX[thread]}" stroke="#000"/><text x="9" y="14" fill="${dark(HEX[thread]) ? '#fff' : '#000'}">${mark.get(thread)}</text><text x="26" y="14" text-anchor="start" font-size="13">${THREADS[thread][0]} ${THREADS[thread][1]}, ${crosses} crosses</text></g>`).join('');
  save(`<svg xmlns="http://www.w3.org/2000/svg" viewBox="-20 -20 ${across * u + 40} ${down * u + foot + 20}" font-family="sans-serif" font-size="10" text-anchor="middle"><rect x="-20" y="-20" width="100%" height="100%" fill="#fff"/>${cells}<g stroke="#000" fill="none">${lines}</g>${key}</svg>`, 'image/svg+xml', `${name}-chart.svg`);
});

$('photos').innerHTML = Object.entries(DATA.photos).map(([id, data]) => `<button data-photo="${id}" aria-label="${NAMES[id]}"><img src="data:image/webp;base64,${data}" alt=""></button>`).join('');
const press = () => document.querySelectorAll('[data-photo]').forEach((b) => b.setAttribute('aria-pressed', b.dataset.photo === name));
$('photos').addEventListener('click', async (e) => {
  const b = e.target.closest('button');
  if (!b) return;
  name = b.dataset.photo;
  press();
  await open(`data:image/webp;base64,${DATA.photos[name]}`);
  design();
  if (!calm) sew(true);
});
$('own').addEventListener('change', async () => {
  const [mine] = $('own').files;
  if (!mine) return;
  const url = URL.createObjectURL(mine);
  try {
    await open(url);
    name = 'mine';
    press();
    design();
  } catch {
    document.querySelector('.own').firstChild.textContent = 'That isn’t a picture. Try another';
  }
  URL.revokeObjectURL(url);
  $('own').value = '';
});
let later;
for (const id of ['across', 'many', 'bare', 'mix']) $(id).addEventListener('input', () => {
  $('manyo').value = $('many').value;
  clearTimeout(later);
  later = setTimeout(design, 60);
});
$('sew').addEventListener('click', () => sew(true));

press();
await open(`data:image/webp;base64,${DATA.photos[name]}`);
design();
document.body.dataset.ready = 'yes';
if (!calm) sew(true);
