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

  // API reference example tab
  const [refTab, setRefTab] = useState<'curl' | 'js' | 'php'>('curl');
  const [copiedRef, setCopiedRef] = useState(false);

  // Test form state
  const [testApiKey, setTestApiKey] = useState('');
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
      setTestApiKey(created.raw_key);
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
      setTestApiKey(rotated.raw_key);
      await loadData();
    } catch (err: any) {
      setError(err?.message || 'Failed to rotate key');
    }
  };

  const handleRunTestSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    // Only the key prefix is stored, so the full key has to come from the client.
    const rawKey = testApiKey.trim();
    if (!rawKey) {
      setError('Paste your full API key (shown once when it was generated) to send a test lead.');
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
        rawKey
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

  // API reference: the same endpoint the snippets above post to
  const leadsEndpoint = `${window.location.origin}/api/v1/public/leads`;
  const apiHeaders: [string, string, string][] = [
    ['Content-Type', 'application/json', 'Required. Form posts (application/x-www-form-urlencoded) also work.'],
    ['X-Api-Key', 'YOUR_API_KEY', 'Required. The full key shown once when you generated it.'],
    ['Idempotency-Key', 'unique-id-per-submission', 'Optional. Re-sending the same id never creates a second lead or call.'],
  ];
  const apiFields: [string, string, string][] = [
    ['phone', 'Required', '10-digit Indian mobile, with or without +91. Also accepted: mobile, phone_number.'],
    ['consent_given', 'Required', 'true: the visitor agreed to be called by an AI voice agent.'],
    ['name', 'Recommended', 'Visitor name. Also accepted: full_name.'],
    ['email', 'Optional', 'Visitor email.'],
    ['requirement', 'Optional', 'What they asked for. Also accepted: message, notes, enquiry.'],
    ['consent_text', 'Optional', 'The consent wording the visitor saw.'],
    ['any other field', 'Optional', 'Kept on the lead and shown in the call details (up to 50 fields), e.g. budget, city.'],
  ];
  const exampleBody = `{
  "name": "Ravi Kumar",
  "phone": "9848012345",
  "email": "ravi@example.com",
  "requirement": "3BHK, east facing",
  "budget": "85 lakh",
  "consent_given": true,
  "consent_text": "I agree to receive a call from an AI voice agent."
}`;
  const apiExamples: Record<'curl' | 'js' | 'php', string> = {
    curl: `curl -X POST "${leadsEndpoint}" \\
  -H "Content-Type: application/json" \\
  -H "X-Api-Key: YOUR_API_KEY" \\
  -d '${exampleBody.replace(/\n\s*/g, ' ')}'`,
    js: `// Browser (publishable key; add your website to its allowed origins)
const form = document.querySelector('#contact-form');
form.addEventListener('submit', async (event) => {
  event.preventDefault();
  const data = Object.fromEntries(new FormData(form));
  const res = await fetch('${leadsEndpoint}', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', 'X-Api-Key': 'YOUR_API_KEY' },
    body: JSON.stringify({ ...data, consent_given: true }),
  });
  const result = await res.json();
  console.log(result.call.status); // QUEUED when auto-call is on
});`,
    php: `<?php // Server side (secret key): e.g. in your contact-form handler
$payload = [
  'name' => $_POST['name'],
  'phone' => $_POST['phone'],
  'email' => $_POST['email'] ?? '',
  'requirement' => $_POST['message'] ?? '',
  'consent_given' => true,
];
$ch = curl_init('${leadsEndpoint}');
curl_setopt_array($ch, [
  CURLOPT_POST => true,
  CURLOPT_RETURNTRANSFER => true,
  CURLOPT_HTTPHEADER => ['Content-Type: application/json', 'X-Api-Key: YOUR_API_KEY'],
  CURLOPT_POSTFIELDS => json_encode($payload),
]);
$response = json_decode(curl_exec($ch), true);
curl_close($ch);`,
  };
  const exampleResponse = `HTTP 201 Created
{
  "lead_id": "8f3c...",
  "status": "created",
  "message": "Lead received successfully.",
  "call": { "status": "QUEUED", "delay_seconds": 30, "scheduled_for": "2026-10-29T10:15:30+00:00" }
}`;

  const handleCopyRef = (text: string) => {
    navigator.clipboard.writeText(text);
    setCopiedRef(true);
    setTimeout(() => setCopiedRef(false), 2000);
  };

  return (
    <div className="space-y-6 pb-16 max-w-5xl">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <h2 className="text-xl font-bold text-[#111113] tracking-tight flex items-center gap-2">
            <Globe className="w-5 h-5 text-emerald-600" />
            API
          </h2>
          <p className="text-xs text-[#716a65] mt-1">
            Connect your website forms to the AI Voice Agent CRM. Manage publishable/secret keys, configure automatic
            calling, and see the Lead API reference.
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
                Trigger outbound Telugu voice calls automatically when a visitor submits your website form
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
                Auto-call new website leads
              </label>
              <p className="text-[11px] text-[#716a65]">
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
                setAutoCall({ ...autoCall, auto_call_delay_seconds: parseInt(e.target.value) || 0 })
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
              Secret keys for server-to-server endpoints; publishable keys for browser-rendered forms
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
                    No API keys created yet. Click "Generate Key" to create your first publishable key.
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
                      {k.allowed_origins && k.allowed_origins.length > 0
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
                            className="px-2.5 py-1 rounded-lg border border-zinc-200 hover:bg-zinc-100 text-[#111113] text-[11px] font-medium transition"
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

      {/* API Reference */}
      <div className="bg-[#fdfaf7] rounded-3xl border border-[#e6d8ce] shadow-xs p-6 space-y-5">
        <div className="border-b border-[#ede0d5] pb-3">
          <h3 className="text-sm font-bold text-[#111113] flex items-center gap-2">
            <Code className="w-4 h-4 text-emerald-600" />
            Lead API
          </h3>
          <p className="text-[11px] text-[#716a65]">
            Send your website's contact-form leads to the CRM. Each new lead is saved to your account and, when
            auto-call is on, called by your AI voice agent. The call appears under Instant Call → Auto.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <span className="px-2 py-0.5 rounded bg-emerald-600 text-white text-[10px] font-bold tracking-wide">POST</span>
          <code className="font-mono text-xs text-[#111113] break-all">{leadsEndpoint}</code>
          <button
            type="button"
            onClick={() => handleCopyRef(leadsEndpoint)}
            className="px-2 py-1 rounded-lg border border-zinc-200 hover:bg-zinc-50 text-[#716a65] text-[11px] flex items-center gap-1"
          >
            <Copy className="w-3 h-3" /> Copy
          </button>
        </div>

        <div>
          <h4 className="text-xs font-semibold text-[#111113] mb-2">Headers</h4>
          <div className="overflow-x-auto rounded-xl border border-zinc-200">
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
          <h4 className="text-xs font-semibold text-[#111113] mb-2">Body fields</h4>
          <div className="overflow-x-auto rounded-xl border border-zinc-200">
            <table className="w-full text-left text-xs">
              <tbody className="divide-y divide-[#ede0d5]/60">
                {apiFields.map(([field, need, note]) => (
                  <tr key={field}>
                    <td className="py-2 px-3 font-mono text-[#111113] whitespace-nowrap">{field}</td>
                    <td className="py-2 px-3 whitespace-nowrap">
                      <span
                        className={`text-[10px] font-semibold ${need === 'Required' ? 'text-rose-700' : 'text-[#716a65]'}`}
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

        <div>
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2 mb-2">
            <h4 className="text-xs font-semibold text-[#111113]">Example</h4>
            <div className="flex items-center gap-1 bg-zinc-100 p-1 rounded-xl">
              {(['curl', 'js', 'php'] as const).map((tab) => (
                <button
                  key={tab}
                  type="button"
                  onClick={() => setRefTab(tab)}
                  className={`px-3 py-1 text-xs font-semibold rounded-lg transition ${
                    refTab === tab ? 'bg-[#111113] text-white shadow-2xs' : 'text-[#716a65] hover:text-[#111113]'
                  }`}
                >
                  {tab === 'curl' ? 'cURL' : tab === 'js' ? 'JavaScript' : 'PHP'}
                </button>
              ))}
            </div>
          </div>
          <div className="relative">
            <pre className="p-4 rounded-xl bg-zinc-900 text-emerald-300 font-mono text-[11px] overflow-x-auto whitespace-pre-wrap leading-relaxed">
              {apiExamples[refTab]}
            </pre>
            <button
              type="button"
              onClick={() => handleCopyRef(apiExamples[refTab])}
              className="absolute top-3 right-3 px-3 py-1.5 rounded-lg bg-zinc-800 hover:bg-zinc-700 text-white text-xs font-medium flex items-center gap-1.5 transition"
            >
              {copiedRef ? <Check className="w-3.5 h-3.5 text-emerald-400" /> : <Copy className="w-3.5 h-3.5" />}
              <span>{copiedRef ? 'Copied!' : 'Copy'}</span>
            </button>
          </div>
        </div>

        <div>
          <h4 className="text-xs font-semibold text-[#111113] mb-2">Response</h4>
          <pre className="p-4 rounded-xl bg-zinc-50 border border-zinc-200 text-[#111113] font-mono text-[11px] overflow-x-auto whitespace-pre-wrap leading-relaxed">
            {exampleResponse}
          </pre>
          <ul className="mt-2 text-[11px] text-[#716a65] space-y-1 list-disc pl-4">
            <li>
              <code className="font-mono">call.status</code>: <code className="font-mono">QUEUED</code> (called after
              the delay set above), <code className="font-mono">IDLE</code> (auto-call is off),{' '}
              <code className="font-mono">BLOCKED</code> (plan expired or minutes used up; the lead is still saved),{' '}
              <code className="font-mono">deduplicated</code> (same number within 24 hours; not called again).
            </li>
            <li>
              Errors: <code className="font-mono">401</code> missing or wrong key, <code className="font-mono">403</code>{' '}
              website not in the key's allowed origins or integrations not in your plan,{' '}
              <code className="font-mono">422</code> invalid phone or no consent, <code className="font-mono">429</code>{' '}
              too many requests.
            </li>
            <li>
              Use a publishable key in browser code (limit it to your website's origins) and a secret key only on your
              server.
            </li>
          </ul>
        </div>
      </div>

      {/* Embed & Integration Guide */}
      <div className="bg-[#fdfaf7] rounded-3xl border border-[#e6d8ce] shadow-xs p-6 space-y-4">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2 border-b border-[#ede0d5] pb-3">
          <div>
            <h3 className="text-sm font-bold text-[#111113] flex items-center gap-2">
              <Code className="w-4 h-4 text-emerald-600" />
              Website Integration Snippet
            </h3>
            <p className="text-[11px] text-[#716a65]">
              Embed this script tag on your landing pages to enable instant Telugu voice call leads
            </p>
          </div>
          <div className="flex items-center gap-1 bg-zinc-100 p-1 rounded-xl">
            <button
              type="button"
              onClick={() => setActiveTab('embed')}
              className={`px-3 py-1 text-xs font-semibold rounded-lg transition ${
                activeTab === 'embed' ? 'bg-[#111113] text-white shadow-2xs' : 'text-[#716a65] hover:text-[#111113]'
              }`}
            >
              Embed Script
            </button>
            <button
              type="button"
              onClick={() => setActiveTab('html')}
              className={`px-3 py-1 text-xs font-semibold rounded-lg transition ${
                activeTab === 'html' ? 'bg-[#111113] text-white shadow-2xs' : 'text-[#716a65] hover:text-[#111113]'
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
      <div className="bg-[#fdfaf7] rounded-3xl border border-[#e6d8ce] shadow-xs p-6">
        <div className="flex items-center gap-2.5 border-b border-[#ede0d5] pb-3 mb-4">
          <div className="w-8 h-8 rounded-lg bg-blue-50 border border-blue-200 flex items-center justify-center text-blue-700">
            <Send className="w-4 h-4" />
          </div>
          <div>
            <h3 className="text-sm font-bold text-[#111113]">Test Website Intake Form</h3>
            <p className="text-[11px] text-[#716a65]">
              Simulate a visitor submitting your website form. Verifies consent hashing, anti-spam, deduplication and auto-calling.
            </p>
          </div>
        </div>

        <form onSubmit={handleRunTestSubmit} className="space-y-4 max-w-xl">
          <div>
            <label className="text-[11px] font-semibold text-[#111113] block mb-1">API Key *</label>
            <input
              type="password"
              required
              value={testApiKey}
              onChange={(e) => setTestApiKey(e.target.value)}
              className="w-full text-xs px-3 py-2 bg-zinc-50 border border-zinc-200 rounded-lg focus:outline-none focus:border-zinc-900 font-mono"
              placeholder="Paste the full publishable key"
              autoComplete="off"
            />
            <p className="text-[11px] text-[#716a65] mt-1">
              Use a publishable key whose allowed origins include this page ({window.location.origin}) or all origins.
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
                placeholder="Ramesh Reddy"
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
                placeholder="+91 98480 12345"
              />
            </div>
          </div>

          <div>
            <label className="text-[11px] font-semibold text-[#111113] block mb-1">Requirement / Notes</label>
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
            <label htmlFor="test-consent" className="text-[11px] text-[#111113] leading-snug cursor-pointer">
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
            <span className="text-[11px] text-[#716a65]">
              With auto-call on, this places a real call to the number above.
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
                  placeholder="e.g. Vennela Heights Landing Page"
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
                    <div className="text-[10px] text-[#716a65]">For browser scripts & web forms (plk_pub_)</div>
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
                    <div className="text-[10px] text-[#716a65]">For backend server calls only (plk_live_)</div>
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
                    placeholder="https://vennelaheights.com, http://localhost:3000"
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
