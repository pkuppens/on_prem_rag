import { test, expect } from '@playwright/test';

/** Smallest valid single-page PDF containing the text "Hello". */
function minimalPdf(): Buffer {
  const objs = [
    '<< /Type /Catalog /Pages 2 0 R >>',
    '<< /Type /Pages /Kids [3 0 R] /Count 1 >>',
    '<< /Type /Page /Parent 2 0 R /MediaBox [0 0 200 100] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>',
    '', // content stream, filled below
    '<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>',
  ];
  const stream = 'BT /F1 24 Tf 20 40 Td (Hello) Tj ET';
  objs[3] = `<< /Length ${stream.length} >>\nstream\n${stream}\nendstream`;
  let out = '%PDF-1.4\n';
  const offsets: number[] = [];
  objs.forEach((o, i) => {
    offsets.push(out.length);
    out += `${i + 1} 0 obj\n${o}\nendobj\n`;
  });
  const xref = out.length;
  out += `xref\n0 ${objs.length + 1}\n0000000000 65535 f \n`;
  offsets.forEach((o) => (out += `${String(o).padStart(10, '0')} 00000 n \n`));
  out += `trailer\n<< /Size ${objs.length + 1} /Root 1 0 R >>\nstartxref\n${xref}\n%%EOF`;
  return Buffer.from(out, 'latin1');
}

test.describe('react-pdf rendering (guards react-pdf major upgrades)', () => {
  test('renders a PDF page to a canvas using the local worker', async ({ page }) => {
    const consoleErrors: string[] = [];
    page.on('console', (m) => m.type() === 'error' && consoleErrors.push(m.text()));

    await page.route('**/api/v1/documents/**/content', (route) =>
      route.fulfill({ status: 200, contentType: 'application/pdf', body: minimalPdf() }),
    );

    const workerResponse = page.waitForResponse((r) => /pdf\.worker\.min[^/]*\.mjs/.test(r.url()));
    await page.goto('/?test=pdf');

    expect((await workerResponse).status()).toBe(200);
    await expect(page.locator('canvas').first()).toBeVisible({ timeout: 15000 });
    await expect(page.getByText('Failed to load PDF document')).toHaveCount(0);
    expect(consoleErrors.filter((e) => /worker|pdfjs|react-pdf/i.test(e))).toEqual([]);
  });

  test('shows the Document error fallback for an invalid PDF (not an uncaught Suspense error)', async ({ page }) => {
    await page.route('**/api/v1/documents/**/content', (route) =>
      route.fulfill({ status: 200, contentType: 'application/pdf', body: 'not a pdf' }),
    );
    await page.goto('/?test=pdf');
    await expect(page.getByText('Failed to load PDF document')).toBeVisible({ timeout: 15000 });
  });
});
