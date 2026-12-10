import axios from 'axios';
import { mapErrorToEngineStatus } from './networkException';

const AUTH_STORAGE_KEY = 'lotew.industrial.auth.v1';
const baseURL = import.meta.env.DEV ? '' : (import.meta.env.VITE_API_BASE_URL || '');

export const apiClient = axios.create({
  baseURL,
  timeout: 15000,
  headers: {
    'Content-Type': 'application/json',
  },
});

apiClient.interceptors.request.use((config) => {
  try {
    if (typeof window !== 'undefined' && window.localStorage) {
      const raw = window.localStorage.getItem(AUTH_STORAGE_KEY);
      if (raw) {
        const parsed = JSON.parse(raw) as { token?: string };
        if (parsed?.token) {
          config.headers = config.headers ?? {};
          config.headers.Authorization = `Bearer ${parsed.token}`;
        }
      }
    }
  } catch {
    // Ignore storage read issues
  }
  return config;
});

apiClient.interceptors.response.use(
  (response) => response,
  (error: unknown) => {
    const maybeResp = (error as { response?: { status?: number } })?.response;
    if (maybeResp?.status === 401 && typeof window !== 'undefined') {
      const path = window.location.pathname || '';
      const isAuthPublicRoute =
        path.startsWith('/login') ||
        path.startsWith('/accept-invite') ||
        path.startsWith('/forgot-password') ||
        path.startsWith('/reset-password');
      if (!isAuthPublicRoute) {
        try {
          window.localStorage.removeItem(AUTH_STORAGE_KEY);
        } catch {
          // Ignore storage removal errors
        }
        window.location.href = '/login';
      }
    }
    return Promise.reject(mapErrorToEngineStatus(error));
  }
);
