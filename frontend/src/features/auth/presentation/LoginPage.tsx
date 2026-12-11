import React, { useState } from 'react';
import { Link, useLocation, useNavigate, useSearchParams } from 'react-router-dom';
import { ROLE_CONFIG } from '../../../core/constants/appConstants';
import { getErrorMessage } from '../../../core/network/networkException';
import { roleDefaultPath, useAuthStore } from '../../../core/store/useAuthStore';
import { useUiStore } from '../../../core/store/useUiStore';

export const LoginPage: React.FC = () => {
  const login = useAuthStore((s) => s.login);
  const loading = useAuthStore((s) => s.loading);
  const showToast = useUiStore((s) => s.showToast);
  const navigate = useNavigate();
  const location = useLocation();
  const [searchParams] = useSearchParams();

  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [showPassword, setShowPassword] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const resetSuccess = searchParams.get('reset') === 'ok';

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    try {
      const user = await login(email.trim(), password);
      const signedInName =
        user.full_name?.replace(/\s*\([^)]*\)\s*$/, '').trim() || user.email;
      showToast(`${signedInName} signed in successfully.`, {
        tone: 'success',
        title: 'Signed in',
      });
      const fromPath = (location.state as { from?: string } | null)?.from;
      const roleBase = ROLE_CONFIG[user.role]?.basePath || '';
      const target =
        fromPath && roleBase && fromPath.startsWith(roleBase)
          ? fromPath
          : roleDefaultPath(user.role);
      navigate(target, { replace: true });
    } catch (err) {
      setError(getErrorMessage(err));
    }
  };

  return (
    <main className="auth-shell">
      <div className="auth-card auth-card-centered">
        <div className="auth-brand">
          <div className="logo">
            lot<span>ew</span>
            <small>INDUSTRIAL AUTHORITY</small>
          </div>
        </div>

        <h1 className="auth-title">Sign in to Lotew Industrial</h1>
        <p className="auth-subtitle">Sign in with your invited work email.</p>

        {resetSuccess ? (
          <div className="auth-alert ok" role="status">
            Password updated. Sign in with your new password.
          </div>
        ) : null}

        {error ? (
          <div className="auth-alert err" role="alert">
            {error}
          </div>
        ) : null}

        <form onSubmit={handleSubmit} className="auth-form">
          <div className="field">
            <label htmlFor="loginEmail">Work email</label>
            <input
              id="loginEmail"
              type="email"
              autoComplete="email"
              placeholder="name@company.com"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              required
            />
          </div>

          <div className="field">
            <label htmlFor="loginPassword">Password</label>
            <div className="auth-password-wrap">
              <input
                id="loginPassword"
                type={showPassword ? 'text' : 'password'}
                autoComplete="current-password"
                placeholder="Enter your password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                required
              />
              <button
                type="button"
                className="auth-eye-btn"
                aria-label={showPassword ? 'Hide password' : 'Show password'}
                onClick={() => setShowPassword((v) => !v)}
              >
                {showPassword ? (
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
                    <path d="M17.94 17.94A10.07 10.07 0 0 1 12 20c-7 0-11-8-11-8a18.45 18.45 0 0 1 5.06-5.94" />
                    <path d="M9.9 4.24A9.12 9.12 0 0 1 12 4c7 0 11 8 11 8a18.5 18.5 0 0 1-2.16 3.19" />
                    <line x1="1" y1="1" x2="23" y2="23" />
                  </svg>
                ) : (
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
                    <path d="M1 12s4-8 11-8 11 8 11 8-4 8-11 8-11-8-11-8z" />
                    <circle cx="12" cy="12" r="3" />
                  </svg>
                )}
              </button>
            </div>
          </div>

          <div className="auth-row-between" style={{ justifyContent: 'flex-end' }}>
            <Link to="/forgot-password" className="auth-link">
              Forgot password?
            </Link>
          </div>

          <button type="submit" className="btn primary auth-submit" disabled={loading}>
            {loading ? 'Signing in...' : 'Sign in'}
          </button>
        </form>

        <div className="auth-footer">
          Need access? Contact your organization administrator for an email invitation.
        </div>
      </div>
    </main>
  );
};
