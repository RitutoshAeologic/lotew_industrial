import { create } from 'zustand';
import type { DecisionRecord8Field, DemoLedgerEntry } from '../models/authority';

export type ToastTone = 'info' | 'success' | 'warning' | 'alert';

export interface ToastItem {
  id: string;
  title?: string;
  message: string;
  tone: ToastTone;
}

export interface ToastOptions {
  tone?: ToastTone;
  title?: string;
  durationMs?: number;
}

interface UiState {
  toastMessage: string | null;
  toasts: ToastItem[];
  modalRecord: {
    chain: string;
    entry: DemoLedgerEntry;
    backendRecord?: DecisionRecord8Field;
  } | null;
  isAddAssetModalOpen: boolean;
  addAssetDefaultTenant: string | null;
  registryVersion: number;
  showToast: (msg: string, toneOrOptions?: ToastTone | ToastOptions) => void;
  dismissToast: (id: string) => void;
  clearToast: () => void;
  openRecordModal: (
    chain: string,
    entry: DemoLedgerEntry,
    backendRecord?: DecisionRecord8Field
  ) => void;
  closeRecordModal: () => void;
  setAddAssetModalOpen: (open: boolean, defaultTenant?: string | null) => void;
  bumpRegistryVersion: () => void;
}

const timers = new Map<string, ReturnType<typeof setTimeout>>();

function inferTone(msg: string): ToastTone {
  const low = msg.toLowerCase();
  if (
    low.includes('fail') ||
    low.includes('error') ||
    low.includes('cannot') ||
    low.includes('unavailable') ||
    low.includes('alarm') ||
    low.includes('alert') ||
    low.includes('tamper')
  ) {
    return low.includes('dismissed') ? 'info' : 'alert';
  }
  if (
    low.includes('warning') ||
    low.includes('simulated') ||
    low.includes('not confirmed')
  ) {
    return 'warning';
  }
  if (
    low.includes('created') ||
    low.includes('saved') ||
    low.includes('passed') ||
    low.includes('restored') ||
    low.includes('added') ||
    low.includes('updated') ||
    low.includes('deleted') ||
    low.includes('registered') ||
    low.includes('submitted') ||
    low.includes('exported') ||
    low.includes('verified') ||
    low.includes('ingested')
  ) {
    return 'success';
  }
  return 'info';
}

export const useUiStore = create<UiState>((set, get) => ({
  toastMessage: null,
  toasts: [],
  modalRecord: null,
  isAddAssetModalOpen: false,
  addAssetDefaultTenant: null,
  registryVersion: 0,
  showToast: (msg, toneOrOptions) => {
    const opts: ToastOptions =
      typeof toneOrOptions === 'string'
        ? { tone: toneOrOptions }
        : toneOrOptions || {};
    const tone = opts.tone || inferTone(msg);
    const alreadyVisible = get().toasts.some(
      (t) => t.message === msg && t.title === opts.title && t.tone === tone
    );
    if (alreadyVisible) {
      return;
    }
    const id = `t_${Date.now()}_${Math.random().toString(36).slice(2, 7)}`;
    const duration = opts.durationMs ?? (tone === 'alert' ? 7500 : 5500);

    set((state) => ({
      toastMessage: msg,
      toasts: [...state.toasts.slice(-3), { id, title: opts.title, message: msg, tone }],
    }));

    const timer = setTimeout(() => {
      timers.delete(id);
      set((state) => {
        const remaining = state.toasts.filter((t) => t.id !== id);
        return {
          toasts: remaining,
          toastMessage: remaining[remaining.length - 1]?.message ?? null,
        };
      });
    }, duration);
    timers.set(id, timer);
  },
  dismissToast: (id) => {
    const existing = timers.get(id);
    if (existing) {
      clearTimeout(existing);
      timers.delete(id);
    }
    set((state) => {
      const remaining = state.toasts.filter((t) => t.id !== id);
      return {
        toasts: remaining,
        toastMessage: remaining[remaining.length - 1]?.message ?? null,
      };
    });
  },
  clearToast: () => {
    timers.forEach((timer) => clearTimeout(timer));
    timers.clear();
    set({ toastMessage: null, toasts: [] });
  },
  openRecordModal: (chain, entry, backendRecord) =>
    set({ modalRecord: { chain, entry, backendRecord } }),
  closeRecordModal: () => set({ modalRecord: null }),
  setAddAssetModalOpen: (open, defaultTenant = null) =>
    set({ isAddAssetModalOpen: open, addAssetDefaultTenant: defaultTenant }),
  bumpRegistryVersion: () => set((s) => ({ registryVersion: s.registryVersion + 1 })),
}));
