import { test, expect, type Page } from '@playwright/test';

const source = { document_name: 'leaflet.pdf', page_number: 2, similarity_score: 0.9, text_preview: 'One tablet daily.' };
const sse = (...events: object[]) => events.map((event) => `data: ${JSON.stringify(event)}\n\n`).join('');
const answer = (text: string) =>
  sse({ type: 'sources', sources: [source], chunks_retrieved: 1 }, { type: 'token', content: text }, { type: 'done' });

/** Serve the stream route with `replies` in turn and collect the request bodies. */
async function openChat(page: Page, ...replies: string[]) {
  const requests: { messages: { role: string; content: string }[]; params_name: string; strategy: string }[] = [];
  await page.route('**/api/v1/chat/stream', async (route) => {
    requests.push(route.request().postDataJSON());
    await route.fulfill({ status: 200, contentType: 'text/event-stream', body: replies.shift() ?? '' });
  });
  await page.goto('http://localhost:5173/');
  await page.getByRole('button', { name: 'Chat', exact: true }).click();
  return requests;
}

async function say(page: Page, text: string) {
  await page.getByLabel('Message').fill(text);
  await page.getByRole('button', { name: 'Send' }).click();
}

test.describe('Chat', () => {
  // requirement: question-answering / Follow-up question in the frontend
  test('a follow-up carries the earlier messages and shows sources', async ({ page }) => {
    const requests = await openChat(page, answer('One tablet.'), answer('With water.'));

    await say(page, 'What is the dose?');
    await expect(page.getByText('One tablet.', { exact: true })).toBeVisible();
    await say(page, 'How do I take it?');

    await expect(page.getByText('With water.', { exact: true })).toBeVisible();
    await expect(page.getByText('[1] leaflet.pdf, page 2').first()).toBeVisible();
    expect(requests[1].messages).toEqual([
      { role: 'user', content: 'What is the dose?' },
      { role: 'assistant', content: 'One tablet.' },
      { role: 'user', content: 'How do I take it?' },
    ]);
    expect(requests[1]).toMatchObject({ params_name: 'fast', strategy: 'hybrid' });
  });

  // requirement: question-answering / New conversation
  test('a new conversation sends no earlier messages', async ({ page }) => {
    const requests = await openChat(page, answer('One tablet.'), answer('Hello.'));

    await say(page, 'What is the dose?');
    await expect(page.getByText('One tablet.', { exact: true })).toBeVisible();
    await page.getByRole('button', { name: 'New conversation' }).click();
    await say(page, 'Hi');

    await expect(page.getByText('Hello.', { exact: true })).toBeVisible();
    expect(requests[1].messages).toEqual([{ role: 'user', content: 'Hi' }]);
  });

  // requirement: question-answering / Stream error
  test('an error event shows a message and the user can send again', async ({ page }) => {
    const failed = sse({ type: 'error', content: 'Error during chat.' }, { type: 'done' });
    const requests = await openChat(page, failed, answer('One tablet.'));

    await say(page, 'What is the dose?');
    await expect(page.getByRole('alert').filter({ hasText: 'Error during chat.' })).toBeVisible();
    await expect(page.getByLabel('Message')).toHaveValue('What is the dose?');
    await page.getByRole('button', { name: 'Send' }).click();

    await expect(page.getByText('One tablet.', { exact: true })).toBeVisible();
    expect(requests[1].messages).toHaveLength(1);
  });
});
