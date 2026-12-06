import { AppBar, Box, Button, Toolbar, Typography } from '@mui/material';
import { useAuth } from './useAuth';
import { LoginForm } from './LoginForm';
import { useState } from 'react';
import { BackendStatus } from '../BackendStatus';

export const Header = () => {
  const { user, logout } = useAuth();
  const [showLogin, setShowLogin] = useState(false);

  return (
    <AppBar position="static" color="transparent" elevation={0}>
      <Toolbar>
        <Typography variant="h6" sx={{ flexGrow: 1 }}>
          RAG Demo
        </Typography>

        {/* Backend Status Indicator */}
        <Box sx={{ mr: 2 }}>
          <BackendStatus />
        </Box>

        {user ? (
          <Box sx={{ display: 'flex', alignItems: 'center', gap: 1 }}>
            <Typography>{user.username}</Typography>
            <Button color="inherit" onClick={logout}>
              Logout
            </Button>
          </Box>
        ) : showLogin ? (
          <LoginForm />
        ) : (
          <Button color="inherit" onClick={() => setShowLogin(true)}>
            Login
          </Button>
        )}
      </Toolbar>
    </AppBar>
  );
};
