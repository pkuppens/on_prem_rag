import { CssBaseline, ThemeProvider, createTheme, useMediaQuery, Box, Grid, Paper, ToggleButton, ToggleButtonGroup } from '@mui/material';
import { useMemo, useState } from 'react';
import { ThemeTestPage } from './pages/ThemeTestPage';
import { AuthProvider } from './components/auth/AuthContext';
import { Header } from './components/auth/Header';
import { ThemeSelector, type ThemeMode } from './components/theme/ThemeSelector';
import { RAGParamsSelector } from './components/config/RAGParamsSelector';
import { FileDropzone } from './components/upload/FileDropzone';
import { UploadProgress } from './components/upload/UploadProgress';
import { ChatPanel } from './components/chat/ChatPanel';
import { QuerySection } from './components/query/QuerySection';
import { SourcesSidebar } from './components/query/SourcesSidebar';
import { DocumentPreview } from './components/preview/DocumentPreview';
import axios from 'axios';
import Logger from './utils/logger';
import { useBackendStatus } from './hooks/useBackendStatus';
import { enhanceErrorMessage } from './utils/errorUtils';
// Initialize PDF.js for secure on-premises deployment (must be imported early)
import './utils/pdfSetup';
import { PDFTestPage } from './pages/PDFTestPage';
import DocxTestPage from './pages/DocxTestPage';
import TextTestPage from './pages/TextTestPage';
import DocumentPreviewTestPage from './pages/DocumentPreviewTestPage';
import { WebSocketTestPage } from './pages/WebSocketTestPage';
import StatusPage from './pages/StatusPage'; // Import the new StatusPage
import { apiUrls } from './config/api';
import { useWebSocket } from './hooks/useWebSocket';

function useAppTheme(mode: ThemeMode) {
  const prefersDark = useMediaQuery('(prefers-color-scheme: dark)');
  return useMemo(
    () =>
      createTheme({
        palette: { mode: mode === 'system' ? (prefersDark ? 'dark' : 'light') : mode },
      }),
    [mode, prefersDark],
  );
}

interface UploadProgress {
  [key: string]: {
    progress: number;
    error?: string;
    isComplete?: boolean;
  };
}

interface EmbeddingResult {
  text: string;
  similarity_score: number;
  document_id: string;
  document_name: string;
  chunk_index: number;
  record_id: string;
  page_number: number | string;
  page_label?: string;
}

