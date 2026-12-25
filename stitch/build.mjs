// Pack the page into one file that opens anywhere: node stitch/build.mjs
import { readFileSync, writeFileSync } from 'node:fs';

const at = (name) => new URL(name, import.meta.url);
const text = (name) => readFileSync(at(name), 'utf8').replaceAll('\r\n', '\n');
const base64 = (name) => readFileSync(at(name)).toString('base64');

let page = text('page/source.html');
for (const [key, value] of Object.entries({
  '@@SHOW@@': base64('page/Pixelify.woff2'),
  '@@TEXT@@': base64('page/Hind500.woff2'),
  '@@BOLD@@': base64('page/Hind700.woff2'),
  '@@DATA@@': JSON.stringify({
    threads: JSON.parse(text('threads.json')),
    photos: Object.fromEntries(['plate', 'vase', 'flask', 'picture'].map((name) => [name, base64(`page/photos/${name}.webp`)])),
  }),
  '@@CODE@@': (text('stitch.js') + text('page/page.js')).replace(/^export /gm, ''),
}))
  page = page.replace(key, () => value);
writeFileSync(at('index.html'), page);
