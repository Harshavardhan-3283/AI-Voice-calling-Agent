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
    if (newPassword.length < 8) {
      setPwdMsg({ type: 'err', text: 'New password must be at least 8 characters.' });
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
      <div className="bg-white p-6 rounded-2xl border border-zinc-200/90 shadow-xs">
        <div className="flex items-center gap-2 mb-1">
          <span className="px-2.5 py-0.5 rounded-full text-[10px] font-semibold uppercase tracking-wider bg-zinc-100 text-zinc-800 border border-zinc-200">
            Profile
          </span>
        </div>
        <h1 className="text-xl font-bold tracking-tight text-zinc-900">Admin Profile</h1>
        <p className="text-xs text-zinc-500 mt-0.5">Your account details only — not platform settings.</p>
      </div>

      {loadError && (
        <div className="px-3 py-2 rounded-xl bg-rose-50 border border-rose-200 text-rose-700 text-xs flex items-center gap-2">
          <AlertCircle className="w-3.5 h-3.5 shrink-0" />
          {loadError}
        </div>
      )}

      <div className="bg-white p-6 rounded-2xl border border-zinc-200/90 shadow-xs space-y-4">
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

      <div className="bg-white p-6 rounded-2xl border border-zinc-200/90 shadow-xs">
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
    </div>
  );
};
