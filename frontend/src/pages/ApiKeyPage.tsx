import React, { useCallback, useEffect, useMemo, useState } from 'react';
import {
  Key,
  Copy,
  Check,
  Eye,
  EyeOff,
  RefreshCw,
  ShieldCheck,
  AlertCircle,
  Plus,
  Globe,
  Sliders,
  Send,
  CheckCircle2,
  Code,
  Pencil,
  Activity,
  ArrowRight,
  Lock,
} from 'lucide-react';
import { api } from '../services/api';
import { getAuthUser } from '../services/authContext';
import { canUseWebsiteIntegrations } from '../services/platformAccess';
import {
  ApiKeyItem,
  AutoCallSettings,
  ProjectItem,
  RecentApiSubmissionItem,
} from '../types';
import {
  buildAllLanguageSnippets,
  CodeLanguageId,
} from '../utils/leadIntakeSnippets';

const LANGUAGE_OPTIONS = [
  { value: '', label: 'Organization Default' },
  { value: 'te', label: 'Telugu (te)' },
  { value: 'en', label: 'English (en)' },
  { value: 'hi', label: 'Hindi (hi)' },
  { value: 'ta', label: 'Tamil (ta)' },
  { value: 'kn', label: 'Kannada (kn)' },
  { value: 'mr', label: 'Marathi (mr)' },
];

