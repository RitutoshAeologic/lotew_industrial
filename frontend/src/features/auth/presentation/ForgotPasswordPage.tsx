import React, { useState } from 'react';
import { Link } from 'react-router-dom';
import { getErrorMessage } from '../../../core/network/networkException';
import { useAuthStore } from '../../../core/store/useAuthStore';

export const ForgotPasswordPage: React.FC = () => {
  const requestPasswordReset = useAuthStore((s) => s.requestPasswordReset);
  const [email, setEmail] = useState('');
  const [sent, setSent] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setSubmitting(true);
    try {
      await requestPasswordReset(email.trim());
      setSent(true);
    } catch (err) {
      setError(getErrorMessage(err));
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <main className="auth-shell">
      <div className="auth-card auth-card-centered">
        <div className="auth-brand">
          <div className="logo">
            lot<span>ew</span>
            <small>PASSWORD RECOVERY</small>
          </div>
        </div>

        <h1 className="auth-title">Reset your password</h1>
        <p className="auth-subtitle">
          Enter your invited work email. If an active account matches, we will send a time-limited reset link.
        </p>

        {error ? (
          <div className="auth-alert err" role="alert">
            {error}
          </div>
        ) : null}

        {sent ? (
          <div className="auth-alert ok">
            If an account exists for <b>{email}</b>, a password reset link has been sent to that email address.
          </div>
        ) : (
          <form onSubmit={handleSubmit} className="auth-form">
            <div className="field">
              <label htmlFor="forgotEmail">Work email</label>
              <input
                id="forgotEmail"
                type="email"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                placeholder="name@company.com"
                required
              />
            </div>
            <button type="submit" className="btn primary auth-submit" disabled={submitting}>
              {submitting ? 'Sending reset link...' : 'Send reset email'}
            </button>
          </form>
        )}

        <div className="auth-footer">
          <Link to="/login" className="auth-link">
            Back to Sign in
          </Link>
        </div>
      </div>
    </main>
  );
};
