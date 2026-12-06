import { useCallback, useEffect, useState } from 'react';
import axios from 'axios';
import { AuthContext, type User } from './useAuth';
import { setSessionToken, UNAUTHORIZED_EVENT } from '../../utils/session';

const authBaseUrl = import.meta.env.VITE_AUTH_URL || 'http://localhost:9181';

const readStoredToken = () => {
  const stored = localStorage.getItem('auth_token');
  const exp = localStorage.getItem('auth_expires');
  return stored && exp && Date.now() < Number(exp) ? stored : null;
};

export const AuthProvider = ({ children }: { children: React.ReactNode }) => {
  const [storedToken] = useState(readStoredToken);
  const [user, setUser] = useState<User | null>(null);
  const [token, setToken] = useState<string | null>(storedToken);
  // Set during render so that requests of child components already carry the token
  setSessionToken(token);

  const clearSession = useCallback(() => {
    setUser(null);
    setToken(null);
    localStorage.removeItem('auth_token');
    localStorage.removeItem('auth_expires');
  }, []);

  const logout = useCallback(async () => {
    if (token) {
      try {
        await axios.post(
          `${authBaseUrl}/logout`,
          {},
          { headers: { Authorization: `Bearer ${token}` } },
        );
      } catch {
        /* ignore */
      }
    }
    clearSession();
  }, [token, clearSession]);

  const login = async (username: string, password: string) => {
    const res = await axios.post(`${authBaseUrl}/login`, {
      username,
      password,
    });
    const newToken = res.data.token as string;
    setToken(newToken);
    localStorage.setItem('auth_token', newToken);
    localStorage.setItem('auth_expires', String(Date.now() + 30 * 60 * 1000));
    const me = await axios.get<User>(`${authBaseUrl}/me`, {
      headers: { Authorization: `Bearer ${newToken}` },
    });
    setUser(me.data);
  };

  // The query service refused our session (401): forget it; the header then offers sign-in
  useEffect(() => {
    window.addEventListener(UNAUTHORIZED_EVENT, clearSession);
    return () => window.removeEventListener(UNAUTHORIZED_EVENT, clearSession);
  }, [clearSession]);

  useEffect(() => {
    if (!storedToken) return;
    axios
      .get<User>(`${authBaseUrl}/me`, {
        headers: { Authorization: `Bearer ${storedToken}` },
      })
      .then((res) => setUser(res.data))
      .catch(clearSession);
  }, [storedToken, clearSession]);

  useEffect(() => {
    const updateExpiry = () => {
      if (token) {
        localStorage.setItem('auth_expires', String(Date.now() + 30 * 60 * 1000));
      }
    };
    document.addEventListener('click', updateExpiry);
    document.addEventListener('keydown', updateExpiry);
    const interval = setInterval(() => {
      const exp = Number(localStorage.getItem('auth_expires') || 0);
      if (token && Date.now() > exp) {
        logout();
      }
    }, 60000);
    return () => {
      document.removeEventListener('click', updateExpiry);
      document.removeEventListener('keydown', updateExpiry);
      clearInterval(interval);
    };
  }, [token, logout]);

  return (
    <AuthContext.Provider value={{ user, token, login, logout }}>
      {children}
    </AuthContext.Provider>
  );
};
