import React, { useState } from 'react';
import { useLocation, useNavigate } from 'react-router-dom';
import { ROLE_CONFIG } from '../../core/constants/appConstants';
import { useAuthStore } from '../../core/store/useAuthStore';
import { usePersonaStore } from '../../core/store/usePersonaStore';
import { useReplayStore } from '../../core/store/useReplayStore';
import { useUiStore } from '../../core/store/useUiStore';
import { ModalDialog } from './ModalDialog';

export const TopBar: React.FC = () => {
  const role = usePersonaStore((s) => s.role);
  const user = useAuthStore((s) => s.user);
  const logout = useAuthStore((s) => s.logout);
  const stopReplay = useReplayStore((s) => s.stopReplay);
  const showToast = useUiStore((s) => s.showToast);
  const location = useLocation();
  const navigate = useNavigate();
  // const [showMethodology, setShowMethodology] = useState(false);
  const [confirmSignOutOpen, setConfirmSignOutOpen] = useState(false);

  const effectiveRole = user?.role ?? role;
  const meta = ROLE_CONFIG[effectiveRole] ?? ROLE_CONFIG.operator;
  const currentNav = meta.nav.find((n) => n.path === location.pathname);
  const crumbTitle = currentNav ? currentNav.label : meta.nav[0].label;

  const rawName = user?.full_name || 'Authenticated User';
  const displayName = rawName.replace(/\s*\([^)]*\)\s*$/, '').trim() || rawName;
  const initials =
    displayName
      .split(/\s+/)
      .filter(Boolean)
      .slice(0, 2)
      .map((part) => part[0]?.toUpperCase() || '')
      .join('') || 'U';
  const scopeLabel = user?.insurer_org_id || user?.tenant_id || meta.tenant;

  const handleConfirmSignOut = () => {
    setConfirmSignOutOpen(false);
    stopReplay();
    logout();
    showToast(`${displayName} signed out successfully.`, {
      tone: 'info',
      title: 'Signed out',
    });
    navigate('/login', { replace: true });
  };

  return (
    <>
      <header className="top">
      <div className="crumb">
        Workspace / <b>{crumbTitle}</b>
      </div>
      <div className="topbar-user">
        {/* Temporarily hidden pending final review
        <button
          type="button"
          className="btn sm topbar-action-btn"
          onClick={() => setShowMethodology((v) => !v)}
        >
          ? Methodology
        </button>
        <span className="topbar-divider" aria-hidden="true" />
        */}
        <div className="topbar-user-chip" title={rawName}>
          <span className="topbar-avatar" aria-hidden="true">
            {initials}
          </span>
          <div className="topbar-user-meta">
            <span className="topbar-user-name">{displayName}</span>
            <span className="topbar-user-sub">
              {effectiveRole.toUpperCase()} · {scopeLabel}
            </span>
          </div>
          <span className="topbar-chip-sep" aria-hidden="true" />
          <button
            type="button"
            className="topbar-signout-btn"
            aria-label="Sign out"
            title="Sign out"
            onClick={() => setConfirmSignOutOpen(true)}
          >
            <svg
              width="16"
              height="16"
              viewBox="0 0 24 24"
              fill="none"
              stroke="currentColor"
              strokeWidth="2"
              strokeLinecap="round"
              strokeLinejoin="round"
              aria-hidden="true"
            >
              <path d="M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4" />
              <polyline points="16 17 21 12 16 7" />
              <line x1="21" y1="12" x2="9" y2="12" />
            </svg>
          </button>
        </div>
      </div>
      {/* Temporarily hidden pending final review
      {showMethodology ? (
        <div
          className="methodology-popover"
          style={{
            position: 'absolute',
            top: '56px',
            right: '20px',
            width: 'min(480px, calc(100vw - 40px))',
            zIndex: 80,
            boxShadow: '0 12px 28px rgba(15, 23, 42, 0.14)',
          }}
        >
          <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: 4 }}>
            <b>Lotew Causal Authority Methodology</b>
            <button type="button" className="btn sm" onClick={() => setShowMethodology(false)}>
              Close
            </button>
          </div>
          Lotew separates descriptive telemetry signals from deterministic authority verdicts. Every record preserves
          Occurred, Documented, Ingested, and Available timestamps, enforces a provisional 15-minute freshness TTL,
          never turns WAIT or missing corroboration into ACT, and seals decisions into an append-only SHA-256 chain.
        </div>
      ) : null}
      */}
    </header>

    <ModalDialog
      isOpen={confirmSignOutOpen}
      title="Sign out of Lotew Industrial"
      subtitle={`Signed in as ${displayName} (${user?.email || effectiveRole.toUpperCase()})`}
      onClose={() => setConfirmSignOutOpen(false)}
      footer={
        <>
          <button type="button" className="btn" onClick={() => setConfirmSignOutOpen(false)}>
            Cancel
          </button>
          <button type="button" className="btn red" onClick={handleConfirmSignOut}>
            Sign out
          </button>
        </>
      }
    >
      <p className="small muted" style={{ margin: 0 }}>
        You are about to sign out of your current session. Click <b>Sign out</b> to confirm.
      </p>
    </ModalDialog>
    </>
  );
};
