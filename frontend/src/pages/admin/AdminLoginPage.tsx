import React, { useState } from 'react';
import { ShieldCheck, AlertCircle, Bot, Eye, EyeOff } from 'lucide-react';
import { api } from '../../services/api';
import { clearAdminSession, persistAdminSession } from '../../services/adminAuth';

interface AdminLoginPageProps {
  onLoggedIn: () => void;
}

export const AdminLoginPage: React.FC<AdminLoginPageProps> = ({ onLoggedIn }) => {
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [showPassword, setShowPassword] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [infoMsg, setInfoMsg] = useState<string | null>(null);
  const [mode, setMode] = useState<'login' | 'mfa' | 'forgot' | 'reset'>(() => {
    try {
      return new URLSearchParams(window.location.search).get('reset_token') ? 'reset' : 'login';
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

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setInfoMsg(null);
    setLoading(true);
    try {
      const res = await api.adminLogin(email.trim(), password);
      if (res?.mfa_required && res?.challenge_token) {
        setChallengeToken(res.challenge_token);
        setMfaCode('');
        setMode('mfa');
        return;
      }
      if (!res?.access_token || !res?.admin) {
        throw new Error('Login succeeded but no access token was returned');
      }
      persistAdminSession(res.access_token, res.admin);
      await api.adminMe();
      onLoggedIn();
    } catch (err: any) {
      clearAdminSession();
      setError(err?.message || 'Admin login failed');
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
      if (!res?.access_token || !res?.admin) {
        throw new Error('MFA verification did not return an admin session.');
      }
      persistAdminSession(res.access_token, res.admin);
      await api.adminMe();
      onLoggedIn();
    } catch (err: any) {
      clearAdminSession();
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
      setError(err?.message || 'Could not process reset request.');
    } finally {
      setLoading(false);
    }
  };

  const handleResetPassword = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setInfoMsg(null);
    if (resetNewPwd.length < 12) {
      setError('Admin password must be at least 12 characters with upper, lower, number, and symbol.');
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
      setError(err?.message || 'Password reset failed.');
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="min-h-screen bg-zinc-950 flex items-center justify-center p-6">
      <div className="w-full max-w-md bg-zinc-900 border border-zinc-800 rounded-2xl p-8 shadow-2xl">
        <div className="flex items-center gap-3 mb-6">
          <div className="w-10 h-10 rounded-xl bg-zinc-800 flex items-center justify-center">
            <Bot className="w-5 h-5 text-emerald-400" />
          </div>
          <div>
            <h1 className="text-lg font-bold text-white tracking-tight">Company Admin</h1>
            <p className="text-[11px] text-zinc-500">Agent Voice CRM</p>
          </div>
        </div>

        <div className="flex items-center gap-2 mb-4 text-[11px] text-emerald-400/90">
          <ShieldCheck className="w-3.5 h-3.5" />
          Admin authentication required · use http://localhost:3001
        </div>

        {infoMsg && (
          <div className="mb-4 px-3 py-2 rounded-xl bg-emerald-500/10 border border-emerald-500/30 text-emerald-300 text-xs">
            {infoMsg}
          </div>
        )}

        {error && (
          <div className="mb-4 px-3 py-2 rounded-xl bg-rose-500/10 border border-rose-500/30 text-rose-300 text-xs flex items-center gap-2">
            <AlertCircle className="w-3.5 h-3.5 shrink-0" />
            {error}
          </div>
        )}

        {mode === 'mfa' && (
          <form onSubmit={handleMfaVerify} className="space-y-3">
            <p className="text-xs text-zinc-400">Enter your 6-digit authenticator code or recovery code.</p>
            <input
              type="text"
              required
              autoFocus
              value={mfaCode}
              onChange={(e) => setMfaCode(e.target.value)}
              placeholder="123456 or XXXX-XXXX"
              className="w-full px-3 py-2.5 rounded-xl bg-zinc-950 border border-zinc-700 text-white text-sm focus:outline-none focus:ring-1 focus:ring-emerald-500/50"
            />
            <button
              type="submit"
              disabled={loading}
              className="w-full py-2.5 rounded-xl bg-emerald-600 hover:bg-emerald-500 text-white text-sm font-semibold disabled:opacity-50"
            >
              {loading ? 'Verifying…' : 'Verify & Enter Admin'}
            </button>
            <button
              type="button"
              onClick={() => { setMode('login'); setError(null); setChallengeToken(''); }}
              className="w-full text-xs text-zinc-400 hover:text-white cursor-pointer"
            >
              ← Back to Sign In
            </button>
          </form>
        )}

        {mode === 'forgot' && (
          <form onSubmit={handleForgotPassword} className="space-y-3">
            <label className="block text-xs text-zinc-400">
              Admin email
              <input
                type="email"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                required
                className="mt-1 w-full px-3 py-2.5 rounded-xl bg-zinc-950 border border-zinc-700 text-white text-sm focus:outline-none focus:ring-1 focus:ring-emerald-500/50"
              />
            </label>
            <button
              type="submit"
              disabled={loading}
              className="w-full py-2.5 rounded-xl bg-emerald-600 hover:bg-emerald-500 text-white text-sm font-semibold disabled:opacity-50"
            >
              {loading ? 'Sending…' : 'Send Reset Link'}
            </button>
            <div className="flex items-center justify-between text-xs">
              <button type="button" onClick={() => { setMode('login'); setError(null); }} className="text-zinc-400 hover:text-white cursor-pointer">
                ← Back
              </button>
              <button type="button" onClick={() => { setMode('reset'); setError(null); }} className="text-emerald-400 hover:text-emerald-300 cursor-pointer">
                Have a reset token?
              </button>
            </div>
          </form>
        )}

        {mode === 'reset' && (
          <form onSubmit={handleResetPassword} className="space-y-3">
            <input
              type="text"
              required
              value={resetToken}
              onChange={(e) => setResetToken(e.target.value)}
              placeholder="Reset token"
              className="w-full px-3 py-2.5 rounded-xl bg-zinc-950 border border-zinc-700 text-white text-sm focus:outline-none focus:ring-1 focus:ring-emerald-500/50"
            />
            <input
              type="password"
              required
              minLength={12}
              value={resetNewPwd}
              onChange={(e) => setResetNewPwd(e.target.value)}
              placeholder="New password (12+ chars, mixed case, digit, symbol)"
              className="w-full px-3 py-2.5 rounded-xl bg-zinc-950 border border-zinc-700 text-white text-sm focus:outline-none focus:ring-1 focus:ring-emerald-500/50"
            />
            <input
              type="password"
              required
              minLength={12}
              value={resetConfirmPwd}
              onChange={(e) => setResetConfirmPwd(e.target.value)}
              placeholder="Confirm new password"
              className="w-full px-3 py-2.5 rounded-xl bg-zinc-950 border border-zinc-700 text-white text-sm focus:outline-none focus:ring-1 focus:ring-emerald-500/50"
            />
            <button
              type="submit"
              disabled={loading}
              className="w-full py-2.5 rounded-xl bg-emerald-600 hover:bg-emerald-500 text-white text-sm font-semibold disabled:opacity-50"
            >
              {loading ? 'Resetting…' : 'Set New Password'}
            </button>
            <button type="button" onClick={() => { setMode('login'); setError(null); }} className="w-full text-xs text-zinc-400 hover:text-white cursor-pointer">
              ← Back to Sign In
            </button>
          </form>
        )}

        {mode === 'login' && (
        <form onSubmit={handleSubmit} className="space-y-3">
          <label className="block text-xs text-zinc-400">
            Admin email
            <input
              type="email"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              required
              className="mt-1 w-full px-3 py-2.5 rounded-xl bg-zinc-950 border border-zinc-700 text-white text-sm focus:outline-none focus:ring-1 focus:ring-emerald-500/50"
            />
          </label>
          <div className="block text-xs text-zinc-400">
            <div className="flex items-center justify-between mb-1">
              <span>Password</span>
              <button
                type="button"
                onClick={() => { setMode('forgot'); setError(null); setInfoMsg(null); }}
                className="text-[11px] text-zinc-400 hover:text-emerald-400 cursor-pointer"
              >
                Forgot password?
              </button>
            </div>
            <div className="relative">
              <input
                type={showPassword ? 'text' : 'password'}
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                required
                className="w-full pl-3 pr-10 py-2.5 rounded-xl bg-zinc-950 border border-zinc-700 text-white text-sm focus:outline-none focus:ring-1 focus:ring-emerald-500/50"
              />
              <button
                type="button"
                onClick={() => setShowPassword(!showPassword)}
                className="absolute right-3 top-1/2 -translate-y-1/2 p-1 text-zinc-400 hover:text-zinc-200 transition rounded-md cursor-pointer"
                title={showPassword ? 'Hide password' : 'Show password'}
                tabIndex={-1}
              >
                {showPassword ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
              </button>
            </div>
          </div>
          <button
            type="submit"
            disabled={loading}
            className="w-full mt-2 py-2.5 rounded-xl bg-emerald-600 hover:bg-emerald-500 text-white text-sm font-semibold disabled:opacity-50"
          >
            {loading ? 'Signing in…' : 'Sign in to Admin Portal'}
          </button>
        </form>
        )}

        <p className="mt-4 text-[10px] text-zinc-600 leading-relaxed">
          Sign in with the admin email and password configured in the server environment.
        </p>
      </div>
    </div>
  );
};
