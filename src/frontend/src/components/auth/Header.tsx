import { AppBar, Box, Button, Toolbar, Typography, Tooltip, Link } from '@mui/material';
import { useAuth } from './useAuth';
import { LoginForm } from './LoginForm';
import { useEffect, useState } from 'react';
import { UNAUTHORIZED_EVENT } from '../../utils/session';
import { BackendStatus } from '../BackendStatus';
import { apiUrls } from '../../config/api';

export const Header = () => {
  const { user, logout } = useAuth();
  const [showLogin, setShowLogin] = useState(false);

  // A 401 from the query service leads to sign-in
  useEffect(() => {
    const show = () => setShowLogin(true);
    window.addEventListener(UNAUTHORIZED_EVENT, show);
    return () => window.removeEventListener(UNAUTHORIZED_EVENT, show);
  }, []);

  return (
    <AppBar position="static" color="transparent" elevation={0}>
      <Toolbar>
        <Typography variant="h6" sx={{ flexGrow: 1 }}>
          RAG Demo
        </Typography>

        {/* Search / Chat toggle: React = Search; Chainlit = Chat */}
        <Tooltip title="Open Chainlit chat (voice, document upload)" arrow>
          <Link
            href={apiUrls.chat()}
            target="_blank"
            rel="noopener noreferrer"
            color="inherit"
            underline="hover"
            sx={{ mr: 2 }}
          >
            Chat
          </Link>
        </Tooltip>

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
