import React, { useState } from 'react';
import { useLocation, useNavigate } from 'react-router-dom';
import { ROLE_CONFIG } from '../../core/constants/appConstants';
import { useAuthStore } from '../../core/store/useAuthStore';
import { usePersonaStore } from '../../core/store/usePersonaStore';
import { useReplayStore } from '../../core/store/useReplayStore';

export const TopBar: React.FC = () => {
  const role = usePersonaStore((s) => s.role);
  const user = useAuthStore((s) => s.user);
  const logout = useAuthStore((s) => s.logout);
  const stopReplay = useReplayStore((s) => s.stopReplay);
  const location = useLocation();
  const navigate = useNavigate();
  const [showMethodology, setShowMethodology] = useState(false);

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

  const handleSignOut = () => {
    stopReplay();
    logout();
    navigate('/login', { replace: true });
  };

  return (
    <header className="top" style={{ position: 'relative' }}>
      <div className="crumb">
        Workspace / <b>{crumbTitle}</b>
      </div>
      <div className="topbar-user">
        <button
          type="button"
          className="btn sm topbar-action-btn"
          onClick={() => setShowMethodology((v) => !v)}
        >
          ? Methodology
        </button>
        <span className="topbar-divider" aria-hidden="true" />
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
        </div>
        <button type="button" className="btn sm topbar-action-btn" onClick={handleSignOut}>
          Sign out
        </button>
      </div>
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
    </header>
  );
};
