import React, { useState, useEffect } from 'react';
import {
  Building2,
  Search,
  Eye,
  Power,
  RefreshCw,
  X,
  AlertTriangle,
  CheckCircle2,
  PhoneCall,
  CalendarCheck,
  PhoneOff,
  Clock,
  Calendar,
  IndianRupee,
  User,
  Mail,
  Phone,
  PhoneIncoming,
  MapPin,
  ShieldCheck,
  Tag,
  Settings,
  Bot,
  Save,
  Sparkles,
  Send,
  Globe,
  FileText,
  Copy,
  Check
} from 'lucide-react';
import { api } from '../../services/api';
import { PlatformPermissionsPanel } from '../../components/PlatformPermissionsPanel';
import {
  DEFAULT_PLATFORM_PERMISSIONS,
  PlatformPermissionsEditor,
  validatePlatformPermissionsForm,
} from '../../components/PlatformPermissionsEditor';
import {
  ChangeHistoryTable,
  formatEffectiveDate,
  formatMoneyInr,
  summarizePermissions,
} from '../../components/ChangeHistoryTable';
import {
  MasterClientItem,
  ClientFullDetailsData,
  PlatformPermissions,
  BillingHistoryRow,
  PermissionHistoryRow,
} from '../../types';
import { SUPPORTED_LANGUAGES, findLanguage } from '../../utils/languages';

interface MasterClientsPageProps {
  onNavigateToRevision?: (clientId: string) => void;
  onNavigateToBilling?: (clientId: string) => void;
  onSwitchToWorkspace?: (clientId: string) => void;
}

/** Display code for a real org id — never remap to hardcoded mock CLI-101…108 tenants. */
export const formatClientId = (id?: string | null): string => {
  if (!id) return '—';
  if (/^CLI-\d+$/i.test(id)) return id.toUpperCase();
  if (/^CLI-/i.test(id)) return id.toUpperCase();
  const clean = id.replace(/^(org_|cli_|client_)/i, '').replace(/[^a-zA-Z0-9]/g, '-').toUpperCase();
  if (/^\d+$/.test(clean)) return `CLI-${clean}`;
  return id.length <= 16 ? id.toUpperCase() : `CLI-${clean.slice(0, 8)}`;
};

