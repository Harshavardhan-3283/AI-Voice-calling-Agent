import React, { useState, useEffect } from 'react';
import { Lock, Mail, Eye, EyeOff } from 'lucide-react';
import { api } from '../services/api';
import { persistSession } from '../services/authContext';

interface LoginPageProps {
  onLoggedIn: (mustChangePassword: boolean) => void;
}

const GOOGLE_ERROR_MESSAGES: Record<string, string> = {
  cancelled: 'Google sign-in was cancelled.',
  auth_failed: 'Google sign-in failed. Please try again.',
  missing_code: 'Google did not return an authorization code.',
  no_id_token: 'Google did not return a verified identity.',
  deactivated: 'Your account or organization is currently deactivated. Please contact your administrator.',
  email_conflict: 'This email is already linked to a different Google account.',
  admin_email: 'This email belongs to a Company Admin account. Please sign in through the Admin portal.',
  no_account: 'No account was found for this Google email. Client accounts must be created by an administrator.',
  unverified_email: 'Your Google email is not verified.',
  not_configured: 'Google sign-in is not configured on the server.',
  email_mismatch: 'Google email must match your account email to link.',
};

function GoogleMark({ className }: { className?: string }) {
  return (
    <svg className={className} viewBox="0 0 48 48" aria-hidden="true">
      <path fill="#FFC107" d="M43.6 20.1H42V20H24v8h11.3C33.7 32.7 29.3 36 24 36c-6.6 0-12-5.4-12-12s5.4-12 12-12c3.1 0 5.8 1.1 8 3l5.7-5.7C34.2 6.1 29.4 4 24 4 12.9 4 4 12.9 4 24s8.9 20 20 20 20-8.9 20-20c0-1.3-.1-2.6-.4-3.9z" />
      <path fill="#FF3D00" d="M6.3 14.7l6.6 4.8C14.7 16.1 19 12 24 12c3.1 0 5.8 1.1 8 3l5.7-5.7C34.2 6.1 29.4 4 24 4 16.3 4 9.7 8.3 6.3 14.7z" />
      <path fill="#4CAF50" d="M24 44c5.2 0 10-2 13.6-5.2l-6.3-5.3C29.2 35.1 26.7 36 24 36c-5.3 0-9.7-3.3-11.3-7.9l-6.5 5C9.5 39.6 16.2 44 24 44z" />
      <path fill="#1976D2" d="M43.6 20.1H42V20H24v8h11.3c-.8 2.2-2.2 4.1-4.1 5.5l6.3 5.3C39.1 37.1 44 32 44 24c0-1.3-.1-2.6-.4-3.9z" />
    </svg>
  );
}

function stripGoogleParamsFromUrl() {
  try {
    const url = new URL(window.location.href);
    url.searchParams.delete('google_ticket');
    url.searchParams.delete('google_error');
    window.history.replaceState({}, '', url.pathname + url.search + url.hash);
  } catch {
    /* ignore */
  }
}

