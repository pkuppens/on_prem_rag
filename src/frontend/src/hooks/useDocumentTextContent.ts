import { useEffect, useState } from 'react';
import { apiUrls } from '../config/api';
import { authHeaders } from '../utils/session';

/**
 * Fetch document content as plain text from the as-text endpoint.
 * Used by TextViewer (txt, md) and DOCXViewer (docx).
 */
export function useDocumentTextContent(
  documentName: string | null,
  enabled: boolean
): { content: string | null; loading: boolean; error: string | null } {
  const requested = enabled ? documentName : null;
  const [result, setResult] = useState<{ name: string; content: string | null; error: string | null } | null>(null);

  useEffect(() => {
    if (!requested) return;

    let cancelled = false;
    fetch(apiUrls.fileAsText(requested), { headers: authHeaders() })
      .then((res) => {
        if (!res.ok) throw new Error(`Failed to load: ${res.status} ${res.statusText}`);
        return res.text();
      })
      .then((text) => {
        if (!cancelled) setResult({ name: requested, content: text, error: null });
      })
      .catch((err) => {
        if (!cancelled) setResult({ name: requested, content: null, error: err instanceof Error ? err.message : String(err) });
      });

    return () => {
      cancelled = true;
    };
  }, [requested]);

  // A result only counts for the document it was fetched for
  const current = result && result.name === requested ? result : null;
  const content = current?.content ?? null;
  const error = current?.error ?? null;
  const loading = requested !== null && current === null;

  return { content, loading, error };
}
