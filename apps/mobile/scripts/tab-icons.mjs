// Draws the tab bar's icons as PNGs (the native tab bar can't draw our SVG icons).
// Run after changing an icon in src/components/icons/Icon.tsx:
//   node scripts/tab-icons.mjs        (needs rsvg-convert, e.g. `brew install librsvg`)
// Black on transparent: the system tints them. Each tab has a line icon and a filled one for
// when it is selected, at 1x, 2x and 3x, in assets/tabs/.
import { execFileSync } from 'node:child_process';
import { mkdirSync, readFileSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';

const root = fileURLToPath(new URL('..', import.meta.url));
const source = readFileSync(join(root, 'src/components/icons/Icon.tsx'), 'utf8');

/** The object literal that follows `marker`, up to its closing `};` / `} as const;`. */
function literal(marker) {
  const start = source.indexOf(marker);
  if (start < 0) throw new Error(`no ${marker} in Icon.tsx`);
  const open = source.indexOf('{', source.indexOf('=', start));
  let depth = 0;
  for (let i = open; i < source.length; i++) {
    if (source[i] === '{') depth++;
    if (source[i] === '}' && --depth === 0)
      return new Function(`return (${source.slice(open, i + 1)})`)();
  }
  throw new Error(`unterminated ${marker}`);
}
const paths = literal('export const ICON_PATHS');
const solids = literal('export const ICON_SOLIDS');
const circles = literal('const ICON_CIRCLES');

const TABS = {
  home: 'home',
  explore: 'explore',
  genial: 'genial',
  activity: 'activity',
  user: 'user',
};
const FILLED = new Set(['home', 'activity', 'user']);
const SIZE = 28; // points

function svg(name, selected) {
  const fill = selected && FILLED.has(name) ? '#000' : 'none';
  const stroke = selected ? 2.5 : 2;
  const d = (paths[name] ?? []).map((p) => `<path d="${p}"/>`).join('');
  const c = (circles[name] ?? [])
    .map(([cx, cy, r]) => `<circle cx="${cx}" cy="${cy}" r="${r}"/>`)
    .join('');
  const s = (solids[name] ?? [])
    .map((p) => `<path d="${p}" fill="#000" fill-rule="evenodd" stroke="none"/>`)
    .join('');
  return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" width="${SIZE}" height="${SIZE}"><g fill="${fill}" stroke="#000" stroke-width="${stroke}" stroke-linecap="round" stroke-linejoin="round">${d}${c}</g>${s}</svg>`;
}

const out = join(root, 'assets/tabs');
mkdirSync(out, { recursive: true });
for (const [tab, icon] of Object.entries(TABS)) {
  for (const selected of [false, true]) {
    const base = `${tab}${selected ? '-selected' : ''}`;
    const file = join(tmpdir(), `${base}.svg`);
    writeFileSync(file, svg(icon, selected));
    for (const scale of [1, 2, 3]) {
      const name = scale === 1 ? `${base}.png` : `${base}@${scale}x.png`;
      execFileSync('rsvg-convert', [
        '-w',
        String(SIZE * scale),
        '-h',
        String(SIZE * scale),
        '-o',
        join(out, name),
        file,
      ]);
    }
  }
}
console.log(`Wrote ${Object.keys(TABS).length * 2 * 3} icons to assets/tabs/`);
