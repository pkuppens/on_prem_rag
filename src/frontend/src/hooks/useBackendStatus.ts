import { useState, useEffect } from 'react';
import { apiUrlBuilder } from '../config/api';

/** Polls the backend health endpoint; `isChecking` is true until the first answer. */
export const useBackendStatus = () => {
  const [isBackendRunning, setIsBackendRunning] = useState<boolean | null>(null);

  useEffect(() => {
    const check = async () => {
      try {
        const response = await fetch(apiUrlBuilder.buildUrl('/health'), {
          method: 'GET',
          signal: AbortSignal.timeout(3000), // 3 second timeout
        });
        setIsBackendRunning(response.ok);
      } catch {
        setIsBackendRunning(false);
      }
    };

    check();
    // Check every 30 seconds
    const interval = setInterval(check, 30000);

    return () => clearInterval(interval);
  }, []);

  return { isBackendRunning, isChecking: isBackendRunning === null };
};
