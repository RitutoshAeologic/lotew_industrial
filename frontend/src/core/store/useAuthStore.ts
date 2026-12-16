import { create } from 'zustand';
import type { AuthUser, InvitePreview, RoleId } from '../models/authority';
import { apiClient } from '../network/apiClient';
import { API_ENDPOINTS } from '../network/apiEndpoints';
import { usePersonaStore } from './usePersonaStore';
import { useReplayStore } from './useReplayStore';

const AUTH_STORAGE_KEY = 'lotew.industrial.auth.v1';

interface StoredAuth {
  token: string;
  user: AuthUser;
}

function loadStoredAuth(): StoredAuth | null {
  try {
    if (typeof window === 'undefined' || !window.localStorage) return null;
    const raw = window.localStorage.getItem(AUTH_STORAGE_KEY);
    if (!raw) return null;
    const parsed = JSON.parse(raw) as StoredAuth;
    if (parsed?.token && parsed?.user?.email && parsed?.user?.role) {
      return parsed;
    }
    return null;
  } catch {
    return null;
  }
}

function saveStoredAuth(data: StoredAuth | null): void {
  try {
    if (typeof window === 'undefined' || !window.localStorage) return;
    if (!data) {
      window.localStorage.removeItem(AUTH_STORAGE_KEY);
    } else {
      window.localStorage.setItem(AUTH_STORAGE_KEY, JSON.stringify(data));
    }
  } catch {
    // Ignore storage quota errors cleanly
  }
}

export function roleDefaultPath(role: RoleId): string {
  switch (role) {
    case 'admin':
      return '/admin/overview';
    case 'yard':
      return '/yard/fleet';
    case 'operator':
      return '/operator/live';
    // Inspector role commented out until client requests it
    // case 'inspector':
    //   return '/inspector/inspections';
    case 'insurer':
      return '/insurer/claims';
    default:
      return '/login';
  }
}

interface AuthState {
  token: string | null;
  user: AuthUser | null;
  isAuthenticated: boolean;
  loading: boolean;
  login: (email: string, password: string) => Promise<AuthUser>;
  acceptInvite: (token: string, password: string, fullName?: string) => Promise<AuthUser>;
  previewInvite: (token: string) => Promise<InvitePreview>;
  requestPasswordReset: (email: string) => Promise<void>;
  confirmPasswordReset: (token: string, newPassword: string) => Promise<void>;
  refreshMe: () => Promise<void>;
  logout: () => void;
  setSession: (token: string, user: AuthUser) => void;
}

const initial = loadStoredAuth();
if (initial?.user?.role) {
  usePersonaStore.getState().setRole(initial.user.role);
}

export const useAuthStore = create<AuthState>((set, get) => ({
  token: initial?.token ?? null,
  user: initial?.user ?? null,
  isAuthenticated: Boolean(initial?.token && initial?.user),
  loading: false,

  setSession: (token, user) => {
    saveStoredAuth({ token, user });
    usePersonaStore.getState().setRole(user.role);
    set({ token, user, isAuthenticated: true, loading: false });
  },

  login: async (email, password) => {
    set({ loading: true });
    try {
      const { data } = await apiClient.post<{ access_token: string; user: AuthUser }>(
        API_ENDPOINTS.authLogin,
        { email, password }
      );
      get().setSession(data.access_token, data.user);
      return data.user;
    } catch (err) {
      set({ loading: false });
      throw err;
    }
  },

  previewInvite: async (token) => {
    const { data } = await apiClient.get<InvitePreview>(API_ENDPOINTS.authInvitePreview(token));
    return data;
  },

  acceptInvite: async (token, password, fullName) => {
    set({ loading: true });
    try {
      const { data } = await apiClient.post<{ access_token: string; user: AuthUser }>(
        API_ENDPOINTS.authAcceptInvite,
        { token, password, full_name: fullName }
      );
      get().setSession(data.access_token, data.user);
      return data.user;
    } catch (err) {
      set({ loading: false });
      throw err;
    }
  },

  requestPasswordReset: async (email) => {
    await apiClient.post(API_ENDPOINTS.authForgotPassword, { email });
  },

  confirmPasswordReset: async (token, newPassword) => {
    await apiClient.post(API_ENDPOINTS.authResetPassword, { token, new_password: newPassword });
  },

  refreshMe: async () => {
    const token = get().token;
    if (!token) return;
    try {
      const { data } = await apiClient.get<AuthUser>(API_ENDPOINTS.authMe);
      saveStoredAuth({ token, user: data });
      usePersonaStore.getState().setRole(data.role);
      set({ user: data, isAuthenticated: true });
    } catch {
      get().logout();
    }
  },

  logout: () => {
    saveStoredAuth(null);
    useReplayStore.getState().resetReplay();
    set({ token: null, user: null, isAuthenticated: false, loading: false });
  },
}));
