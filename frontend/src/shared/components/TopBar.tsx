import React from 'react';
import { useLocation } from 'react-router-dom';
import { getRoleMeta } from '../../core/constants/appConstants';
import { useAuthStore } from '../../core/store/useAuthStore';
import { usePersonaStore } from '../../core/store/usePersonaStore';

export const TopBar: React.FC = () => {
  const role = usePersonaStore((s) => s.role);
  const user = useAuthStore((s) => s.user);
  const location = useLocation();

  const effectiveRole = user?.role ?? role;
  const meta = getRoleMeta(effectiveRole);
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
  const roleDisplayLabel =
    effectiveRole === 'yard' ? 'FLEET MANAGER' : effectiveRole.toUpperCase();

  return (
    <header className="top">
      <div className="crumb">
        Workspace / <b>{crumbTitle}</b>
      </div>
      <div className="topbar-user">
        <div className="topbar-user-chip" title={rawName}>
          <span className="topbar-avatar" aria-hidden="true">
            {initials}
          </span>
          <div className="topbar-user-meta">
            <span className="topbar-user-name">{displayName}</span>
            <span className="topbar-user-sub">
              {roleDisplayLabel} · {scopeLabel}
            </span>
          </div>
        </div>
      </div>
    </header>
  );
};
