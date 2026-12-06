/**
 * The session token of the signed-in user, shared by everything that talks to the query service.
 *
 * AuthContext stores the token here; an axios interceptor adds it to requests to the query service, and a 401 answer
 * from the query service raises UNAUTHORIZED_EVENT so the app clears the session and shows the sign-in form.
 */
import axios from 'axios';

export const UNAUTHORIZED_EVENT = 'auth:unauthorized';

let token: string | null = null;

export const setSessionToken = (value: string | null) => {
  token = value;
};

export const getSessionToken = () => token;

/** Headers for a request to the query service (empty when nobody is signed in). */
export const authHeaders = (): Record<string, string> => (token ? { Authorization: `Bearer ${token}` } : {});

/** The WebSocket URL with the token: a browser WebSocket cannot send headers. */
export const withSessionToken = (url: string): string =>
  token ? `${url}${url.includes('?') ? '&' : '?'}token=${encodeURIComponent(token)}` : url;

/** Add the token to axios requests for `baseUrl` and announce a 401 from it. Call once at start-up. */
export const installSessionInterceptors = (baseUrl: string) => {
  const isBackend = (url?: string) => !!url && url.startsWith(baseUrl);
  axios.interceptors.request.use((config) => {
    if (token && isBackend(config.url) && !config.headers.Authorization) {
      config.headers.Authorization = `Bearer ${token}`;
    }
    return config;
  });
  axios.interceptors.response.use(
    (response) => response,
    (error) => {
      if (axios.isAxiosError(error) && error.response?.status === 401 && isBackend(error.config?.url)) {
        window.dispatchEvent(new Event(UNAUTHORIZED_EVENT));
      }
      return Promise.reject(error);
    },
  );
};
