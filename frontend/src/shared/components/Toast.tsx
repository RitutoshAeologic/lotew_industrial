import React from 'react';
import { useUiStore, type ToastTone } from '../../core/store/useUiStore';

const TONE_ICON: Record<ToastTone, string> = {
  success: '✓',
  info: 'ℹ',
  warning: '⚠',
  alert: '!',
};

export const Toast: React.FC = () => {
  const toasts = useUiStore((s) => s.toasts);
  const dismissToast = useUiStore((s) => s.dismissToast);

  if (toasts.length === 0) return null;

  return (
    <div className="toast-stack" aria-live="polite" aria-label="Notifications">
      {toasts.map((t) => (
        <div
          key={t.id}
          className={`toast toast-${t.tone}`}
          role={t.tone === 'alert' ? 'alert' : 'status'}
        >
          <span className="toast-badge" aria-hidden="true">
            {TONE_ICON[t.tone]}
          </span>
          <div className="toast-body">
            {t.title ? <div className="toast-title">{t.title}</div> : null}
            <div>{t.message}</div>
          </div>
          <button
            type="button"
            className="toast-close"
            onClick={() => dismissToast(t.id)}
            aria-label="Dismiss notification"
          >
            ✕
          </button>
        </div>
      ))}
    </div>
  );
};
