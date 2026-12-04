import { test, expect } from '@playwright/test';
import { minimalPdf } from './helpers/minimalPdf';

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
