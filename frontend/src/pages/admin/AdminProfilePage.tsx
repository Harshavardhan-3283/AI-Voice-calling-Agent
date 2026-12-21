import React, { useEffect, useState } from 'react';
import {
  UserRound,
  Mail,
  ShieldCheck,
  KeyRound,
  RefreshCw,
  CheckCircle2,
  AlertCircle,
  Eye,
  EyeOff,
} from 'lucide-react';
import { api } from '../../services/api';
import { getAdminUser, persistAdminSession, getAdminToken, AdminUserInfo } from '../../services/adminAuth';

export const AdminProfilePage: React.FC = () => {
  const [admin, setAdmin] = useState<AdminUserInfo | null>(getAdminUser());
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);

  const [currentPassword, setCurrentPassword] = useState('');
  const [newPassword, setNewPassword] = useState('');
  const [confirmPassword, setConfirmPassword] = useState('');
  const [showCurrentPassword, setShowCurrentPassword] = useState(false);
  const [showNewPassword, setShowNewPassword] = useState(false);
  const [showConfirmPassword, setShowConfirmPassword] = useState(false);
  const [pwdLoading, setPwdLoading] = useState(false);
  const [pwdMsg, setPwdMsg] = useState<{ type: 'ok' | 'err'; text: string } | null>(null);
  const [mfaSetupSecret, setMfaSetupSecret] = useState<string | null>(null);
  const [mfaSetupUri, setMfaSetupUri] = useState<string | null>(null);
  const [mfaCode, setMfaCode] = useState('');
  const [mfaDisablePwd, setMfaDisablePwd] = useState('');
  const [mfaRecoveryCodes, setMfaRecoveryCodes] = useState<string[] | null>(null);
  const [mfaLoading, setMfaLoading] = useState(false);
  const [mfaMsg, setMfaMsg] = useState<{ type: 'ok' | 'err'; text: string } | null>(null);

  const loadProfile = async () => {
    setLoading(true);
    setLoadError(null);
    try {
      const me = await api.adminMe();
      const next = {
        id: me.id,
        name: me.name,
        email: me.email,
        role: me.role,
        status: (me as any).status,
        portal: 'admin',
        mfa_enabled: Boolean((me as any).mfa_enabled),
      };
      setAdmin(next);
      const token = getAdminToken();
      if (token) persistAdminSession(token, next);
    } catch (err: any) {
      setLoadError(err?.message || 'Could not load profile');
      setAdmin(getAdminUser());
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadProfile();
  }, []);

  const handleChangePassword = async (e: React.FormEvent) => {
    e.preventDefault();
    setPwdMsg(null);
    if (newPassword.length < 12) {
      setPwdMsg({ type: 'err', text: 'Admin password must be at least 12 characters with uppercase, lowercase, number, and symbol.' });
      return;
    }
    if (newPassword !== confirmPassword) {
      setPwdMsg({ type: 'err', text: 'New password and confirmation do not match.' });
      return;
    }
    setPwdLoading(true);
    try {
      await api.adminChangePassword(currentPassword, newPassword);
      setCurrentPassword('');
      setNewPassword('');
      setConfirmPassword('');
      setPwdMsg({ type: 'ok', text: 'Password updated successfully.' });
    } catch (err: any) {
      setPwdMsg({ type: 'err', text: err?.message || 'Failed to update password' });
    } finally {
      setPwdLoading(false);
    }
  };

  const handleStartMfaSetup = async () => {
    setMfaMsg(null);
    setMfaRecoveryCodes(null);
    setMfaLoading(true);
    try {
      const res = await api.adminMfaSetup();
      setMfaSetupSecret(res.secret);
      setMfaSetupUri(res.otpauth_uri);
      setMfaCode('');
    } catch (err: any) {
      setMfaMsg({ type: 'err', text: err?.message || 'Could not start MFA setup.' });
    } finally {
      setMfaLoading(false);
    }
  };

  const handleEnableMfa = async (e: React.FormEvent) => {
    e.preventDefault();
    setMfaMsg(null);
    setMfaLoading(true);
    try {
      const res = await api.adminMfaEnable(mfaCode.trim());
      setMfaRecoveryCodes(res.recovery_codes || []);
      setMfaSetupSecret(null);
      setMfaSetupUri(null);
      setMfaCode('');
      if (admin) {
        const next = { ...admin, mfa_enabled: true };
        setAdmin(next);
        const token = getAdminToken();
        if (token) persistAdminSession(token, next);
      }
      setMfaMsg({ type: 'ok', text: 'Admin TOTP MFA enabled. Save your recovery codes below.' });
    } catch (err: any) {
      setMfaMsg({ type: 'err', text: err?.message || 'Invalid MFA code.' });
    } finally {
      setMfaLoading(false);
    }
  };

  const handleDisableMfa = async (e: React.FormEvent) => {
    e.preventDefault();
    setMfaMsg(null);
    setMfaLoading(true);
    try {
      await api.adminMfaDisable(mfaDisablePwd, mfaCode.trim());
      setMfaDisablePwd('');
      setMfaCode('');
      setMfaRecoveryCodes(null);
      if (admin) {
        const next = { ...admin, mfa_enabled: false };
        setAdmin(next);
        const token = getAdminToken();
        if (token) persistAdminSession(token, next);
      }
      setMfaMsg({ type: 'ok', text: 'Admin TOTP MFA disabled.' });
    } catch (err: any) {
      setMfaMsg({ type: 'err', text: err?.message || 'Could not disable MFA.' });
    } finally {
      setMfaLoading(false);
    }
  };

  if (loading) {
    return (
      <div className="py-20 text-center text-zinc-400 text-xs">
        <RefreshCw className="w-6 h-6 animate-spin mx-auto mb-2 text-zinc-500" />
        Loading profile…
      </div>
    );
  }

  return (
    <div className="space-y-6 max-w-xl">
      <div className="flex flex-col sm:flex-row sm:items-start sm:justify-between gap-3">
        <div>
          <div className="flex items-center gap-2 mb-1">
            <span className="px-2.5 py-0.5 rounded-full text-[10px] font-semibold uppercase tracking-wider bg-zinc-100 text-zinc-800 border border-zinc-200">
              Profile
            </span>
          </div>
          <h1 className="text-xl font-bold tracking-tight text-zinc-900">Admin Profile</h1>
          <p className="text-xs text-zinc-600 mt-0.5">Your account details only — not platform settings.</p>
        </div>
      </div>

      {loadError && (
        <div className="px-3 py-2 rounded-xl bg-rose-50 border border-rose-200 text-rose-700 text-xs flex items-center gap-2">
          <AlertCircle className="w-3.5 h-3.5 shrink-0" />
          {loadError}
        </div>
      )}

      <div className="space-y-4">
        <div className="flex items-center gap-3">
          <div className="w-12 h-12 rounded-xl bg-emerald-600 text-white flex items-center justify-center text-sm font-bold">
            {(admin?.name || 'A').slice(0, 2).toUpperCase()}
          </div>
          <div>
            <div className="text-sm font-bold text-zinc-900">{admin?.name || '—'}</div>
            <div className="text-[11px] text-zinc-500 flex items-center gap-1 mt-0.5">
              <ShieldCheck className="w-3 h-3 text-emerald-600" />
              {admin?.role || 'ADMIN'}
            </div>
          </div>
        </div>

        <div className="grid gap-3 pt-2 border-t border-zinc-100">
          <div className="flex items-center gap-2 text-xs text-zinc-700">
            <UserRound className="w-3.5 h-3.5 text-zinc-400" />
            <span className="text-zinc-500 w-16">Name</span>
            <span className="font-medium">{admin?.name || '—'}</span>
          </div>
          <div className="flex items-center gap-2 text-xs text-zinc-700">
            <Mail className="w-3.5 h-3.5 text-zinc-400" />
            <span className="text-zinc-500 w-16">Email</span>
            <span className="font-medium font-mono">{admin?.email || '—'}</span>
          </div>
        </div>
      </div>

      <div className="bg-white rounded-2xl border border-zinc-200 p-5 shadow-xs">
        <h2 className="text-sm font-bold text-zinc-900 flex items-center gap-2 mb-4">
          <KeyRound className="w-4 h-4 text-zinc-600" />
          Change password
        </h2>
        <form onSubmit={handleChangePassword} className="space-y-3">
          <div className="block text-xs text-zinc-500">
            <span className="block mb-1">Current password</span>
            <div className="relative">
              <input
                type={showCurrentPassword ? 'text' : 'password'}
                value={currentPassword}
                onChange={(e) => setCurrentPassword(e.target.value)}
                required
                className="w-full pl-3 pr-10 py-2 rounded-xl border border-zinc-200 text-sm focus:outline-none focus:ring-1 focus:ring-zinc-400"
              />
              <button
                type="button"
                onClick={() => setShowCurrentPassword(!showCurrentPassword)}
                className="absolute right-3 top-1/2 -translate-y-1/2 p-1 text-zinc-400 hover:text-zinc-600 transition cursor-pointer"
                title={showCurrentPassword ? 'Hide password' : 'Show password'}
                tabIndex={-1}
              >
                {showCurrentPassword ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
              </button>
            </div>
          </div>
          <div className="block text-xs text-zinc-500">
            <span className="block mb-1">New password</span>
            <div className="relative">
              <input
                type={showNewPassword ? 'text' : 'password'}
                value={newPassword}
                onChange={(e) => setNewPassword(e.target.value)}
                required
                minLength={8}
                className="w-full pl-3 pr-10 py-2 rounded-xl border border-zinc-200 text-sm focus:outline-none focus:ring-1 focus:ring-zinc-400"
              />
              <button
                type="button"
                onClick={() => setShowNewPassword(!showNewPassword)}
                className="absolute right-3 top-1/2 -translate-y-1/2 p-1 text-zinc-400 hover:text-zinc-600 transition cursor-pointer"
                title={showNewPassword ? 'Hide password' : 'Show password'}
                tabIndex={-1}
              >
                {showNewPassword ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
              </button>
            </div>
          </div>
          <div className="block text-xs text-zinc-500">
            <span className="block mb-1">Confirm new password</span>
            <div className="relative">
              <input
                type={showConfirmPassword ? 'text' : 'password'}
                value={confirmPassword}
                onChange={(e) => setConfirmPassword(e.target.value)}
                required
                minLength={8}
                className="w-full pl-3 pr-10 py-2 rounded-xl border border-zinc-200 text-sm focus:outline-none focus:ring-1 focus:ring-zinc-400"
              />
              <button
                type="button"
                onClick={() => setShowConfirmPassword(!showConfirmPassword)}
                className="absolute right-3 top-1/2 -translate-y-1/2 p-1 text-zinc-400 hover:text-zinc-600 transition cursor-pointer"
                title={showConfirmPassword ? 'Hide password' : 'Show password'}
                tabIndex={-1}
              >
                {showConfirmPassword ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
              </button>
            </div>
          </div>
          {pwdMsg && (
            <div
              className={`px-3 py-2 rounded-xl text-xs flex items-center gap-2 ${
                pwdMsg.type === 'ok'
                  ? 'bg-emerald-50 border border-emerald-200 text-emerald-800'
                  : 'bg-rose-50 border border-rose-200 text-rose-700'
              }`}
            >
              {pwdMsg.type === 'ok' ? (
                <CheckCircle2 className="w-3.5 h-3.5" />
              ) : (
                <AlertCircle className="w-3.5 h-3.5" />
              )}
              {pwdMsg.text}
            </div>
          )}
          <button
            type="submit"
            disabled={pwdLoading}
            className="px-4 py-2 rounded-xl bg-zinc-900 text-white text-xs font-semibold hover:bg-zinc-800 disabled:opacity-50"
          >
            {pwdLoading ? 'Updating…' : 'Update password'}
          </button>
        </form>
      </div>

      <div className="bg-white rounded-2xl border border-zinc-200 p-5 shadow-xs space-y-3">
        <div className="flex items-center justify-between">
          <h2 className="text-sm font-bold text-zinc-900 flex items-center gap-2">
            <ShieldCheck className="w-4 h-4 text-emerald-600" />
            Two-Factor Authentication (TOTP)
          </h2>
          <span
            className={`px-2 py-0.5 rounded-full text-[10px] font-semibold ${
              admin?.mfa_enabled ? 'bg-emerald-100 text-emerald-800' : 'bg-zinc-100 text-zinc-600'
            }`}
          >
            {admin?.mfa_enabled ? 'Enabled' : 'Disabled'}
          </span>
        </div>

        {mfaMsg && (
          <div
            className={`px-3 py-2 rounded-xl text-xs ${
              mfaMsg.type === 'ok'
                ? 'bg-emerald-50 border border-emerald-200 text-emerald-800'
                : 'bg-rose-50 border border-rose-200 text-rose-700'
            }`}
          >
            {mfaMsg.text}
          </div>
        )}

        {mfaRecoveryCodes && mfaRecoveryCodes.length > 0 && (
          <div className="p-3 rounded-xl bg-amber-50 border border-amber-200 space-y-1">
            <p className="text-xs font-semibold text-amber-900">One-Time Recovery Codes (store safely):</p>
            <div className="grid grid-cols-2 gap-1 font-mono text-[11px] text-amber-950">
              {mfaRecoveryCodes.map((c) => (
                <span key={c}>{c}</span>
              ))}
            </div>
          </div>
        )}

        {!admin?.mfa_enabled && !mfaSetupSecret && (
          <button
            type="button"
            disabled={mfaLoading}
            onClick={handleStartMfaSetup}
            className="px-4 py-2 rounded-xl bg-zinc-900 text-white text-xs font-semibold hover:bg-zinc-800 disabled:opacity-50"
          >
            {mfaLoading ? 'Preparing…' : 'Set up Admin MFA'}
          </button>
        )}

        {!admin?.mfa_enabled && mfaSetupSecret && (
          <form onSubmit={handleEnableMfa} className="space-y-3">
            <div className="p-3 rounded-xl bg-zinc-50 border border-zinc-200 space-y-1">
              <p className="text-[11px] text-zinc-600">Secret key for your authenticator app:</p>
              <p className="font-mono text-xs font-semibold text-zinc-900 break-all">{mfaSetupSecret}</p>
              {mfaSetupUri && (
                <p className="font-mono text-[10px] text-zinc-500 break-all">{mfaSetupUri}</p>
              )}
            </div>
            <input
              type="text"
              required
              value={mfaCode}
              onChange={(e) => setMfaCode(e.target.value)}
              placeholder="Enter 6-digit verification code"
              className="w-full px-3 py-2 rounded-xl border border-zinc-200 text-sm focus:outline-none focus:ring-1 focus:ring-zinc-400"
            />
            <div className="flex gap-2">
              <button
                type="submit"
                disabled={mfaLoading}
                className="px-4 py-2 rounded-xl bg-emerald-600 text-white text-xs font-semibold hover:bg-emerald-500 disabled:opacity-50"
              >
                {mfaLoading ? 'Verifying…' : 'Verify & Enable'}
              </button>
              <button
                type="button"
                onClick={() => { setMfaSetupSecret(null); setMfaSetupUri(null); }}
                className="px-3 py-2 rounded-xl border border-zinc-200 text-zinc-600 text-xs"
              >
                Cancel
              </button>
            </div>
          </form>
        )}

        {admin?.mfa_enabled && (
          <form onSubmit={handleDisableMfa} className="space-y-2.5">
            <input
              type="password"
              required
              value={mfaDisablePwd}
              onChange={(e) => setMfaDisablePwd(e.target.value)}
              placeholder="Current admin password"
              className="w-full px-3 py-2 rounded-xl border border-zinc-200 text-sm"
            />
            <input
              type="text"
              required
              value={mfaCode}
              onChange={(e) => setMfaCode(e.target.value)}
              placeholder="6-digit TOTP or recovery code"
              className="w-full px-3 py-2 rounded-xl border border-zinc-200 text-sm"
            />
            <button
              type="submit"
              disabled={mfaLoading}
              className="px-4 py-2 rounded-xl bg-rose-700 text-white text-xs font-semibold hover:bg-rose-600 disabled:opacity-50"
            >
              {mfaLoading ? 'Disabling…' : 'Disable Admin MFA'}
            </button>
          </form>
        )}
      </div>
    </div>
  );
};
