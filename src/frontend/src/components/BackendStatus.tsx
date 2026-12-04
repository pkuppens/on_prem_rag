import { Chip, Tooltip } from '@mui/material';
import WifiIcon from '@mui/icons-material/Wifi';
import WifiOffIcon from '@mui/icons-material/WifiOff';
import HourglassEmptyIcon from '@mui/icons-material/HourglassEmpty';
import { useBackendStatus } from '../hooks/useBackendStatus';

// BackendStatus component displays backend health
export const BackendStatus = () => {
  const { isBackendRunning, isChecking } = useBackendStatus();

  // Render the status chip based on backend state
  if (isChecking) {
    return (
      <Tooltip title="Checking backend connection..." arrow>
        <Chip
          icon={<HourglassEmptyIcon />}
          label="Checking..."
          size="small"
          color="default"
          variant="outlined"
        />
      </Tooltip>
    );
  }

  if (isBackendRunning) {
    return (
      <Tooltip title="Backend is running" arrow>
        <Chip
          icon={<WifiIcon />}
          label="Backend Online"
          size="small"
          color="success"
          variant="outlined"
        />
      </Tooltip>
    );
  }

    return (
      <Tooltip title="Backend is offline. Check that the backend is running." arrow>
      <Chip
        icon={<WifiOffIcon />}
        label="Backend Offline"
        size="small"
        color="error"
        variant="outlined"
      />
    </Tooltip>
  );
};
