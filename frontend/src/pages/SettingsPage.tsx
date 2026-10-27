import React, { useEffect, useState } from 'react';
import {
  UserRound,
  Building2,
  Mail,
  Phone,
  MapPin,
  ShieldCheck,
  KeyRound,
  RefreshCw,
  CheckCircle2,
  AlertCircle,
  Clock,
  Tag,
} from 'lucide-react';
import { api } from '../services/api';
import {
  AuthUser,
  getAuthUser,
  persistSession,
  updateAuthUser,
} from '../services/authContext';
import { FollowUpSettingsSection } from '../components/settings/FollowUpSettingsSection';
import { CallingSettingsSection } from '../components/settings/CallingSettingsSection';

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
}

export const SettingsPage: React.FC = () => {
  const [user, setUser] = useState<AuthUser | null>(getAuthUser());
  const [org, setOrg] = useState<OrgProfile | null>(null);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);

  const [currentPassword, setCurrentPassword] = useState('');
  const [newPassword, setNewPassword] = useState('');
  const [confirmPassword, setConfirmPassword] = useState('');
  const [pwdLoading, setPwdLoading] = useState(false);
  const [pwdMsg, setPwdMsg] = useState<{ type: 'ok' | 'err'; text: string } | null>(null);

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
    <div className="space-y-6 pb-12 max-w-3xl lg:max-w-4xl">
      <div className="flex items-center justify-between bg-white p-5 rounded-2xl border border-zinc-200/80 shadow-subtle">
        <div>
          <h2 className="text-xl font-bold text-zinc-950 tracking-tight flex items-center gap-2">
            <UserRound className="w-5 h-5 text-zinc-700" />
            Client Profile
          </h2>
          <p className="text-xs text-zinc-600 mt-0.5">
            Your account and business details for this CRM portal
          </p>
        </div>
        <button
          type="button"
          onClick={loadProfile}
          disabled={loading}
          className="inline-flex items-center gap-1.5 px-3 py-2 rounded-xl bg-zinc-100 hover:bg-zinc-200 text-zinc-800 text-xs font-semibold transition disabled:opacity-50"
        >
          <RefreshCw className={`w-3.5 h-3.5 ${loading ? 'animate-spin' : ''}`} />
          Refresh
        </button>
      </div>

      {loadError && (
        <div className="px-3 py-2 rounded-xl border border-amber-200 bg-amber-50 text-amber-900 text-xs flex items-center gap-2">
          <AlertCircle className="w-3.5 h-3.5 shrink-0" />
          {loadError}
        </div>
      )}

      {/* Account */}
      <div className="bg-white rounded-2xl border border-zinc-200/80 shadow-subtle overflow-hidden">
        <div className="px-5 py-4 border-b border-zinc-100 flex items-center gap-3">
          <div className="w-12 h-12 rounded-xl bg-zinc-900 text-white flex items-center justify-center text-sm font-bold shrink-0">
            {initials}
          </div>
          <div className="min-w-0">
            <h3 className="text-sm font-bold text-zinc-900 truncate">{user?.name || '—'}</h3>
            <p className="text-[11px] text-zinc-500 truncate">{user?.email || '—'}</p>
          </div>
          {user?.role && (
            <span className="ml-auto shrink-0 inline-flex items-center gap-1 px-2 py-0.5 rounded-lg bg-emerald-50 text-emerald-800 border border-emerald-200 text-[10px] font-semibold uppercase tracking-wide">
              <ShieldCheck className="w-3 h-3" />
              {user.role}
            </span>
          )}
        </div>

        <div className="p-5 grid grid-cols-1 sm:grid-cols-2 gap-4 text-xs">
          <div>
            <p className="text-[10px] font-semibold uppercase tracking-wider text-zinc-400 mb-1">
              Login email
            </p>
            <p className="font-medium text-zinc-900 flex items-center gap-1.5">
              <Mail className="w-3.5 h-3.5 text-zinc-400" />
              {user?.email || '—'}
            </p>
          </div>
          <div>
            <p className="text-[10px] font-semibold uppercase tracking-wider text-zinc-400 mb-1">
              Organization
            </p>
            <p className="font-medium text-zinc-900 flex items-center gap-1.5">
              <Building2 className="w-3.5 h-3.5 text-zinc-400" />
              {user?.organization_name || org?.name || '—'}
            </p>
          </div>
        </div>
      </div>

      {/* Business profile */}
      <div className="bg-white rounded-2xl border border-zinc-200/80 shadow-subtle overflow-hidden">
        <div className="px-5 py-4 border-b border-zinc-100">
          <h3 className="text-sm font-bold text-zinc-900 flex items-center gap-2">
            <Building2 className="w-4 h-4 text-emerald-600" />
            Business profile
          </h3>
          <p className="text-[11px] text-zinc-500 mt-0.5">
            Details from your onboarded client account
          </p>
        </div>

        {loading && !org ? (
          <p className="p-5 text-xs text-zinc-400">Loading…</p>
        ) : !org ? (
          <p className="p-5 text-xs text-zinc-400">No business profile linked to this login.</p>
        ) : (
          <div className="p-5 grid grid-cols-1 sm:grid-cols-2 gap-4 text-xs">
            <ProfileField label="Business name" value={org.name} />
            <ProfileField
              label="Business type"
              value={org.business_type}
              icon={<Tag className="w-3.5 h-3.5 text-zinc-400" />}
            />
            <ProfileField
              label="Contact name"
              value={org.contact_name}
            />
            <ProfileField
              label="Contact email"
              value={org.contact_email}
              icon={<Mail className="w-3.5 h-3.5 text-zinc-400" />}
            />
            <ProfileField
              label="Contact phone"
              value={org.contact_phone}
              icon={<Phone className="w-3.5 h-3.5 text-zinc-400" />}
            />
            <ProfileField
              label="AI calling number"
              value={org.receiving_phone_number}
              icon={<Phone className="w-3.5 h-3.5 text-zinc-400" />}
            />
            <div className="sm:col-span-2">
              <ProfileField
                label="Address"
                value={org.address}
                icon={<MapPin className="w-3.5 h-3.5 text-zinc-400" />}
              />
            </div>
            <ProfileField
              label="Business hours"
              value={
                org.business_hours_start && org.business_hours_end
                  ? `${org.business_hours_start} – ${org.business_hours_end}${
                      org.timezone ? ` (${org.timezone})` : ''
                    }`
                  : org.timezone || null
              }
              icon={<Clock className="w-3.5 h-3.5 text-zinc-400" />}
            />
            <ProfileField
              label="Account status"
              value={org.status === 'ACTIVE' ? 'Active' : org.status || '—'}
            />
          </div>
        )}
      </div>

      {/* Calling Settings: Auto-Call & Retry */}
      <CallingSettingsSection />

      {/* Post-Call Follow-up */}
      <FollowUpSettingsSection />

      {/* Change password */}
      <div className="bg-white rounded-2xl border border-zinc-200/80 shadow-subtle overflow-hidden">
        <div className="px-5 py-4 border-b border-zinc-100">
          <h3 className="text-sm font-bold text-zinc-900 flex items-center gap-2">
            <KeyRound className="w-4 h-4 text-amber-600" />
            Change password
          </h3>
          <p className="text-[11px] text-zinc-500 mt-0.5">
            Update the password used to sign in to this portal
          </p>
        </div>

        <form onSubmit={handleChangePassword} className="p-5 space-y-3 max-w-md">
          {pwdMsg && (
            <div
              className={`px-3 py-2 rounded-xl text-[11px] flex items-center gap-2 border ${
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
            <label className="block text-[11px] font-semibold text-zinc-700 mb-1">
              Current password
            </label>
            <input
              type="password"
              value={currentPassword}
              onChange={(e) => setCurrentPassword(e.target.value)}
              required
              className="w-full px-3.5 py-2.5 text-xs bg-zinc-50 border border-zinc-200 rounded-xl focus:outline-none focus:ring-1 focus:ring-zinc-900"
            />
          </div>
          <div>
            <label className="block text-[11px] font-semibold text-zinc-700 mb-1">
              New password
            </label>
            <input
              type="password"
              value={newPassword}
              onChange={(e) => setNewPassword(e.target.value)}
              required
              minLength={8}
              className="w-full px-3.5 py-2.5 text-xs bg-zinc-50 border border-zinc-200 rounded-xl focus:outline-none focus:ring-1 focus:ring-zinc-900"
            />
          </div>
          <div>
            <label className="block text-[11px] font-semibold text-zinc-700 mb-1">
              Confirm new password
            </label>
            <input
              type="password"
              value={confirmPassword}
              onChange={(e) => setConfirmPassword(e.target.value)}
              required
              minLength={8}
              className="w-full px-3.5 py-2.5 text-xs bg-zinc-50 border border-zinc-200 rounded-xl focus:outline-none focus:ring-1 focus:ring-zinc-900"
            />
          </div>
          <button
            type="submit"
            disabled={pwdLoading}
            className="px-4 py-2.5 rounded-xl bg-zinc-900 hover:bg-zinc-800 text-white text-xs font-semibold transition disabled:opacity-50"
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
    <p className="text-[10px] font-semibold uppercase tracking-wider text-zinc-400 mb-1">{label}</p>
    <p className="font-medium text-zinc-900 flex items-start gap-1.5">
      {icon}
      <span>{value?.trim() || '—'}</span>
    </p>
  </div>
);
