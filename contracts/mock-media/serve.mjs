#!/usr/bin/env node
// Static server for the mock media referenced by the contract's examples.
// No dependencies. Supports HTTP Range requests, which iOS needs to play MP4.
//
//   node mock-media/serve.mjs                         # http://127.0.0.1:4011
//   node mock-media/serve.mjs --host 0.0.0.0 --port 4011
import { createReadStream } from 'node:fs';
import { stat } from 'node:fs/promises';
import { createServer } from 'node:http';
import { extname, join, normalize, resolve, sep } from 'node:path';
import { fileURLToPath } from 'node:url';
import { parseArgs } from 'node:util';

const { values } = parseArgs({
  options: {
    host: { type: 'string', default: '127.0.0.1' },
    port: { type: 'string', default: '4011' },
  },
});

// Without a trailing separator, so the containment check below is exact.
const root = resolve(fileURLToPath(new URL('.', import.meta.url)));
const types = {
  '.mp4': 'video/mp4',
  '.mp3': 'audio/mpeg',
  '.jpg': 'image/jpeg',
  '.jpeg': 'image/jpeg',
  '.png': 'image/png',
};

function send(res, status, headers = {}) {
  res.writeHead(status, { 'Access-Control-Allow-Origin': '*', ...headers });
  res.end();
}

const server = createServer(async (req, res) => {
  if (req.method !== 'GET' && req.method !== 'HEAD') return send(res, 405, { Allow: 'GET, HEAD' });

  const pathname = decodeURIComponent(new URL(req.url ?? '/', 'http://localhost').pathname);
  const file = normalize(join(root, pathname));
  const type = types[extname(file).toLowerCase()];
  if (!file.startsWith(root + sep) || !type) return send(res, 404);

  let size;
  try {
    const info = await stat(file);
    if (!info.isFile()) return send(res, 404);
    size = info.size;
  } catch {
    return send(res, 404);
  }

  const headers = {
    'Access-Control-Allow-Origin': '*',
    'Accept-Ranges': 'bytes',
    'Content-Type': type,
    'Cache-Control': 'no-cache',
  };

  let start = 0;
  let end = size - 1;
  let status = 200;
  const range = req.headers.range && /^bytes=(\d*)-(\d*)$/.exec(req.headers.range);
  if (req.headers.range) {
    if (!range || (range[1] === '' && range[2] === '')) {
      return send(res, 416, { 'Content-Range': `bytes */${size}` });
    }
    if (range[1] === '') {
      start = Math.max(0, size - Number(range[2])); // suffix: last N bytes
    } else {
      start = Number(range[1]);
      if (range[2] !== '') end = Math.min(Number(range[2]), size - 1);
    }
    if (start > end || start >= size) {
      return send(res, 416, { 'Content-Range': `bytes */${size}` });
    }
    status = 206;
    headers['Content-Range'] = `bytes ${start}-${end}/${size}`;
  }

  res.writeHead(status, { ...headers, 'Content-Length': end - start + 1 });
  if (req.method === 'HEAD') return res.end();
  createReadStream(file, { start, end }).pipe(res);
});

server.listen(Number(values.port), values.host, () => {
  console.log(`Mock media on http://${values.host}:${values.port}`);
});
