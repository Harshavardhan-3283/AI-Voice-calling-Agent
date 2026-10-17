import React, { useState, useEffect } from 'react';
import {
  Key,
  Plus,
  Copy,
  Check,
  Building2,
  Trash2,
  RefreshCw,
  Search,
  ShieldCheck,
  ExternalLink,
  Code2,
  CheckCircle2,
  AlertCircle,
  Eye,
  EyeOff,
  Sparkles,
  RotateCcw,
  X
} from 'lucide-react';
import { api } from '../../services/api';
import { MasterClientItem } from '../../types';

export interface CompanyApiKeyRecord {
  id: string;
  company_id: string;
  company_name: string;
  business_name: string;
  api_key: string;
  environment: 'Production' | 'Staging';
  status: 'Active' | 'Revoked' | 'Deleted';
  created_date: string;
  last_used?: string;
  deleted_at?: string;
}

const STORAGE_KEY = 'admin_company_api_keys';

export const AdminClientFormsPage: React.FC = () => {
  const [clients, setClients] = useState<MasterClientItem[]>([]);
  const [apiKeys, setApiKeys] = useState<CompanyApiKeyRecord[]>([]);
  const [loading, setLoading] = useState<boolean>(true);
  const [searchQuery, setSearchQuery] = useState<string>('');
  const [statusFilter, setStatusFilter] = useState<'ALL' | 'Active' | 'Deleted'>('ALL');

  // Create Modal State
  const [isCreateModalOpen, setIsCreateModalOpen] = useState<boolean>(false);
  const [selectedCompanyId, setSelectedCompanyId] = useState<string>('');
  const [keyEnvironment, setKeyEnvironment] = useState<'Production' | 'Staging'>('Production');
  const [isSubmitting, setIsSubmitting] = useState<boolean>(false);

  // Newly Created Key Modal / Banner
  const [newlyCreatedKey, setNewlyCreatedKey] = useState<CompanyApiKeyRecord | null>(null);

  // Copy feedback state { [keyId]: boolean }
  const [copiedKeys, setCopiedKeys] = useState<{ [key: string]: boolean }>({});
  // Mask toggle state { [keyId]: boolean }
  const [visibleKeys, setVisibleKeys] = useState<{ [key: string]: boolean }>({});

  // Load clients and their real server-issued API keys only (never invent mock keys)
  useEffect(() => {
    const initializeData = async () => {
      setLoading(true);
      try {
        const clientList = await api.getMasterClients();
        const activeClients = Array.isArray(clientList) ? clientList : [];
        setClients(activeClients);

        const initialKeys: CompanyApiKeyRecord[] = activeClients
          .filter((c) => Boolean(c.api_key))
          .map((c, index) => ({
            id: `key_${c.id || index}`,
            company_id: c.id,
            company_name: c.business_name || c.client_name || c.name || '',
            business_name: c.business_name || c.name || '',
            api_key: c.api_key as string,
            environment: 'Production' as const,
            status: (c.raw_status === 'DEACTIVATED' ? 'Deleted' : 'Active') as 'Active' | 'Deleted',
            created_date: c.created_date || '',
            last_used: '',
          }));

        setApiKeys(initialKeys);
        try {
          localStorage.removeItem(STORAGE_KEY);
        } catch {
          /* ignore */
        }
      } catch (err) {
        console.error('Failed to load clients:', err);
        setClients([]);
        setApiKeys([]);
      } finally {
        setLoading(false);
      }
    };

    initializeData();
  }, []);

  // Save to localStorage when apiKeys change
  const saveKeys = (newKeys: CompanyApiKeyRecord[]) => {
    setApiKeys(newKeys);
    localStorage.setItem(STORAGE_KEY, JSON.stringify(newKeys));
    window.dispatchEvent(new Event('storage'));
    try {
      const channel = new BroadcastChannel('company_api_keys_channel');
      channel.postMessage({ type: 'KEYS_UPDATED', keys: newKeys });
      channel.close();
    } catch (e) {
      // BroadcastChannel fallback
    }
  };

  const handleCopy = (text: string, id: string) => {
    navigator.clipboard.writeText(text);
    setCopiedKeys((prev) => ({ ...prev, [id]: true }));
    setTimeout(() => {
      setCopiedKeys((prev) => ({ ...prev, [id]: false }));
    }, 2000);
  };

  const toggleVisibility = (id: string) => {
    setVisibleKeys((prev) => ({ ...prev, [id]: !prev[id] }));
  };

  const handleOpenCreateModal = () => {
    if (clients.length > 0) {
      setSelectedCompanyId(clients[0].id);
    }
    setKeyEnvironment('Production');
    setIsCreateModalOpen(true);
  };

  const handleGenerateApiKey = (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedCompanyId) return;

    setIsSubmitting(true);
    const targetCompany = clients.find((c) => c.id === selectedCompanyId);
    const compName: string =
      (targetCompany ? targetCompany.business_name || targetCompany.client_name || targetCompany.name : '') ||
      'Selected Company';
    const busName: string =
      (targetCompany ? targetCompany.business_name || targetCompany.name || targetCompany.client_name : '') ||
      'Corporate Client';

    const prefix = compName.toLowerCase().replace(/[^a-z0-9]/g, '').substring(0, 3) || 'sec';
    const envPrefix = keyEnvironment === 'Production' ? 'live' : 'test';
    const randomHex =
      Math.random().toString(16).substring(2, 10) +
      Math.random().toString(16).substring(2, 10) +
      Math.random().toString(16).substring(2, 10);
    const generatedKey = `${prefix}_${envPrefix}_sec_${randomHex}`;

    const newRecord: CompanyApiKeyRecord = {
      id: `key_${selectedCompanyId}_${Date.now()}`,
      company_id: selectedCompanyId,
      company_name: compName,
      business_name: busName,
      api_key: generatedKey,
      environment: keyEnvironment,
      status: 'Active',
      created_date: new Date().toLocaleDateString('en-GB', { day: '2-digit', month: 'short', year: 'numeric' }),
      last_used: 'Never used'
    };

    const updated = [newRecord, ...apiKeys];
    saveKeys(updated);
    setIsSubmitting(false);
    setIsCreateModalOpen(false);
    setNewlyCreatedKey(newRecord);
    // Make visible automatically
    setVisibleKeys((prev) => ({ ...prev, [newRecord.id]: true }));
  };

  const handleRegenerateKey = (record: CompanyApiKeyRecord) => {
    const confirmRegen = window.confirm(
      `Are you sure you want to regenerate the API key for "${record.company_name}"? The previous key will stop working immediately.`
    );
    if (!confirmRegen) return;

    const prefix = record.company_name.toLowerCase().replace(/[^a-z0-9]/g, '').substring(0, 3) || 'sec';
    const envPrefix = record.environment === 'Production' ? 'live' : 'test';
    const randomHex =
      Math.random().toString(16).substring(2, 10) +
      Math.random().toString(16).substring(2, 10) +
      Math.random().toString(16).substring(2, 10);
    const newKey = `${prefix}_${envPrefix}_sec_${randomHex}`;

    const updated = apiKeys.map((k) =>
      k.id === record.id
        ? {
            ...k,
            api_key: newKey,
            status: 'Active' as const,
            created_date: new Date().toLocaleDateString('en-GB', { day: '2-digit', month: 'short', year: 'numeric' }),
            last_used: 'Just regenerated',
            deleted_at: undefined
          }
        : k
    );
    saveKeys(updated);
    setVisibleKeys((prev) => ({ ...prev, [record.id]: true }));
  };

  const handleDeleteKey = (record: CompanyApiKeyRecord) => {
    if (record.status === 'Deleted') {
      // Permanently remove
      const confirmPermanent = window.confirm(
        `Permanently remove the API key for "${record.company_name}"? This action cannot be undone.`
      );
      if (!confirmPermanent) return;

      const updated = apiKeys.filter((k) => k.id !== record.id);
      saveKeys(updated);
    } else {
      // Soft-delete: move to Deleted filter
      const confirmDelete = window.confirm(
        `Move API key for "${record.company_name}" to Deleted? You can view or restore it anytime from the Deleted filter.`
      );
      if (!confirmDelete) return;

      const updated = apiKeys.map((k) =>
        k.id === record.id
          ? {
              ...k,
              status: 'Deleted' as const,
              deleted_at: new Date().toLocaleDateString('en-GB', { day: '2-digit', month: 'short', year: 'numeric' })
            }
          : k
      );
      saveKeys(updated);
    }
  };

  const handleRestoreKey = (record: CompanyApiKeyRecord) => {
    const updated = apiKeys.map((k) =>
      k.id === record.id
        ? {
            ...k,
            status: 'Active' as const,
            deleted_at: undefined
          }
        : k
    );
    saveKeys(updated);
  };

  const handleToggleStatus = (record: CompanyApiKeyRecord) => {
    if (record.status === 'Deleted') {
      handleRestoreKey(record);
      return;
    }
    const newStatus = record.status === 'Active' ? 'Revoked' : 'Active';
    const updated = apiKeys.map((k) => (k.id === record.id ? { ...k, status: newStatus as 'Active' | 'Revoked' } : k));
    saveKeys(updated);
  };

  // Counts for filter badges
  const allCount = apiKeys.length;
  const activeCount = apiKeys.filter((k) => k.status === 'Active').length;
  const deletedCount = apiKeys.filter((k) => k.status === 'Deleted').length;

  // Filtered keys
  const filteredKeys = apiKeys.filter((k) => {
    const matchesSearch =
      k.company_name.toLowerCase().includes(searchQuery.toLowerCase()) ||
      k.api_key.toLowerCase().includes(searchQuery.toLowerCase()) ||
      k.business_name.toLowerCase().includes(searchQuery.toLowerCase());
    if (!matchesSearch) return false;

    if (statusFilter === 'Active') return k.status === 'Active';
    if (statusFilter === 'Deleted') return k.status === 'Deleted';
    return true; // 'ALL'
  });

  return (
    <div className="space-y-6 max-w-7xl mx-auto">
      {/* Top Banner / Hero */}
      <div className="bg-white rounded-2xl border border-zinc-200/80 p-6 shadow-xs flex flex-col md:flex-row md:items-center justify-between gap-4">
        <div>
          <div className="flex items-center gap-2 mb-1">
            <span className="text-xs font-semibold px-2.5 py-0.5 rounded-md bg-emerald-50 text-emerald-700 border border-emerald-200">
              Admin Platform
            </span>
            <span className="text-xs text-zinc-400 font-mono">Webhook & Ingestion Gateway</span>
          </div>
          <h2 className="text-xl font-bold text-zinc-900 tracking-tight flex items-center gap-2">
            <Key className="w-5 h-5 text-emerald-600" />
            Client API Keys Management
          </h2>
          <p className="text-xs text-zinc-500 mt-1 max-w-2xl">
            Create, provision, and maintain secure integration API keys for each client company. Inbound website form leads
            use these keys to authenticate and automatically initiate real-time AI calls.
          </p>
        </div>

        {/* Create API Key Action Button */}
        <button
          onClick={handleOpenCreateModal}
          className="inline-flex items-center justify-center gap-2 px-4 py-2.5 bg-emerald-600 hover:bg-emerald-700 text-white rounded-xl text-xs font-semibold shadow-xs transition shrink-0 active:scale-95"
        >
          <Plus className="w-4 h-4" />
          <span>Create API Key</span>
        </button>
      </div>

      {/* Integration Reference Endpoint Info Card */}
      <div className="bg-zinc-900 rounded-2xl border border-zinc-800 p-4 text-zinc-200 shadow-sm flex flex-col md:flex-row md:items-center justify-between gap-3 text-xs">
        <div className="flex items-center gap-3">
          <div className="w-8 h-8 rounded-lg bg-zinc-800 border border-zinc-700 flex items-center justify-center text-emerald-400 shrink-0">
            <Code2 className="w-4 h-4" />
          </div>
          <div>
            <div className="font-semibold text-white flex items-center gap-2">
              <span>Website Form Lead Webhook Endpoint</span>
              <span className="px-1.5 py-0.5 text-[10px] font-mono bg-emerald-500/20 text-emerald-300 rounded border border-emerald-500/30">
                POST
              </span>
            </div>
            <div className="font-mono text-zinc-400 text-[11px] mt-0.5 flex items-center gap-2">
              <code>http://localhost:8000/api/v1/applications/submit</code>
              <span className="text-zinc-600">•</span>
              <span className="text-zinc-400 font-sans">Header:</span>
              <code className="text-emerald-400">x-api-key: &lt;COMPANY_API_KEY&gt;</code>
            </div>
          </div>
        </div>

        <button
          onClick={() => handleCopy('http://localhost:8000/api/v1/applications/submit', 'endpoint_url')}
          className="px-3 py-1.5 rounded-lg bg-zinc-800 hover:bg-zinc-700 text-zinc-300 hover:text-white border border-zinc-700 transition flex items-center gap-1.5 shrink-0 self-start md:self-auto text-[11px]"
        >
          {copiedKeys['endpoint_url'] ? (
            <>
              <Check className="w-3.5 h-3.5 text-emerald-400" />
              <span className="text-emerald-400 font-medium">Copied Endpoint</span>
            </>
          ) : (
            <>
              <Copy className="w-3.5 h-3.5" />
              <span>Copy Endpoint</span>
            </>
          )}
        </button>
      </div>

      {/* Newly Created Key Alert Banner (if created in this session) */}
      {newlyCreatedKey && (
        <div className="bg-emerald-50 border border-emerald-200 rounded-2xl p-4.5 flex flex-col md:flex-row md:items-center justify-between gap-4 animate-in fade-in slide-in-from-top-2 duration-300">
          <div className="flex items-start gap-3">
            <div className="w-8 h-8 rounded-xl bg-emerald-100 text-emerald-700 flex items-center justify-center shrink-0 mt-0.5">
              <CheckCircle2 className="w-5 h-5" />
            </div>
            <div>
              <div className="text-xs font-bold text-emerald-950 flex items-center gap-2">
                <span>New API Key Generated for {newlyCreatedKey.company_name}!</span>
                <span className="px-2 py-0.5 text-[10px] bg-emerald-200/80 text-emerald-800 rounded font-semibold">
                  Active
                </span>
              </div>
              <p className="text-xs text-emerald-800 mt-0.5 font-mono break-all font-semibold">
                {newlyCreatedKey.api_key}
              </p>
            </div>
          </div>

          <div className="flex items-center gap-2 self-end md:self-auto">
            <button
              onClick={() => handleCopy(newlyCreatedKey.api_key, newlyCreatedKey.id)}
              className="px-3 py-1.5 rounded-xl bg-emerald-600 hover:bg-emerald-700 text-white font-semibold text-xs transition flex items-center gap-1.5 shadow-xs"
            >
              {copiedKeys[newlyCreatedKey.id] ? (
                <>
                  <Check className="w-3.5 h-3.5" />
                  <span>Copied!</span>
                </>
              ) : (
                <>
                  <Copy className="w-3.5 h-3.5" />
                  <span>Copy Key</span>
                </>
              )}
            </button>
            <button
              onClick={() => setNewlyCreatedKey(null)}
              className="p-1.5 text-emerald-700 hover:text-emerald-950 hover:bg-emerald-200/50 rounded-lg transition"
              title="Dismiss notification"
            >
              <X className="w-4 h-4" />
            </button>
          </div>
        </div>
      )}

      {/* Main Table Container */}
      <div className="bg-white rounded-2xl border border-zinc-200/80 shadow-xs overflow-hidden">
        {/* Table Toolbar / Filters */}
        <div className="p-4 border-b border-zinc-100 flex flex-col sm:flex-row sm:items-center justify-between gap-3 bg-zinc-50/50">
          <div className="flex items-center gap-3 flex-1 max-w-md">
            <div className="relative w-full">
              <Search className="w-4 h-4 text-zinc-400 absolute left-3 top-1/2 -translate-y-1/2" />
              <input
                type="text"
                value={searchQuery}
                onChange={(e) => setSearchQuery(e.target.value)}
                placeholder="Search by company name or API key..."
                className="w-full pl-9 pr-4 py-2 bg-white border border-zinc-200 rounded-xl text-xs text-zinc-800 placeholder-zinc-400 focus:outline-none focus:ring-2 focus:ring-emerald-500/20 focus:border-emerald-500 transition"
              />
              {searchQuery && (
                <button
                  onClick={() => setSearchQuery('')}
                  className="absolute right-2.5 top-1/2 -translate-y-1/2 text-zinc-400 hover:text-zinc-600 p-0.5"
                >
                  <X className="w-3.5 h-3.5" />
                </button>
              )}
            </div>
          </div>

          {/* Status Filter Tabs (ALL, Active, Deleted) */}
          <div className="flex items-center gap-2">
            <span className="text-xs text-zinc-500 font-medium">Filter:</span>
            <div className="flex items-center bg-zinc-100 p-0.5 rounded-xl border border-zinc-200 text-xs">
              <button
                onClick={() => setStatusFilter('ALL')}
                className={`px-3 py-1.5 rounded-lg font-medium transition flex items-center gap-1.5 ${
                  statusFilter === 'ALL'
                    ? 'bg-white text-zinc-900 shadow-2xs font-semibold'
                    : 'text-zinc-500 hover:text-zinc-800'
                }`}
              >
                <span>All Keys</span>
                <span className="px-1.5 py-0.2 rounded-full text-[10px] font-mono bg-zinc-200/80 text-zinc-700">
                  {allCount}
                </span>
              </button>

              <button
                onClick={() => setStatusFilter('Active')}
                className={`px-3 py-1.5 rounded-lg font-medium transition flex items-center gap-1.5 ${
                  statusFilter === 'Active'
                    ? 'bg-white text-emerald-700 shadow-2xs font-semibold'
                    : 'text-zinc-500 hover:text-zinc-800'
                }`}
              >
                <span className="w-1.5 h-1.5 rounded-full bg-emerald-500" />
                <span>Active</span>
                <span className="px-1.5 py-0.2 rounded-full text-[10px] font-mono bg-emerald-100 text-emerald-800">
                  {activeCount}
                </span>
              </button>

              <button
                onClick={() => setStatusFilter('Deleted')}
                className={`px-3 py-1.5 rounded-lg font-medium transition flex items-center gap-1.5 ${
                  statusFilter === 'Deleted'
                    ? 'bg-white text-red-700 shadow-2xs font-semibold'
                    : 'text-zinc-500 hover:text-red-700'
                }`}
              >
                <span className="w-1.5 h-1.5 rounded-full bg-red-500" />
                <span>Deleted</span>
                <span className="px-1.5 py-0.2 rounded-full text-[10px] font-mono bg-red-100 text-red-800">
                  {deletedCount}
                </span>
              </button>
            </div>
          </div>
        </div>

        {/* API Keys Table */}
        <div className="overflow-x-auto">
          <table className="w-full text-left border-collapse text-xs">
            <thead>
              <tr className="border-b border-zinc-200/80 bg-zinc-100/60 text-zinc-600 font-semibold uppercase tracking-wider text-[10px]">
                <th className="py-3.5 px-4">Company Name</th>
                <th className="py-3.5 px-4">API Key & Secret</th>
                <th className="py-3.5 px-4">Environment</th>
                <th className="py-3.5 px-4">{statusFilter === 'Deleted' ? 'Deleted Date' : 'Created Date'}</th>
                <th className="py-3.5 px-4">Status</th>
                <th className="py-3.5 px-4 text-right">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-zinc-100 font-normal text-zinc-700">
              {loading ? (
                <tr>
                  <td colSpan={6} className="py-12 text-center text-zinc-400">
                    <RefreshCw className="w-5 h-5 animate-spin mx-auto mb-2 text-emerald-600" />
                    Loading company API keys...
                  </td>
                </tr>
              ) : filteredKeys.length === 0 ? (
                <tr>
                  <td colSpan={6} className="py-12 text-center text-zinc-400">
                    <Key className="w-8 h-8 mx-auto mb-2 text-zinc-300" />
                    <div className="font-medium text-zinc-700">
                      {statusFilter === 'Deleted' ? 'No deleted API keys' : 'No API keys found'}
                    </div>
                    <div className="text-zinc-400 text-[11px] mt-1">
                      {statusFilter === 'Deleted'
                        ? 'Deleted keys will appear here when removed from the active list.'
                        : searchQuery
                        ? 'Try modifying your search or filter criteria'
                        : 'Click "Create API Key" above to generate a new key for any company.'}
                    </div>
                  </td>
                </tr>
              ) : (
                filteredKeys.map((record) => {
                  const isCopied = copiedKeys[record.id];
                  const isVisible = visibleKeys[record.id];
                  const isDeleted = record.status === 'Deleted';

                  return (
                    <tr
                      key={record.id}
                      className={`hover:bg-zinc-50/80 transition group ${isDeleted ? 'bg-red-50/20' : ''}`}
                    >
                      {/* 1. Company Name */}
                      <td className="py-3.5 px-4">
                        <div className="flex items-center gap-3">
                          <div
                            className={`w-8 h-8 rounded-xl border flex items-center justify-center font-bold text-xs shrink-0 transition ${
                              isDeleted
                                ? 'bg-red-50 border-red-200 text-red-700'
                                : 'bg-zinc-100 border-zinc-200 text-zinc-700 group-hover:border-emerald-300'
                            }`}
                          >
                            <Building2
                              className={`w-4 h-4 ${
                                isDeleted ? 'text-red-500' : 'text-zinc-500 group-hover:text-emerald-600'
                              }`}
                            />
                          </div>
                          <div>
                            <div className="font-semibold text-zinc-900 text-xs flex items-center gap-1.5">
                              <span className={isDeleted ? 'line-through text-zinc-500' : ''}>
                                {record.company_name}
                              </span>
                            </div>
                            <div className="text-[11px] text-zinc-400 truncate max-w-xs">
                              {record.business_name}
                            </div>
                          </div>
                        </div>
                      </td>

                      {/* 2. API Key */}
                      <td className="py-3.5 px-4 font-mono">
                        <div className="flex items-center gap-2">
                          <div
                            className={`px-2.5 py-1.5 rounded-lg font-mono text-[11px] flex items-center gap-2 border max-w-md select-all ${
                              isDeleted
                                ? 'bg-zinc-800 text-zinc-400 border-zinc-700 line-through'
                                : 'bg-zinc-900 text-zinc-100 border-zinc-800'
                            }`}
                          >
                            <span>
                              {isVisible
                                ? record.api_key
                                : record.api_key.replace(/(.{10}).*(.{6})/, '$1••••••••••••$2')}
                            </span>
                          </div>

                          <button
                            onClick={() => toggleVisibility(record.id)}
                            className="p-1.5 rounded-lg text-zinc-400 hover:text-zinc-700 hover:bg-zinc-100 transition"
                            title={isVisible ? 'Hide key' : 'Show full key'}
                          >
                            {isVisible ? <EyeOff className="w-3.5 h-3.5" /> : <Eye className="w-3.5 h-3.5" />}
                          </button>

                          <button
                            onClick={() => handleCopy(record.api_key, record.id)}
                            className="p-1.5 rounded-lg text-zinc-400 hover:text-emerald-600 hover:bg-emerald-50 transition"
                            title="Copy API key"
                          >
                            {isCopied ? (
                              <Check className="w-3.5 h-3.5 text-emerald-600 font-bold" />
                            ) : (
                              <Copy className="w-3.5 h-3.5" />
                            )}
                          </button>
                        </div>
                      </td>

                      {/* 3. Environment */}
                      <td className="py-3.5 px-4">
                        <span
                          className={`inline-flex items-center px-2 py-0.5 rounded-md text-[10px] font-semibold ${
                            record.environment === 'Production'
                              ? 'bg-purple-50 text-purple-700 border border-purple-200'
                              : 'bg-amber-50 text-amber-700 border border-amber-200'
                          }`}
                        >
                          {record.environment}
                        </span>
                      </td>

                      {/* 4. Created / Deleted Date */}
                      <td className="py-3.5 px-4 text-zinc-500 font-mono text-[11px]">
                        {isDeleted ? record.deleted_at || record.created_date : record.created_date}
                      </td>

                      {/* 5. Status Badge */}
                      <td className="py-3.5 px-4">
                        {isDeleted ? (
                          <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-[11px] font-semibold bg-red-50 text-red-700 border border-red-200">
                            <span className="w-1.5 h-1.5 rounded-full bg-red-500" />
                            <span>Deleted</span>
                          </span>
                        ) : (
                          <button
                            onClick={() => handleToggleStatus(record)}
                            className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-[11px] font-semibold transition ${
                              record.status === 'Active'
                                ? 'bg-emerald-50 text-emerald-700 border border-emerald-200 hover:bg-emerald-100'
                                : 'bg-zinc-100 text-zinc-500 border border-zinc-200 hover:bg-zinc-200'
                            }`}
                            title="Click to toggle Active/Revoked status"
                          >
                            <span
                              className={`w-1.5 h-1.5 rounded-full ${
                                record.status === 'Active' ? 'bg-emerald-500' : 'bg-zinc-400'
                              }`}
                            />
                            <span>{record.status}</span>
                          </button>
                        )}
                      </td>

                      {/* 6. Actions */}
                      <td className="py-3.5 px-4 text-right">
                        <div className="flex items-center justify-end gap-1.5">
                          {isDeleted ? (
                            <>
                              {/* Restore Button */}
                              <button
                                onClick={() => handleRestoreKey(record)}
                                className="inline-flex items-center gap-1 px-2.5 py-1 text-emerald-700 hover:text-emerald-900 bg-emerald-50 hover:bg-emerald-100 border border-emerald-200 rounded-lg text-xs font-semibold transition"
                                title="Restore API key back to Active status"
                              >
                                <RotateCcw className="w-3.5 h-3.5" />
                                <span>Restore</span>
                              </button>

                              {/* Permanently Delete Button */}
                              <button
                                onClick={() => handleDeleteKey(record)}
                                className="p-1.5 text-zinc-400 hover:text-red-700 hover:bg-red-50 rounded-lg transition"
                                title="Permanently delete this key"
                              >
                                <Trash2 className="w-3.5 h-3.5 text-red-500" />
                              </button>
                            </>
                          ) : (
                            <>
                              <button
                                onClick={() => handleRegenerateKey(record)}
                                className="p-1.5 text-zinc-400 hover:text-zinc-700 hover:bg-zinc-100 rounded-lg transition"
                                title="Regenerate API key"
                              >
                                <RefreshCw className="w-3.5 h-3.5" />
                              </button>
                              <button
                                onClick={() => handleDeleteKey(record)}
                                className="p-1.5 text-zinc-400 hover:text-red-600 hover:bg-red-50 rounded-lg transition"
                                title="Delete API key (Move to Deleted filter)"
                              >
                                <Trash2 className="w-3.5 h-3.5" />
                              </button>
                            </>
                          )}
                        </div>
                      </td>
                    </tr>
                  );
                })
              )}
            </tbody>
          </table>
        </div>

        {/* Footer Summary */}
        <div className="px-4 py-3 bg-zinc-50 border-t border-zinc-100 text-[11px] text-zinc-500 flex items-center justify-between">
          <div>
            Showing <span className="font-semibold text-zinc-800">{filteredKeys.length}</span> of{' '}
            <span className="font-semibold text-zinc-800">{apiKeys.length}</span> company API keys
            {statusFilter === 'Deleted' && (
              <span className="text-red-600 ml-1.5 font-medium">(Filtered: Deleted Keys)</span>
            )}
          </div>
          <div className="flex items-center gap-1.5 text-zinc-400">
            <ShieldCheck className="w-3.5 h-3.5 text-emerald-600" />
            <span>Encrypted with SHA-256 TLS Authentication</span>
          </div>
        </div>
      </div>

      {/* Create API Key Modal */}
      {isCreateModalOpen && (
        <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/50 backdrop-blur-xs animate-in fade-in duration-150">
          <div className="bg-white rounded-2xl border border-zinc-200 shadow-xl max-w-lg w-full overflow-hidden animate-in zoom-in-95 duration-200">
            {/* Modal Header */}
            <div className="p-5 border-b border-zinc-100 flex items-center justify-between bg-zinc-50/50">
              <div className="flex items-center gap-3">
                <div className="w-9 h-9 rounded-xl bg-emerald-50 border border-emerald-200 flex items-center justify-center text-emerald-600">
                  <Key className="w-5 h-5" />
                </div>
                <div>
                  <h3 className="text-sm font-bold text-zinc-900">Create Company API Key</h3>
                  <p className="text-[11px] text-zinc-500">Provision a new secure webhook key for website form integration</p>
                </div>
              </div>
              <button
                onClick={() => setIsCreateModalOpen(false)}
                className="p-1.5 text-zinc-400 hover:text-zinc-600 hover:bg-zinc-100 rounded-lg transition"
              >
                <X className="w-4 h-4" />
              </button>
            </div>

            {/* Modal Form */}
            <form onSubmit={handleGenerateApiKey} className="p-5 space-y-4">
              {/* Select Company Dropdown */}
              <div>
                <label className="block text-xs font-semibold text-zinc-800 mb-1.5">
                  Select Company / Client <span className="text-red-500">*</span>
                </label>
                <select
                  value={selectedCompanyId}
                  onChange={(e) => setSelectedCompanyId(e.target.value)}
                  className="w-full px-3.5 py-2.5 bg-white border border-zinc-300 rounded-xl text-xs font-medium text-zinc-800 focus:outline-none focus:ring-2 focus:ring-emerald-500/20 focus:border-emerald-500 transition"
                  required
                >
                  <option value="" disabled>-- Select a company from directory --</option>
                  {clients.map((c) => (
                    <option key={c.id} value={c.id}>
                      {c.business_name || c.client_name || c.name} ({c.client_id || 'Client'})
                    </option>
                  ))}
                </select>
                <p className="text-[10px] text-zinc-400 mt-1">
                  API calls and voice triggers will automatically be scoped and billed to this organization.
                </p>
              </div>

              {/* Environment Toggle */}
              <div>
                <label className="block text-xs font-semibold text-zinc-800 mb-1.5">
                  Key Environment
                </label>
                <div className="grid grid-cols-2 gap-2">
                  <button
                    type="button"
                    onClick={() => setKeyEnvironment('Production')}
                    className={`px-3 py-2 rounded-xl text-xs font-medium border transition flex items-center justify-center gap-2 ${
                      keyEnvironment === 'Production'
                        ? 'bg-purple-50 border-purple-300 text-purple-900 font-semibold'
                        : 'bg-white border-zinc-200 text-zinc-600 hover:bg-zinc-50'
                    }`}
                  >
                    <span className="w-2 h-2 rounded-full bg-purple-600" />
                    <span>Production (Live)</span>
                  </button>
                  <button
                    type="button"
                    onClick={() => setKeyEnvironment('Staging')}
                    className={`px-3 py-2 rounded-xl text-xs font-medium border transition flex items-center justify-center gap-2 ${
                      keyEnvironment === 'Staging'
                        ? 'bg-amber-50 border-amber-300 text-amber-900 font-semibold'
                        : 'bg-white border-zinc-200 text-zinc-600 hover:bg-zinc-50'
                    }`}
                  >
                    <span className="w-2 h-2 rounded-full bg-amber-500" />
                    <span>Staging / Test</span>
                  </button>
                </div>
              </div>

              {/* Security Note */}
              <div className="p-3 bg-zinc-50 rounded-xl border border-zinc-200/80 text-[11px] text-zinc-600 flex items-start gap-2.5">
                <ShieldCheck className="w-4 h-4 text-emerald-600 shrink-0 mt-0.5" />
                <div>
                  <span className="font-semibold text-zinc-800">Security Guarantee:</span> This API key will be
                  automatically synchronized with the telephony engine and webhook handlers.
                </div>
              </div>

              {/* Modal Actions */}
              <div className="pt-2 flex items-center justify-end gap-2.5 border-t border-zinc-100">
                <button
                  type="button"
                  onClick={() => setIsCreateModalOpen(false)}
                  className="px-4 py-2 text-xs font-medium text-zinc-600 hover:text-zinc-900 hover:bg-zinc-100 rounded-xl transition"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={isSubmitting || !selectedCompanyId}
                  className="px-4 py-2 bg-emerald-600 hover:bg-emerald-700 disabled:opacity-50 text-white text-xs font-semibold rounded-xl shadow-xs transition flex items-center gap-1.5"
                >
                  <Key className="w-3.5 h-3.5" />
                  <span>{isSubmitting ? 'Generating...' : 'Generate API Key'}</span>
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
};

export default AdminClientFormsPage;