export const LoginPage: React.FC<LoginPageProps> = ({ onLoggedIn }) => {
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [showPassword, setShowPassword] = useState(false);
  const [loading, setLoading] = useState(false);
  const [googleLoading, setGoogleLoading] = useState(false);
  const [mode, setMode] = useState<'login' | 'mfa' | 'forgot' | 'reset'>(() => {
    try {
      const rt = new URLSearchParams(window.location.search).get('reset_token');
      return rt ? 'reset' : 'login';
    } catch {
      return 'login';
    }
  });
  const [challengeToken, setChallengeToken] = useState('');
  const [mfaCode, setMfaCode] = useState('');
  const [resetToken, setResetToken] = useState(() => {
    try {
      const sp = new URLSearchParams(window.location.search);
      const rt = sp.get('reset_token') || '';
      if (rt) {
        sp.delete('reset_token');
        window.history.replaceState({}, '', `${window.location.pathname}${sp.toString() ? `?${sp}` : ''}${window.location.hash}`);
      }
      return rt;
    } catch {
      return '';
    }
  });
  const [resetNewPwd, setResetNewPwd] = useState('');
  const [resetConfirmPwd, setResetConfirmPwd] = useState('');
  const [infoMsg, setInfoMsg] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(() => {
    try {
      const reason = sessionStorage.getItem('client_deactivated_reason');
      if (reason) {
        sessionStorage.removeItem('client_deactivated_reason');
        return reason;
      }
    } catch {
      /* ignore */
    }
    return null;
  });

  // Complete Google OAuth redirect (one-time ticket → JWT)
  useEffect(() => {
    let cancelled = false;
    const run = async () => {
      try {
        const searchParams = new URLSearchParams(window.location.search);
        const ticket = searchParams.get('google_ticket');
        const googleError = searchParams.get('google_error');
        if (googleError) {
          setError(GOOGLE_ERROR_MESSAGES[googleError] || GOOGLE_ERROR_MESSAGES.auth_failed);
          stripGoogleParamsFromUrl();
          return;
        }
        if (!ticket) return;
        setGoogleLoading(true);
        setError(null);
        const res = await api.googleExchange(ticket);
        if (cancelled) return;
        stripGoogleParamsFromUrl();
        persistSession(res);
        onLoggedIn(Boolean(res.must_change_password));
      } catch (err: any) {
        if (!cancelled) {
          setError(err?.message || 'Google sign-in failed. Please try again.');
          stripGoogleParamsFromUrl();
        }
      } finally {
        if (!cancelled) setGoogleLoading(false);
      }
    };
    void run();
    return () => {
      cancelled = true;
    };
  }, [onLoggedIn]);

  const startGoogle = () => {
    setError(null);
    setGoogleLoading(true);
    const returnTo = `${window.location.origin}/login`;
    window.location.href = api.googleStartUrl({
      mode: 'login',
      return_to: returnTo,
    });
  };

  const handleLogin = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setInfoMsg(null);
    setLoading(true);
    try {
      const res = await api.login(email.trim(), password);
      if (res?.mfa_required && res?.challenge_token) {
        setChallengeToken(res.challenge_token);
        setMfaCode('');
        setMode('mfa');
        return;
      }
      persistSession(res);
      onLoggedIn(Boolean(res.must_change_password));
    } catch (err: any) {
      setError(err?.message || 'Login failed. Check your email and password.');
    } finally {
      setLoading(false);
    }
  };

  const handleMfaVerify = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setLoading(true);
    try {
      const res = await api.verifyMfa(challengeToken, mfaCode.trim());
      persistSession(res);
      onLoggedIn(Boolean(res.must_change_password));
    } catch (err: any) {
      setError(err?.message || 'Invalid MFA verification code.');
    } finally {
      setLoading(false);
    }
  };

  const handleForgotPassword = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setInfoMsg(null);
    setLoading(true);
    try {
      const res = await api.forgotPassword(email.trim());
      setInfoMsg(res?.message || 'If an active account exists for that email, password reset instructions have been sent.');
    } catch (err: any) {
      setError(err?.message || 'Could not process password reset request.');
    } finally {
      setLoading(false);
    }
  };

  const handleResetPassword = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setInfoMsg(null);
    if (resetNewPwd.length < 8) {
      setError('New password must be at least 8 characters.');
      return;
    }
    if (resetNewPwd !== resetConfirmPwd) {
      setError('Passwords do not match.');
      return;
    }
    setLoading(true);
    try {
      const res = await api.resetPassword(resetToken.trim(), resetNewPwd);
      setInfoMsg(res?.message || 'Password reset successfully. Please sign in.');
      setResetToken('');
      setResetNewPwd('');
      setResetConfirmPwd('');
      setMode('login');
    } catch (err: any) {
      setError(err?.message || 'Failed to reset password.');
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="min-h-screen bg-zinc-100 flex items-center justify-center p-4">
      <div className="w-full max-w-sm bg-white rounded-xl border border-zinc-200 shadow-sm p-5 sm:p-6 space-y-4">
        <div className="flex items-center justify-between">
          <a
            href={(import.meta.env.VITE_LANDING_URL as string | undefined) || 'http://localhost:5000'}
            className="text-[11px] text-zinc-500 hover:text-zinc-900 transition font-medium"
          >
            ← Back to website
          </a>
        </div>

        <div className="space-y-1 text-center">
          <h1 className="text-lg font-bold text-zinc-900 tracking-tight">
            Client Portal Sign In
          </h1>
          <p className="text-[11px] text-zinc-500 leading-relaxed">
            Sign in with your admin-provisioned Pay as you go credentials.
          </p>
        </div>

        {infoMsg && (
          <div className="text-xs text-emerald-800 bg-emerald-50 border border-emerald-200 rounded-xl px-3 py-2.5 leading-relaxed">
            {infoMsg}
          </div>
        )}

        {error && (
          <div className="text-xs text-red-700 bg-red-50 border border-red-200 rounded-xl px-3 py-2.5 leading-relaxed">
            {error}
          </div>
        )}

        {mode === 'mfa' && (
          <form onSubmit={handleMfaVerify} className="space-y-4">
            <p className="text-xs text-zinc-600">
              Enter the 6-digit code from your authenticator app or an unused recovery code.
            </p>
            <div>
              <label className="block text-xs font-semibold text-zinc-700 mb-1.5">Verification Code</label>
              <input
                type="text"
                required
                autoFocus
                value={mfaCode}
                onChange={(e) => setMfaCode(e.target.value)}
                placeholder="123456 or XXXX-XXXX"
                className="w-full px-3 py-2.5 bg-zinc-50 border border-zinc-200 rounded-xl text-sm text-zinc-900 focus:outline-none focus:ring-1 focus:ring-zinc-900"
              />
            </div>
            <button
              type="submit"
              disabled={loading}
              className="w-full py-2.5 bg-zinc-900 hover:bg-zinc-800 disabled:opacity-60 text-white text-sm font-semibold rounded-lg transition cursor-pointer"
            >
              {loading ? 'Verifying…' : 'Verify & Sign In'}
            </button>
            <button
              type="button"
              onClick={() => { setMode('login'); setError(null); setChallengeToken(''); }}
              className="w-full text-xs text-zinc-500 hover:text-zinc-900 cursor-pointer"
            >
              ← Back to Sign In
            </button>
          </form>
        )}

        {mode === 'forgot' && (
          <form onSubmit={handleForgotPassword} className="space-y-4">
            <p className="text-xs text-zinc-600">
              Enter your registered email to receive a one-time password reset link.
            </p>
            <div>
              <label className="block text-xs font-semibold text-zinc-700 mb-1.5">Email</label>
              <input
                type="email"
                required
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                placeholder="login@yourcompany.com"
                className="w-full px-3 py-2.5 bg-zinc-50 border border-zinc-200 rounded-xl text-sm text-zinc-900 focus:outline-none focus:ring-1 focus:ring-zinc-900"
              />
            </div>
            <button
              type="submit"
              disabled={loading}
              className="w-full py-2.5 bg-zinc-900 hover:bg-zinc-800 disabled:opacity-60 text-white text-sm font-semibold rounded-lg transition cursor-pointer"
            >
              {loading ? 'Sending…' : 'Send Reset Link'}
            </button>
            <div className="flex items-center justify-between text-xs">
              <button
                type="button"
                onClick={() => { setMode('login'); setError(null); }}
                className="text-zinc-500 hover:text-zinc-900 cursor-pointer"
              >
                ← Back to Sign In
              </button>
              <button
                type="button"
                onClick={() => { setMode('reset'); setError(null); }}
                className="text-zinc-700 hover:text-zinc-900 font-medium cursor-pointer"
              >
                Have a reset token?
              </button>
            </div>
          </form>
        )}

        {mode === 'reset' && (
          <form onSubmit={handleResetPassword} className="space-y-3">
            <div>
              <label className="block text-xs font-semibold text-zinc-700 mb-1">Reset Token</label>
              <input
                type="text"
                required
                value={resetToken}
                onChange={(e) => setResetToken(e.target.value)}
                placeholder="Paste token from reset email"
                className="w-full px-3 py-2 bg-zinc-50 border border-zinc-200 rounded-xl text-sm text-zinc-900 focus:outline-none focus:ring-1 focus:ring-zinc-900"
              />
            </div>
            <div>
              <label className="block text-xs font-semibold text-zinc-700 mb-1">New Password</label>
              <input
                type="password"
                required
                minLength={8}
                value={resetNewPwd}
                onChange={(e) => setResetNewPwd(e.target.value)}
                className="w-full px-3 py-2 bg-zinc-50 border border-zinc-200 rounded-xl text-sm text-zinc-900 focus:outline-none focus:ring-1 focus:ring-zinc-900"
              />
            </div>
            <div>
              <label className="block text-xs font-semibold text-zinc-700 mb-1">Confirm New Password</label>
              <input
                type="password"
                required
                minLength={8}
                value={resetConfirmPwd}
                onChange={(e) => setResetConfirmPwd(e.target.value)}
                className="w-full px-3 py-2 bg-zinc-50 border border-zinc-200 rounded-xl text-sm text-zinc-900 focus:outline-none focus:ring-1 focus:ring-zinc-900"
              />
            </div>
            <button
              type="submit"
              disabled={loading}
              className="w-full py-2.5 bg-zinc-900 hover:bg-zinc-800 disabled:opacity-60 text-white text-sm font-semibold rounded-lg transition cursor-pointer"
            >
              {loading ? 'Resetting…' : 'Set New Password'}
            </button>
            <button
              type="button"
              onClick={() => { setMode('login'); setError(null); }}
              className="w-full text-xs text-zinc-500 hover:text-zinc-900 cursor-pointer"
            >
              ← Back to Sign In
            </button>
          </form>
        )}

        {mode === 'login' && (
        <form onSubmit={handleLogin} className="space-y-4">
          <div>
            <label className="block text-xs font-semibold text-zinc-700 mb-1.5">Email</label>
            <div className="relative">
              <Mail className="w-4 h-4 text-zinc-400 absolute left-3 top-1/2 -translate-y-1/2" />
              <input
                type="email"
                required
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                placeholder="login@yourcompany.com"
                className="w-full pl-10 pr-3 py-2.5 bg-zinc-50 border border-zinc-200 rounded-xl text-sm text-zinc-900 focus:outline-none focus:ring-1 focus:ring-zinc-900"
              />
            </div>
          </div>

          <div>
            <div className="flex items-center justify-between mb-1.5">
              <label className="block text-xs font-semibold text-zinc-700">Password</label>
              <button
                type="button"
                onClick={() => { setMode('forgot'); setError(null); setInfoMsg(null); }}
                className="text-[11px] font-medium text-zinc-500 hover:text-zinc-900 cursor-pointer"
              >
                Forgot password?
              </button>
            </div>
            <div className="relative">
              <Lock className="w-4 h-4 text-zinc-400 absolute left-3 top-1/2 -translate-y-1/2" />
              <input
                type={showPassword ? 'text' : 'password'}
                required
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                placeholder="Your account password"
                className="w-full pl-10 pr-10 py-2.5 bg-zinc-50 border border-zinc-200 rounded-xl text-sm text-zinc-900 focus:outline-none focus:ring-1 focus:ring-zinc-900"
              />
              <button
                type="button"
                onClick={() => setShowPassword(!showPassword)}
                className="absolute right-3 top-1/2 -translate-y-1/2 p-1 text-zinc-400 hover:text-zinc-600 transition rounded-md cursor-pointer"
                title={showPassword ? 'Hide password' : 'Show password'}
                tabIndex={-1}
              >
                {showPassword ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
              </button>
            </div>
          </div>

          <button
            type="submit"
            disabled={loading || googleLoading}
            className="w-full py-2.5 bg-zinc-900 hover:bg-zinc-800 disabled:opacity-60 text-white text-sm font-semibold rounded-lg transition cursor-pointer"
          >
            {loading ? 'Signing in…' : 'Sign In'}
          </button>

          <div className="space-y-3">
            <div className="relative flex items-center gap-3">
              <div className="flex-1 h-px bg-zinc-200" />
              <span className="text-[10px] font-semibold uppercase tracking-wider text-zinc-400">or</span>
              <div className="flex-1 h-px bg-zinc-200" />
            </div>
            <button
              type="button"
              onClick={startGoogle}
              disabled={loading || googleLoading}
              className="w-full py-2.5 bg-white hover:bg-zinc-50 disabled:opacity-60 text-zinc-800 text-sm font-semibold rounded-xl border border-zinc-200 transition cursor-pointer flex items-center justify-center gap-2.5 shadow-sm"
            >
              <GoogleMark className="w-4 h-4 shrink-0" />
              {googleLoading ? 'Continuing with Google…' : 'Sign in with Google'}
            </button>
          </div>
        </form>
        )}
      </div>
    </div>
  );
};
