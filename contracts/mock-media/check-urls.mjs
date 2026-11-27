#!/usr/bin/env node
// Fails if a mock-media URL in the given specs points at a file that doesn't exist.
//   node mock-media/check-urls.mjs openapi/platform-api.yaml
import { existsSync, readFileSync } from 'node:fs';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';

const ORIGIN = 'http://127.0.0.1:4011/';
const root = fileURLToPath(new URL('.', import.meta.url));

let checked = 0;
const missing = [];
for (const spec of process.argv.slice(2)) {
  const urls = readFileSync(spec, 'utf8').match(/http:\/\/127\.0\.0\.1:4011\/[^\s"']+/g) ?? [];
  for (const url of new Set(urls)) {
    checked += 1;
    if (!existsSync(join(root, url.slice(ORIGIN.length)))) missing.push(`${spec}: ${url}`);
  }
}

if (missing.length > 0) {
  console.error(`Missing mock media:\n  ${missing.join('\n  ')}`);
  process.exit(1);
}
console.log(`${checked} mock media URLs resolve to files in mock-media/.`);
