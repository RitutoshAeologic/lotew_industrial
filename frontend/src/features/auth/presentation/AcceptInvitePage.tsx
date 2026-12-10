import React, { useEffect, useState } from 'react';
import { Link, useNavigate, useSearchParams } from 'react-router-dom';
import type { InvitePreview } from '../../../core/models/authority';
import { getErrorMessage } from '../../../core/network/networkException';
import { roleDefaultPath, useAuthStore } from '../../../core/store/useAuthStore';

export const AcceptInvitePage: React.FC = () => {
  const [params] = useSearchParams();
  const token = params.get('token') || '';
  const previewInvite = useAuthStore((s) => s.previewInvite);
  const acceptInvite = useAuthStore((s) => s.acceptInvite);
  const navigate = useNavigate();

  const [preview, setPreview] = useState<InvitePreview | null>(null);
  const [fullName, setFullName] = useState('');
  const [password, setPassword] = useState('');
  const [confirmPwd, setConfirmPwd] = useState('');
  const [showPassword, setShowPassword] = useState(false);
  const [loading, setLoading] = useState(true);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!token) {
      setError('Missing invitation token in link.');
      setLoading(false);
      return;
    }
    let mounted = true;
    previewInvite(token)
      .then((info) => {
        if (!mounted) return;
        setPreview(info);
        setFullName(info.full_name || '');
        setLoading(false);
      })
      .catch((err) => {
        if (!mounted) return;
        setError(getErrorMessage(err));
        setLoading(false);
      });
    return () => {
      mounted = false;
    };
  }, [token, previewInvite]);

  const handleAccept = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    if (password.length < 8) {
      setError('Password must be at least 8 characters long.');
      return;
    }
    if (password !== confirmPwd) {
      setError('Passwords do not match.');
      return;
    }
    setSubmitting(true);
    try {
      const user = await acceptInvite(token, password, fullName.trim() || undefined);
      navigate(roleDefaultPath(user.role), { replace: true });
    } catch (err) {
      setError(getErrorMessage(err));
      setSubmitting(false);
    }
  };

  return (
    <main className="auth-shell">
      <div className="auth-card auth-card-centered">
        <div className="auth-brand" style={{ flexDirection: 'column', gap: '8px' }}>
          <div className="logo">
            lot<span>ew</span>
            <small>INVITATION ACTIVATION</small>
          </div>
          {preview ? <span className="pill green">{preview.role.toUpperCase()}</span> : null}
        </div>

        <h1 className="auth-title">Accept Workspace Invitation</h1>

        {loading ? <p className="muted">Validating invitation link...</p> : null}

        {error ? (
          <div className="auth-alert err" role="alert">
            {error}
          </div>
        ) : null}

        {preview ? (
          <>
            <div className="auth-meta-box" style={{ textAlign: 'left' }}>
              <div>
                <span className="muted">Invited Email:</span> <b>{preview.email}</b>
              </div>
              <div>
                <span className="muted">Role:</span> <b>{preview.role}</b>
              </div>
              <div>
                <span className="muted">Organization / Tenant:</span>{' '}
                <b>{preview.insurer_org_name || preview.tenant_id}</b>
              </div>
            </div>

            <form onSubmit={handleAccept} className="auth-form">
              <div className="field">
                <label htmlFor="inviteFullName">Full name</label>
                <input
                  id="inviteFullName"
                  type="text"
                  value={fullName}
                  onChange={(e) => setFullName(e.target.value)}
                  required
                />
              </div>

              <div className="field">
                <label htmlFor="invitePassword">Create password (min 8 characters)</label>
                <div className="auth-password-wrap">
                  <input
                    id="invitePassword"
                    type={showPassword ? 'text' : 'password'}
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                    minLength={8}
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

              <div className="field">
                <label htmlFor="inviteConfirmPassword">Confirm password</label>
                <input
                  id="inviteConfirmPassword"
                  type={showPassword ? 'text' : 'password'}
                  value={confirmPwd}
                  onChange={(e) => setConfirmPwd(e.target.value)}
                  minLength={8}
                  required
                />
              </div>

              <button type="submit" className="btn primary auth-submit" disabled={submitting}>
                {submitting ? 'Activating account...' : 'Activate & Sign in'}
              </button>
            </form>
          </>
        ) : null}

        <div className="auth-footer">
          <Link to="/login" className="auth-link">
            Return to Sign in
          </Link>
        </div>
      </div>
    </main>
  );
};
