import React from 'react';
import { useNavigate } from 'react-router-dom';
import { roleDefaultPath, useAuthStore } from '../../../core/store/useAuthStore';

export const UnauthorizedPage: React.FC = () => {
  const user = useAuthStore((s) => s.user);
  const logout = useAuthStore((s) => s.logout);
  const navigate = useNavigate();

  return (
    <main className="auth-shell">
      <div className="auth-card auth-card-centered">
        <div className="auth-brand" style={{ flexDirection: 'column', gap: '8px' }}>
          <div className="logo">
            lot<span>ew</span>
            <small>ACCESS RESTRICTED</small>
          </div>
          <span className="pill red">403 Forbidden</span>
        </div>
        <h1 className="auth-title">Permission required</h1>
        <p className="auth-subtitle">
          Your signed-in role (<b>{user?.role || 'guest'}</b>) is not authorized to open this workspace route.
        </p>
        <div style={{ display: 'flex', gap: 10, marginTop: 16, justifyContent: 'center' }}>
          <button
            type="button"
            className="btn primary"
            onClick={() => navigate(user ? roleDefaultPath(user.role) : '/login', { replace: true })}
          >
            Go to my workspace
          </button>
          <button
            type="button"
            className="btn"
            onClick={() => {
              logout();
              navigate('/login', { replace: true });
            }}
          >
            Sign out
          </button>
        </div>
      </div>
    </main>
  );
};
