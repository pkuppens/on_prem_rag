import { createRequire } from 'module';
import { dirname, join } from 'path';

/**
 * Locate pdf.worker.min.mjs of the pdfjs-dist version that react-pdf actually uses.
 * Resolving from react-pdf's own location works whether npm hoists pdfjs-dist
 * (react-pdf >= 10) or nests it under react-pdf/node_modules (react-pdf 9).
 */
export function resolvePdfWorkerSource() {
  const appRequire = createRequire(import.meta.url);
  const reactPdfRequire = createRequire(appRequire.resolve('react-pdf'));
  const pdfjsRoot = dirname(reactPdfRequire.resolve('pdfjs-dist/package.json'));
  return join(pdfjsRoot, 'build', 'pdf.worker.min.mjs');
}
