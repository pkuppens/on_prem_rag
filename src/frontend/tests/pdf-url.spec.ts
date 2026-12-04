import { test, expect } from '@playwright/test';
import { minimalPdf } from './helpers/minimalPdf';

const contentUrl = (name: string) => `http://localhost:8000/api/v1/documents/${name}/content`;

test.describe('PDF URL Construction (mocked backend)', () => {
  test.beforeEach(async ({ page }) => {
    await page.routeWebSocket(/\/ws\/upload-progress/, () => {});
    await page.route('**/api/v1/documents/*/content', (route) =>
      route.fulfill({ status: 200, contentType: 'application/pdf', body: minimalPdf() }),
    );
  });

  test('should request the test PDF from the content endpoint', async ({ page }) => {
    const contentRequest = page.waitForRequest(contentUrl('2303.18223v16.pdf'));

    await page.goto('/?test=pdf');

    await contentRequest;
    await expect(page.locator('a[href*="api/v1/documents"]')).toHaveAttribute('href', contentUrl('2303.18223v16.pdf'));
  });

  test('should upload a PDF and then show it from its content URL', async ({ page }) => {
    await page.route('**/api/v1/documents', (route) =>
      route.fulfill({ status: 201, contentType: 'application/json', body: JSON.stringify({ status: 'uploaded' }) }),
    );
    await page.goto('/?test=pdf');
    const upload = page.waitForRequest((r) => r.method() === 'POST' && r.url().endsWith('/api/v1/documents'));
    const contentRequest = page.waitForRequest(contentUrl('uploaded.pdf'));

    await page
      .locator('input[type="file"]')
      .setInputFiles({ name: 'uploaded.pdf', mimeType: 'application/pdf', buffer: minimalPdf() });

    expect((await upload).headers()['content-type']).toContain('multipart/form-data');
    await contentRequest;
    await expect(page.locator('a[href*="api/v1/documents"]')).toHaveAttribute('href', contentUrl('uploaded.pdf'));
  });
});
