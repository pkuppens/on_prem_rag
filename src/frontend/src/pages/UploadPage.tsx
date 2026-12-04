import { useState } from 'react';
import { Container, Box } from '@mui/material';
import { FileDropzone } from '../components/upload/FileDropzone';
import { UploadProgress } from '../components/upload/UploadProgress';
import axios from 'axios';
import Logger from '../utils/logger';
import { apiUrls } from '../config/api';
import { useWebSocket } from '../hooks/useWebSocket';

interface UploadProgress {
  [key: string]: {
    progress: number;
    error?: string;
    isComplete?: boolean;
  };
}

export const UploadPage = () => {
  const [uploadProgress, setUploadProgress] = useState<UploadProgress>({});
  const paramSet = 'default';

  // WebSocket setup for upload progress using the custom hook
  useWebSocket({
    url: apiUrls.uploadProgressWebSocket(),
    onMessage: (data) => {
      Logger.debug(
        'Received progress update',
        'UploadPage.tsx',
        'useWebSocket.onMessage',
        27,
        data
      );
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
      Logger.error(
        'WebSocket error occurred',
        'UploadPage.tsx',
        'useWebSocket.onError',
        35,
        error
      );
    },
    onOpen: () => {
      Logger.info(
        'WebSocket connection established',
        'UploadPage.tsx',
        'useWebSocket.onOpen',
        20
      );
    },
    onClose: () => {
      Logger.info(
        'WebSocket connection closed',
        'UploadPage.tsx',
        'useWebSocket.onClose',
        42
      );
    },
    reconnectInterval: 5000,
    maxReconnectAttempts: 5,
    pingInterval: 30000,
  });

  const handleFileSelect = async (files: File[]) => {
    for (const file of files) {
      Logger.info(
        'Starting file upload',
        'UploadPage.tsx',
        'handleFileSelect',
        55,
        { filename: file.name, size: file.size, type: file.type }
      );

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
          'UploadPage.tsx',
          'handleFileSelect',
          70,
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
          'UploadPage.tsx',
          'handleFileSelect',
          77,
          error
        );

        // Set error state
        setUploadProgress(prev => ({
          ...prev,
          [file.name]: {
            ...prev[file.name],
            error: error instanceof Error ? error.message : 'Upload failed'
          }
        }));
      }
    }
  };

  return (
    <Container maxWidth="md" sx={{ py: 4 }}>
      <Box sx={{ mb: 4 }}>
        <FileDropzone onFileSelect={handleFileSelect} />
      </Box>

      <Box>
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
    </Container>
  );
};
