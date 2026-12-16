import React, { useEffect, useState } from 'react';
import { useLocation, useNavigate } from 'react-router-dom';
import { getRoleMeta } from '../../core/constants/appConstants';
import type { TenantItem } from '../../core/models/workspace';
import { apiClient } from '../../core/network/apiClient';
import { API_ENDPOINTS } from '../../core/network/apiEndpoints';
import { useAuthStore } from '../../core/store/useAuthStore';
import { usePersonaStore } from '../../core/store/usePersonaStore';
import { useReplayStore } from '../../core/store/useReplayStore';
import { useUiStore } from '../../core/store/useUiStore';
import { ModalDialog } from './ModalDialog';

export const SidebarNav: React.FC = () => {
  const role = usePersonaStore((s) => s.role);
  const user = useAuthStore((s) => s.user);
  const logout = useAuthStore((s) => s.logout);
  const stopReplay = useReplayStore((s) => s.stopReplay);
  const showToast = useUiStore((s) => s.showToast);
  const location = useLocation();
  const navigate = useNavigate();
  const [confirmSignOutOpen, setConfirmSignOutOpen] = useState(false);
  const [tenantName, setTenantName] = useState<string | null>(null);

  const effectiveRole = user?.role ?? role;
  const meta = getRoleMeta(effectiveRole);
  const rawName = user?.full_name || 'Authenticated User';
  const displayName = rawName.replace(/\s*\([^)]*\)\s*$/, '').trim() || rawName;

  useEffect(() => {
    const tid = user?.tenant_id;
    if (!tid || effectiveRole === 'admin' || user?.insurer_org_id) {
      setTenantName(null);
      return;
    }
    let active = true;
    void apiClient
      .get<TenantItem[]>(API_ENDPOINTS.tenants, { params: { customer_only: true } })
      .then((res) => {
        if (!active) return;
        const matched = res.data.find((t) => t.id === tid);
        setTenantName(matched?.name || tid);
      })
      .catch(() => {
        if (active) setTenantName(tid);
      });
    return () => {
      active = false;
    };
  }, [effectiveRole, user?.insurer_org_id, user?.tenant_id]);

  const workspaceTitle =
    user?.insurer_org_id ||
    (effectiveRole === 'admin' ? meta.tenant : tenantName || user?.tenant_id || meta.tenant);

  const handleNavigate = (path: string) => {
    if (location.pathname.includes('/replay') && !path.includes('/replay')) {
      stopReplay();
    }
    navigate(path);
  };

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
      <aside className="side">
        <div className="logo">
          lot<span>ew</span>
          <small>INDUSTRIAL AUTHORITY</small>
        </div>

        <div className="tenant">
          <div className="tenant-label">Current workspace</div>
          <b>{workspaceTitle}</b>
          <span className="small muted">{user?.email || meta.desc}</span>
        </div>

        <div className="navlabel">Workspace</div>
        <nav className="nav">
          {meta.nav.map((item) => {
            const isActive = location.pathname === item.path;
            return (
              <button
                key={item.key}
                type="button"
                className={isActive ? 'active' : ''}
                onClick={() => handleNavigate(item.path)}
              >
                <span>{item.icon}</span>
                {item.label}
              </button>
            );
          })}
        </nav>

        <div className="sidefoot">
          <button
            type="button"
            className="sidebar-signout-btn"
            onClick={() => setConfirmSignOutOpen(true)}
          >
            <svg
              width="15"
              height="15"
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
            <span>Sign out</span>
          </button>
        </div>
      </aside>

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
