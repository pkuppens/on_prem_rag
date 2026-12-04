import { test, expect, type Page } from '@playwright/test';

// The module reads `import.meta.env`, which only Vite provides, so it is evaluated in the browser.
const API_MODULE = '/src/config/api.ts';

async function loadApiConfig(page: Page) {
  await page.goto('/');
  return page.evaluate(async (modulePath) => {
    const { apiUrls, apiConfig } = await import(/* @vite-ignore */ modulePath);
    return {
      config: { ...apiConfig },
      file: apiUrls.file('test.pdf') as string,
      upload: apiUrls.upload('fast') as string,
      query: apiUrls.query() as string,
      progressSocket: apiUrls.uploadProgressWebSocket() as string,
      fileWithSpaces: apiUrls.file('my document.pdf') as string,
      uploadWithAmpersand: apiUrls.upload('fast&reliable') as string,
    };
  }, API_MODULE);
}

test.describe('API Configuration', () => {
  test('should construct correct URLs in development', async ({ page }) => {
    const urls = await loadApiConfig(page);

    expect(urls.file).toBe('http://localhost:8000/api/v1/documents/test.pdf/content');
    expect(urls.upload).toBe('http://localhost:8000/api/v1/documents?params_name=fast');
    expect(urls.query).toBe('http://localhost:8000/api/v1/retrieval/chunks');
    expect(urls.progressSocket).toBe('ws://localhost:8000/ws/upload-progress');
  });

  test('should have correct configuration in development', async ({ page }) => {
    const { config } = await loadApiConfig(page);

    expect(config).toMatchObject({
      baseUrl: 'http://localhost:8000',
      websocketUrl: 'ws://localhost:8000',
      timeout: 30000,
      debug: true,
    });
  });

  test('should handle URL encoding correctly', async ({ page }) => {
    const urls = await loadApiConfig(page);

    expect(urls.fileWithSpaces).toBe('http://localhost:8000/api/v1/documents/my%20document.pdf/content');
    expect(urls.uploadWithAmpersand).toBe('http://localhost:8000/api/v1/documents?params_name=fast%26reliable');
  });
});