function App() {
  const [view, setView] = useState<'documents' | 'chat'>('documents');
  const [mode, setMode] = useState<ThemeMode>('light');
  const [paramSet, setParamSet] = useState<string>('fast');
  const [uploadProgress, setUploadProgress] = useState<UploadProgress>({});
  const [sources, setSources] = useState<EmbeddingResult[]>([]);
  const [selectedSourceIndex, setSelectedSourceIndex] = useState(0);
  const selectedResult = sources[selectedSourceIndex] ?? null;
  const theme = useAppTheme(mode);
  const { isBackendRunning, isChecking } = useBackendStatus();

  // WebSocket setup for upload progress using the custom hook
  useWebSocket({
    url: apiUrls.uploadProgressWebSocket(),
    onMessage: (data) => {
      Logger.debug('Received progress update', 'App.tsx', 'useWebSocket.onMessage', 47, data);
      if (data.type === 'initial_state') {
        // Uploads still processing when this connection opened: { file_id: progress }
        const active = Object.entries((data.data ?? {}) as Record<string, number>);
        setUploadProgress(prev => ({
          ...prev,
          ...Object.fromEntries(active.map(([fileId, progress]) => [fileId, { progress, isComplete: false }])),
        }));
        return;
      }
      const fileId = data.file_id;
      if (!fileId) return;
      setUploadProgress(prev => ({
        ...prev,
        [fileId]: {
          progress: data.progress ?? 0,
          error: data.error,
          isComplete: data.isComplete
        }
      }));
    },
    onError: (error) => {
      Logger.error('WebSocket error occurred', 'App.tsx', 'useWebSocket.onError', 56, error);
    },
    onOpen: () => {
      Logger.info('WebSocket connection established', 'App.tsx', 'useWebSocket.onOpen', 60);
    },
    onClose: () => {
      Logger.info('WebSocket connection closed', 'App.tsx', 'useWebSocket.onClose', 63);
    },
    reconnectInterval: 5000,
    maxReconnectAttempts: 5,
    pingInterval: 30000,
  });

  // Check if we're on test pages
  const isThemeTestPage = window.location.search.includes('test=theme');
  const isPDFTestPage = window.location.search.includes('test=pdf');
  const isDocxTestPage = window.location.search.includes('test=docx');
  const isTextTestPage = window.location.search.includes('test=text');
  const isPreviewTestPage = window.location.search.includes('test=preview');
  const isWebSocketTestPage = window.location.search.includes('test=websocket');
  const isStatusPage = window.location.search.includes('test=status');

  // If it's a test page, show only the test component without authentication
  if (isThemeTestPage) {
    return <ThemeTestPage />;
  }
  if (isStatusPage) {
    return <StatusPage />;
  }

  if (isPDFTestPage) {
    return <PDFTestPage />;
  }
  if (isDocxTestPage) {
    return <DocxTestPage />;
  }
  if (isTextTestPage) {
    return <TextTestPage />;
  }
  if (isPreviewTestPage) {
    return <DocumentPreviewTestPage />;
  }

  if (isWebSocketTestPage) {
    return <WebSocketTestPage />;
  }

  const handleFileSelect = async (files: File[]) => {
    for (const file of files) {
      Logger.info(
        'Starting file upload',
        'App.tsx',
        'handleFileSelect',
        78,
        { filename: file.name, size: file.size, type: file.type, paramSet }
      );

      // Provide immediate feedback: set progress at 5% and yield to UI
      setUploadProgress(prev => ({
        ...prev,
        [file.name]: {
          progress: 5,
          isComplete: false
        }
      }));

      // Small async wait to give UI time to accept the progress update
      await new Promise(resolve => setTimeout(resolve, 100));

      const formData = new FormData();
      formData.append('file', file);

      try {
        const response = await axios.post(
          apiUrls.upload(paramSet),
          formData,
          {
            headers: {
              'Content-Type': 'multipart/form-data',
            },
          }
        );

        Logger.info(
          'File upload completed',
          'App.tsx',
          'handleFileSelect',
          95,
          response.data
        );

        // Mark upload as complete
        setUploadProgress(prev => ({
          ...prev,
          [file.name]: {
            ...prev[file.name],
            progress: 100,
            isComplete: true
          }
        }));
      } catch (error) {
        Logger.error(
          'Error uploading file',
          'App.tsx',
          'handleFileSelect',
          102,
          error
        );

        // Set error state with enhanced message
        const originalError = error instanceof Error ? error.message : 'Upload failed';
        const enhancedError = enhanceErrorMessage(originalError, isBackendRunning, isChecking);
        setUploadProgress(prev => ({
          ...prev,
          [file.name]: {
            ...prev[file.name],
            error: enhancedError
          }
        }));
      }
    }
  };

  return (
    <ThemeProvider theme={theme}>
      <CssBaseline />
      <AuthProvider>
        <Header />
        <Box sx={{ py: { xs: 1.5, sm: 2 }, px: { xs: 2, sm: 3 }, width: '100%' }}>
          <Grid container spacing={3}>
            {/* Left Sidebar - 3 columns for ultrawide */}
            <Grid size={{ xs: 12, lg: 3, xl: 2 }}>
              <Box sx={{ display: 'flex', flexDirection: 'column', gap: 3 }}>
                {/* 1. Theme Selector */}
                <ThemeSelector mode={mode} onChange={setMode} />

                {/* 2. Parameter Selector */}
                <RAGParamsSelector value={paramSet} onChange={setParamSet} />

                {/* 3. Drag/Drop Upload */}
                <Box>
                  <FileDropzone onFileSelect={handleFileSelect} />
                  {Object.entries(uploadProgress).map(([filename, data]) => (
                    <UploadProgress
                      key={filename}
                      filename={filename}
                      progress={data.progress}
                      error={data.error}
                      isComplete={data.isComplete}
                      onComplete={() => {
                        // Remove the completed upload from the progress list
                        setUploadProgress(prev => {
                          const newProgress = { ...prev };
                          delete newProgress[filename];
                          return newProgress;
                        });
                      }}
                    />
                  ))}
                </Box>

                {/* 4. Keyword Query with Search */}
                <QuerySection
                  paramSet={paramSet}
                  sources={sources}
                  selectedSourceIndex={selectedSourceIndex}
                  onResultsChange={(results) => {
                    setSources(results);
                    if (results.length > 0) setSelectedSourceIndex(0);
                  }}
                  onSourceSelect={(index) => {
                    setSelectedSourceIndex(index);
                  }}
                />
              </Box>
            </Grid>

            {/* Right Area: DocumentPreview + Sources sidebar; stack on mobile */}
            <Grid size={{ xs: 12, lg: 9, xl: 10 }}>
              <ToggleButtonGroup
                size="small"
                exclusive
                value={view}
                onChange={(_, value) => value && setView(value)}
                aria-label="View"
                sx={{ mb: 2 }}
              >
                <ToggleButton value="documents">Documents</ToggleButton>
                <ToggleButton value="chat">Chat</ToggleButton>
              </ToggleButtonGroup>
              {/* Both stay mounted, so switching views keeps the conversation and the open document. */}
              <Box sx={{ display: view === 'chat' ? 'block' : 'none' }}>
                <ChatPanel paramSet={paramSet} />
              </Box>
              <Box sx={{ display: view === 'documents' ? 'block' : 'none' }}>
                <Grid container spacing={2}>
                  <Grid size={{ xs: 12, md: 8 }}>
                    <DocumentPreview selectedResult={selectedResult} />
                  </Grid>
                  <Grid size={{ xs: 12, md: 4 }}>
                    <Paper sx={{ p: 2, height: '100%', minHeight: { xs: 180, md: 200 } }}>
                      <SourcesSidebar
                        sources={sources}
                        selectedIndex={selectedSourceIndex}
                        onSourceSelect={(idx) => {
                          setSelectedSourceIndex(idx);
                          document.getElementById(`source-${idx}`)?.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
                        }}
                      />
                    </Paper>
                  </Grid>
                </Grid>
              </Box>
            </Grid>
          </Grid>
        </Box>
      </AuthProvider>
    </ThemeProvider>
  );
}

export default App;
