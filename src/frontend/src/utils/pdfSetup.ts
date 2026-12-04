import { pdfjs } from 'react-pdf';
import 'react-pdf/dist/Page/TextLayer.css';
import 'react-pdf/dist/Page/AnnotationLayer.css';

/**
 * PDF.js Security Configuration for On-Premises Deployment
 *
 * Uses local worker files to avoid CDN dependencies, ensuring:
 * - No external network requests for PDF processing
 * - Compatible with strict Content Security Policy (CSP)
 * - Offline operation capability
 * - High security environment compliance
 */

// Vite emits the worker of the installed pdfjs-dist as a local asset, so its version always matches react-pdf.
pdfjs.GlobalWorkerOptions.workerSrc = new URL('pdfjs-dist/build/pdf.worker.min.mjs', import.meta.url).toString();

export { pdfjs };
