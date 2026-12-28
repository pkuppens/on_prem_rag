import { useRef, useState } from 'react';
import { apiUrls } from '../config/api';
import { authHeaders, UNAUTHORIZED_EVENT } from '../utils/session';

export interface ChatSource {
  document_name: string;
  page_number: number | string;
  similarity_score: number;
  text_preview: string;
}

export interface ChatMessage {
  role: 'user' | 'assistant';
  content: string;
  sources?: ChatSource[];
}

interface StreamEvent {
  type: 'sources' | 'token' | 'answer' | 'error' | 'done';
  content?: string;
  sources?: ChatSource[];
}

/** The `data:` events of a server-sent event stream. */
async function* readEvents(body: ReadableStream<Uint8Array>): AsyncGenerator<StreamEvent> {
  const reader = body.getReader();
  const decoder = new TextDecoder();
  let buffer = '';
  for (;;) {
    const { done, value } = await reader.read();
    if (done) return;
    buffer += decoder.decode(value, { stream: true });
    const events = buffer.split('\n\n');
    buffer = events.pop() ?? '';
    for (const event of events) {
      if (event.startsWith('data: ')) yield JSON.parse(event.slice('data: '.length)) as StreamEvent;
    }
  }
}

/** A conversation with `/api/v1/chat/stream`, kept only in this component's state. */
export const useChat = (paramSet: string) => {
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [isStreaming, setIsStreaming] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const request = useRef<AbortController | null>(null);

  const reset = () => {
    request.current?.abort();
    request.current = null;
    setMessages([]);
    setIsStreaming(false);
    setError(null);
  };

  /** Ask a question. Resolves to false when it failed; the exchange is then removed so the user can send again. */
  const send = async (question: string): Promise<boolean> => {
    const earlier = messages;
    const user: ChatMessage = { role: 'user', content: question };
    const answer: ChatMessage = { role: 'assistant', content: '' };
    const controller = new AbortController();
    request.current = controller;
    const show = () => {
      if (request.current === controller) setMessages([...earlier, user, { ...answer }]);
    };
    setError(null);
    setIsStreaming(true);
    show();
    try {
      const response = await fetch(apiUrls.chatStream(), {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', ...authHeaders() },
        body: JSON.stringify({
          messages: [...earlier, user].map(({ role, content }) => ({ role, content })),
          params_name: paramSet,
          strategy: 'hybrid',
        }),
        signal: controller.signal,
      });
      if (response.status === 401) window.dispatchEvent(new Event(UNAUTHORIZED_EVENT));
      if (!response.ok || !response.body) throw new Error(`The chat request failed (${response.status}).`);
      let finished = false;
      for await (const event of readEvents(response.body)) {
        if (event.type === 'error') throw new Error(event.content);
        if (event.type === 'sources') answer.sources = event.sources;
        if (event.type === 'token' || event.type === 'answer') answer.content += event.content ?? '';
        if (event.type === 'done') finished = true;
        show();
      }
      if (!finished) throw new Error('The answer stopped before it was complete.');
      return true;
    } catch (failure) {
      if (request.current !== controller) return true; // a new conversation was started
      setMessages(earlier);
      setError(failure instanceof Error ? failure.message : 'The chat request failed.');
      return false;
    } finally {
      if (request.current === controller) setIsStreaming(false);
    }
  };

  return { messages, isStreaming, error, send, reset };
};