export const MasterClientsPage: React.FC<MasterClientsPageProps> = () => {
  const [clients, setClients] = useState<MasterClientItem[]>([]);
  const [loading, setLoading] = useState<boolean>(false);
  const [search, setSearch] = useState<string>('');
  const [rangeFilter, setRangeFilter] = useState<'monthly' | 'yearly'>('monthly');
  const [statusFilter, setStatusFilter] = useState<'ALL' | 'ACTIVE' | 'DEACTIVATED'>('ALL');
  const [statusModalClient, setStatusModalClient] = useState<MasterClientItem | null>(null);
  const [actionLoading, setActionLoading] = useState<boolean>(false);

  // Drawer states
  const [selectedClientId, setSelectedClientId] = useState<string | null>(null);
  const [clientDetails, setClientDetails] = useState<ClientFullDetailsData | null>(null);
  const [detailsLoading, setDetailsLoading] = useState<boolean>(false);
  const [activeDrawerView, setActiveDrawerView] = useState<'view' | 'configure'>('view');
  const [configTab, setConfigTab] = useState<'ai' | 'whatsapp' | 'crm' | 'profile' | 'permissions'>('permissions');
  const [copiedKey, setCopiedKey] = useState<boolean>(false);

  // Configuration Form State
  const [configForm, setConfigForm] = useState({
    business_name: '',
    name: '',
    email: '',
    phone: '',
    business_type: 'Technology & Software Development',
    address: '',
    rate_per_minute: 4.5 as number | '',
    ai_language: 'Telugu (తెలుగు)',
    ai_voice: 'Pavithra (Natural Female Telugu)',
    ai_goal: 'Book AI Platform Demo',
    ai_greeting_te: '',
    whatsapp_brochure_url: '',
    whatsapp_location_url: '',
    crm_webhook_url: '',
  });
  const [editPerms, setEditPerms] = useState<PlatformPermissions>({ ...DEFAULT_PLATFORM_PERMISSIONS });
  const [saveLoading, setSaveLoading] = useState<boolean>(false);
  const [saveSuccess, setSaveSuccess] = useState<string | null>(null);

  const fetchClients = async () => {
    try {
      setLoading(true);
      const res = await api.getMasterClients({
        status: statusFilter,
        search: search || undefined,
      });
      setClients(Array.isArray(res) ? res : []);
    } catch {
      setClients([]);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    fetchClients();
  }, [statusFilter, rangeFilter]);

  const handleSearchSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    fetchClients();
  };

  const handleOpenDetails = async (client: MasterClientItem) => {
    const formattedId = formatClientId(client.client_id || client.id);
    setSelectedClientId(formattedId);
    setActiveDrawerView('view');
    setSaveSuccess(null);

    const businessName = client.business_name || client.name || client.client_name || '';

    try {
      setDetailsLoading(true);
      const data = await api.getClientFullDetails(client.id);
      if (data && data.client_info) {
        setClientDetails({
          ...data,
          client_info: {
            ...data.client_info,
            client_id: formatClientId(data.client_info.client_id || client.id),
            name: data.client_info.name || client.name || client.client_name,
            email: data.client_info.email || client.email,
            phone: data.client_info.phone || client.phone,
          }
        });

        setConfigForm({
          business_name: data.client_info.business_name || businessName,
          name: data.client_info.name || client.name || '',
          email: data.client_info.email || client.email || '',
          phone: data.client_info.phone || client.phone || '',
          business_type: data.client_info.business_type || client.business_type || '',
          address: data.client_info.address || client.address || '',
          rate_per_minute: data.client_info.rate_per_minute || client.rate_per_minute || 4.5,
          ai_language: (data as any).customization_config?.ai_language || (client as any).ai_language || 'Telugu (తెలుగు)',
          ai_voice: (data as any).customization_config?.ai_voice || '',
          ai_goal: (data as any).customization_config?.ai_goal || '',
          ai_greeting_te: (data as any).customization_config?.ai_greeting_te || '',
          whatsapp_brochure_url: (data as any).customization_config?.whatsapp_brochure_url || '',
          whatsapp_location_url: (data as any).customization_config?.whatsapp_location_url || '',
          crm_webhook_url: (data as any).customization_config?.crm_webhook_url || '',
        });
        setEditPerms({
          ...DEFAULT_PLATFORM_PERMISSIONS,
          ...(data.platform_permissions ||
            data.client_info.platform_permissions ||
            {}),
        });
      } else {
        setClientDetails({
          client_info: {
            client_id: formattedId,
            id: client.id,
            name: client.name || client.client_name || '',
            client_name: client.client_name || client.name || '',
            business_name: client.business_name,
            email: client.email || '',
            phone: client.phone || '',
            business_type: client.business_type || '',
            address: client.address || '',
            status: client.status,
            raw_status: client.raw_status || (client.status === 'Active' ? 'ACTIVE' : 'DEACTIVATED'),
            created_date: client.created_date,
            rate_per_minute: client.rate_per_minute || 4.50,
            billing_status: client.status || 'Active',
            api_key: client.api_key || '',
          },
          usage_metrics: {
            total_ai_calls: client.total_calls ?? client.ai_calls ?? 0,
            appointments_booked: client.appointments ?? 0,
            missed_calls: 0,
            calling_minutes: client.ai_calling_minutes || client.calling_minutes || 0,
          },
          billing_summary: {
            billing_period: rangeFilter === 'monthly' ? 'Current month' : 'Current year',
            total_minutes: client.ai_calling_minutes || client.calling_minutes || 0,
            current_rate: client.rate_per_minute || 4.50,
            current_amount_inr: client.billing ?? 0,
            billing_status: client.status || 'Active',
          },
        });

        setConfigForm({
          business_name: businessName,
          name: client.name || client.client_name || '',
          email: client.email || '',
          phone: client.phone || '',
          business_type: client.business_type || '',
          address: client.address || '',
          rate_per_minute: client.rate_per_minute || 4.50,
          ai_language: 'Telugu (తెలుగు)',
          ai_voice: '',
          ai_goal: '',
          ai_greeting_te: '',
          whatsapp_brochure_url: '',
          whatsapp_location_url: '',
          crm_webhook_url: '',
        });
      }
    } catch (err) {
      console.error('Failed to load client details:', err);
    } finally {
      setDetailsLoading(false);
    }
  };

  const handleSaveConfiguration = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedClientId) return;
    const permErr = validatePlatformPermissionsForm(editPerms, configForm.rate_per_minute);
    if (permErr) {
      alert(permErr);
      return;
    }
    try {
      setSaveLoading(true);
      setSaveSuccess(null);
      const rawId = clientDetails?.client_info.id || selectedClientId;
      const rate =
        typeof configForm.rate_per_minute === 'number'
          ? configForm.rate_per_minute
          : parseFloat(String(configForm.rate_per_minute));
      await api.updateClientDetails(rawId, {
        ...configForm,
        rate_per_minute: rate,
        platform_permissions: editPerms,
      });
      setSaveSuccess(
        `Settings saved for ${configForm.business_name}. New rate applies from now; past minutes keep prior rate.`
      );
      await fetchClients();
      const refreshed = await api.getClientFullDetails(rawId);
      if (refreshed?.client_info) {
        setClientDetails(refreshed);
        setEditPerms({
          ...DEFAULT_PLATFORM_PERMISSIONS,
          ...(refreshed.platform_permissions ||
            refreshed.client_info.platform_permissions ||
            {}),
        });
      }
    } catch (err: any) {
      alert('Error saving configuration: ' + (err.message || 'Error'));
    } finally {
      setSaveLoading(false);
    }
  };

  const handleToggleStatus = async (client: MasterClientItem) => {
    const isCurrentlyActive = client.status === 'Active' || client.raw_status === 'ACTIVE' || client.status === 'ACTIVE';
    const newStatus = isCurrentlyActive ? 'DEACTIVATED' : 'ACTIVE';
    try {
      setActionLoading(true);
      await api.updateClientStatus(client.id, newStatus);
      setStatusModalClient(null);
      await fetchClients();
      if (selectedClientId === formatClientId(client.client_id || client.id)) {
        handleOpenDetails(client);
      }
    } catch (err) {
      console.error('Failed to update client status:', err);
    } finally {
      setActionLoading(false);
    }
  };

  return (
    <div className="space-y-6">
      {/* Header Banner */}
      <div className="flex flex-col md:flex-row md:items-center justify-between gap-3 bg-white p-4 md:p-5 rounded-2xl border border-zinc-200/90 shadow-xs">
        <div>
          <div className="flex items-center gap-2 mb-1">
            <span className="px-2.5 py-0.5 rounded-full text-[10px] font-semibold uppercase tracking-wider bg-zinc-100 text-zinc-700 border border-zinc-200">
              Master Module
            </span>
            <span className="text-xs text-zinc-400 font-mono">Clients Directory</span>
          </div>
          <h1 className="text-lg md:text-xl font-bold tracking-tight text-zinc-900">
            Clients Management
          </h1>
          <p className="text-xs text-zinc-500 mt-0.5">
            Client accounts directory with real-time usage metrics, activation toggles, and detailed profile inspection.
          </p>
        </div>

        <div className="flex items-center gap-2">
          <button
            onClick={fetchClients}
            className="flex items-center gap-1.5 px-3 py-1.5 bg-zinc-100 hover:bg-zinc-200 text-zinc-800 rounded-xl text-xs font-medium transition"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${loading ? 'animate-spin' : ''}`} />
            <span>Refresh</span>
          </button>
        </div>
      </div>

      {/* TOP FILTERS: Range (Monthly / Yearly) & Status (All / Active / Deactivated) */}
      <div className="bg-white p-3.5 rounded-xl border border-zinc-200/90 shadow-xs flex flex-col md:flex-row md:items-center justify-between gap-3">
        {/* Search */}
        <form onSubmit={handleSearchSubmit} className="relative flex-1 max-w-md">
          <Search className="w-4 h-4 text-zinc-400 absolute left-3 top-1/2 -translate-y-1/2" />
          <input
            type="text"
            placeholder="Search by client ID, business name, business type..."
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            className="w-full pl-9 pr-4 py-1.5 bg-zinc-50 border border-zinc-200 rounded-lg text-xs text-zinc-900 placeholder:text-zinc-400 focus:outline-none focus:ring-1 focus:ring-zinc-900"
          />
        </form>

        <div className="flex flex-wrap items-center justify-end gap-3 shrink-0">
          {/* Range Filter: Monthly | Yearly */}
          <div className="flex items-center gap-1.5">
            <span className="text-xs text-zinc-500 font-medium">Range:</span>
            <div className="flex items-center bg-zinc-100 p-0.5 rounded-lg border border-zinc-200 text-xs">
              <button
                onClick={() => setRangeFilter('monthly')}
                className={`px-2.5 py-1 rounded-md transition font-medium ${
                  rangeFilter === 'monthly' ? 'bg-white text-zinc-900 shadow-xs font-semibold' : 'text-zinc-500 hover:text-zinc-900'
                }`}
              >
                Monthly
              </button>
              <button
                onClick={() => setRangeFilter('yearly')}
                className={`px-2.5 py-1 rounded-md transition font-medium ${
                  rangeFilter === 'yearly' ? 'bg-white text-zinc-900 shadow-xs font-semibold' : 'text-zinc-500 hover:text-zinc-900'
                }`}
              >
                Yearly
              </button>
            </div>
          </div>

          {/* Status Filter: All | Active | Deactivated */}
          <div className="flex items-center gap-1.5">
            <span className="text-xs text-zinc-500 font-medium">Status:</span>
            <div className="flex items-center bg-zinc-100 p-0.5 rounded-lg border border-zinc-200 text-xs">
              <button
                onClick={() => setStatusFilter('ALL')}
                className={`px-2.5 py-1 rounded-md transition font-medium ${
                  statusFilter === 'ALL' ? 'bg-white text-zinc-900 shadow-xs font-semibold' : 'text-zinc-500 hover:text-zinc-900'
                }`}
              >
                All
              </button>
              <button
                onClick={() => setStatusFilter('ACTIVE')}
                className={`px-2.5 py-1 rounded-md transition font-medium ${
                  statusFilter === 'ACTIVE' ? 'bg-white text-emerald-700 shadow-xs font-semibold' : 'text-zinc-500 hover:text-zinc-900'
                }`}
              >
                Active
              </button>
              <button
                onClick={() => setStatusFilter('DEACTIVATED')}
                className={`px-2.5 py-1 rounded-md transition font-medium ${
                  statusFilter === 'DEACTIVATED' ? 'bg-white text-zinc-900 shadow-xs font-semibold' : 'text-zinc-500 hover:text-zinc-900'
                }`}
              >
                Deactivated
              </button>
            </div>
          </div>
        </div>
      </div>

      {/* FIXED FORMAT TABLE: Sticky Header & Body-Only Scrolling */}
      <div className="bg-white rounded-xl border border-zinc-200/90 shadow-xs overflow-hidden flex flex-col w-full">
        <div className="overflow-x-auto overflow-y-auto max-h-[calc(100vh-240px)] min-h-[400px] relative w-full">
          <table className="w-full text-left text-xs text-zinc-600 border-collapse">
            <thead className="sticky top-0 z-20 bg-zinc-100 border-b border-zinc-200 text-zinc-700 font-semibold uppercase tracking-wider text-[11px] shadow-2xs">
              <tr>
                <th className="py-2.5 px-3 bg-zinc-100 whitespace-nowrap">Client ID</th>
                <th className="py-2.5 px-3 bg-zinc-100 min-w-[200px]">Business Name</th>
                <th className="py-2.5 px-3 bg-zinc-100 whitespace-nowrap">Business Type</th>
                <th className="py-2.5 px-2.5 bg-zinc-100 text-right whitespace-nowrap">Total Calls</th>
                <th className="py-2.5 px-2.5 bg-zinc-100 text-right whitespace-nowrap">Appointments</th>
                <th className="py-2.5 px-2.5 bg-zinc-100 text-center whitespace-nowrap">Status</th>
                <th className="py-2.5 px-3 bg-zinc-100 whitespace-nowrap">Created Date</th>
                <th className="py-2.5 px-3 bg-zinc-100 text-right whitespace-nowrap">AI Calling Minutes</th>
                <th className="py-2.5 px-3 bg-zinc-100 text-right whitespace-nowrap">Billing</th>
                <th className="py-2.5 px-3 bg-zinc-100 text-right whitespace-nowrap">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-zinc-100 font-sans">
              {loading ? (
                <tr>
                  <td colSpan={10} className="py-16 text-center text-zinc-400 text-xs">
                    <RefreshCw className="w-5 h-5 animate-spin mx-auto mb-2 text-zinc-500" />
                    Loading clients...
                  </td>
                </tr>
              ) : clients.length === 0 ? (
                <tr>
                  <td colSpan={10} className="py-16 text-center text-zinc-400 text-xs">
                    No clients found matching filter criteria.
                  </td>
                </tr>
              ) : (
                clients.map((client) => {
                  const isActive = client.status === 'Active' || client.raw_status === 'ACTIVE' || client.status === 'ACTIVE';
                  const formattedId = formatClientId(client.client_id || client.id);

                  return (
                    <tr key={client.id} className="hover:bg-zinc-50/80 transition">
                      {/* Client ID (Code Format Badge) */}
                      <td className="py-2.5 px-3 whitespace-nowrap">
                        <span className="font-mono font-bold text-zinc-900 bg-zinc-100 border border-zinc-200/90 px-2 py-0.5 rounded text-[11px] inline-block tracking-tight">
                          {formattedId}
                        </span>
                      </td>

                      {/* Business Name */}
                      <td className="py-2.5 px-3 font-semibold text-zinc-900 min-w-[200px]">
                        {client.business_name}
                      </td>

                      {/* Business Type */}
                      <td className="py-2.5 px-3 whitespace-nowrap">
                        <span className="px-2 py-0.5 rounded-full bg-zinc-100 text-zinc-700 text-[11px] font-medium border border-zinc-200/60">
                          {client.business_type || 'Luxury Real Estate'}
                        </span>
                      </td>

                      {/* Total Calls */}
                      <td className="py-2.5 px-2.5 text-right font-bold text-emerald-700 font-mono text-xs whitespace-nowrap">
                        {client.total_calls ?? 0}
                      </td>

                      {/* Appointments */}
                      <td className="py-2.5 px-2.5 text-right font-bold text-amber-700 font-mono text-xs whitespace-nowrap">
                        {client.appointments ?? 0}
                      </td>

                      {/* Status */}
                      <td className="py-2.5 px-2.5 text-center whitespace-nowrap">
                        <span
                          className={`text-[10px] px-2 py-0.5 rounded-full font-semibold inline-block ${
                            isActive
                              ? 'bg-emerald-50 text-emerald-700 border border-emerald-200'
                              : 'bg-zinc-100 text-zinc-600 border border-zinc-200'
                          }`}
                        >
                          {isActive ? 'Active' : 'Deactivated'}
                        </span>
                      </td>

                      {/* Created Date */}
                      <td className="py-2.5 px-3 text-zinc-500 whitespace-nowrap text-[11px]">
                        {client.created_date}
                      </td>

                      {/* AI Calling Minutes */}
                      <td className="py-2.5 px-3 text-right font-bold text-zinc-900 font-mono text-xs whitespace-nowrap">
                        {client.ai_calling_minutes ?? client.calling_minutes ?? 0}m
                      </td>

                      {/* Billing */}
                      <td className="py-2.5 px-3 text-right font-bold text-emerald-800 font-mono text-xs whitespace-nowrap">
                        ₹{(client.billing ?? ((client.ai_calling_minutes || client.calling_minutes || 0) * (client.rate_per_minute || 4.5))).toFixed(2)}
                      </td>

                      {/* Actions */}
                      <td className="py-2.5 px-3 text-right whitespace-nowrap">
                        <div className="flex items-center justify-end gap-1.5">
                          {/* View Button */}
                          <button
                            onClick={() => handleOpenDetails(client)}
                            className="px-2 py-1 bg-zinc-100 hover:bg-zinc-200 text-zinc-800 rounded-lg text-xs font-semibold transition flex items-center gap-1 shadow-2xs"
                            title="View Client Details & Contact"
                          >
                            <Eye className="w-3.5 h-3.5 text-zinc-600" />
                            <span>View</span>
                          </button>

                          {/* Deactivate / Activate Toggle */}
                          <button
                            onClick={() => setStatusModalClient(client)}
                            className={`px-2 py-1 rounded-lg text-xs font-semibold transition flex items-center gap-1 shadow-2xs ${
                              isActive
                                ? 'bg-red-50 hover:bg-red-100 text-red-700 border border-red-200'
                                : 'bg-emerald-50 hover:bg-emerald-100 text-emerald-700 border border-emerald-200'
                            }`}
                            title={isActive ? 'Deactivate Client' : 'Activate Client'}
                          >
                            <Power className="w-3.5 h-3.5" />
                            <span>{isActive ? 'Deactivate' : 'Activate'}</span>
                          </button>
                        </div>
                      </td>
                    </tr>
                  );
                })
              )}
            </tbody>
          </table>
        </div>
      </div>

      {/* VIEW DRAWER: Contact Info (Name, Email, Phone) + Business Profile + 4 Usage Metrics + Billing Summary */}
      {selectedClientId && (
        <div className="fixed inset-0 z-50 bg-black/40 backdrop-blur-xs flex justify-end animate-in fade-in duration-150">
          <div className="bg-white w-full max-w-xl h-full flex flex-col shadow-2xl animate-in slide-in-from-right duration-200">
            {/* Header */}
            <div className="p-5 border-b border-zinc-200 flex items-center justify-between bg-zinc-50">
              <div>
                <div className="flex items-center gap-2 mb-1">
                  <span className="font-mono text-xs font-bold text-zinc-900 bg-zinc-200/80 px-2 py-0.5 rounded border border-zinc-300">
                    {clientDetails?.client_info.client_id || selectedClientId}
                  </span>
                  <span
                    className={`text-[10px] px-2.5 py-0.5 rounded-full font-semibold ${
                      clientDetails?.client_info.status === 'Active' || clientDetails?.client_info.raw_status === 'ACTIVE'
                        ? 'bg-emerald-50 text-emerald-700 border border-emerald-200'
                        : 'bg-zinc-100 text-zinc-600 border border-zinc-200'
                    }`}
                  >
                    {clientDetails?.client_info.status || 'Active'}
                  </span>
                </div>
                <h2 className="text-base font-bold text-zinc-900">
                  {clientDetails?.client_info.business_name || 'Client Details'}
                </h2>
              </div>

              <button
                onClick={() => setSelectedClientId(null)}
                className="p-1.5 text-zinc-400 hover:text-zinc-700 rounded-lg hover:bg-zinc-200 transition"
              >
                <X className="w-5 h-5" />
              </button>
            </div>

            {/* Content Body */}
            <div className="flex-1 overflow-y-auto p-6 space-y-6">
              {detailsLoading ? (
                <div className="text-center py-20 text-zinc-400 text-xs">
                  <RefreshCw className="w-6 h-6 animate-spin mx-auto mb-2 text-zinc-500" />
                  Loading client details...
                </div>
              ) : clientDetails ? (
                <>
                  {/* 1. PRIMARY CONTACT & PROFILE CARD (Contains Name, Email, Phone moved from table) */}
                  <div className="bg-zinc-50 rounded-2xl border border-zinc-200 p-5 space-y-4">
                    <div className="flex items-center justify-between border-b border-zinc-200/80 pb-2.5">
                      <h3 className="text-xs font-bold uppercase tracking-wider text-zinc-800 flex items-center gap-1.5">
                        <User className="w-4 h-4 text-zinc-600" />
                        <span>Primary Contact & Client Profile</span>
                      </h3>
                      <span className="text-[11px] font-mono text-zinc-500">
                        {clientDetails.client_info.client_id}
                      </span>
                    </div>

                    <div className="grid grid-cols-1 md:grid-cols-2 gap-3.5 text-xs">
                      {/* Contact Person Name */}
                      <div className="p-3 bg-white rounded-xl border border-zinc-200/80 shadow-2xs">
                        <div className="flex items-center gap-1.5 text-zinc-500 text-[11px] mb-1">
                          <User className="w-3.5 h-3.5 text-zinc-400" />
                          <span>Contact Person Name</span>
                        </div>
                        <div className="font-bold text-zinc-900 text-sm">
                          {clientDetails.client_info.name || clientDetails.client_info.client_name || 'Primary Contact'}
                        </div>
                      </div>

                      {/* Business Type */}
                      <div className="p-3 bg-white rounded-xl border border-zinc-200/80 shadow-2xs">
                        <div className="flex items-center gap-1.5 text-zinc-500 text-[11px] mb-1">
                          <Tag className="w-3.5 h-3.5 text-zinc-400" />
                          <span>Business Type</span>
                        </div>
                        <div className="font-semibold text-zinc-900">
                          {clientDetails.client_info.business_type || 'Luxury Real Estate'}
                        </div>
                      </div>

                      {/* Email */}
                      <div className="p-3 bg-white rounded-xl border border-zinc-200/80 shadow-2xs">
                        <div className="flex items-center gap-1.5 text-zinc-500 text-[11px] mb-1">
                          <Mail className="w-3.5 h-3.5 text-zinc-400" />
                          <span>Email Address</span>
                        </div>
                        <div className="font-mono text-zinc-900 font-medium text-xs break-all">
                          {clientDetails.client_info.email}
                        </div>
                      </div>

                      {/* Phone */}
                      <div className="p-3 bg-white rounded-xl border border-zinc-200/80 shadow-2xs">
                        <div className="flex items-center gap-1.5 text-zinc-500 text-[11px] mb-1">
                          <Phone className="w-3.5 h-3.5 text-zinc-400" />
                          <span>Phone Number</span>
                        </div>
                        <div className="font-mono text-zinc-900 font-bold text-xs">
                          {clientDetails.client_info.phone}
                        </div>
                      </div>

                      {/* Company AI Calling Number */}
                      <div className="p-3 bg-white rounded-xl border border-zinc-200/80 shadow-2xs">
                        <div className="flex items-center gap-1.5 text-zinc-500 text-[11px] mb-1">
                          <PhoneIncoming className="w-3.5 h-3.5 text-emerald-600" />
                          <span>Company AI Calling Number</span>
                        </div>
                        <div className="font-mono text-emerald-800 font-bold text-xs">
                          {clientDetails.client_info.ai_calling_number || clientDetails.client_info.phone}
                        </div>
                      </div>

                      {/* Address */}
                      <div className="p-3 bg-white rounded-xl border border-zinc-200/80 shadow-2xs md:col-span-2">
                        <div className="flex items-center gap-1.5 text-zinc-500 text-[11px] mb-1">
                          <MapPin className="w-3.5 h-3.5 text-zinc-400" />
                          <span>Registered Office Address</span>
                        </div>
                        <div className="text-zinc-800 font-medium text-xs">
                          {clientDetails.client_info.address || 'HiTech City, Hyderabad, Telangana'}
                        </div>
                      </div>

                      {/* Created Date */}
                      <div className="p-3 bg-white rounded-xl border border-zinc-200/80 shadow-2xs">
                        <div className="flex items-center gap-1.5 text-zinc-500 text-[11px] mb-1">
                          <Calendar className="w-3.5 h-3.5 text-zinc-400" />
                          <span>Account Created Date</span>
                        </div>
                        <div className="text-zinc-900 font-semibold text-xs">
                          {clientDetails.client_info.created_date}
                        </div>
                      </div>

                      {/* Billing Rate */}
                      <div className="p-3 bg-white rounded-xl border border-zinc-200/80 shadow-2xs">
                        <div className="flex items-center gap-1.5 text-zinc-500 text-[11px] mb-1">
                          <IndianRupee className="w-3.5 h-3.5 text-emerald-600" />
                          <span>Assigned Service Rate</span>
                        </div>
                        <div className="font-bold text-emerald-800 font-mono text-sm">
                          ₹{clientDetails.client_info.rate_per_minute}/min
                        </div>
                      </div>
                    </div>
                  </div>

                  <PlatformPermissionsPanel
                    permissions={
                      clientDetails.platform_permissions ||
                      clientDetails.client_info.platform_permissions ||
                      null
                    }
                    ratePerMinute={clientDetails.client_info.rate_per_minute}
                    billingMode={(clientDetails.client_info as any).billing_mode}
                    planTier={(clientDetails.client_info as any).plan_tier}
                    subtitle="Assigned during Master Creations"
                  />

                  <form
                    onSubmit={handleSaveConfiguration}
                    className="bg-white rounded-2xl border border-zinc-200/90 p-5 space-y-4 shadow-xs"
                  >
                    <div className="flex items-center justify-between gap-2 border-b border-zinc-100 pb-3">
                      <h3 className="text-xs font-bold uppercase tracking-wider text-zinc-800 flex items-center gap-1.5">
                        <Settings className="w-4 h-4 text-emerald-600" />
                        Edit platform permissions & rate
                      </h3>
                      <button
                        type="submit"
                        disabled={saveLoading}
                        className="px-3 py-1.5 rounded-lg bg-zinc-900 text-white text-[11px] font-semibold flex items-center gap-1.5 disabled:opacity-50"
                      >
                        {saveLoading ? (
                          <RefreshCw className="w-3.5 h-3.5 animate-spin" />
                        ) : (
                          <Save className="w-3.5 h-3.5" />
                        )}
                        Save
                      </button>
                    </div>
                    {saveSuccess && (
                      <p className="text-[11px] text-emerald-700 bg-emerald-50 border border-emerald-200 rounded-lg px-3 py-2">
                        {saveSuccess}
                      </p>
                    )}
                    <PlatformPermissionsEditor
                      perms={editPerms}
                      onChange={setEditPerms}
                      ratePerMinute={configForm.rate_per_minute}
                      onRateChange={(rate) =>
                        setConfigForm((prev) => ({ ...prev, rate_per_minute: rate }))
                      }
                    />
                  </form>

                  <ChangeHistoryTable
                    title="Billing history"
                    rows={((clientDetails as any).billing_history || []) as BillingHistoryRow[]}
                    columns={[
                      {
                        key: 'previous',
                        label: 'Previous rate',
                        render: (r) => formatMoneyInr(r.previous_rate as number | null),
                      },
                      {
                        key: 'current',
                        label: 'Current rate',
                        render: (r) => formatMoneyInr(r.current_rate as number | null),
                      },
                      {
                        key: 'from',
                        label: 'Effective from',
                        render: (r) => formatEffectiveDate(r.effective_from as string | null),
                      },
                    ]}
                  />

                  <ChangeHistoryTable
                    title="Permission history"
                    rows={((clientDetails as any).permission_history || []) as PermissionHistoryRow[]}
                    columns={[
                      {
                        key: 'previous',
                        label: 'Previous permissions',
                        render: (r) => (
                          <span className="text-[11px] leading-relaxed">
                            {summarizePermissions(r.previous_permissions)}
                          </span>
                        ),
                      },
                      {
                        key: 'current',
                        label: 'Current permissions',
                        render: (r) => (
                          <span className="text-[11px] leading-relaxed">
                            {summarizePermissions(r.current_permissions)}
                          </span>
                        ),
                      },
                      {
                        key: 'from',
                        label: 'Effective from',
                        render: (r) => formatEffectiveDate(r.effective_from as string | null),
                      },
                    ]}
                  />
                  {/* 1B. AI AGENT LANGUAGE & VOICE CONFIGURATION */}
                  <div className="bg-zinc-50 rounded-2xl border border-zinc-200 p-5 space-y-4">
                    <div className="flex items-center justify-between border-b border-zinc-200/80 pb-2.5">
                      <h3 className="text-xs font-bold uppercase tracking-wider text-zinc-800 flex items-center gap-1.5">
                        <Bot className="w-4 h-4 text-purple-600" />
                        <span>AI Agent Language & Speech Model</span>
                      </h3>
                      <span className="text-[10px] font-semibold text-emerald-700 bg-emerald-50 px-2 py-0.5 rounded border border-emerald-200">
                        Multilingual Switching Active
                      </span>
                    </div>

                    <div className="grid grid-cols-1 md:grid-cols-2 gap-3.5 text-xs">
                      <div>
                        <label className="text-zinc-600 font-semibold block mb-1">Spoken Language</label>
                        <select
                          value={configForm.ai_language || 'Telugu (తెలుగు)'}
                          onChange={(e) => {
                            const selected = findLanguage(e.target.value);
                            setConfigForm({
                              ...configForm,
                              ai_language: selected.label,
                              ai_voice: selected.defaultVoice,
                            });
                          }}
                          className="w-full px-3 py-2 bg-white border border-zinc-200 rounded-xl text-zinc-900 font-medium focus:outline-none focus:border-zinc-900"
                        >
                          {SUPPORTED_LANGUAGES.map((lang) => (
                            <option key={lang.code} value={lang.label}>
                              {lang.label}
                            </option>
                          ))}
                        </select>
                        <p className="text-[10px] text-zinc-500 mt-1">
                          Default agent language. Seamlessly code-mixes and auto-switches if customer speaks another language during call.
                        </p>
                      </div>

                      <div>
                        <label className="text-zinc-600 font-semibold block mb-1">
                          {findLanguage(configForm.ai_language).name} Voice Persona
                        </label>
                        <select
                          value={configForm.ai_voice || findLanguage(configForm.ai_language).defaultVoice}
                          onChange={(e) => setConfigForm({ ...configForm, ai_voice: e.target.value })}
                          className="w-full px-3 py-2 bg-white border border-zinc-200 rounded-xl text-zinc-900 font-medium focus:outline-none focus:border-zinc-900"
                        >
                          {findLanguage(configForm.ai_language).availableVoices.map((v) => (
                            <option key={v.id} value={v.id}>
                              {v.name}
                            </option>
                          ))}
                        </select>
                      </div>
                    </div>

                    <div className="flex items-center justify-between pt-2 border-t border-zinc-200/80">
                      {saveSuccess && (
                        <span className="text-xs font-semibold text-emerald-700 animate-in fade-in">
                          {saveSuccess}
                        </span>
                      )}
                      <button
                        onClick={handleSaveConfiguration}
                        disabled={saveLoading}
                        className="ml-auto px-4 py-2 bg-zinc-900 hover:bg-zinc-800 text-white rounded-xl text-xs font-semibold flex items-center gap-2 transition disabled:opacity-50"
                      >
                        <Save className="w-3.5 h-3.5" />
                        <span>{saveLoading ? 'Saving...' : 'Save Agent Language Settings'}</span>
                      </button>
                    </div>
                  </div>

                  {/* 2. 4 VOICE AI USAGE METRICS */}
                  <div className="space-y-3">
                    <h3 className="text-xs font-bold uppercase tracking-wider text-zinc-700">
                      Voice AI Usage Statistics
                    </h3>
                    <div className="grid grid-cols-2 gap-3">
                      {/* Metric 1: Total AI Calls */}
                      <div className="p-4 bg-emerald-50/60 border border-emerald-200 rounded-xl">
                        <div className="flex items-center justify-between text-emerald-700 mb-1">
                          <span className="text-[11px] font-semibold">Total AI Calls</span>
                          <PhoneCall className="w-4 h-4" />
                        </div>
                        <div className="text-2xl font-bold text-zinc-900 font-mono mt-1">
                          {clientDetails.usage_metrics?.total_ai_calls ?? clientDetails.usage?.total_ai_calls ?? 0}
                        </div>
                        <div className="text-[10px] text-emerald-700 mt-0.5 font-medium">Autonomous calls dialed</div>
                      </div>

                      {/* Metric 2: Appointments Booked */}
                      <div className="p-4 bg-amber-50/60 border border-amber-200 rounded-xl">
                        <div className="flex items-center justify-between text-amber-700 mb-1">
                          <span className="text-[11px] font-semibold">Appointments Booked</span>
                          <CalendarCheck className="w-4 h-4" />
                        </div>
                        <div className="text-2xl font-bold text-zinc-900 font-mono mt-1">
                          {clientDetails.usage_metrics?.appointments_booked ?? clientDetails.usage?.total_appointments ?? 0}
                        </div>
                        <div className="text-[10px] text-amber-700 mt-0.5 font-medium">Confirmed appointments</div>
                      </div>

                      {/* Metric 3: Missed Calls */}
                      <div className="p-4 bg-rose-50/60 border border-rose-200 rounded-xl">
                        <div className="flex items-center justify-between text-rose-700 mb-1">
                          <span className="text-[11px] font-semibold">Missed Calls</span>
                          <PhoneOff className="w-4 h-4" />
                        </div>
                        <div className="text-2xl font-bold text-zinc-900 font-mono mt-1">
                          {clientDetails.usage_metrics?.missed_calls ?? 0}
                        </div>
                        <div className="text-[10px] text-rose-700 mt-0.5 font-medium">No answer / unreachable</div>
                      </div>

                      {/* Metric 4: Calling Minutes */}
                      <div className="p-4 bg-purple-50/60 border border-purple-200 rounded-xl">
                        <div className="flex items-center justify-between text-purple-700 mb-1">
                          <span className="text-[11px] font-semibold">Calling Minutes</span>
                          <Clock className="w-4 h-4" />
                        </div>
                        <div className="text-2xl font-bold text-zinc-900 font-mono mt-1">
                          {clientDetails.usage_metrics?.calling_minutes ?? clientDetails.usage?.total_calling_minutes ?? 0}m
                        </div>
                        <div className="text-[10px] text-purple-700 mt-0.5 font-medium">Spoken voice duration</div>
                      </div>
                    </div>
                  </div>

                  {/* 3. BILLING SUMMARY */}
                  {clientDetails.billing_summary && (
                    <div className="p-4 bg-zinc-900 text-white rounded-2xl border border-zinc-800 space-y-2.5">
                      <div className="flex items-center justify-between text-xs">
                        <span className="text-zinc-400">Current Calculated Billed Amount</span>
                        <span className="text-emerald-400 font-bold font-mono text-base">
                          ₹{clientDetails.billing_summary.current_amount_inr.toFixed(2)}
                        </span>
                      </div>
                      <div className="text-[11px] text-zinc-400 flex items-center justify-between border-t border-zinc-800 pt-2">
                        <span>Rate: ₹{clientDetails.billing_summary.current_rate}/min</span>
                        <span>{clientDetails.billing_summary.total_minutes} Billable Minutes</span>
                      </div>
                    </div>
                  )}
                </>
              ) : null}
            </div>
          </div>
        </div>
      )}

      {/* DEACTIVATE / ACTIVATE CONFIRMATION MODAL */}
      {statusModalClient && (
        <div className="fixed inset-0 z-50 bg-black/50 backdrop-blur-xs flex items-center justify-center p-4">
          <div className="bg-white rounded-2xl max-w-md w-full p-6 space-y-4 shadow-2xl animate-in zoom-in-95 duration-150">
            <div className="flex items-center gap-3">
              <div
                className={`w-10 h-10 rounded-xl flex items-center justify-center ${
                  statusModalClient.status === 'Active' || statusModalClient.raw_status === 'ACTIVE'
                    ? 'bg-amber-100 text-amber-700'
                    : 'bg-emerald-100 text-emerald-700'
                }`}
              >
                {statusModalClient.status === 'Active' || statusModalClient.raw_status === 'ACTIVE' ? (
                  <AlertTriangle className="w-5 h-5" />
                ) : (
                  <CheckCircle2 className="w-5 h-5" />
                )}
              </div>
              <div>
                <h3 className="text-sm font-bold text-zinc-900">
                  {statusModalClient.status === 'Active' || statusModalClient.raw_status === 'ACTIVE'
                    ? 'Deactivate Client Account?'
                    : 'Activate Client Account?'}
                </h3>
                <p className="text-xs text-zinc-500 font-medium">{statusModalClient.business_name}</p>
              </div>
            </div>

            <div className="p-4 bg-zinc-50 rounded-xl border border-zinc-200 text-xs text-zinc-600 space-y-2">
              {statusModalClient.status === 'Active' || statusModalClient.raw_status === 'ACTIVE' ? (
                <>
                  <p>
                    Deactivating this account will temporarily pause active campaigns and dashboard access.
                  </p>
                  <p className="font-semibold text-emerald-800 bg-emerald-50 p-2 rounded border border-emerald-200">
                    ✓ All historical data (calls, minutes, appointments, recordings, and billing ledgers) remains 100% preserved.
                  </p>
                </>
              ) : (
                <p>
                  Activating will restore full platform capabilities and AI calling services for this client.
                </p>
              )}
            </div>

            <div className="flex items-center justify-end gap-2.5 pt-2">
              <button
                onClick={() => setStatusModalClient(null)}
                className="px-4 py-2 bg-zinc-100 hover:bg-zinc-200 text-zinc-700 rounded-xl text-xs font-medium transition"
              >
                Cancel
              </button>
              <button
                onClick={() => handleToggleStatus(statusModalClient)}
                disabled={actionLoading}
                className={`px-4 py-2 rounded-xl text-xs font-semibold text-white transition ${
                  statusModalClient.status === 'Active' || statusModalClient.raw_status === 'ACTIVE'
                    ? 'bg-red-600 hover:bg-red-700'
                    : 'bg-emerald-600 hover:bg-emerald-700'
                }`}
              >
                {actionLoading
                  ? 'Updating...'
                  : statusModalClient.status === 'Active' || statusModalClient.raw_status === 'ACTIVE'
                  ? 'Confirm Deactivation'
                  : 'Confirm Activation'}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
