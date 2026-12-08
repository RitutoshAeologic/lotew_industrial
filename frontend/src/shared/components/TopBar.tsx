import React from 'react';
import { useLocation, useNavigate } from 'react-router-dom';
import { ROLE_CONFIG } from '../../core/constants/appConstants';
import type { RoleId } from '../../core/models/authority';
import { usePersonaStore } from '../../core/store/usePersonaStore';
import { useReplayStore } from '../../core/store/useReplayStore';

export const TopBar: React.FC = () => {
  const role = usePersonaStore((s) => s.role);
  const setRole = usePersonaStore((s) => s.setRole);
  const stopReplay = useReplayStore((s) => s.stopReplay);
  const location = useLocation();
  const navigate = useNavigate();

  const meta = ROLE_CONFIG[role];
  const currentNav = meta.nav.find((n) => n.path === location.pathname);
  const crumbTitle = currentNav ? currentNav.label : meta.nav[0].label;

  const handleRoleChange = (nextRole: RoleId) => {
    stopReplay();
    setRole(nextRole);
    navigate(ROLE_CONFIG[nextRole].nav[0].path);
  };

  return (
    <header className="top">
      <div className="crumb">
        Workspace / <b>{crumbTitle}</b>
      </div>
      <select
        className="role"
        aria-label="Active Role Selector"
        value={role}
        onChange={(e) => handleRoleChange(e.target.value as RoleId)}
      >
        {(Object.keys(ROLE_CONFIG) as RoleId[]).map((rKey) => (
          <option key={rKey} value={rKey}>
            {ROLE_CONFIG[rKey].label}
          </option>
        ))}
      </select>
    </header>
  );
};
