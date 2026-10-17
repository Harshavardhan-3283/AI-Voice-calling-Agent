import React, { useState, useEffect } from 'react';
import {
  Building2,
  Users,
  Shield,
  ShieldCheck,
  Bell,
  Lock,
  Plus,
  Edit2,
  CheckCircle2,
  AlertCircle,
  RefreshCw,
  X,
  Layers,
  Sparkles,
  Save
} from 'lucide-react';
import { api } from '../../services/api';
import { AdminSettingsData } from '../../types';

export const SettingsAdminPage: React.FC = () => {
  const [settings, setSettings] = useState<AdminSettingsData | null>(null);
  const [loading, setLoading] = useState<boolean>(false);
  const [activeTab, setActiveTab] = useState<'company' | 'admins' | 'roles' | 'security' | 'notifications'>('company');

  // Create admin modal
  const [isAddAdminOpen, setIsAddAdminOpen] = useState<boolean>(false);
  const [newAdminForm, setNewAdminForm] = useState({
    name: '',
    email: '',
    role: 'ADMIN',
  });
  const [savingAdmin, setSavingAdmin] = useState<boolean>(false);

  // Status message
  const [toastMessage, setToastMessage] = useState<string | null>(null);

  const fetchSettings = async () => {
    try {
      const data = await api.getCompanyAdminSettings();
      if (data && data.company) {
        setSettings(data);
      }
    } catch (err) {
      setSettings(null);
    }
  };

  useEffect(() => {
    fetchSettings();
  }, []);

  const showToast = (msg: string) => {
    setToastMessage(msg);
    setTimeout(() => setToastMessage(null), 3000);
  };

  const handleCreateAdmin = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      setSavingAdmin(true);
      await api.createAdminUser(newAdminForm);
      setIsAddAdminOpen(false);
      setNewAdminForm({ name: '', email: '', role: 'ADMIN' });
      fetchSettings();
      showToast('Admin user created successfully.');
    } catch (err) {
      console.error('Failed to create admin:', err);
    } finally {
      setSavingAdmin(false);
    }
  };

  const handleToggleAdminStatus = async (adminId: string, currentStatus: string) => {
    const nextStatus = currentStatus === 'ACTIVE' ? 'DEACTIVATED' : 'ACTIVE';
    try {
      await api.updateAdminUserStatus(adminId, nextStatus as any);
      fetchSettings();
      showToast(`Admin user status updated to ${nextStatus}.`);
    } catch (err) {
      console.error('Failed to toggle admin status:', err);
    }
  };

  const handleSaveCompany = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!settings) return;
    try {
      await api.updateCompanyProfile(settings.company);
      showToast('Company profile saved successfully.');
    } catch (err) {
      console.error('Failed to save company settings:', err);
    }
  };

  const handleSaveSecurity = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!settings) return;
    try {
      await api.updateSecuritySettings(settings.security);
      showToast('Security settings updated successfully.');
    } catch (err) {
      console.error('Failed to save security settings:', err);
    }
  };

  const handleSaveNotifications = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!settings) return;
    try {
      await api.updateNotificationSettings(settings.notifications);
      showToast('Notification channels updated successfully.');
    } catch (err) {
      console.error('Failed to save notifications:', err);
    }
  };

  return (
    <div className="space-y-6">
      {/* Header Banner */}
      <div className="flex flex-col md:flex-row md:items-center justify-between gap-4 bg-white p-6 rounded-2xl border border-zinc-200/90 shadow-xs">
        <div>
          <div className="flex items-center gap-2 mb-1">
            <span className="px-2.5 py-0.5 rounded-full text-[10px] font-semibold uppercase tracking-wider bg-zinc-100 text-zinc-800 border border-zinc-200">
              Platform Configuration
            </span>
            <span className="text-xs text-zinc-400 font-mono">Company Settings & RBAC</span>
          </div>
          <h1 className="text-xl font-bold tracking-tight text-zinc-900">
            Platform Settings & Administration
          </h1>
          <p className="text-xs text-zinc-500 mt-0.5">
            Configure company legal info, internal administrative staff, role permissions, 2FA security, and incident notifications.
          </p>
        </div>

        {toastMessage && (
          <div className="flex items-center gap-2 px-3.5 py-2 bg-emerald-50 border border-emerald-200 text-emerald-800 rounded-xl text-xs font-semibold animate-in fade-in">
            <CheckCircle2 className="w-4 h-4 text-emerald-600" />
            <span>{toastMessage}</span>
          </div>
        )}
      </div>

      {/* TABS NAVIGATION */}
      <div className="flex border-b border-zinc-200 gap-6 text-xs font-medium bg-white px-6 rounded-xl border border-zinc-200/90 shadow-xs">
        <button
          onClick={() => setActiveTab('company')}
          className={`py-4 border-b-2 transition flex items-center gap-2 ${
            activeTab === 'company'
              ? 'border-zinc-900 text-zinc-900 font-bold'
              : 'border-transparent text-zinc-500 hover:text-zinc-800'
          }`}
        >
          <Building2 className="w-4 h-4" />
          <span>Company</span>
        </button>

        <button
          onClick={() => setActiveTab('admins')}
          className={`py-4 border-b-2 transition flex items-center gap-2 ${
            activeTab === 'admins'
              ? 'border-zinc-900 text-zinc-900 font-bold'
              : 'border-transparent text-zinc-500 hover:text-zinc-800'
          }`}
        >
          <Users className="w-4 h-4" />
          <span>Admin Users</span>
          <span className="px-1.5 py-0.2 rounded-full bg-zinc-100 text-zinc-700 text-[10px]">
            {settings?.admin_users.length ?? 0}
          </span>
        </button>

        <button
          onClick={() => setActiveTab('roles')}
          className={`py-4 border-b-2 transition flex items-center gap-2 ${
            activeTab === 'roles'
              ? 'border-zinc-900 text-zinc-900 font-bold'
              : 'border-transparent text-zinc-500 hover:text-zinc-800'
          }`}
        >
          <Shield className="w-4 h-4" />
          <span>Roles & Permissions</span>
        </button>

        <button
          onClick={() => setActiveTab('security')}
          className={`py-4 border-b-2 transition flex items-center gap-2 ${
            activeTab === 'security'
              ? 'border-zinc-900 text-zinc-900 font-bold'
              : 'border-transparent text-zinc-500 hover:text-zinc-800'
          }`}
        >
          <Lock className="w-4 h-4" />
          <span>Security</span>
        </button>

        <button
          onClick={() => setActiveTab('notifications')}
          className={`py-4 border-b-2 transition flex items-center gap-2 ${
            activeTab === 'notifications'
              ? 'border-zinc-900 text-zinc-900 font-bold'
              : 'border-transparent text-zinc-500 hover:text-zinc-800'
          }`}
        >
          <Bell className="w-4 h-4" />
          <span>Notifications</span>
        </button>
      </div>

      {/* TAB CONTENT */}
      {loading ? (
        <div className="py-20 text-center text-zinc-400 text-xs">
          <RefreshCw className="w-6 h-6 animate-spin mx-auto mb-2 text-zinc-500" />
          Loading settings...
        </div>
      ) : settings ? (
        <>
          {/* 1. COMPANY SETTINGS */}
          {activeTab === 'company' && (
            <div className="bg-white rounded-2xl border border-zinc-200/90 p-6 shadow-xs space-y-5">
              <div className="flex items-center justify-between border-b border-zinc-100 pb-3">
                <div>
                  <h3 className="text-sm font-bold text-zinc-900">Company Identity & Regional Settings</h3>
                  <p className="text-xs text-zinc-500">Legal business entity details shown on client invoices and receipts.</p>
                </div>
              </div>

              <form onSubmit={handleSaveCompany} className="space-y-4 text-xs max-w-2xl">
                <div>
                  <label className="block text-zinc-700 font-semibold mb-1">Company Name</label>
                  <input
                    type="text"
                    value={settings.company.name}
                    onChange={(e) =>
                      setSettings({
                        ...settings,
                        company: { ...settings.company, name: e.target.value },
                      })
                    }
                    className="w-full px-3.5 py-2 bg-zinc-50 border border-zinc-200 rounded-xl text-zinc-900 focus:outline-none"
                  />
                </div>

                <div className="grid grid-cols-2 gap-3">
                  <div>
                    <label className="block text-zinc-700 font-semibold mb-1">Official Email</label>
                    <input
                      type="email"
                      value={settings.company.email}
                      onChange={(e) =>
                        setSettings({
                          ...settings,
                          company: { ...settings.company, email: e.target.value },
                        })
                      }
                      className="w-full px-3.5 py-2 bg-zinc-50 border border-zinc-200 rounded-xl text-zinc-900 focus:outline-none"
                    />
                  </div>
                  <div>
                    <label className="block text-zinc-700 font-semibold mb-1">Official Phone</label>
                    <input
                      type="text"
                      value={settings.company.phone}
                      onChange={(e) =>
                        setSettings({
                          ...settings,
                          company: { ...settings.company, phone: e.target.value },
                        })
                      }
                      className="w-full px-3.5 py-2 bg-zinc-50 border border-zinc-200 rounded-xl text-zinc-900 focus:outline-none"
                    />
                  </div>
                </div>

                <div>
                  <label className="block text-zinc-700 font-semibold mb-1">Registered Address</label>
                  <input
                    type="text"
                    value={settings.company.address}
                    onChange={(e) =>
                      setSettings({
                        ...settings,
                        company: { ...settings.company, address: e.target.value },
                      })
                    }
                    className="w-full px-3.5 py-2 bg-zinc-50 border border-zinc-200 rounded-xl text-zinc-900 focus:outline-none"
                  />
                </div>

                <div className="grid grid-cols-2 gap-3">
                  <div>
                    <label className="block text-zinc-700 font-semibold mb-1">Base Currency</label>
                    <input
                      type="text"
                      value={settings.company.currency}
                      disabled
                      className="w-full px-3.5 py-2 bg-zinc-100 border border-zinc-200 rounded-xl text-zinc-600 font-mono"
                    />
                  </div>
                  <div>
                    <label className="block text-zinc-700 font-semibold mb-1">System Timezone</label>
                    <input
                      type="text"
                      value={settings.company.timezone}
                      disabled
                      className="w-full px-3.5 py-2 bg-zinc-100 border border-zinc-200 rounded-xl text-zinc-600 font-mono"
                    />
                  </div>
                </div>

                <div className="pt-2">
                  <button
                    type="submit"
                    className="px-5 py-2.5 bg-zinc-900 hover:bg-zinc-800 text-white rounded-xl font-bold text-xs transition flex items-center gap-1.5 shadow-xs"
                  >
                    <Save className="w-3.5 h-3.5" />
                    <span>Save Company Profile</span>
                  </button>
                </div>
              </form>
            </div>
          )}

          {/* 2. ADMIN USERS */}
          {activeTab === 'admins' && (
            <div className="bg-white rounded-2xl border border-zinc-200/90 shadow-xs overflow-hidden space-y-4">
              <div className="p-5 border-b border-zinc-100 flex items-center justify-between">
                <div>
                  <h3 className="text-sm font-bold text-zinc-900">Internal Admin Users</h3>
                  <p className="text-xs text-zinc-500">Staff members authorized to access the Company Admin Dashboard.</p>
                </div>
                <button
                  onClick={() => setIsAddAdminOpen(true)}
                  className="flex items-center gap-1.5 px-3 py-1.5 bg-zinc-900 hover:bg-zinc-800 text-white rounded-lg text-xs font-semibold transition"
                >
                  <Plus className="w-3.5 h-3.5 text-emerald-400" />
                  <span>Create Admin User</span>
                </button>
              </div>

              <div className="overflow-x-auto px-5 pb-5">
                <table className="w-full text-left text-xs text-zinc-600">
                  <thead className="bg-zinc-50 border-b border-zinc-200 text-zinc-700 font-semibold uppercase tracking-wider text-[10px]">
                    <tr>
                      <th className="py-3 px-4">Admin Name</th>
                      <th className="py-3 px-3">Email</th>
                      <th className="py-3 px-3">Role</th>
                      <th className="py-3 px-3 text-center">Status</th>
                      <th className="py-3 px-3">Last Login</th>
                      <th className="py-3 px-4 text-right">Actions</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-zinc-100">
                    {settings.admin_users.map((adm) => (
                      <tr key={adm.id} className="hover:bg-zinc-50/70 transition">
                        <td className="py-3 px-4 font-bold text-zinc-900">{adm.name}</td>
                        <td className="py-3 px-3 font-mono text-zinc-700">{adm.email}</td>
                        <td className="py-3 px-3">
                          <span className="px-2 py-0.5 rounded-full bg-zinc-100 text-zinc-800 font-semibold text-[10px]">
                            {adm.role}
                          </span>
                        </td>
                        <td className="py-3 px-3 text-center">
                          <span
                            className={`text-[10px] px-2 py-0.5 rounded-full font-semibold ${
                              adm.status === 'ACTIVE'
                                ? 'bg-emerald-50 text-emerald-700 border border-emerald-200'
                                : 'bg-zinc-100 text-zinc-600 border border-zinc-200'
                            }`}
                          >
                            {adm.status}
                          </span>
                        </td>
                        <td className="py-3 px-3 text-zinc-500">{adm.last_login || 'Just now'}</td>
                        <td className="py-3 px-4 text-right">
                          <button
                            onClick={() => handleToggleAdminStatus(adm.id, adm.status)}
                            className={`text-[11px] font-semibold px-2 py-1 rounded transition ${
                              adm.status === 'ACTIVE'
                                ? 'text-red-700 hover:bg-red-50'
                                : 'text-emerald-700 hover:bg-emerald-50'
                            }`}
                          >
                            {adm.status === 'ACTIVE' ? 'Deactivate' : 'Activate'}
                          </button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          )}

          {/* 3. ROLES & PERMISSIONS */}
          {activeTab === 'roles' && (
            <div className="bg-white rounded-2xl border border-zinc-200/90 p-6 shadow-xs space-y-6">
              <div>
                <h3 className="text-sm font-bold text-zinc-900">Role-Based Access Control (RBAC) Matrix</h3>
                <p className="text-xs text-zinc-500">Fine-grained module permission boundaries across internal administrative tiers.</p>
              </div>

              {/* Roles Cards */}
              <div className="grid grid-cols-1 md:grid-cols-4 gap-3">
                {settings.roles.map((r) => (
                  <div key={r.code} className="p-4 bg-zinc-50 rounded-xl border border-zinc-200 space-y-2">
                    <div className="flex items-center justify-between">
                      <span className="font-bold text-zinc-900 text-xs">{r.role}</span>
                      <span className="text-[10px] font-mono px-2 py-0.5 rounded bg-zinc-200 text-zinc-700">
                        {r.users_count} users
                      </span>
                    </div>
                    <p className="text-[11px] text-zinc-500">{r.description}</p>
                  </div>
                ))}
              </div>

              {/* Permissions Checklist Table */}
              <div className="border border-zinc-200 rounded-xl overflow-hidden text-xs">
                <table className="w-full text-left">
                  <thead className="bg-zinc-50 border-b border-zinc-200 font-semibold text-zinc-700">
                    <tr>
                      <th className="py-3 px-4">Platform Module</th>
                      <th className="py-3 px-3 text-center">Super Admin</th>
                      <th className="py-3 px-3 text-center">Admin</th>
                      <th className="py-3 px-3 text-center">Finance Admin</th>
                      <th className="py-3 px-3 text-center">Operations Admin</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-zinc-100 text-zinc-700">
                    <tr>
                      <td className="py-2.5 px-4 font-medium">Client Management (Master)</td>
                      <td className="py-2.5 px-3 text-center text-emerald-600 font-bold">✓ Full</td>
                      <td className="py-2.5 px-3 text-center text-emerald-600 font-bold">✓ Full</td>
                      <td className="py-2.5 px-3 text-center text-zinc-400">View Only</td>
                      <td className="py-2.5 px-3 text-center text-zinc-400">View Only</td>
                    </tr>
                    <tr>
                      <td className="py-2.5 px-4 font-medium">Revision Telemetrics</td>
                      <td className="py-2.5 px-3 text-center text-emerald-600 font-bold">✓ Full</td>
                      <td className="py-2.5 px-3 text-center text-emerald-600 font-bold">✓ Full</td>
                      <td className="py-2.5 px-3 text-center text-zinc-400">View Only</td>
                      <td className="py-2.5 px-3 text-center text-emerald-600 font-bold">✓ Full</td>
                    </tr>
                    <tr>
                      <td className="py-2.5 px-4 font-medium">Billing & Invoices</td>
                      <td className="py-2.5 px-3 text-center text-emerald-600 font-bold">✓ Full</td>
                      <td className="py-2.5 px-3 text-center text-zinc-400">View Only</td>
                      <td className="py-2.5 px-3 text-center text-emerald-600 font-bold">✓ Full</td>
                      <td className="py-2.5 px-3 text-center text-red-500 font-semibold">✗ Denied</td>
                    </tr>
                    <tr>
                      <td className="py-2.5 px-4 font-medium">Finance Setup & Margins</td>
                      <td className="py-2.5 px-3 text-center text-emerald-600 font-bold">✓ Full</td>
                      <td className="py-2.5 px-3 text-center text-red-500 font-semibold">✗ Denied</td>
                      <td className="py-2.5 px-3 text-center text-emerald-600 font-bold">✓ Full</td>
                      <td className="py-2.5 px-3 text-center text-red-500 font-semibold">✗ Denied</td>
                    </tr>
                    <tr>
                      <td className="py-2.5 px-4 font-medium">API & Integrations</td>
                      <td className="py-2.5 px-3 text-center text-emerald-600 font-bold">✓ Full</td>
                      <td className="py-2.5 px-3 text-center text-emerald-600 font-bold">✓ Full</td>
                      <td className="py-2.5 px-3 text-center text-red-500 font-semibold">✗ Denied</td>
                      <td className="py-2.5 px-3 text-center text-zinc-400">View Only</td>
                    </tr>
                    <tr>
                      <td className="py-2.5 px-4 font-medium">Audit Logs & Security</td>
                      <td className="py-2.5 px-3 text-center text-emerald-600 font-bold">✓ Full</td>
                      <td className="py-2.5 px-3 text-center text-zinc-400">View Only</td>
                      <td className="py-2.5 px-3 text-center text-zinc-400">View Only</td>
                      <td className="py-2.5 px-3 text-center text-zinc-400">View Only</td>
                    </tr>
                  </tbody>
                </table>
              </div>
            </div>
          )}

          {/* 4. SECURITY */}
          {activeTab === 'security' && (
            <div className="bg-white rounded-2xl border border-zinc-200/90 p-6 shadow-xs space-y-5">
              <div>
                <h3 className="text-sm font-bold text-zinc-900">Authentication & Perimeter Security</h3>
                <p className="text-xs text-zinc-500">Enforce enterprise access restrictions and session timeouts.</p>
              </div>

              <form onSubmit={handleSaveSecurity} className="space-y-4 text-xs max-w-2xl">
                <div className="flex items-center justify-between p-4 bg-zinc-50 rounded-xl border border-zinc-200">
                  <div>
                    <span className="font-bold text-zinc-900 block">Enforce Two-Factor Authentication (2FA)</span>
                    <span className="text-zinc-500 text-[11px]">Require OTP verification for all admin logins</span>
                  </div>
                  <input
                    type="checkbox"
                    checked={settings.security.two_factor_auth}
                    onChange={(e) =>
                      setSettings({
                        ...settings,
                        security: { ...settings.security, two_factor_auth: e.target.checked },
                      })
                    }
                    className="w-4 h-4 rounded text-zinc-900 cursor-pointer"
                  />
                </div>

                <div>
                  <label className="block text-zinc-700 font-semibold mb-1">Admin Session Timeout (Minutes)</label>
                  <input
                    type="number"
                    value={settings.security.session_timeout_minutes}
                    onChange={(e) =>
                      setSettings({
                        ...settings,
                        security: { ...settings.security, session_timeout_minutes: parseInt(e.target.value) || 60 },
                      })
                    }
                    className="w-full px-3.5 py-2 bg-zinc-50 border border-zinc-200 rounded-xl text-zinc-900 focus:outline-none"
                  />
                </div>

                <div>
                  <label className="block text-zinc-700 font-semibold mb-1">IP Allowlist CIDRs (Optional)</label>
                  <input
                    type="text"
                    value={settings.security.ip_allowlist}
                    onChange={(e) =>
                      setSettings({
                        ...settings,
                        security: { ...settings.security, ip_allowlist: e.target.value },
                      })
                    }
                    className="w-full px-3.5 py-2 bg-zinc-50 border border-zinc-200 rounded-xl text-zinc-900 font-mono focus:outline-none"
                  />
                </div>

                <div className="pt-2">
                  <button
                    type="submit"
                    className="px-5 py-2.5 bg-zinc-900 hover:bg-zinc-800 text-white rounded-xl font-bold text-xs transition flex items-center gap-1.5 shadow-xs"
                  >
                    <Save className="w-3.5 h-3.5" />
                    <span>Save Security Settings</span>
                  </button>
                </div>
              </form>
            </div>
          )}

          {/* 5. NOTIFICATIONS */}
          {activeTab === 'notifications' && (
            <div className="bg-white rounded-2xl border border-zinc-200/90 p-6 shadow-xs space-y-5">
              <div>
                <h3 className="text-sm font-bold text-zinc-900">Platform Alert Channels</h3>
                <p className="text-xs text-zinc-500">Configure real-time notifications for critical operational events.</p>
              </div>

              <form onSubmit={handleSaveNotifications} className="space-y-3 text-xs max-w-2xl">
                <div className="flex items-center justify-between p-3.5 bg-zinc-50 rounded-xl border border-zinc-200">
                  <span className="font-semibold text-zinc-900">Alert on New Client Provisioned</span>
                  <input
                    type="checkbox"
                    checked={settings.notifications.notify_new_client}
                    onChange={(e) =>
                      setSettings({
                        ...settings,
                        notifications: { ...settings.notifications, notify_new_client: e.target.checked },
                      })
                    }
                    className="w-4 h-4 rounded text-zinc-900 cursor-pointer"
                  />
                </div>

                <div className="flex items-center justify-between p-3.5 bg-zinc-50 rounded-xl border border-zinc-200">
                  <span className="font-semibold text-zinc-900">Alert on High Usage / Budget Exceeded</span>
                  <input
                    type="checkbox"
                    checked={settings.notifications.notify_high_usage}
                    onChange={(e) =>
                      setSettings({
                        ...settings,
                        notifications: { ...settings.notifications, notify_high_usage: e.target.checked },
                      })
                    }
                    className="w-4 h-4 rounded text-zinc-900 cursor-pointer"
                  />
                </div>

                <div className="flex items-center justify-between p-3.5 bg-zinc-50 rounded-xl border border-zinc-200">
                  <span className="font-semibold text-zinc-900">Alert on Billing Generated / Invoice Created</span>
                  <input
                    type="checkbox"
                    checked={settings.notifications.notify_billing_generated}
                    onChange={(e) =>
                      setSettings({
                        ...settings,
                        notifications: { ...settings.notifications, notify_billing_generated: e.target.checked },
                      })
                    }
                    className="w-4 h-4 rounded text-zinc-900 cursor-pointer"
                  />
                </div>

                <div className="flex items-center justify-between p-3.5 bg-zinc-50 rounded-xl border border-zinc-200">
                  <span className="font-semibold text-zinc-900">Critical: Alert on API Provider or Telephony Carrier Failure</span>
                  <input
                    type="checkbox"
                    checked={settings.notifications.notify_api_failure}
                    onChange={(e) =>
                      setSettings({
                        ...settings,
                        notifications: { ...settings.notifications, notify_api_failure: e.target.checked },
                      })
                    }
                    className="w-4 h-4 rounded text-zinc-900 cursor-pointer"
                  />
                </div>

                <div className="pt-2">
                  <button
                    type="submit"
                    className="px-5 py-2.5 bg-zinc-900 hover:bg-zinc-800 text-white rounded-xl font-bold text-xs transition flex items-center gap-1.5 shadow-xs"
                  >
                    <Save className="w-3.5 h-3.5" />
                    <span>Save Notification Preferences</span>
                  </button>
                </div>
              </form>
            </div>
          )}
        </>
      ) : null}

      {/* CREATE ADMIN USER MODAL */}
      {isAddAdminOpen && (
        <div className="fixed inset-0 z-50 bg-black/50 backdrop-blur-xs flex items-center justify-center p-4">
          <div className="bg-white rounded-2xl max-w-md w-full p-6 space-y-4 shadow-2xl">
            <div className="flex items-center justify-between border-b border-zinc-100 pb-3">
              <h3 className="text-sm font-bold text-zinc-900">Create Internal Admin User</h3>
              <button onClick={() => setIsAddAdminOpen(false)} className="text-zinc-400 hover:text-zinc-700">
                <X className="w-4 h-4" />
              </button>
            </div>

            <form onSubmit={handleCreateAdmin} className="space-y-3 text-xs">
              <div>
                <label className="block text-zinc-700 font-semibold mb-1">Full Name *</label>
                <input
                  type="text"
                  placeholder="e.g. Ramesh Chandra"
                  value={newAdminForm.name}
                  onChange={(e) => setNewAdminForm({ ...newAdminForm, name: e.target.value })}
                  className="w-full px-3 py-2 bg-zinc-50 border border-zinc-200 rounded-lg text-zinc-900 focus:outline-none"
                  required
                />
              </div>

              <div>
                <label className="block text-zinc-700 font-semibold mb-1">Email Address *</label>
                <input
                  type="email"
                  placeholder="ramesh@karnipuna.com"
                  value={newAdminForm.email}
                  onChange={(e) => setNewAdminForm({ ...newAdminForm, email: e.target.value })}
                  className="w-full px-3 py-2 bg-zinc-50 border border-zinc-200 rounded-lg text-zinc-900 focus:outline-none"
                  required
                />
              </div>

              <div>
                <label className="block text-zinc-700 font-semibold mb-1">Admin Role *</label>
                <select
                  value={newAdminForm.role}
                  onChange={(e) => setNewAdminForm({ ...newAdminForm, role: e.target.value })}
                  className="w-full px-3 py-2 bg-zinc-50 border border-zinc-200 rounded-lg text-zinc-900 focus:outline-none font-medium"
                >
                  <option value="ADMIN">Admin</option>
                  <option value="FINANCE_ADMIN">Finance Admin</option>
                  <option value="OPERATIONS_ADMIN">Operations Admin</option>
                  <option value="SUPER_ADMIN">Super Admin</option>
                </select>
              </div>

              <div className="flex justify-end gap-2 pt-3 border-t border-zinc-100">
                <button
                  type="button"
                  onClick={() => setIsAddAdminOpen(false)}
                  className="px-4 py-2 bg-zinc-100 hover:bg-zinc-200 text-zinc-700 rounded-xl font-medium transition"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={savingAdmin}
                  className="px-5 py-2 bg-zinc-900 hover:bg-zinc-800 text-white rounded-xl font-bold transition"
                >
                  {savingAdmin ? 'Creating...' : 'Create Admin'}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
};
