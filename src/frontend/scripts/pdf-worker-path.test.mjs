// Run with: npm run test:unit
// react-pdf 10+ no longer nests pdfjs-dist under react-pdf/node_modules; npm hoists it.
// The worker source must therefore be resolved via Node resolution, not a hardcoded path.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { existsSync, readFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import { dirname, join } from 'node:path';
import { resolvePdfWorkerSource } from './pdf-worker-path.js';

test('resolves an existing pdf.worker.min.mjs', () => {
  const source = resolvePdfWorkerSource();
  assert.ok(source.endsWith('pdf.worker.min.mjs'), source);
  assert.ok(existsSync(source), `worker file missing: ${source}`);
});

test('worker comes from the pdfjs-dist version react-pdf uses (API and worker versions must match)', () => {
  const reactPdfRequire = createRequire(createRequire(import.meta.url).resolve('react-pdf'));
  const pkgPath = reactPdfRequire.resolve('pdfjs-dist/package.json');
  const expected = JSON.parse(readFileSync(pkgPath, 'utf8')).version;
  assert.equal(resolvePdfWorkerSource(), join(dirname(pkgPath), 'build', 'pdf.worker.min.mjs'));
  assert.match(expected, /^\d+\.\d+\.\d+/);
});
