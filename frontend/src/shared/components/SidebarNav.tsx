import React from 'react';
import { useLocation, useNavigate } from 'react-router-dom';
import { ROLE_CONFIG } from '../../core/constants/appConstants';
import { usePersonaStore } from '../../core/store/usePersonaStore';
import { useReplayStore } from '../../core/store/useReplayStore';

export const SidebarNav: React.FC = () => {
  const role = usePersonaStore((s) => s.role);
  const stopReplay = useReplayStore((s) => s.stopReplay);
  const location = useLocation();
  const navigate = useNavigate();

  const meta = ROLE_CONFIG[role];

  const handleNavigate = (path: string) => {
    if (location.pathname.includes('/replay') && !path.includes('/replay')) {
      stopReplay();
    }
    navigate(path);
  };

  return (
    <aside className="side">
      <div className="logo">
        lot<span>ew</span>
        <small>INDUSTRIAL AUTHORITY</small>
      </div>

      <div className="tenant">
        <label>Current workspace</label>
        <b>{meta.tenant}</b>
        <span className="small muted">{meta.desc}</span>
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
        Lotew Industrial · React Workspace
        <br />
        Demonstration environment · fictional data
      </div>
    </aside>
  );
};
