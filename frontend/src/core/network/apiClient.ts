import axios from 'axios';
import { mapErrorToEngineStatus } from './networkException';

const baseURL = import.meta.env.DEV ? '' : (import.meta.env.VITE_API_BASE_URL || '');

export const apiClient = axios.create({
  baseURL,
  timeout: 15000,
  headers: {
    'Content-Type': 'application/json',
  },
});

apiClient.interceptors.response.use(
  (response) => response,
  (error: unknown) => Promise.reject(mapErrorToEngineStatus(error))
);