export const ApiKeyPage: React.FC = () => {
  const [keys, setKeys] = useState<ApiKeyItem[]>([]);
  const [projects, setProjects] = useState<ProjectItem[]>([]);
  const [submissions, setSubmissions] = useState<RecentApiSubmissionItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [loadingSubmissions, setLoadingSubmissions] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [successMsg, setSuccessMsg] = useState<string | null>(null);

  // Auto-call settings state
  const [autoCall, setAutoCall] = useState<AutoCallSettings>({
    auto_call_new_leads: false,
    auto_call_delay_seconds: 30,
    auto_call_sources: ['website'],
  });
  const [savingSettings, setSavingSettings] = useState(false);

  // New key modal state
  const [showCreateModal, setShowCreateModal] = useState(false);
  const [keyName, setKeyName] = useState('');
  const [keyType, setKeyType] = useState<'publishable' | 'secret'>('publishable');
  const [originsInput, setOriginsInput] = useState('');
  const [creatingKey, setCreatingKey] = useState(false);

  // Edit key modal state
  const [editingKey, setEditingKey] = useState<ApiKeyItem | null>(null);
  const [editKeyName, setEditKeyName] = useState('');
  const [editOriginsInput, setEditOriginsInput] = useState('');
  const [savingKeyEdit, setSavingKeyEdit] = useState(false);

  // Newly created key display modal
  const [newlyCreatedKey, setNewlyCreatedKey] = useState<{ raw_key: string; name: string } | null>(null);
  const [copiedKey, setCopiedKey] = useState(false);
  const [maskedKey, setMaskedKey] = useState(false);

  // Code & Integration Studio state
  const defaultBaseUrl =
    typeof window !== 'undefined' && (window.location.port === '3001' || window.location.port === '3002')
      ? 'http://localhost:8000'
      : typeof window !== 'undefined'
        ? window.location.origin
        : 'http://localhost:8000';
  const [baseUrl, setBaseUrl] = useState<string>(defaultBaseUrl);
  const [selectedProjectId, setSelectedProjectId] = useState<string>('');
  const [selectedLanguage, setSelectedLanguage] = useState<string>('te');
  const [platformSource, setPlatformSource] = useState<string>('Website Form');
  const [injectSessionKey, setInjectSessionKey] = useState<boolean>(true);
  const [activeCodeLang, setActiveCodeLang] = useState<CodeLanguageId>('html');
  const [copiedSnippet, setCopiedSnippet] = useState(false);
  const [copiedEndpoint, setCopiedEndpoint] = useState(false);
  const [showReference, setShowReference] = useState(false);

  // Test form state (also serves as session raw key holder)
  const [testApiKey, setTestApiKey] = useState('');
  const [testName, setTestName] = useState('Ravi Varma');
  const [testPhone, setTestPhone] = useState('+919848012345');
  const [testEmail, setTestEmail] = useState('');
  const [testNotes, setTestNotes] = useState('Interested in 3BHK East facing unit');
  const [testConsent, setTestConsent] = useState(true);
  const [testingForm, setTestingForm] = useState(false);
  const [testResult, setTestResult] = useState<any>(null);

  const allowed = canUseWebsiteIntegrations(getAuthUser());

  const refreshSubmissions = useCallback(async () => {
    if (!allowed) return;
    setLoadingSubmissions(true);
    try {
      const recent = await api.getRecentApiSubmissions(20);
      setSubmissions(Array.isArray(recent) ? recent : []);
    } catch {
      // Keep previous list if recent submissions endpoint fails transiently
    } finally {
      setLoadingSubmissions(false);
    }
  }, [allowed]);

  const loadData = useCallback(async () => {
    if (!allowed) {
      setLoading(false);
      setError('Website form / API key integrations are not included in your subscription plan.');
      return;
    }
    setLoading(true);
    setError(null);
    try {
      const [keysList, settings, projectList, recent] = await Promise.all([
        api.getApiKeys(),
        api.getAutoCallSettings().catch(() => ({
          auto_call_new_leads: false,
          auto_call_delay_seconds: 30,
          auto_call_sources: ['website'],
        })),
        api.getProjects().catch(() => []),
        api.getRecentApiSubmissions(20).catch(() => []),
      ]);
      setKeys(keysList);
      setAutoCall(settings);
      setProjects(Array.isArray(projectList) ? projectList : []);
      setSubmissions(Array.isArray(recent) ? recent : []);
    } catch (err: any) {
      setError(err?.message || 'Failed to load website integration settings');
    } finally {
      setLoading(false);
    }
  }, [allowed]);

  useEffect(() => {
    loadData();
  }, [loadData]);

  const handleSaveSettings = async (e: React.FormEvent) => {
    e.preventDefault();
    setSavingSettings(true);
    setSuccessMsg(null);
    setError(null);
    try {
      const updated = await api.updateAutoCallSettings(autoCall);
      setAutoCall(updated);
      setSuccessMsg('Auto-call settings updated successfully.');
      setTimeout(() => setSuccessMsg(null), 3000);
    } catch (err: any) {
      setError(err?.message || 'Failed to save auto-call settings');
    } finally {
      setSavingSettings(false);
    }
  };

  const handleCreateKey = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!keyName.trim()) return;
    setCreatingKey(true);
    setError(null);
    try {
      const origins = originsInput
        .split(/[,\n]/)
        .map((s) => s.trim())
        .filter(Boolean);

      const created = await api.createApiKey({
        name: keyName.trim(),
        key_type: keyType,
        allowed_origins: origins,
      });

      setShowCreateModal(false);
      setKeyName('');
      setOriginsInput('');
      setNewlyCreatedKey({ raw_key: created.raw_key, name: created.name });
      if (created.key_type === 'publishable') {
        setTestApiKey(created.raw_key);
        setInjectSessionKey(true);
      }
      await loadData();
    } catch (err: any) {
      setError(err?.message || 'Failed to generate API key');
    } finally {
      setCreatingKey(false);
    }
  };

  const openEditModal = (item: ApiKeyItem) => {
    setEditingKey(item);
    setEditKeyName(item.name);
    setEditOriginsInput((item.allowed_origins || []).join(', '));
  };

  const handleUpdateKey = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!editingKey || !editKeyName.trim()) return;
    setSavingKeyEdit(true);
    setError(null);
    try {
      const origins =
        editingKey.key_type === 'publishable'
          ? editOriginsInput
              .split(/[,\n]/)
              .map((s) => s.trim())
              .filter(Boolean)
          : undefined;
      await api.updateApiKey(editingKey.id, {
        name: editKeyName.trim(),
        ...(origins !== undefined ? { allowed_origins: origins } : {}),
      });
      setEditingKey(null);
      setSuccessMsg('API key updated.');
      setTimeout(() => setSuccessMsg(null), 3000);
      await loadData();
    } catch (err: any) {
      setError(err?.message || 'Failed to update API key');
    } finally {
      setSavingKeyEdit(false);
    }
  };

  const handleRevoke = async (keyId: string, name: string) => {
    if (!confirm(`Are you sure you want to revoke "${name}"? Requests using this key will immediately be rejected.`)) {
      return;
    }
    setError(null);
    try {
      await api.revokeApiKey(keyId);
      await loadData();
      setSuccessMsg(`API key "${name}" has been revoked.`);
      setTimeout(() => setSuccessMsg(null), 3000);
    } catch (err: any) {
      setError(err?.message || 'Failed to revoke key');
    }
  };

  const handleRotate = async (keyId: string, name: string) => {
    if (
      !confirm(
        `Rotate "${name}"? A replacement key will be issued immediately. The previous key will remain valid for a 24-hour grace period before expiring.`
      )
    ) {
      return;
    }
    setError(null);
    try {
      const rotated = await api.rotateApiKey(keyId);
      setNewlyCreatedKey({ raw_key: rotated.raw_key, name: `${name} (Rotated)` });
      if (rotated.key_type === 'publishable') {
        setTestApiKey(rotated.raw_key);
        setInjectSessionKey(true);
      }
      await loadData();
    } catch (err: any) {
      setError(err?.message || 'Failed to rotate key');
    }
  };

  const handleRunTestSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    const rawKey = testApiKey.trim();
    if (!rawKey) {
      setError('Paste or generate a publishable API key (plk_pub_...) to send a test lead from the browser.');
      return;
    }

    setTestingForm(true);
    setTestResult(null);
    setError(null);
    try {
      const res = await api.submitPublicLead(
        {
          name: testName.trim(),
          phone: testPhone.trim(),
          email: testEmail.trim() || undefined,
          requirement: testNotes.trim() || undefined,
          project_id: selectedProjectId || undefined,
          preferred_language: selectedLanguage || undefined,
          platform_source: platformSource.trim() || 'Website Form',
          consent_given: testConsent,
          consent_text:
            'I agree to receive a call from the AI voice agent regarding property details.',
          source_url: window.location.href,
        },
        rawKey
      );
      setTestResult({ success: true, data: res });
      await refreshSubmissions();
    } catch (err: any) {
      setTestResult({ success: false, error: err?.message || 'Submission failed' });
    } finally {
      setTestingForm(false);
    }
  };

  const normalizedBaseUrl = baseUrl.trim().replace(/\/+$/, '') || 'http://localhost:8000';
  const leadsEndpoint = `${normalizedBaseUrl}/api/v1/public/leads`;

  const snippets = useMemo(
    () =>
      buildAllLanguageSnippets({
        baseUrl: normalizedBaseUrl,
        apiKey: injectSessionKey && testApiKey.trim() ? testApiKey.trim() : 'YOUR_API_KEY',
        projectId: selectedProjectId || undefined,
        language: selectedLanguage || undefined,
        platformSource: platformSource.trim() || 'Website Form',
      }),
    [normalizedBaseUrl, injectSessionKey, testApiKey, selectedProjectId, selectedLanguage, platformSource]
  );

  const activeSnippet = snippets.find((s) => s.id === activeCodeLang) || snippets[0];

  const handleCopySnippet = (text: string) => {
    navigator.clipboard.writeText(text);
    setCopiedSnippet(true);
    setTimeout(() => setCopiedSnippet(false), 2000);
  };

  const handleCopyEndpoint = () => {
    navigator.clipboard.writeText(leadsEndpoint);
    setCopiedEndpoint(true);
    setTimeout(() => setCopiedEndpoint(false), 2000);
  };

  const apiHeaders: [string, string, string][] = [
    ['Content-Type', 'application/json', 'Required for JSON. Standard HTML forms (application/x-www-form-urlencoded) also work.'],
    ['X-Api-Key', 'YOUR_API_KEY', 'Required. Pass in header (or api_key field for plain HTML form POST).'],
    ['Idempotency-Key', 'unique-id-per-submission', 'Optional. Re-sending the same ID never creates a duplicate lead or call.'],
  ];
  const apiFields: [string, string, string][] = [
    ['phone', 'Required', '10-digit Indian mobile, with or without +91. Aliases: mobile, phone_number.'],
    ['consent_given', 'Required', 'true: visitor agreed to be contacted by the AI voice agent.'],
    ['name', 'Recommended', 'Lead full name. Aliases: full_name, customer_name.'],
    ['email', 'Optional', 'Lead email address.'],
    ['requirement', 'Optional', 'Inquiry / unit interest. Aliases: message, notes, enquiry.'],
    ['project_id', 'Optional', 'Routes the lead & AI agent knowledge to a specific project (defaults to main project).'],
    ['preferred_language', 'Optional', 'Language code for AI agent call (e.g. te, en, hi, ta, kn, mr).'],
    ['platform_source', 'Optional', 'Origin label shown in CRM (e.g. Website Form, WordPress, Zapier, Meta).'],
    ['consent_text', 'Optional', 'Exact consent copy displayed to the visitor (hashed & audited).'],
    ['any custom field', 'Optional', 'Up to 50 extra fields (budget, city, unit_type, utm_source) stored on the lead.'],
  ];

  const getCallBadgeStyle = (callStatus: string) => {
    const s = (callStatus || 'IDLE').toUpperCase();
    if (s === 'QUEUED' || s === 'CALLING' || s === 'IN_PROGRESS') {
      return 'bg-blue-50 text-blue-700 border-blue-200';
    }
    if (s === 'COMPLETED' || s === 'ANSWERED') {
      return 'bg-emerald-50 text-emerald-800 border-emerald-200';
    }
    if (s === 'BLOCKED' || s === 'FAILED') {
      return 'bg-rose-50 text-rose-700 border-rose-200';
    }
    return 'bg-zinc-100 text-[#716a65] border-zinc-200';
  };

  return (
    <div className="space-y-6 pb-16 max-w-6xl">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <h2 className="text-xl font-bold text-[#111113] tracking-tight flex items-center gap-2">
            <Globe className="w-5 h-5 text-emerald-600" />
            API & Forms
          </h2>
          <p className="text-xs text-[#716a65] mt-1">
            Generate API keys and connect external websites, apps, or webhook platforms directly to your AI Voice Agent.
          </p>
        </div>
        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={loadData}
            disabled={loading}
            className="p-2 rounded-xl border border-zinc-200 text-[#716a65] hover:bg-zinc-50 transition"
            title="Refresh"
          >
            <RefreshCw className={`w-4 h-4 ${loading ? 'animate-spin' : ''}`} />
          </button>
          <button
            type="button"
            onClick={() => setShowCreateModal(true)}
            className="inline-flex items-center gap-2 px-4 py-2 rounded-xl bg-zinc-900 hover:bg-zinc-800 text-white text-xs font-semibold shadow-sm transition"
          >
            <Plus className="w-4 h-4" />
            Generate Key
          </button>
        </div>
      </div>

      {/* End-to-End Flow Strip */}
      <div className="grid grid-cols-1 sm:grid-cols-4 gap-3">
        {[
          { step: '1', title: 'Generate API Key', desc: 'Publishable for browsers, Secret for servers' },
          { step: '2', title: 'Pick Any Language', desc: 'Copy ready code for HTML, JS, Python, PHP, Go…' },
          { step: '3', title: 'Submit Lead Data', desc: 'Validated, deduplicated & consent-hashed' },
          { step: '4', title: 'AI Agent Calls', desc: 'Queued to Instant Call → Auto automatically' },
        ].map((item, idx) => (
          <div
            key={item.step}
            className="bg-[#fdfaf7] border border-[#e6d8ce] rounded-2xl p-3.5 flex items-start gap-2.5 relative"
          >
            <span className="w-6 h-6 rounded-full bg-emerald-600 text-white text-[11px] font-bold flex items-center justify-center shrink-0">
              {item.step}
            </span>
            <div className="min-w-0">
              <div className="text-xs font-bold text-[#111113] flex items-center gap-1">
                {item.title}
                {idx < 3 && <ArrowRight className="w-3 h-3 text-zinc-400 hidden sm:inline" />}
              </div>
              <p className="text-[11px] text-[#716a65] leading-snug mt-0.5">{item.desc}</p>
            </div>
          </div>
        ))}
      </div>

      {/* Notifications */}
      {error && (
        <div className="px-4 py-3 rounded-xl border border-rose-200 bg-rose-50 text-rose-800 text-xs flex items-center gap-2">
          <AlertCircle className="w-4 h-4 shrink-0 text-rose-600" />
          <span>{error}</span>
        </div>
      )}
      {successMsg && (
        <div className="px-4 py-3 rounded-xl border border-emerald-200 bg-emerald-50 text-emerald-900 text-xs flex items-center gap-2">
          <CheckCircle2 className="w-4 h-4 shrink-0 text-emerald-600" />
          <span>{successMsg}</span>
        </div>
      )}

      {/* Auto-Call Settings Section */}
      <div className="bg-[#fdfaf7] rounded-3xl border border-[#e6d8ce] shadow-xs p-6">
        <div className="flex items-center justify-between border-b border-[#ede0d5] pb-4 mb-4">
          <div className="flex items-center gap-2.5">
            <div className="w-8 h-8 rounded-lg bg-emerald-50 border border-emerald-200 flex items-center justify-center text-emerald-700">
              <Sliders className="w-4 h-4" />
            </div>
            <div>
              <h3 className="text-sm font-bold text-[#111113]">Automatic AI Voice Outreach</h3>
              <p className="text-[11px] text-[#716a65]">
                Trigger outbound AI voice calls automatically whenever an external form or platform submits a lead
              </p>
            </div>
          </div>
          <span
            className={`px-2.5 py-1 rounded-full text-[10px] font-semibold border ${
              autoCall.auto_call_new_leads
                ? 'bg-emerald-50 text-emerald-800 border-emerald-200'
                : 'bg-zinc-100 text-[#716a65] border-zinc-200'
            }`}
          >
            {autoCall.auto_call_new_leads ? 'AUTODIAL ACTIVE' : 'MANUAL REVIEW ONLY'}
          </span>
        </div>

        <form onSubmit={handleSaveSettings} className="space-y-4">
          <div className="flex items-center justify-between p-3.5 rounded-xl bg-zinc-50 border border-zinc-200/80">
            <div>
              <label htmlFor="auto-call-toggle" className="text-xs font-semibold text-[#111113] cursor-pointer">
                Auto-call new API & website leads
              </label>
              <p className="text-[11px] text-[#716a65]">
                When enabled, incoming leads are queued into Instant Call → Auto after the configured delay.
              </p>
            </div>
            <input
              id="auto-call-toggle"
              type="checkbox"
              checked={autoCall.auto_call_new_leads}
              onChange={(e) => setAutoCall({ ...autoCall, auto_call_new_leads: e.target.checked })}
              className="w-4 h-4 text-emerald-600 rounded border-zinc-300 focus:ring-emerald-500 cursor-pointer"
            />
          </div>

          <div className="p-3.5 rounded-xl bg-zinc-50 border border-zinc-200/80 space-y-2">
            <div className="flex items-center justify-between">
              <label htmlFor="delay-slider" className="text-xs font-semibold text-[#111113]">
                Call Delay: <span className="font-mono text-emerald-700">{autoCall.auto_call_delay_seconds} seconds</span>
              </label>
              <span className="text-[11px] text-zinc-400">Range: 0 to 300s (Default: 30s)</span>
            </div>
            <input
              id="delay-slider"
              type="range"
              min={0}
              max={300}
              step={5}
              value={autoCall.auto_call_delay_seconds}
              onChange={(e) =>
                setAutoCall({ ...autoCall, auto_call_delay_seconds: parseInt(e.target.value, 10) || 0 })
              }
              className="w-full accent-emerald-600 cursor-pointer"
            />
            <p className="text-[11px] text-[#716a65]">
              Gives visitors a short window to finish viewing confirmation pages before their phone rings.
            </p>
          </div>

          <div className="flex justify-end">
            <button
              type="submit"
              disabled={savingSettings}
              className="px-4 py-2 rounded-xl bg-zinc-900 hover:bg-zinc-800 text-white text-xs font-semibold disabled:opacity-50 transition"
            >
              {savingSettings ? 'Saving...' : 'Save Outreach Settings'}
            </button>
          </div>
        </form>
      </div>

      {/* API Keys Table */}
      <div className="bg-[#fdfaf7] rounded-3xl border border-[#e6d8ce] shadow-xs overflow-hidden">
        <div className="p-5 border-b border-[#ede0d5] flex items-center justify-between">
          <div>
            <h3 className="text-sm font-bold text-[#111113] flex items-center gap-2">
              <Key className="w-4 h-4 text-emerald-600" />
              Active Organization Keys
            </h3>
            <p className="text-[11px] text-[#716a65] mt-0.5">
              Publishable keys (<code className="font-mono">plk_pub_</code>) for browser forms & widgets; Secret keys (
              <code className="font-mono">plk_live_</code>) for backend servers & webhooks.
            </p>
          </div>
          <span className="text-xs text-zinc-400 font-mono">
            {keys.filter((k) => k.active).length} / 10 active keys
          </span>
        </div>

        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="bg-zinc-50/75 border-b border-zinc-200/80 text-[#716a65] uppercase font-semibold text-[10px] tracking-wider">
              <tr>
                <th className="py-3 px-4">Key Name & Prefix</th>
                <th className="py-3 px-4">Type</th>
                <th className="py-3 px-4">Allowed Origins</th>
                <th className="py-3 px-4">Created</th>
                <th className="py-3 px-4">Last Used</th>
                <th className="py-3 px-4">Status</th>
                <th className="py-3 px-4 text-right">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[#ede0d5]/60">
              {loading ? (
                <tr>
                  <td colSpan={7} className="py-8 text-center text-zinc-400">
                    Loading API keys...
                  </td>
                </tr>
              ) : keys.length === 0 ? (
                <tr>
                  <td colSpan={7} className="py-8 text-center text-zinc-400">
                    No API keys created yet. Click &quot;Generate Key&quot; to create your first publishable or secret key.
                  </td>
                </tr>
              ) : (
                keys.map((k) => (
                  <tr key={k.id} className="hover:bg-[#f9f3ee]/80 transition">
                    <td className="py-3 px-4">
                      <div className="font-semibold text-[#111113]">{k.name}</div>
                      <div className="font-mono text-[11px] text-[#716a65]">{k.key_prefix}••••••••</div>
                    </td>
                    <td className="py-3 px-4">
                      <span
                        className={`px-2 py-0.5 rounded text-[10px] font-semibold tracking-wide uppercase ${
                          k.key_type === 'publishable'
                            ? 'bg-emerald-50 text-emerald-700 border border-emerald-200'
                            : 'bg-purple-50 text-purple-700 border border-purple-200'
                        }`}
                      >
                        {k.key_type}
                      </span>
                    </td>
                    <td className="py-3 px-4 font-mono text-[11px] text-[#716a65] max-w-xs truncate">
                      {k.key_type === 'secret'
                        ? 'Server-only (no browser Origin)'
                        : k.allowed_origins && k.allowed_origins.length > 0
                          ? k.allowed_origins.join(', ')
                          : 'All origins (*)'}
                    </td>
                    <td className="py-3 px-4 text-[#716a65]">
                      {new Date(k.created_at).toLocaleDateString()}
                    </td>
                    <td className="py-3 px-4 text-[#716a65]">
                      {k.last_used_at ? new Date(k.last_used_at).toLocaleDateString() : 'Never'}
                    </td>
                    <td className="py-3 px-4">
                      {k.active && k.expires_at ? (
                        <span className="inline-flex items-center gap-1 text-[11px] text-amber-700 font-semibold">
                          Grace (expires {new Date(k.expires_at).toLocaleDateString()})
                        </span>
                      ) : k.active ? (
                        <span className="inline-flex items-center gap-1 text-[11px] text-emerald-700 font-semibold">
                          <CheckCircle2 className="w-3 h-3 text-emerald-600" /> Active
                        </span>
                      ) : (
                        <span className="inline-flex items-center gap-1 text-[11px] text-zinc-400">
                          Revoked
                        </span>
                      )}
                    </td>
                    <td className="py-3 px-4 text-right space-x-1 whitespace-nowrap">
                      {k.active && (
                        <>
                          <button
                            type="button"
                            onClick={() => openEditModal(k)}
                            className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg border border-zinc-200 hover:bg-zinc-100 text-[#111113] text-[11px] font-medium transition"
                            title="Edit key name or allowed origins"
                          >
                            <Pencil className="w-3 h-3" /> Edit
                          </button>
                          {!k.expires_at && (
                            <button
                              type="button"
                              onClick={() => handleRotate(k.id, k.name)}
                              className="px-2.5 py-1 rounded-lg border border-zinc-200 hover:bg-zinc-100 text-[#111113] text-[11px] font-medium transition"
                              title="Rotate key (24h grace period for previous key)"
                            >
                              Rotate
                            </button>
                          )}
                          <button
                            type="button"
                            onClick={() => handleRevoke(k.id, k.name)}
                            className="px-2.5 py-1 rounded-lg border border-rose-200 hover:bg-rose-50 text-rose-700 text-[11px] font-medium transition"
                            title="Revoke key immediately"
                          >
                            Revoke
                          </button>
                        </>
                      )}
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </div>

      {/* Multi-Language Integration Studio */}
      <div className="bg-[#fdfaf7] rounded-3xl border border-[#e6d8ce] shadow-xs p-6 space-y-5">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 border-b border-[#ede0d5] pb-4">
          <div>
            <h3 className="text-sm font-bold text-[#111113] flex items-center gap-2">
              <Code className="w-4 h-4 text-emerald-600" />
              Connect External Websites & Platforms (All Languages)
            </h3>
            <p className="text-[11px] text-[#716a65] mt-0.5">
              Configure your endpoint, target project, and language — then copy ready-to-run code for any website, backend, or webhook platform.
            </p>
          </div>
          <div className="flex items-center gap-2">
            <span className="px-2 py-0.5 rounded bg-emerald-600 text-white text-[10px] font-bold tracking-wide">
              POST
            </span>
            <code className="font-mono text-[11px] text-[#111113] bg-zinc-100 px-2.5 py-1 rounded-lg border border-zinc-200">
              /api/v1/public/leads
            </code>
            <button
              type="button"
              onClick={handleCopyEndpoint}
              className="px-2.5 py-1 rounded-lg border border-zinc-200 hover:bg-zinc-50 text-[#111113] text-[11px] font-medium flex items-center gap-1"
            >
              {copiedEndpoint ? <Check className="w-3 h-3 text-emerald-600" /> : <Copy className="w-3 h-3" />}
              {copiedEndpoint ? 'Copied URL' : 'Copy Full URL'}
            </button>
          </div>
        </div>

        {/* Snippet Builder Controls */}
        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-3 bg-zinc-50/90 border border-zinc-200/80 rounded-2xl p-4">
          <div>
            <label className="text-[11px] font-semibold text-[#111113] block mb-1">
              API Base URL
            </label>
            <input
              type="text"
              value={baseUrl}
              onChange={(e) => setBaseUrl(e.target.value)}
              className="w-full text-xs px-2.5 py-1.5 bg-white border border-zinc-200 rounded-lg font-mono focus:outline-none focus:border-zinc-900"
              placeholder="https://your-api-domain.com"
            />
            <div className="flex items-center gap-2 mt-1 text-[10px]">
              <button
                type="button"
                onClick={() => setBaseUrl('http://localhost:8000')}
                className="text-emerald-700 hover:underline font-medium"
              >
                Local API (:8000)
              </button>
              <span className="text-zinc-300">•</span>
              <button
                type="button"
                onClick={() => setBaseUrl(window.location.origin)}
                className="text-[#716a65] hover:underline"
              >
                Current Origin
              </button>
            </div>
          </div>

          <div>
            <label className="text-[11px] font-semibold text-[#111113] block mb-1">
              Target Project (Optional)
            </label>
            <select
              value={selectedProjectId}
              onChange={(e) => setSelectedProjectId(e.target.value)}
              className="w-full text-xs px-2.5 py-1.5 bg-white border border-zinc-200 rounded-lg focus:outline-none focus:border-zinc-900"
            >
              <option value="">Organization Default Project</option>
              {projects.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.name} ({p.code})
                </option>
              ))}
            </select>
          </div>

          <div>
            <label className="text-[11px] font-semibold text-[#111113] block mb-1">
              Preferred Call Language
            </label>
            <select
              value={selectedLanguage}
              onChange={(e) => setSelectedLanguage(e.target.value)}
              className="w-full text-xs px-2.5 py-1.5 bg-white border border-zinc-200 rounded-lg focus:outline-none focus:border-zinc-900"
            >
              {LANGUAGE_OPTIONS.map((opt) => (
                <option key={opt.value} value={opt.value}>
                  {opt.label}
                </option>
              ))}
            </select>
          </div>

          <div>
            <label className="text-[11px] font-semibold text-[#111113] block mb-1">
              Source Label
            </label>
            <input
              type="text"
              value={platformSource}
              onChange={(e) => setPlatformSource(e.target.value)}
              className="w-full text-xs px-2.5 py-1.5 bg-white border border-zinc-200 rounded-lg focus:outline-none focus:border-zinc-900"
              placeholder="Website Form / WordPress / Meta"
            />
          </div>

          <div className="md:col-span-2 lg:col-span-4 flex flex-wrap items-center justify-between gap-2 pt-2 border-t border-zinc-200/70">
            <label className="inline-flex items-center gap-2 text-[11px] text-[#111113] cursor-pointer">
              <input
                type="checkbox"
                checked={injectSessionKey}
                onChange={(e) => setInjectSessionKey(e.target.checked)}
                className="w-3.5 h-3.5 text-emerald-600 rounded border-zinc-300"
              />
              <span>
                Inject active session key into code examples{' '}
                {testApiKey.trim()
                  ? `(${testApiKey.trim().slice(0, 14)}••••)`
                  : '(generate or paste a key in the tester below)'}
              </span>
            </label>
            <span className="text-[10px] text-[#716a65] inline-flex items-center gap-1">
              <Lock className="w-3 h-3 text-zinc-500" />
              Never place <code className="font-mono">plk_live_</code> secret keys in browser HTML/JS.
            </span>
          </div>
        </div>

        {/* Language Selector Pills */}
        <div className="flex flex-wrap gap-1.5 bg-zinc-100/90 p-1.5 rounded-2xl border border-zinc-200/70">
          {snippets.map((lang) => (
            <button
              key={lang.id}
              type="button"
              onClick={() => setActiveCodeLang(lang.id)}
              className={`px-3 py-1.5 text-xs font-semibold rounded-xl transition ${
                activeCodeLang === lang.id
                  ? 'bg-[#111113] text-white shadow-2xs'
                  : 'text-[#716a65] hover:text-[#111113] hover:bg-white/70'
              }`}
            >
              {lang.label}
            </button>
          ))}
        </div>

        {/* Active Code Viewer */}
        <div className="space-y-2">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <span
                className={`px-2 py-0.5 rounded-full text-[10px] font-semibold border ${
                  activeSnippet.runtime === 'browser'
                    ? 'bg-emerald-50 text-emerald-800 border-emerald-200'
                    : activeSnippet.runtime === 'server'
                      ? 'bg-purple-50 text-purple-800 border-purple-200'
                      : 'bg-zinc-100 text-[#111113] border-zinc-200'
                }`}
              >
                {activeSnippet.recommendedKey}
              </span>
              <span className="text-xs text-[#716a65]">{activeSnippet.description}</span>
            </div>
          </div>

          <div className="relative">
            <pre className="p-4 rounded-2xl bg-zinc-900 text-emerald-300 font-mono text-[11px] overflow-x-auto whitespace-pre leading-relaxed max-h-[420px]">
              {activeSnippet.code}
            </pre>
            <button
              type="button"
              onClick={() => handleCopySnippet(activeSnippet.code)}
              className="absolute top-3 right-3 px-3 py-1.5 rounded-lg bg-zinc-800 hover:bg-zinc-700 text-white text-xs font-medium flex items-center gap-1.5 transition"
            >
              {copiedSnippet ? <Check className="w-3.5 h-3.5 text-emerald-400" /> : <Copy className="w-3.5 h-3.5" />}
              <span>{copiedSnippet ? 'Copied!' : 'Copy Code'}</span>
            </button>
          </div>
        </div>

        {/* Toggleable API Contract Reference */}
        <div className="border-t border-[#ede0d5] pt-3">
          <button
            type="button"
            onClick={() => setShowReference(!showReference)}
            className="text-xs font-semibold text-[#111113] hover:text-emerald-700 flex items-center gap-1.5"
          >
            <Code className="w-3.5 h-3.5 text-emerald-600" />
            {showReference ? 'Hide API Headers, Body Fields & Status Codes' : 'View API Headers, Body Fields & Status Codes'}
          </button>

          {showReference && (
            <div className="mt-4 space-y-4">
              <div>
                <h4 className="text-xs font-semibold text-[#111113] mb-2">Headers</h4>
                <div className="overflow-x-auto rounded-xl border border-zinc-200 bg-white">
                  <table className="w-full text-left text-xs">
                    <tbody className="divide-y divide-[#ede0d5]/60">
                      {apiHeaders.map(([header, value, note]) => (
                        <tr key={header}>
                          <td className="py-2 px-3 font-mono text-[#111113] whitespace-nowrap">{header}</td>
                          <td className="py-2 px-3 font-mono text-[#716a65] whitespace-nowrap">{value}</td>
                          <td className="py-2 px-3 text-[#716a65]">{note}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>

              <div>
                <h4 className="text-xs font-semibold text-[#111113] mb-2">Body Fields</h4>
                <div className="overflow-x-auto rounded-xl border border-zinc-200 bg-white">
                  <table className="w-full text-left text-xs">
                    <tbody className="divide-y divide-[#ede0d5]/60">
                      {apiFields.map(([field, need, note]) => (
                        <tr key={field}>
                          <td className="py-2 px-3 font-mono text-[#111113] whitespace-nowrap">{field}</td>
                          <td className="py-2 px-3 whitespace-nowrap">
                            <span
                              className={`text-[10px] font-semibold ${
                                need === 'Required' ? 'text-rose-700' : 'text-[#716a65]'
                              }`}
                            >
                              {need}
                            </span>
                          </td>
                          <td className="py-2 px-3 text-[#716a65]">{note}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>

              <div className="p-3.5 rounded-xl bg-zinc-50 border border-zinc-200 text-[11px] text-[#716a65] space-y-1">
                <div>
                  <strong className="text-[#111113]">Responses:</strong>{' '}
                  <code className="font-mono">201 Created</code> new lead stored;{' '}
                  <code className="font-mono">202 Accepted</code> idempotent replay, 24h phone deduplication, or honeypot discard.
                </div>
                <div>
                  <strong className="text-[#111113]">call.status:</strong>{' '}
                  <code className="font-mono">QUEUED</code> (AI call scheduled),{' '}
                  <code className="font-mono">IDLE</code> (auto-call off),{' '}
                  <code className="font-mono">BLOCKED</code> (plan/quota inactive — lead still saved),{' '}
                  <code className="font-mono">deduplicated</code> (already submitted within 24h).
                </div>
                <div>
                  <strong className="text-[#111113]">Errors:</strong>{' '}
                  <code className="font-mono">401</code> invalid/missing key,{' '}
                  <code className="font-mono">403</code> origin blocked or secret key used in browser,{' '}
                  <code className="font-mono">422</code> invalid Indian mobile or missing consent,{' '}
                  <code className="font-mono">429</code> rate limit (60/min key, 20/min IP, 3/hr phone).
                </div>
              </div>
            </div>
          )}
        </div>
      </div>

      {/* Live Tester + Recent External Submissions Grid */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
        {/* Inline Test Lead Sender */}
        <div className="lg:col-span-5 bg-[#fdfaf7] rounded-3xl border border-[#e6d8ce] shadow-xs p-6">
          <div className="flex items-center gap-2.5 border-b border-[#ede0d5] pb-3 mb-4">
            <div className="w-8 h-8 rounded-lg bg-blue-50 border border-blue-200 flex items-center justify-center text-blue-700">
              <Send className="w-4 h-4" />
            </div>
            <div>
              <h3 className="text-sm font-bold text-[#111113]">Test Live Lead Intake</h3>
              <p className="text-[11px] text-[#716a65]">
                Send a real submission to <code className="font-mono">/api/v1/public/leads</code> and verify it end-to-end.
              </p>
            </div>
          </div>

          <form onSubmit={handleRunTestSubmit} className="space-y-3.5">
            <div>
              <label className="text-[11px] font-semibold text-[#111113] block mb-1">
                Publishable API Key *
              </label>
              <input
                type="password"
                required
                value={testApiKey}
                onChange={(e) => setTestApiKey(e.target.value)}
                className="w-full text-xs px-3 py-2 bg-zinc-50 border border-zinc-200 rounded-lg focus:outline-none focus:border-zinc-900 font-mono"
                placeholder="Paste plk_pub_... (auto-filled when you generate a key)"
                autoComplete="off"
              />
              <p className="text-[10px] text-[#716a65] mt-1">
                Browser tests require a <code className="font-mono">plk_pub_</code> key allowing{' '}
                <code className="font-mono">{window.location.origin}</code> or all origins.
              </p>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <div>
                <label className="text-[11px] font-semibold text-[#111113] block mb-1">Full Name *</label>
                <input
                  type="text"
                  required
                  value={testName}
                  onChange={(e) => setTestName(e.target.value)}
                  className="w-full text-xs px-3 py-2 bg-zinc-50 border border-zinc-200 rounded-lg focus:outline-none focus:border-zinc-900"
                />
              </div>
              <div>
                <label className="text-[11px] font-semibold text-[#111113] block mb-1">Phone Number *</label>
                <input
                  type="text"
                  required
                  value={testPhone}
                  onChange={(e) => setTestPhone(e.target.value)}
                  className="w-full text-xs px-3 py-2 bg-zinc-50 border border-zinc-200 rounded-lg focus:outline-none focus:border-zinc-900 font-mono"
                />
              </div>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <div>
                <label className="text-[11px] font-semibold text-[#111113] block mb-1">Email (Optional)</label>
                <input
                  type="email"
                  value={testEmail}
                  onChange={(e) => setTestEmail(e.target.value)}
                  className="w-full text-xs px-3 py-2 bg-zinc-50 border border-zinc-200 rounded-lg focus:outline-none focus:border-zinc-900"
                  placeholder="lead@example.com"
                />
              </div>
              <div>
                <label className="text-[11px] font-semibold text-[#111113] block mb-1">Requirement</label>
                <input
                  type="text"
                  value={testNotes}
                  onChange={(e) => setTestNotes(e.target.value)}
                  className="w-full text-xs px-3 py-2 bg-zinc-50 border border-zinc-200 rounded-lg focus:outline-none focus:border-zinc-900"
                />
              </div>
            </div>

            <div className="p-3 rounded-xl bg-zinc-50 border border-zinc-200 flex items-start gap-2.5">
              <input
                id="test-consent"
                type="checkbox"
                checked={testConsent}
                onChange={(e) => setTestConsent(e.target.checked)}
                required
                className="w-4 h-4 text-emerald-600 rounded border-zinc-300 mt-0.5 cursor-pointer"
              />
              <label htmlFor="test-consent" className="text-[11px] text-[#111113] leading-snug cursor-pointer">
                <strong>Consent Proof:</strong> I agree to receive a call from the AI voice agent regarding property details.
              </label>
            </div>

            <button
              type="submit"
              disabled={testingForm}
              className="w-full inline-flex items-center justify-center gap-2 px-4 py-2.5 rounded-xl bg-zinc-900 hover:bg-zinc-800 text-white text-xs font-semibold shadow-sm transition disabled:opacity-50"
            >
              <Send className="w-3.5 h-3.5" />
              <span>{testingForm ? 'Submitting…' : 'Submit Test Lead'}</span>
            </button>

            {testResult && (
              <div
                className={`p-3 rounded-xl border text-xs space-y-1 ${
                  testResult.success
                    ? 'bg-emerald-50 border-emerald-200 text-emerald-900'
                    : 'bg-rose-50 border-rose-200 text-rose-900'
                }`}
              >
                <div className="font-semibold flex items-center gap-1.5">
                  {testResult.success ? (
                    <CheckCircle2 className="w-4 h-4 text-emerald-600" />
                  ) : (
                    <AlertCircle className="w-4 h-4 text-rose-600" />
                  )}
                  {testResult.success ? 'Lead Submitted!' : 'Submission Failed'}
                </div>
                <pre className="text-[10px] font-mono bg-white/80 p-2 rounded border border-zinc-200 overflow-x-auto">
                  {JSON.stringify(testResult.data || testResult.error, null, 2)}
                </pre>
              </div>
            )}
          </form>
        </div>

        {/* Recent External Submissions Feed */}
        <div className="lg:col-span-7 bg-[#fdfaf7] rounded-3xl border border-[#e6d8ce] shadow-xs overflow-hidden flex flex-col">
          <div className="p-5 border-b border-[#ede0d5] flex items-center justify-between">
            <div>
              <h3 className="text-sm font-bold text-[#111113] flex items-center gap-2">
                <Activity className="w-4 h-4 text-emerald-600" />
                Recent External API Submissions
              </h3>
              <p className="text-[11px] text-[#716a65] mt-0.5">
                Live leads arriving from your websites, apps, or webhook integrations
              </p>
            </div>
            <button
              type="button"
              onClick={refreshSubmissions}
              disabled={loadingSubmissions}
              className="px-3 py-1.5 rounded-xl border border-zinc-200 hover:bg-zinc-50 text-xs font-medium text-[#111113] inline-flex items-center gap-1.5"
            >
              <RefreshCw className={`w-3.5 h-3.5 ${loadingSubmissions ? 'animate-spin' : ''}`} />
              Refresh
            </button>
          </div>

          <div className="overflow-x-auto flex-1">
            <table className="w-full text-left text-xs">
              <thead className="bg-zinc-50/75 border-b border-zinc-200/80 text-[#716a65] uppercase font-semibold text-[10px] tracking-wider">
                <tr>
                  <th className="py-2.5 px-4">Lead</th>
                  <th className="py-2.5 px-4">Source / Key</th>
                  <th className="py-2.5 px-4">AI Call Status</th>
                  <th className="py-2.5 px-4">Received</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#ede0d5]/60">
                {submissions.length === 0 ? (
                  <tr>
                    <td colSpan={4} className="py-10 text-center text-zinc-400 text-xs">
                      No external API submissions yet. Use the tester on the left or one of the code snippets above to send your first lead.
                    </td>
                  </tr>
                ) : (
                  submissions.map((sub) => (
                    <tr key={sub.id} className="hover:bg-[#f9f3ee]/80 transition">
                      <td className="py-2.5 px-4">
                        <div className="font-semibold text-[#111113]">{sub.name}</div>
                        <div className="font-mono text-[11px] text-[#716a65]">{sub.phone}</div>
                        {sub.requirement && (
                          <div className="text-[10px] text-[#716a65] truncate max-w-[200px]">{sub.requirement}</div>
                        )}
                      </td>
                      <td className="py-2.5 px-4">
                        <div className="text-[11px] font-medium text-[#111113]">{sub.source}</div>
                        <div className="text-[10px] text-[#716a65]">
                          {sub.api_key_name || 'API Key'}
                          {sub.preferred_language ? ` · ${sub.preferred_language}` : ''}
                        </div>
                      </td>
                      <td className="py-2.5 px-4">
                        <span
                          className={`inline-block px-2 py-0.5 rounded-full text-[10px] font-semibold border ${getCallBadgeStyle(
                            sub.call_status
                          )}`}
                        >
                          {sub.call_status || 'IDLE'}
                        </span>
                        {sub.call_skip_reason && (
                          <div className="text-[10px] text-rose-600 mt-0.5 max-w-[180px] truncate" title={sub.call_skip_reason}>
                            {sub.call_skip_reason}
                          </div>
                        )}
                      </td>
                      <td className="py-2.5 px-4 text-[11px] text-[#716a65] whitespace-nowrap">
                        {sub.created_at ? new Date(sub.created_at).toLocaleString() : '—'}
                      </td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>
        </div>
      </div>

      {/* Generate Key Modal */}
      {showCreateModal && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 backdrop-blur-xs p-4 animate-in fade-in">
          <div className="bg-white rounded-2xl p-6 w-full max-w-md shadow-modal border border-zinc-200">
            <h3 className="text-base font-bold text-[#111113] mb-1">Generate New API Key</h3>
            <p className="text-xs text-[#716a65] mb-4">
              Create an authentication key for website forms or server integrations.
            </p>

            <form onSubmit={handleCreateKey} className="space-y-3.5">
              <div>
                <label className="text-xs font-medium text-[#111113] block mb-1">Key Name *</label>
                <input
                  type="text"
                  required
                  value={keyName}
                  onChange={(e) => setKeyName(e.target.value)}
                  className="w-full text-xs px-3 py-2 border border-zinc-200 rounded-lg focus:outline-none focus:border-zinc-900"
                  placeholder="e.g. Landing Page / CRM Webhook"
                />
              </div>

              <div>
                <label className="text-xs font-medium text-[#111113] block mb-1">Key Type *</label>
                <div className="grid grid-cols-2 gap-2">
                  <button
                    type="button"
                    onClick={() => setKeyType('publishable')}
                    className={`p-2.5 rounded-xl border text-left transition ${
                      keyType === 'publishable'
                        ? 'border-emerald-600 bg-emerald-50 text-emerald-950 font-semibold'
                        : 'border-zinc-200 text-[#716a65] hover:bg-zinc-50'
                    }`}
                  >
                    <div className="text-xs font-bold">Publishable</div>
                    <div className="text-[10px] text-[#716a65]">Browser forms & scripts (plk_pub_)</div>
                  </button>
                  <button
                    type="button"
                    onClick={() => setKeyType('secret')}
                    className={`p-2.5 rounded-xl border text-left transition ${
                      keyType === 'secret'
                        ? 'border-purple-600 bg-purple-50 text-purple-950 font-semibold'
                        : 'border-zinc-200 text-[#716a65] hover:bg-zinc-50'
                    }`}
                  >
                    <div className="text-xs font-bold">Secret</div>
                    <div className="text-[10px] text-[#716a65]">Backend servers & webhooks (plk_live_)</div>
                  </button>
                </div>
              </div>

              {keyType === 'publishable' && (
                <div>
                  <label className="text-xs font-medium text-[#111113] block mb-1">
                    Allowed Domains / Origins (Optional)
                  </label>
                  <input
                    type="text"
                    value={originsInput}
                    onChange={(e) => setOriginsInput(e.target.value)}
                    className="w-full text-xs px-3 py-2 border border-zinc-200 rounded-lg focus:outline-none focus:border-zinc-900 font-mono"
                    placeholder="https://yoursite.com, http://localhost:3002"
                  />
                  <p className="text-[10px] text-[#716a65] mt-1">
                    Comma-separated list. If empty, allows requests from any website origin.
                  </p>
                </div>
              )}

              <div className="flex items-center justify-end gap-2 pt-3 border-t border-zinc-100">
                <button
                  type="button"
                  onClick={() => setShowCreateModal(false)}
                  className="px-3 py-2 text-xs text-[#716a65] hover:text-[#111113]"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={creatingKey}
                  className="px-4 py-2 bg-zinc-900 hover:bg-zinc-800 text-white rounded-xl text-xs font-semibold shadow-sm transition disabled:opacity-50"
                >
                  {creatingKey ? 'Generating…' : 'Generate Key'}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* Edit Key Modal */}
      {editingKey && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 backdrop-blur-xs p-4 animate-in fade-in">
          <div className="bg-white rounded-2xl p-6 w-full max-w-md shadow-modal border border-zinc-200">
            <h3 className="text-base font-bold text-[#111113] mb-1">Edit API Key</h3>
            <p className="text-xs text-[#716a65] mb-4 font-mono">{editingKey.key_prefix}••••••••</p>

            <form onSubmit={handleUpdateKey} className="space-y-3.5">
              <div>
                <label className="text-xs font-medium text-[#111113] block mb-1">Key Name *</label>
                <input
                  type="text"
                  required
                  value={editKeyName}
                  onChange={(e) => setEditKeyName(e.target.value)}
                  className="w-full text-xs px-3 py-2 border border-zinc-200 rounded-lg focus:outline-none focus:border-zinc-900"
                />
              </div>

              {editingKey.key_type === 'publishable' && (
                <div>
                  <label className="text-xs font-medium text-[#111113] block mb-1">
                    Allowed Domains / Origins
                  </label>
                  <input
                    type="text"
                    value={editOriginsInput}
                    onChange={(e) => setEditOriginsInput(e.target.value)}
                    className="w-full text-xs px-3 py-2 border border-zinc-200 rounded-lg focus:outline-none focus:border-zinc-900 font-mono"
                    placeholder="https://yoursite.com (leave empty for all origins)"
                  />
                  <p className="text-[10px] text-[#716a65] mt-1">
                    Comma-separated origins. Leave empty to allow all origins.
                  </p>
                </div>
              )}

              <div className="flex items-center justify-end gap-2 pt-3 border-t border-zinc-100">
                <button
                  type="button"
                  onClick={() => setEditingKey(null)}
                  className="px-3 py-2 text-xs text-[#716a65] hover:text-[#111113]"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={savingKeyEdit}
                  className="px-4 py-2 bg-zinc-900 hover:bg-zinc-800 text-white rounded-xl text-xs font-semibold shadow-sm transition disabled:opacity-50"
                >
                  {savingKeyEdit ? 'Saving…' : 'Save Changes'}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* Show Raw Key Once Modal */}
      {newlyCreatedKey && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 backdrop-blur-xs p-4 animate-in fade-in">
          <div className="bg-white rounded-2xl p-6 w-full max-w-lg shadow-modal border border-zinc-200 space-y-4">
            <div className="flex items-center gap-2.5 text-emerald-800">
              <div className="w-8 h-8 rounded-lg bg-emerald-100 flex items-center justify-center">
                <ShieldCheck className="w-5 h-5 text-emerald-700" />
              </div>
              <div>
                <h3 className="text-base font-bold text-[#111113]">Save Your API Key</h3>
                <p className="text-xs text-[#716a65]">{newlyCreatedKey.name}</p>
              </div>
            </div>

            <div className="p-3.5 rounded-xl bg-amber-50 border border-amber-200 text-amber-900 text-xs flex items-start gap-2">
              <AlertCircle className="w-4 h-4 text-amber-600 shrink-0 mt-0.5" />
              <div>
                <strong>Important:</strong> Copy your key now. It is hashed on our servers and will not be shown again — we also preloaded it into the code snippets and live tester for this session.
              </div>
            </div>

            <div>
              <label className="text-[10px] uppercase font-semibold text-zinc-400 tracking-wider block mb-1">
                Your API Key
              </label>
              <div className="flex items-center gap-2">
                <code className="flex-1 min-w-0 px-3.5 py-2.5 rounded-xl bg-zinc-50 border border-zinc-200 font-mono text-xs break-all select-all">
                  {maskedKey ? '••••••••••••••••••••••••••••••••••••' : newlyCreatedKey.raw_key}
                </code>
                <button
                  type="button"
                  onClick={() => setMaskedKey(!maskedKey)}
                  className="p-2.5 rounded-xl border border-zinc-200 hover:bg-zinc-100 text-[#111113]"
                  title={maskedKey ? 'Show' : 'Hide'}
                >
                  {maskedKey ? <Eye className="w-4 h-4" /> : <EyeOff className="w-4 h-4" />}
                </button>
                <button
                  type="button"
                  onClick={() => {
                    navigator.clipboard.writeText(newlyCreatedKey.raw_key);
                    setCopiedKey(true);
                    setTimeout(() => setCopiedKey(false), 2000);
                  }}
                  className="px-3.5 py-2.5 rounded-xl bg-zinc-900 hover:bg-zinc-800 text-white text-xs font-semibold flex items-center gap-1.5 transition"
                >
                  {copiedKey ? <Check className="w-4 h-4 text-emerald-400" /> : <Copy className="w-4 h-4" />}
                  <span>{copiedKey ? 'Copied!' : 'Copy'}</span>
                </button>
              </div>
            </div>

            <div className="flex justify-end pt-2">
              <button
                type="button"
                onClick={() => setNewlyCreatedKey(null)}
                className="px-4 py-2 bg-zinc-900 hover:bg-zinc-800 text-white rounded-xl text-xs font-semibold"
              >
                Done (I Have Stored the Key)
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
