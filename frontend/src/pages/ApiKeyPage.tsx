import React, { useEffect, useState } from 'react';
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
  Trash2,
  Globe,
  Sliders,
  Send,
  CheckCircle2,
  Info,
  Code,
  Clock,
  Sparkles,
} from 'lucide-react';
import { api } from '../services/api';
import { getAuthUser } from '../services/authContext';
import { canUseWebsiteIntegrations } from '../services/platformAccess';
import { ApiKeyItem, AutoCallSettings } from '../types';

export const ApiKeyPage: React.FC = () => {
  const [keys, setKeys] = useState<ApiKeyItem[]>([]);
  const [loading, setLoading] = useState(true);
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

  // Newly created key display modal
  const [newlyCreatedKey, setNewlyCreatedKey] = useState<{ raw_key: string; name: string } | null>(null);
  const [copiedKey, setCopiedKey] = useState(false);
  const [maskedKey, setMaskedKey] = useState(false);

  // Embed code tab
  const [activeTab, setActiveTab] = useState<'embed' | 'html'>('embed');
  const [copiedSnippet, setCopiedSnippet] = useState(false);

  // Test form state
  const [testName, setTestName] = useState('Ravi Varma');
  const [testPhone, setTestPhone] = useState('+919848012345');
  const [testNotes, setTestNotes] = useState('Interested in 3BHK East facing unit');
  const [testConsent, setTestConsent] = useState(true);
  const [testingForm, setTestingForm] = useState(false);
  const [testResult, setTestResult] = useState<any>(null);

  const allowed = canUseWebsiteIntegrations(getAuthUser());

  const loadData = async () => {
    if (!allowed) {
      setLoading(false);
      setError('Website form / API key integrations are not included in your subscription plan.');
      return;
    }
    setLoading(true);
    setError(null);
    try {
      const [keysList, settings] = await Promise.all([
        api.getApiKeys(),
        api.getAutoCallSettings().catch(() => ({
          auto_call_new_leads: false,
          auto_call_delay_seconds: 30,
          auto_call_sources: ['website'],
        })),
      ]);
      setKeys(keysList);
      setAutoCall(settings);
    } catch (err: any) {
      setError(err?.message || 'Failed to load website integration settings');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadData();
  }, [allowed]);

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
      await loadData();
    } catch (err: any) {
      setError(err?.message || 'Failed to generate API key');
    } finally {
      setCreatingKey(false);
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
      await loadData();
    } catch (err: any) {
      setError(err?.message || 'Failed to rotate key');
    }
  };

  const handleRunTestSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    // Find active publishable key
    const pubKey = keys.find((k) => k.active && k.key_type === 'publishable');
    if (!pubKey) {
      setError('Please create an active Publishable API key before submitting test leads.');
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
          notes: testNotes.trim(),
          consent_given: testConsent,
          consent_text:
            'నేను వెన్నెల హైట్స్ ప్రతినిధి నుండి వాయిస్ కాల్ ద్వారా వివరాలు పొందడానికి అంగీకరిస్తున్నాను. (I agree to receive a call regarding Vennela Heights).',
          source_url: window.location.href,
        },
        pubKey.key_prefix + '...' // Note: in real test sender, we use public lead intake
      );
      setTestResult({ success: true, data: res });
    } catch (err: any) {
      setTestResult({ success: false, error: err?.message || 'Submission failed' });
    } finally {
      setTestingForm(false);
    }
  };

  const activePubKey = keys.find((k) => k.active && k.key_type === 'publishable');
  const embedSnippet = `<script
  src="${window.location.origin}/embed/lead-form.js"
  data-api-key="${activePubKey?.key_prefix || 'plk_pub_your_key_here'}"
  data-api-url="${window.location.origin}"
  data-lang="te"
  defer>
</script>`;

  const htmlFormSnippet = `<!-- Vennela Heights Website Lead Intake Form -->
<form action="${window.location.origin}/api/v1/public/leads" method="POST" id="voice-lead-form">
  <input type="hidden" name="hp" value="" style="display:none !important;" tabindex="-1" autocomplete="off" />
  
  <label for="lead-name">పేరు (Name):</label>
  <input type="text" id="lead-name" name="name" required placeholder="మీ పేరు" />

  <label for="lead-phone">ఫోన్ నంబర్ (Phone):</label>
  <input type="tel" id="lead-phone" name="phone" required placeholder="+91 98480 12345" />

  <label for="lead-notes">ఆసక్తి (Requirement):</label>
  <input type="text" id="lead-notes" name="notes" placeholder="2BHK / 3BHK" />

  <div style="margin-top: 10px;">
    <input type="checkbox" id="lead-consent" name="consent_given" value="true" required checked />
    <label for="lead-consent" style="font-size: 12px;">
      నేను వెన్నెల హైట్స్ ప్రతినిధి నుండి వాయిస్ కాల్ ద్వారా వివరాలు పొందడానికి అంగీకరిస్తున్నాను.
    </label>
    <input type="hidden" name="consent_text" value="నేను వెన్నెల హైట్స్ ప్రతినిధి నుండి వాయిస్ కాల్ ద్వారా వివరాలు పొందడానికి అంగీకరిస్తున్నాను." />
  </div>

  <button type="submit" style="margin-top: 12px; padding: 8px 16px;">వివరాలు పంపండి (Submit)</button>
</form>`;

  const handleCopySnippet = (text: string) => {
    navigator.clipboard.writeText(text);
    setCopiedSnippet(true);
    setTimeout(() => setCopiedSnippet(false), 2000);
  };

  return (
    <div className="space-y-6 pb-16 max-w-5xl">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 bg-white p-6 rounded-2xl border border-zinc-200/80 shadow-subtle">
        <div>
          <h2 className="text-xl font-bold text-zinc-950 tracking-tight flex items-center gap-2">
            <Globe className="w-5 h-5 text-emerald-600" />
            Website Intake & API Keys
          </h2>
          <p className="text-xs text-zinc-600 mt-1">
            Connect your website forms to the AI Voice Agent CRM. Manage publishable/secret keys and configure automatic outbound calling.
          </p>
        </div>
        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={loadData}
            disabled={loading}
            className="p-2 rounded-xl border border-zinc-200 text-zinc-600 hover:bg-zinc-50 transition"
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
      <div className="bg-white rounded-2xl border border-zinc-200/80 shadow-subtle p-6">
        <div className="flex items-center justify-between border-b border-zinc-100 pb-4 mb-4">
          <div className="flex items-center gap-2.5">
            <div className="w-8 h-8 rounded-lg bg-emerald-50 border border-emerald-200 flex items-center justify-center text-emerald-700">
              <Sliders className="w-4 h-4" />
            </div>
            <div>
              <h3 className="text-sm font-bold text-zinc-900">Automatic AI Voice Outreach</h3>
              <p className="text-[11px] text-zinc-500">
                Trigger outbound Telugu voice calls automatically when a visitor submits your website form
              </p>
            </div>
          </div>
          <span
            className={`px-2.5 py-1 rounded-full text-[10px] font-semibold border ${
              autoCall.auto_call_new_leads
                ? 'bg-emerald-50 text-emerald-800 border-emerald-200'
                : 'bg-zinc-100 text-zinc-600 border-zinc-200'
            }`}
          >
            {autoCall.auto_call_new_leads ? 'AUTODIAL ACTIVE' : 'MANUAL REVIEW ONLY'}
          </span>
        </div>

        <form onSubmit={handleSaveSettings} className="space-y-4">
          <div className="flex items-center justify-between p-3.5 rounded-xl bg-zinc-50 border border-zinc-200/80">
            <div>
              <label htmlFor="auto-call-toggle" className="text-xs font-semibold text-zinc-900 cursor-pointer">
                Auto-call new website leads
              </label>
              <p className="text-[11px] text-zinc-500">
                When enabled, qualified web leads are instantly queued for AI calling within standard calling hours (09:00–21:00 IST).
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
              <label htmlFor="delay-slider" className="text-xs font-semibold text-zinc-900">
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
                setAutoCall({ ...autoCall, auto_call_delay_seconds: parseInt(e.target.value) || 0 })
              }
              className="w-full accent-emerald-600 cursor-pointer"
            />
            <p className="text-[11px] text-zinc-500">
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
      <div className="bg-white rounded-2xl border border-zinc-200/80 shadow-subtle overflow-hidden">
        <div className="p-5 border-b border-zinc-100 flex items-center justify-between">
          <div>
            <h3 className="text-sm font-bold text-zinc-900 flex items-center gap-2">
              <Key className="w-4 h-4 text-emerald-600" />
              Active Organization Keys
            </h3>
            <p className="text-[11px] text-zinc-500 mt-0.5">
              Secret keys for server-to-server endpoints; publishable keys for browser-rendered forms
            </p>
          </div>
          <span className="text-xs text-zinc-400 font-mono">
            {keys.filter((k) => k.active).length} / 10 active keys
          </span>
        </div>

        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="bg-zinc-50/75 border-b border-zinc-200/80 text-zinc-500 uppercase font-semibold text-[10px] tracking-wider">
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
            <tbody className="divide-y divide-zinc-100">
              {loading ? (
                <tr>
                  <td colSpan={7} className="py-8 text-center text-zinc-400">
                    Loading API keys...
                  </td>
                </tr>
              ) : keys.length === 0 ? (
                <tr>
                  <td colSpan={7} className="py-8 text-center text-zinc-400">
                    No API keys created yet. Click "Generate Key" to create your first publishable key.
                  </td>
                </tr>
              ) : (
                keys.map((k) => (
                  <tr key={k.id} className="hover:bg-zinc-50/80 transition">
                    <td className="py-3 px-4">
                      <div className="font-semibold text-zinc-900">{k.name}</div>
                      <div className="font-mono text-[11px] text-zinc-500">{k.key_prefix}••••••••</div>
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
                    <td className="py-3 px-4 font-mono text-[11px] text-zinc-600 max-w-xs truncate">
                      {k.allowed_origins && k.allowed_origins.length > 0
                        ? k.allowed_origins.join(', ')
                        : 'All origins (*)'}
                    </td>
                    <td className="py-3 px-4 text-zinc-500">
                      {new Date(k.created_at).toLocaleDateString()}
                    </td>
                    <td className="py-3 px-4 text-zinc-500">
                      {k.last_used_at ? new Date(k.last_used_at).toLocaleDateString() : 'Never'}
                    </td>
                    <td className="py-3 px-4">
                      {k.active ? (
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
                            onClick={() => handleRotate(k.id, k.name)}
                            className="px-2.5 py-1 rounded-lg border border-zinc-200 hover:bg-zinc-100 text-zinc-700 text-[11px] font-medium transition"
                            title="Rotate key (24h grace period for previous key)"
                          >
                            Rotate
                          </button>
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

      {/* Embed & Integration Guide */}
      <div className="bg-white rounded-2xl border border-zinc-200/80 shadow-subtle p-6 space-y-4">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2 border-b border-zinc-100 pb-3">
          <div>
            <h3 className="text-sm font-bold text-zinc-900 flex items-center gap-2">
              <Code className="w-4 h-4 text-emerald-600" />
              Website Integration Snippet
            </h3>
            <p className="text-[11px] text-zinc-500">
              Embed this script tag on your landing pages to enable instant Telugu voice call leads
            </p>
          </div>
          <div className="flex items-center gap-1 bg-zinc-100 p-1 rounded-xl">
            <button
              type="button"
              onClick={() => setActiveTab('embed')}
              className={`px-3 py-1 text-xs font-semibold rounded-lg transition ${
                activeTab === 'embed' ? 'bg-white text-zinc-900 shadow-xs' : 'text-zinc-600 hover:text-zinc-900'
              }`}
            >
              Embed Script
            </button>
            <button
              type="button"
              onClick={() => setActiveTab('html')}
              className={`px-3 py-1 text-xs font-semibold rounded-lg transition ${
                activeTab === 'html' ? 'bg-white text-zinc-900 shadow-xs' : 'text-zinc-600 hover:text-zinc-900'
              }`}
            >
              Full HTML Form
            </button>
          </div>
        </div>

        <div className="relative">
          <pre className="p-4 rounded-xl bg-zinc-900 text-emerald-300 font-mono text-[11px] overflow-x-auto whitespace-pre-wrap leading-relaxed">
            {activeTab === 'embed' ? embedSnippet : htmlFormSnippet}
          </pre>
          <button
            type="button"
            onClick={() => handleCopySnippet(activeTab === 'embed' ? embedSnippet : htmlFormSnippet)}
            className="absolute top-3 right-3 px-3 py-1.5 rounded-lg bg-zinc-800 hover:bg-zinc-700 text-white text-xs font-medium flex items-center gap-1.5 transition"
          >
            {copiedSnippet ? <Check className="w-3.5 h-3.5 text-emerald-400" /> : <Copy className="w-3.5 h-3.5" />}
            <span>{copiedSnippet ? 'Copied!' : 'Copy'}</span>
          </button>
        </div>
      </div>

      {/* Inline Test Lead Sender */}
      <div className="bg-white rounded-2xl border border-zinc-200/80 shadow-subtle p-6">
        <div className="flex items-center gap-2.5 border-b border-zinc-100 pb-3 mb-4">
          <div className="w-8 h-8 rounded-lg bg-blue-50 border border-blue-200 flex items-center justify-center text-blue-700">
            <Send className="w-4 h-4" />
          </div>
          <div>
            <h3 className="text-sm font-bold text-zinc-900">Test Website Intake Form</h3>
            <p className="text-[11px] text-zinc-500">
              Simulate a visitor submitting your website form. Verifies consent hashing, anti-spam, deduplication and auto-calling.
            </p>
          </div>
        </div>

        <form onSubmit={handleRunTestSubmit} className="space-y-4 max-w-xl">
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <div>
              <label className="text-[11px] font-semibold text-zinc-700 block mb-1">Full Name *</label>
              <input
                type="text"
                required
                value={testName}
                onChange={(e) => setTestName(e.target.value)}
                className="w-full text-xs px-3 py-2 bg-zinc-50 border border-zinc-200 rounded-lg focus:outline-none focus:border-zinc-900"
                placeholder="Ramesh Reddy"
              />
            </div>
            <div>
              <label className="text-[11px] font-semibold text-zinc-700 block mb-1">Phone Number *</label>
              <input
                type="text"
                required
                value={testPhone}
                onChange={(e) => setTestPhone(e.target.value)}
                className="w-full text-xs px-3 py-2 bg-zinc-50 border border-zinc-200 rounded-lg focus:outline-none focus:border-zinc-900 font-mono"
                placeholder="+91 98480 12345"
              />
            </div>
          </div>

          <div>
            <label className="text-[11px] font-semibold text-zinc-700 block mb-1">Requirement / Notes</label>
            <input
              type="text"
              value={testNotes}
              onChange={(e) => setTestNotes(e.target.value)}
              className="w-full text-xs px-3 py-2 bg-zinc-50 border border-zinc-200 rounded-lg focus:outline-none focus:border-zinc-900"
              placeholder="3BHK East facing, budget 85L"
            />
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
            <label htmlFor="test-consent" className="text-[11px] text-zinc-700 leading-snug cursor-pointer">
              <strong>Consent Proof:</strong> నేను వెన్నెల హైట్స్ ప్రతినిధి నుండి వాయిస్ కాల్ ద్వారా వివరాలు పొందడానికి అంగీకరిస్తున్నాను. (I agree to receive a call regarding Vennela Heights).
            </label>
          </div>

          <div className="flex items-center gap-3">
            <button
              type="submit"
              disabled={testingForm}
              className="inline-flex items-center gap-2 px-4 py-2.5 rounded-xl bg-zinc-900 hover:bg-zinc-800 text-white text-xs font-semibold shadow-sm transition disabled:opacity-50"
            >
              <Send className="w-3.5 h-3.5" />
              <span>{testingForm ? 'Submitting…' : 'Submit Test Lead'}</span>
            </button>
            <span className="text-[11px] text-zinc-500">
              Uses active publishable key: <code className="font-mono">{activePubKey?.key_prefix || 'none'}</code>
            </span>
          </div>

          {testResult && (
            <div
              className={`p-3.5 rounded-xl border text-xs space-y-1 ${
                testResult.success
                  ? 'bg-emerald-50 border-emerald-200 text-emerald-900'
                  : 'bg-rose-50 border-rose-200 text-rose-900'
              }`}
            >
              <div className="font-semibold flex items-center gap-1.5">
                {testResult.success ? <CheckCircle2 className="w-4 h-4 text-emerald-600" /> : <AlertCircle className="w-4 h-4 text-rose-600" />}
                {testResult.success ? 'Lead Created Successfully!' : 'Submission Failed'}
              </div>
              <pre className="text-[10px] font-mono bg-white/70 p-2 rounded border border-zinc-200 overflow-x-auto">
                {JSON.stringify(testResult.data || testResult.error, null, 2)}
              </pre>
            </div>
          )}
        </form>
      </div>

      {/* Generate Key Modal */}
      {showCreateModal && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 backdrop-blur-xs p-4 animate-in fade-in">
          <div className="bg-white rounded-2xl p-6 w-full max-w-md shadow-modal border border-zinc-200">
            <h3 className="text-base font-bold text-zinc-900 mb-1">Generate New API Key</h3>
            <p className="text-xs text-zinc-500 mb-4">
              Create an authentication key for website forms or server integrations.
            </p>

            <form onSubmit={handleCreateKey} className="space-y-3.5">
              <div>
                <label className="text-xs font-medium text-zinc-700 block mb-1">Key Name *</label>
                <input
                  type="text"
                  required
                  value={keyName}
                  onChange={(e) => setKeyName(e.target.value)}
                  className="w-full text-xs px-3 py-2 border border-zinc-200 rounded-lg focus:outline-none focus:border-zinc-900"
                  placeholder="e.g. Vennela Heights Landing Page"
                />
              </div>

              <div>
                <label className="text-xs font-medium text-zinc-700 block mb-1">Key Type *</label>
                <div className="grid grid-cols-2 gap-2">
                  <button
                    type="button"
                    onClick={() => setKeyType('publishable')}
                    className={`p-2.5 rounded-xl border text-left transition ${
                      keyType === 'publishable'
                        ? 'border-emerald-600 bg-emerald-50 text-emerald-950 font-semibold'
                        : 'border-zinc-200 text-zinc-600 hover:bg-zinc-50'
                    }`}
                  >
                    <div className="text-xs font-bold">Publishable</div>
                    <div className="text-[10px] text-zinc-500">For browser scripts & web forms (plk_pub_)</div>
                  </button>
                  <button
                    type="button"
                    onClick={() => setKeyType('secret')}
                    className={`p-2.5 rounded-xl border text-left transition ${
                      keyType === 'secret'
                        ? 'border-purple-600 bg-purple-50 text-purple-950 font-semibold'
                        : 'border-zinc-200 text-zinc-600 hover:bg-zinc-50'
                    }`}
                  >
                    <div className="text-xs font-bold">Secret</div>
                    <div className="text-[10px] text-zinc-500">For backend server calls only (plk_live_)</div>
                  </button>
                </div>
              </div>

              {keyType === 'publishable' && (
                <div>
                  <label className="text-xs font-medium text-zinc-700 block mb-1">
                    Allowed Domains / Origins (Optional)
                  </label>
                  <input
                    type="text"
                    value={originsInput}
                    onChange={(e) => setOriginsInput(e.target.value)}
                    className="w-full text-xs px-3 py-2 border border-zinc-200 rounded-lg focus:outline-none focus:border-zinc-900 font-mono"
                    placeholder="https://vennelaheights.com, http://localhost:3000"
                  />
                  <p className="text-[10px] text-zinc-500 mt-1">
                    Comma-separated list. If empty, allows requests from any website origin.
                  </p>
                </div>
              )}

              <div className="flex items-center justify-end gap-2 pt-3 border-t border-zinc-100">
                <button
                  type="button"
                  onClick={() => setShowCreateModal(false)}
                  className="px-3 py-2 text-xs text-zinc-600 hover:text-zinc-900"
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

      {/* Show Raw Key Once Modal */}
      {newlyCreatedKey && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 backdrop-blur-xs p-4 animate-in fade-in">
          <div className="bg-white rounded-2xl p-6 w-full max-w-lg shadow-modal border border-zinc-200 space-y-4">
            <div className="flex items-center gap-2.5 text-emerald-800">
              <div className="w-8 h-8 rounded-lg bg-emerald-100 flex items-center justify-center">
                <ShieldCheck className="w-5 h-5 text-emerald-700" />
              </div>
              <div>
                <h3 className="text-base font-bold text-zinc-900">Save Your API Key</h3>
                <p className="text-xs text-zinc-500">{newlyCreatedKey.name}</p>
              </div>
            </div>

            <div className="p-3.5 rounded-xl bg-amber-50 border border-amber-200 text-amber-900 text-xs flex items-start gap-2">
              <AlertCircle className="w-4 h-4 text-amber-600 shrink-0 mt-0.5" />
              <div>
                <strong>Important:</strong> Copy your key now. For security, this raw key is stored as a cryptographic hash on our servers and will never be shown again!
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
                  className="p-2.5 rounded-xl border border-zinc-200 hover:bg-zinc-100 text-zinc-700"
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
