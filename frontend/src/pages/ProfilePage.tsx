import React, { useEffect, useState } from 'react';
import {
  Building2,
  Mail,
  Phone,
  MapPin,
  ShieldCheck,
  KeyRound,
  RefreshCw,
  CheckCircle2,
  AlertCircle,
  Eye,
  EyeOff,
} from 'lucide-react';
import { api } from '../services/api';
import { PlatformPermissionsPanel } from '../components/PlatformPermissionsPanel';
import { PlatformPermissions } from '../types';
import {
  AuthUser,
  getAuthUser,
  persistSession,
  updateAuthUser,
} from '../services/authContext';

interface OrgProfile {
  id: string;
  name: string;
  slug?: string;
  business_type?: string | null;
  address?: string | null;
  contact_name?: string | null;
  contact_email?: string | null;
  contact_phone?: string | null;
  timezone?: string | null;
  business_hours_start?: string | null;
  business_hours_end?: string | null;
  status?: string | null;
  billing_status?: string | null;
  website_url?: string | null;
  receiving_phone_number?: string | null;
  created_at?: string | null;
  platform_permissions?: PlatformPermissions | null;
}

export const ProfilePage: React.FC = () => {
  const [user, setUser] = useState<AuthUser | null>(getAuthUser());
  const [org, setOrg] = useState<OrgProfile | null>(null);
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
  const [googleLinkLoading, setGoogleLinkLoading] = useState(false);
  const [googleLinkMsg, setGoogleLinkMsg] = useState<{ type: 'ok' | 'err'; text: string } | null>(null);

  const loadProfile = async () => {
    setLoading(true);
    setLoadError(null);
    try {
      const profile = await api.getClientProfile();
      if (profile?.user) {
        setUser(profile.user);
        updateAuthUser(profile.user);
      }
      setOrg(profile?.organization || null);
    } catch (err: any) {
      setLoadError(err?.message || 'Could not load profile');
      setUser(getAuthUser());
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadProfile();
    try {
      const sp = new URLSearchParams(window.location.search);
      if (sp.get('google_linked') === '1') {
        setGoogleLinkMsg({ type: 'ok', text: 'Google account linked successfully.' });
        sp.delete('google_linked');
        const next = `${window.location.pathname}${sp.toString() ? `?${sp}` : ''}${window.location.hash}`;
        window.history.replaceState({}, '', next);
      }
      const gErr = sp.get('google_error');
      if (gErr) {
        const messages: Record<string, string> = {
          cancelled: 'Google linking was cancelled.',
          email_mismatch: 'Google email must match your account email to link.',
          email_conflict: 'This Google account is already linked elsewhere.',
          account_exists: 'Could not link Google to this account.',
          auth_failed: 'Google linking failed. Please try again.',
          not_configured: 'Google sign-in is not configured on the server.',
        };
        setGoogleLinkMsg({ type: 'err', text: messages[gErr] || messages.auth_failed });
        sp.delete('google_error');
        const next = `${window.location.pathname}${sp.toString() ? `?${sp}` : ''}${window.location.hash}`;
        window.history.replaceState({}, '', next);
      }
    } catch {
      /* ignore */
    }
  }, []);

  const handleLinkGoogle = async () => {
    setGoogleLinkMsg(null);
    setGoogleLinkLoading(true);
    try {
      const returnTo = `${window.location.origin}/profile`;
      const res = await api.googleLinkStart(returnTo);
      if (!res?.authorize_url) {
        throw new Error('Google linking is unavailable.');
      }
      window.location.href = res.authorize_url;
    } catch (err: any) {
      setGoogleLinkMsg({ type: 'err', text: err?.message || 'Could not start Google linking.' });
      setGoogleLinkLoading(false);
    }
  };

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
      const res = await api.changePassword(currentPassword, newPassword);
      persistSession({
        access_token: res.access_token,
        token_type: res.token_type || 'bearer',
        must_change_password: false,
        user: { ...res.user, must_change_password: false },
      });
      setUser({ ...res.user, must_change_password: false });
      setCurrentPassword('');
      setNewPassword('');
      setConfirmPassword('');
      setPwdMsg({ type: 'ok', text: 'Password updated successfully.' });
    } catch (err: any) {
      setPwdMsg({ type: 'err', text: err?.message || 'Unable to change password.' });
    } finally {
      setPwdLoading(false);
    }
  };

  const initials = (user?.name || 'C')
    .split(/\s+/)
    .map((p) => p[0])
    .join('')
    .slice(0, 2)
    .toUpperCase();

  return (
    <div className="space-y-4 pb-12 max-w-5xl">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-start sm:justify-between gap-3">
        <div>
          <h2 className="text-xl font-bold tracking-tight text-[#111113]">Client Profile</h2>
          <p className="text-xs text-[#716a65] mt-0.5">
            Your account and business details for this CRM portal
          </p>
        </div>
        <button
          type="button"
          onClick={loadProfile}
          disabled={loading}
          className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-zinc-200 hover:bg-zinc-50 text-[#111113] text-xs font-medium transition disabled:opacity-50 cursor-pointer self-start"
        >
          <RefreshCw className={`w-3.5 h-3.5 ${loading ? 'animate-spin' : ''}`} />
          Refresh
        </button>
      </div>

      {loadError && (
        <div className="p-2.5 rounded-lg border border-amber-200 bg-amber-50 text-amber-900 text-xs flex items-center gap-2">
          <AlertCircle className="w-3.5 h-3.5 shrink-0" />
          {loadError}
        </div>
      )}

      {/* Account Info */}
      <div className="bg-[#fdfaf7] rounded-3xl border border-[#e6d8ce] shadow-xs overflow-hidden">
        <div className="px-4 py-3 border-b border-[#ede0d5] flex items-center gap-3">
          <div className="w-9 h-9 rounded-lg bg-zinc-900 text-white flex items-center justify-center text-xs font-bold shrink-0">
            {initials}
          </div>
          <div className="min-w-0">
            <h3 className="text-xs font-bold text-[#111113] truncate">{user?.name || '—'}</h3>
            <p className="text-[10px] text-[#716a65] truncate">{user?.email || '—'}</p>
          </div>
          {user?.role && (
            <span className="ml-auto shrink-0 inline-flex items-center gap-1 px-2 py-0.5 rounded-md bg-emerald-50 text-emerald-800 border border-emerald-200 text-[9px] font-semibold uppercase tracking-wide">
              <ShieldCheck className="w-3 h-3 text-emerald-600" />
              {user.role}
            </span>
          )}
        </div>

        <div className="p-4 grid grid-cols-1 sm:grid-cols-2 gap-3 text-xs">
          <div>
            <p className="text-[10px] font-semibold uppercase tracking-wider text-zinc-400 mb-0.5">
              Login email
            </p>
            <p className="font-medium text-[#111113] flex items-center gap-1.5 text-xs">
              <Mail className="w-3.5 h-3.5 text-zinc-400" />
              {user?.email || '—'}
            </p>
          </div>
          <div>
            <p className="text-[10px] font-semibold uppercase tracking-wider text-zinc-400 mb-0.5">
              Organization
            </p>
            <p className="font-medium text-[#111113] flex items-center gap-1.5 text-xs">
              <Building2 className="w-3.5 h-3.5 text-zinc-400" />
              {user?.organization_name || org?.name || '—'}
            </p>
          </div>
          <div className="sm:col-span-2 pt-1 border-t border-[#ede0d5]">
            <p className="text-[10px] font-semibold uppercase tracking-wider text-zinc-400 mb-1.5">
              Google sign-in
            </p>
            {googleLinkMsg && (
              <div
                className={`mb-2 text-[11px] rounded-lg px-2.5 py-2 border ${
                  googleLinkMsg.type === 'ok'
                    ? 'bg-emerald-50 border-emerald-200 text-emerald-900'
                    : 'bg-red-50 border-red-200 text-red-800'
                }`}
              >
                {googleLinkMsg.text}
              </div>
            )}
            {user?.google_linked ? (
              <p className="text-xs text-emerald-800 font-medium flex items-center gap-1.5">
                <CheckCircle2 className="w-3.5 h-3.5" />
                Google account linked
              </p>
            ) : (
              <button
                type="button"
                onClick={handleLinkGoogle}
                disabled={googleLinkLoading}
                className="inline-flex items-center gap-2 px-4 py-2 rounded-full border border-[#e6d8ce] bg-[#f4ebe3] hover:bg-[#ede0d5] text-xs font-semibold text-[#111113] transition disabled:opacity-60 cursor-pointer shadow-2xs"
              >
                {googleLinkLoading ? 'Redirecting to Google…' : 'Link Google account'}
              </button>
            )}
            <p className="text-[10px] text-[#716a65] mt-1.5">
              Linking requires the same verified Google email as this account. It never grants admin access.
            </p>
          </div>
        </div>
      </div>

      {/* Business profile */}
      <div className="bg-[#fdfaf7] rounded-3xl border border-[#e6d8ce] shadow-xs overflow-hidden">
        <div className="px-4 py-3 border-b border-[#ede0d5]">
          <h3 className="text-xs font-bold text-[#111113] flex items-center gap-1.5">
            <Building2 className="w-3.5 h-3.5 text-emerald-600" />
            Business profile
          </h3>
          <p className="text-[11px] text-[#716a65]">
            Details from your onboarded client account
          </p>
        </div>

        {loading && !org ? (
          <p className="p-4 text-xs text-zinc-400">Loading…</p>
        ) : !org ? (
          <p className="p-4 text-xs text-zinc-400">No business profile linked to this login.</p>
        ) : (
          <div className="p-4 grid grid-cols-1 sm:grid-cols-2 gap-3 text-xs">
            <ProfileField label="Business name" value={org.name} />
            <ProfileField
              label="Authorized signatory"
              value={org.contact_name}
            />
            <ProfileField
              label="Contact email"
              value={org.contact_email}
              icon={<Mail className="w-3 h-3 text-zinc-400" />}
            />
            <ProfileField
              label="Contact phone"
              value={org.contact_phone}
              icon={<Phone className="w-3 h-3 text-zinc-400" />}
            />
            <div className="sm:col-span-2">
              <ProfileField
                label="Address"
                value={org.address}
                icon={<MapPin className="w-3 h-3 text-zinc-400" />}
              />
            </div>
            <ProfileField
              label="Account status"
              value={org.status === 'ACTIVE' ? 'Active' : org.status || '—'}
            />
          </div>
        )}
      </div>

      <PlatformPermissionsPanel
        permissions={org?.platform_permissions || user?.platform_permissions || null}
        ratePerMinute={(org as any)?.rate_per_minute ?? user?.rate_per_minute ?? null}
        billingMode={user?.billing_mode || (org as any)?.billing_mode}
        planTier={user?.plan_tier || (org as any)?.plan_tier}
        subtitle="Features and limits set by your platform administrator"
        className="rounded-xl shadow-subtle"
      />

      {/* Change password */}
      <div className="bg-[#fdfaf7] rounded-3xl border border-[#e6d8ce] shadow-xs overflow-hidden">
        <div className="px-4 py-3 border-b border-[#ede0d5]">
          <h3 className="text-xs font-bold text-[#111113] flex items-center gap-1.5">
            <KeyRound className="w-3.5 h-3.5 text-amber-600" />
            Change password
          </h3>
          <p className="text-[11px] text-[#716a65]">
            Update the password used to sign in to this portal
          </p>
        </div>

        <form onSubmit={handleChangePassword} className="p-4 space-y-2.5 max-w-sm">
          {pwdMsg && (
            <div
              className={`p-2 rounded-lg text-[11px] flex items-center gap-2 border ${
                pwdMsg.type === 'ok'
                  ? 'bg-emerald-50 border-emerald-200 text-emerald-900'
                  : 'bg-red-50 border-red-200 text-red-800'
              }`}
            >
              {pwdMsg.type === 'ok' ? (
                <CheckCircle2 className="w-3.5 h-3.5 shrink-0" />
              ) : (
                <AlertCircle className="w-3.5 h-3.5 shrink-0" />
              )}
              {pwdMsg.text}
            </div>
          )}

          <div>
            <label className="block text-[11px] font-semibold text-[#111113] mb-0.5">
              Current password
            </label>
            <div className="relative">
              <input
                type={showCurrentPassword ? 'text' : 'password'}
                value={currentPassword}
                onChange={(e) => setCurrentPassword(e.target.value)}
                required
                className="w-full pl-2.5 pr-8 py-1.5 text-xs bg-zinc-50/50 border border-zinc-200 rounded-lg focus:outline-none focus:ring-1 focus:ring-zinc-900"
              />
              <button
                type="button"
                onClick={() => setShowCurrentPassword(!showCurrentPassword)}
                className="absolute right-2 top-1/2 -translate-y-1/2 p-0.5 text-zinc-400 hover:text-[#716a65] transition cursor-pointer"
                title={showCurrentPassword ? 'Hide password' : 'Show password'}
                tabIndex={-1}
              >
                {showCurrentPassword ? <EyeOff className="w-3.5 h-3.5" /> : <Eye className="w-3.5 h-3.5" />}
              </button>
            </div>
          </div>
          <div>
            <label className="block text-[11px] font-semibold text-[#111113] mb-0.5">
              New password
            </label>
            <div className="relative">
              <input
                type={showNewPassword ? 'text' : 'password'}
                value={newPassword}
                onChange={(e) => setNewPassword(e.target.value)}
                required
                minLength={8}
                className="w-full pl-2.5 pr-8 py-1.5 text-xs bg-zinc-50/50 border border-zinc-200 rounded-lg focus:outline-none focus:ring-1 focus:ring-zinc-900"
              />
              <button
                type="button"
                onClick={() => setShowNewPassword(!showNewPassword)}
                className="absolute right-2 top-1/2 -translate-y-1/2 p-0.5 text-zinc-400 hover:text-[#716a65] transition cursor-pointer"
                title={showNewPassword ? 'Hide password' : 'Show password'}
                tabIndex={-1}
              >
                {showNewPassword ? <EyeOff className="w-3.5 h-3.5" /> : <Eye className="w-3.5 h-3.5" />}
              </button>
            </div>
          </div>
          <div>
            <label className="block text-[11px] font-semibold text-[#111113] mb-0.5">
              Confirm new password
            </label>
            <div className="relative">
              <input
                type={showConfirmPassword ? 'text' : 'password'}
                value={confirmPassword}
                onChange={(e) => setConfirmPassword(e.target.value)}
                required
                minLength={8}
                className="w-full pl-2.5 pr-8 py-1.5 text-xs bg-zinc-50/50 border border-zinc-200 rounded-lg focus:outline-none focus:ring-1 focus:ring-zinc-900"
              />
              <button
                type="button"
                onClick={() => setShowConfirmPassword(!showConfirmPassword)}
                className="absolute right-2 top-1/2 -translate-y-1/2 p-0.5 text-zinc-400 hover:text-[#716a65] transition cursor-pointer"
                title={showConfirmPassword ? 'Hide password' : 'Show password'}
                tabIndex={-1}
              >
                {showConfirmPassword ? <EyeOff className="w-3.5 h-3.5" /> : <Eye className="w-3.5 h-3.5" />}
              </button>
            </div>
          </div>
          <button
            type="submit"
            disabled={pwdLoading}
            className="px-3.5 py-1.5 rounded-lg bg-zinc-900 hover:bg-zinc-800 text-white text-xs font-medium transition disabled:opacity-50 cursor-pointer shadow-xs"
          >
            {pwdLoading ? 'Updating…' : 'Update password'}
          </button>
        </form>
      </div>
    </div>
  );
};

const ProfileField: React.FC<{
  label: string;
  value?: string | null;
  icon?: React.ReactNode;
}> = ({ label, value, icon }) => (
  <div>
    <p className="text-[10px] font-semibold uppercase tracking-wider text-zinc-400 mb-0.5">{label}</p>
    <p className="font-medium text-[#111113] flex items-start gap-1.5 text-xs">
      {icon}
      <span>{value?.trim() || '—'}</span>
    </p>
  </div>
);

export default ProfilePage;
