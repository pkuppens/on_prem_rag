import { useState } from 'react';
import { Alert, Box, Button, Paper, Stack, TextField, Typography } from '@mui/material';
import { useChat } from '../../hooks/useChat';

interface Props {
  /** Parameter set to chat with; its embedding model decides which uploaded documents are found. */
  paramSet: string;
}

export const ChatPanel = ({ paramSet }: Props) => {
  const { messages, isStreaming, error, send, reset } = useChat(paramSet);
  const [draft, setDraft] = useState('');

  const submit = async () => {
    const question = draft.trim();
    if (!question || isStreaming) return;
    setDraft('');
    if (!(await send(question))) setDraft(question);
  };

  return (
    <Paper sx={{ p: 2 }}>
      <Box sx={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', mb: 2 }}>
        <Typography variant="h6">Chat</Typography>
        <Button onClick={() => { reset(); setDraft(''); }} disabled={messages.length === 0 && !error}>
          New conversation
        </Button>
      </Box>

      <Stack spacing={1.5} sx={{ mb: 2 }} aria-live="polite">
        {messages.map((message, index) => (
          <Box key={index} data-testid={`chat-${message.role}`}>
            <Typography variant="caption" color="text.secondary">
              {message.role === 'user' ? 'You' : 'Assistant'}
            </Typography>
            <Typography sx={{ whiteSpace: 'pre-wrap' }}>{message.content || '…'}</Typography>
            {message.sources?.map((source, i) => (
              <Typography key={i} variant="body2" color="text.secondary">
                [{i + 1}] {source.document_name}, page {source.page_number}
              </Typography>
            ))}
          </Box>
        ))}
      </Stack>

      {error && <Alert severity="error" sx={{ mb: 2 }}>{error}</Alert>}

      <Box component="form" sx={{ display: 'flex', gap: 1 }} onSubmit={(event) => { event.preventDefault(); void submit(); }}>
        <TextField fullWidth size="small" label="Message" value={draft} onChange={(event) => setDraft(event.target.value)} />
        <Button type="submit" variant="contained" disabled={isStreaming || !draft.trim()}>
          Send
        </Button>
      </Box>
    </Paper>
  );
};
