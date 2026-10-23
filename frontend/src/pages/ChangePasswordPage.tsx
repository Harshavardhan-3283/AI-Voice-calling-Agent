import React, { useState } from 'react';
import { KeyRound, ShieldCheck } from 'lucide-react';
import { api } from '../services/api';
import { clearSession, getAuthUser, persistSession } from '../services/authContext';

interface ChangePasswordPageProps {
  onPasswordChanged: () => void;
  onCancelLogout?: () => void;
}

export const ChangePasswordPage: React.FC<ChangePasswordPageProps> = ({
  onPasswordChanged,
  onCancelLogout,
}) => {
  const user = getAuthUser();
  const [currentPassword, setCurrentPassword] = useState('');
  const [newPassword, setNewPassword] = useState('');
  const [confirmPassword, setConfirmPassword] = useState('');
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);

    if (newPassword.length < 8) {
      setError('New password must be at least 8 characters.');
      return;
    }
    if (newPassword !== confirmPassword) {
      setError('New password and confirmation do not match.');
      return;
    }
    if (newPassword === currentPassword) {
      setError('Choose a new password different from the one-time password.');
      return;
    }

    setLoading(true);
    try {
      if (typeof window !== 'undefined' && window.location.port !== '3001') {
        localStorage.removeItem('admin_access_token');
        localStorage.removeItem('admin_user');
      }
      const res = await api.changePassword(currentPassword, newPassword);
      persistSession({
        access_token: res.access_token,
        token_type: res.token_type || 'bearer',
        must_change_password: false,
        user: { ...res.user, must_change_password: false },
      });
      onPasswordChanged();
    } catch (err: any) {
      setError(err?.message || 'Unable to change password.');
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="min-h-screen bg-zinc-100 flex items-center justify-center p-6">
      <div className="w-full max-w-md bg-white rounded-2xl border border-zinc-200 shadow-sm p-8 space-y-6">
        <div className="space-y-1 text-center">
          <div className="w-12 h-12 rounded-xl bg-amber-100 text-amber-800 flex items-center justify-center mx-auto mb-3">
            <KeyRound className="w-5 h-5" />
          </div>
          <h1 className="text-xl font-bold text-zinc-900">Change password</h1>
          <p className="text-xs text-zinc-500">
            First login requires a new password before you can access the portal
            {user?.email ? (
              <>
                {' '}
                for <span className="font-medium text-zinc-700">{user.email}</span>
              </>
            ) : null}
            .
          </p>
        </div>

        <form onSubmit={handleSubmit} className="space-y-4">
          <div>
            <label className="block text-xs font-semibold text-zinc-700 mb-1.5">
              Current / one-time password
            </label>
            <input
              type="password"
              required
              value={currentPassword}
              onChange={(e) => setCurrentPassword(e.target.value)}
              className="w-full px-3 py-2.5 bg-zinc-50 border border-zinc-200 rounded-xl text-sm focus:outline-none focus:ring-1 focus:ring-zinc-900"
            />
          </div>
          <div>
            <label className="block text-xs font-semibold text-zinc-700 mb-1.5">New password</label>
            <input
              type="password"
              required
              minLength={8}
              value={newPassword}
              onChange={(e) => setNewPassword(e.target.value)}
              className="w-full px-3 py-2.5 bg-zinc-50 border border-zinc-200 rounded-xl text-sm focus:outline-none focus:ring-1 focus:ring-zinc-900"
            />
          </div>
          <div>
            <label className="block text-xs font-semibold text-zinc-700 mb-1.5">Confirm new password</label>
            <input
              type="password"
              required
              minLength={8}
              value={confirmPassword}
              onChange={(e) => setConfirmPassword(e.target.value)}
              className="w-full px-3 py-2.5 bg-zinc-50 border border-zinc-200 rounded-xl text-sm focus:outline-none focus:ring-1 focus:ring-zinc-900"
            />
          </div>

          {error && (
            <div className="text-xs text-red-700 bg-red-50 border border-red-200 rounded-xl px-3 py-2">
              {error}
            </div>
          )}

          <button
            type="submit"
            disabled={loading}
            className="w-full py-2.5 bg-zinc-900 hover:bg-zinc-800 disabled:opacity-60 text-white text-sm font-semibold rounded-xl transition flex items-center justify-center gap-2"
          >
            <ShieldCheck className="w-4 h-4" />
            {loading ? 'Updating…' : 'Save password & continue'}
          </button>

          {onCancelLogout && (
            <button
              type="button"
              onClick={() => {
                clearSession();
                onCancelLogout();
              }}
              className="w-full py-2 text-xs text-zinc-500 hover:text-zinc-800"
            >
              Sign out
            </button>
          )}
        </form>
      </div>
    </div>
  );
};
