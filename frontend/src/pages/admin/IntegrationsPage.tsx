import React, { useState, useEffect, useCallback } from 'react';
import {
  ShieldCheck,
  Clock,
  Zap,
  RefreshCw,
  X,
  CheckCircle2,
  AlertCircle,
  Plug,
  Power,
} from 'lucide-react';
import { api } from '../../services/api';
import { IntegrationCardItem } from '../../types';

type ConfigField = {
  key: string;
  label: string;
  type?: 'text' | 'password';
  placeholder?: string;
  required?: boolean;
};

const CONFIG_FIELDS: Record<string, ConfigField[]> = {
  int_telephony_plivo: [
    { key: 'auth_id', label: 'Auth ID', placeholder: 'PLIVO_AUTH_ID', required: true },
    { key: 'auth_token', label: 'Auth Token', type: 'password', placeholder: 'PLIVO_AUTH_TOKEN', required: true },
    { key: 'caller_id', label: 'Caller ID / DID', placeholder: '+91…' },
  ],
  int_telephony_exotel: [
    { key: 'api_key', label: 'API Key', type: 'password', required: true },
    { key: 'api_token', label: 'API Token', type: 'password', required: true },
    { key: 'caller_id', label: 'Caller ID / DID', placeholder: '+91…' },
    { key: 'region', label: 'Region', placeholder: 'India (Mumbai)' },
  ],
  int_stt_sarvam: [
    { key: 'api_key', label: 'Sarvam API Key', type: 'password', placeholder: 'SARVAM_API_KEY', required: true },
    { key: 'model', label: 'STT Model', placeholder: 'saaras:v2' },
  ],
  int_tts_sarvam: [
    { key: 'api_key', label: 'Sarvam API Key', type: 'password', placeholder: 'SARVAM_API_KEY', required: true },
    { key: 'model', label: 'TTS Model', placeholder: 'bulbul:v2' },
    { key: 'voice', label: 'Default Voice', placeholder: 'pavithra' },
  ],
  int_tts_elevenlabs: [
    { key: 'api_key', label: 'ElevenLabs API Key', type: 'password', required: true },
    { key: 'voice_id', label: 'Voice ID', placeholder: 'te-IN-…' },
  ],
  int_llm_openai: [
    { key: 'api_key', label: 'OpenAI API Key', type: 'password', required: true },
    { key: 'model', label: 'Model', placeholder: 'gpt-4o' },
  ],
  int_realtime_livekit: [
    { key: 'server_url', label: 'LiveKit URL', placeholder: 'wss://…' },
    { key: 'api_key', label: 'API Key', type: 'password', required: true },
    { key: 'api_secret', label: 'API Secret', type: 'password', required: true },
  ],
  int_db_firebase: [
    { key: 'project_id', label: 'Firebase Project ID', placeholder: 'voice-agent-…' },
    { key: 'credentials_path', label: 'Credentials Path', placeholder: 'serviceAccountKey.json' },
  ],
  int_storage_gcs: [
    { key: 'bucket', label: 'Storage Bucket', placeholder: '….appspot.com', required: true },
  ],
  int_calendar_google: [
    { key: 'client_id', label: 'OAuth Client ID', required: true },
    { key: 'client_secret', label: 'OAuth Client Secret', type: 'password', required: true },
    { key: 'sync_calendar', label: 'Calendar Name', placeholder: 'Sales Demos' },
  ],
  int_other_webhook: [
    { key: 'webhook_url', label: 'Webhook URL', placeholder: 'https://…', required: true },
    { key: 'secret', label: 'Signing Secret', type: 'password' },
  ],
  int_email_resend: [
    { key: 'api_key', label: 'Resend API Key', type: 'password', placeholder: 're_…' },
    { key: 'smtp_host', label: 'SMTP Host (fallback)', placeholder: 'smtp.…' },
    { key: 'smtp_user', label: 'SMTP User' },
    { key: 'smtp_password', label: 'SMTP Password', type: 'password' },
  ],
};

const DEFAULT_FIELDS: ConfigField[] = [
  { key: 'api_key', label: 'API Key / Token', type: 'password', required: true },
];

const CATEGORIES = [
  'ALL',
  'Telephony',
  'Speech-to-Text',
  'LLM',
  'Text-to-Speech',
  'Realtime',
  'Firebase',
  'Storage',
  'Calendar',
  'Other Integrations',
];

export const IntegrationsPage: React.FC = () => {
  const [integrations, setIntegrations] = useState<IntegrationCardItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [categoryFilter, setCategoryFilter] = useState('ALL');
  const [platformHealth, setPlatformHealth] = useState<any | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [successMsg, setSuccessMsg] = useState<string | null>(null);

  const [testingId, setTestingId] = useState<string | null>(null);
  const [testResult, setTestResult] = useState<{
    id: string;
    latency_ms: number;
    message: string;
    success: boolean;
  } | null>(null);

  const [configuringItem, setConfiguringItem] = useState<IntegrationCardItem | null>(null);
  const [configForm, setConfigForm] = useState<Record<string, string>>({});
  const [configEnabled, setConfigEnabled] = useState(true);
  const [updating, setUpdating] = useState(false);
  const [togglingId, setTogglingId] = useState<string | null>(null);

  const fetchIntegrations = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [list, health] = await Promise.all([
        api.getCompanyIntegrations(),
        api.getIntegrationsStatus().catch(() => null),
      ]);
      setIntegrations(Array.isArray(list) ? list : []);
      setPlatformHealth(health);
    } catch (err: any) {
      console.error(err);
      setError(err?.message || 'Failed to load integrations');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    fetchIntegrations();
  }, [fetchIntegrations]);

  const openConfigure = (item: IntegrationCardItem) => {
    setConfiguringItem(item);
    setConfigEnabled(item.is_enabled);
    setConfigForm({});
    setSuccessMsg(null);
  };

  const handleTestConnection = async (item: IntegrationCardItem) => {
    try {
      setTestingId(item.id);
      setTestResult(null);
      const res = await api.testCompanyIntegration(item.id);
      setTestResult({
        id: item.id,
        latency_ms: res.latency_ms,
        message: res.message,
        success: !!res.success,
      });
      await fetchIntegrations();
    } catch (err: any) {
      setTestResult({
        id: item.id,
        latency_ms: 0,
        message: err?.message || 'Test failed',
        success: false,
      });
    } finally {
      setTestingId(null);
    }
  };

  const handleToggleEnable = async (item: IntegrationCardItem) => {
    try {
      setTogglingId(item.id);
      await api.updateCompanyIntegration(item.id, { is_enabled: !item.is_enabled });
      await fetchIntegrations();
    } catch (err: any) {
      setError(err?.message || 'Failed to toggle integration');
    } finally {
      setTogglingId(null);
    }
  };

  const handleSaveConfig = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!configuringItem) return;
    try {
      setUpdating(true);
      setError(null);
      const cleaned: Record<string, string> = {};
      Object.entries(configForm).forEach(([k, v]) => {
        if (v && v.trim()) cleaned[k] = v.trim();
      });
      const res = await api.updateCompanyIntegration(configuringItem.id, {
        is_enabled: configEnabled,
        config: Object.keys(cleaned).length ? cleaned : undefined,
      });
      setSuccessMsg(res?.message || `${configuringItem.provider} saved`);
      setConfiguringItem(null);
      setConfigForm({});
      await fetchIntegrations();
    } catch (err: any) {
      setError(err?.message || 'Failed to save configuration');
    } finally {
      setUpdating(false);
    }
  };

  const filteredIntegrations = integrations.filter((item) => {
    if (categoryFilter === 'ALL') return true;
    return item.category === categoryFilter;
  });

  const connectedCount = integrations.filter((i) => i.status === 'CONNECTED').length;

  return (
    <div className="space-y-6">
      <div className="flex flex-col md:flex-row md:items-center justify-between gap-4 bg-white p-6 rounded-2xl border border-zinc-200/90 shadow-xs">
        <div>
          <div className="flex items-center gap-2 mb-1">
            <span className="px-2.5 py-0.5 rounded-full text-[10px] font-semibold uppercase tracking-wider bg-emerald-50 text-emerald-800 border border-emerald-200">
              API & Cloud Providers
            </span>
            <span className="text-xs text-zinc-400 font-mono">
              {connectedCount}/{integrations.length || 0} connected
            </span>
          </div>
          <h1 className="text-xl font-bold tracking-tight text-zinc-900 flex items-center gap-2">
            <Plug className="w-5 h-5 text-emerald-600" />
            API & Integrations Hub
          </h1>
          <p className="text-xs text-zinc-500 mt-0.5 max-w-2xl">
            Connect telephony, speech, realtime media, storage, and email APIs. Paste credentials, save, then test
            each provider from this hub.
          </p>
        </div>

        <button
          onClick={fetchIntegrations}
          disabled={loading}
          className="flex items-center gap-1.5 px-3 py-2 bg-zinc-100 hover:bg-zinc-200 text-zinc-800 rounded-xl text-xs font-medium transition disabled:opacity-60"
        >
          <RefreshCw className={`w-3.5 h-3.5 ${loading ? 'animate-spin' : ''}`} />
          <span>Refresh Health</span>
        </button>
      </div>

      {platformHealth && (
        <div className="grid grid-cols-2 md:grid-cols-5 gap-3">
          {[
            {
              label: 'Plivo',
              ok: platformHealth.telephony_provider?.connected || platformHealth.telephony_provider?.configured,
            },
            {
              label: 'Sarvam',
              ok: platformHealth.speech_ai_engine?.connected || platformHealth.speech_ai_engine?.configured,
            },
            { label: 'LiveKit', ok: platformHealth.realtime_media?.connected },
            { label: 'Firebase', ok: platformHealth.primary_database?.connected },
            { label: 'Redis', ok: platformHealth.realtime_state_cache?.connected },
          ].map((chip) => (
            <div
              key={chip.label}
              className="bg-white border border-zinc-200 rounded-xl px-3 py-2.5 flex items-center justify-between text-xs"
            >
              <span className="font-medium text-zinc-700">{chip.label}</span>
              <span
                className={`inline-flex items-center gap-1 font-semibold ${
                  chip.ok ? 'text-emerald-700' : 'text-amber-700'
                }`}
              >
                <span className={`w-1.5 h-1.5 rounded-full ${chip.ok ? 'bg-emerald-500' : 'bg-amber-500'}`} />
                {chip.ok ? 'Live' : 'Setup'}
              </span>
            </div>
          ))}
        </div>
      )}

      <div className="p-4 bg-zinc-900 text-white rounded-2xl border border-zinc-800 flex items-start gap-3 shadow-xs">
        <ShieldCheck className="w-5 h-5 text-emerald-400 shrink-0 mt-0.5" />
        <div className="space-y-1 text-xs">
          <div className="font-bold flex items-center gap-2">
            <span>Integrate APIs securely</span>
            <span className="text-[10px] bg-emerald-500/20 text-emerald-300 px-2 py-0.5 rounded-full font-mono">
              MASKED
            </span>
          </div>
          <p className="text-zinc-300 text-[11px]">
            Secrets are stored on the server only. The UI shows masked fingerprints (e.g.{' '}
            <span className="font-mono text-zinc-200">••••••••••••7F92</span>). After saving, run Test Connection.
          </p>
        </div>
      </div>

      {error && (
        <div className="flex items-center gap-2 p-3 rounded-xl bg-rose-50 border border-rose-200 text-xs text-rose-800">
          <AlertCircle className="w-4 h-4 shrink-0" />
          {error}
        </div>
      )}
      {successMsg && (
        <div className="flex items-center gap-2 p-3 rounded-xl bg-emerald-50 border border-emerald-200 text-xs text-emerald-800">
          <CheckCircle2 className="w-4 h-4 shrink-0" />
          {successMsg}
        </div>
      )}

      <div className="flex items-center gap-1.5 overflow-x-auto pb-1 text-xs">
        {CATEGORIES.map((cat) => (
          <button
            key={cat}
            onClick={() => setCategoryFilter(cat)}
            className={`px-3 py-1.5 rounded-xl font-medium transition whitespace-nowrap ${
              categoryFilter === cat
                ? 'bg-zinc-900 text-white shadow-xs'
                : 'bg-white text-zinc-600 hover:bg-zinc-100 border border-zinc-200/80'
            }`}
          >
            {cat}
          </button>
        ))}
      </div>

      <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
        {loading ? (
          <div className="col-span-3 py-16 text-center text-zinc-400 text-xs">
            <RefreshCw className="w-6 h-6 animate-spin mx-auto mb-2 text-zinc-500" />
            Loading provider health & credentials...
          </div>
        ) : filteredIntegrations.length === 0 ? (
          <div className="col-span-3 py-16 text-center text-zinc-500 text-xs border border-dashed border-zinc-200 rounded-2xl bg-white">
            No integrations in this category. Click Refresh Health to seed platform APIs.
          </div>
        ) : (
          filteredIntegrations.map((item) => {
            const isConnected = item.status === 'CONNECTED';
            const isTestingThis = testingId === item.id;
            const thisTestResult = testResult?.id === item.id ? testResult : null;

            return (
              <div
                key={item.id}
                className="bg-white rounded-2xl border border-zinc-200/90 shadow-xs p-5 flex flex-col justify-between space-y-4 hover:border-zinc-300 transition"
              >
                <div>
                  <div className="flex items-start justify-between gap-2 mb-2">
                    <span className="text-[10px] font-semibold uppercase tracking-wider px-2 py-0.5 rounded-full bg-zinc-100 text-zinc-700 border border-zinc-200">
                      {item.category}
                    </span>
                    <span
                      className={`text-[10px] px-2 py-0.5 rounded-full font-semibold flex items-center gap-1 ${
                        isConnected
                          ? 'bg-emerald-50 text-emerald-700 border border-emerald-200'
                          : 'bg-amber-50 text-amber-700 border border-amber-200'
                      }`}
                    >
                      <span
                        className={`w-1.5 h-1.5 rounded-full ${isConnected ? 'bg-emerald-500' : 'bg-amber-500'}`}
                      />
                      {item.status}
                    </span>
                  </div>
                  <h3 className="text-sm font-bold text-zinc-900">{item.provider}</h3>
                  {(item.usage_stats as any)?.purpose && (
                    <p className="text-[11px] text-zinc-500 mt-0.5">{(item.usage_stats as any).purpose}</p>
                  )}
                </div>

                <div className="p-3 bg-zinc-50 rounded-xl border border-zinc-200 space-y-2 text-xs">
                  <span className="text-[10px] uppercase font-semibold text-zinc-400 tracking-wider">
                    Masked Credentials
                  </span>
                  <div className="space-y-1">
                    {Object.entries(item.config_masked || {}).map(([k, v]) => (
                      <div key={k} className="flex justify-between gap-2 font-mono text-[11px]">
                        <span className="text-zinc-400 shrink-0">{k}</span>
                        <span className="text-zinc-800 text-right break-all">{String(v)}</span>
                      </div>
                    ))}
                    {Object.keys(item.config_masked || {}).length === 0 && (
                      <p className="text-zinc-400">No credentials yet — click Integrate</p>
                    )}
                  </div>
                  <div className="text-[10px] text-zinc-400 pt-1 flex items-center gap-1 border-t border-zinc-200/60">
                    <Clock className="w-3 h-3" />
                    <span>Last checked: {item.last_checked}</span>
                  </div>
                </div>

                {thisTestResult && (
                  <div
                    className={`p-2.5 rounded-lg text-xs flex items-center justify-between border ${
                      thisTestResult.success
                        ? 'bg-emerald-50 border-emerald-200 text-emerald-800'
                        : 'bg-amber-50 border-amber-200 text-amber-900'
                    }`}
                  >
                    <span className="pr-2">{thisTestResult.message}</span>
                    <span className="font-bold font-mono text-[11px] shrink-0">
                      {thisTestResult.latency_ms}ms
                    </span>
                  </div>
                )}

                <div className="pt-2 border-t border-zinc-100 flex items-center gap-2">
                  <button
                    type="button"
                    onClick={() => handleToggleEnable(item)}
                    disabled={togglingId === item.id}
                    className={`p-1.5 rounded-lg border transition ${
                      item.is_enabled
                        ? 'bg-emerald-50 border-emerald-200 text-emerald-700'
                        : 'bg-zinc-50 border-zinc-200 text-zinc-400'
                    }`}
                    title={item.is_enabled ? 'Enabled — click to disable' : 'Disabled — click to enable'}
                  >
                    <Power className="w-3.5 h-3.5" />
                  </button>
                  <button
                    onClick={() => handleTestConnection(item)}
                    disabled={isTestingThis}
                    className="flex-1 py-1.5 px-2.5 bg-zinc-100 hover:bg-zinc-200 text-zinc-800 rounded-lg text-xs font-semibold transition flex items-center justify-center gap-1"
                  >
                    <Zap className={`w-3 h-3 text-amber-600 ${isTestingThis ? 'animate-bounce' : ''}`} />
                    <span>{isTestingThis ? 'Testing…' : 'Test'}</span>
                  </button>
                  <button
                    onClick={() => openConfigure(item)}
                    className="py-1.5 px-3 bg-zinc-900 hover:bg-zinc-800 text-white rounded-lg text-xs font-semibold transition"
                  >
                    Integrate
                  </button>
                </div>
              </div>
            );
          })
        )}
      </div>

      {configuringItem && (
        <div className="fixed inset-0 z-50 bg-black/50 backdrop-blur-xs flex items-center justify-center p-4">
          <div className="bg-white rounded-2xl max-w-md w-full p-6 space-y-4 shadow-2xl max-h-[90vh] overflow-y-auto">
            <div className="flex items-center justify-between border-b border-zinc-100 pb-3">
              <div>
                <h3 className="text-sm font-bold text-zinc-900">Integrate: {configuringItem.provider}</h3>
                <p className="text-xs text-zinc-500">{configuringItem.category}</p>
              </div>
              <button onClick={() => setConfiguringItem(null)} className="text-zinc-400 hover:text-zinc-700">
                <X className="w-4 h-4" />
              </button>
            </div>

            <form onSubmit={handleSaveConfig} className="space-y-3 text-xs">
              {(CONFIG_FIELDS[configuringItem.id] || DEFAULT_FIELDS).map((field) => (
                <div key={field.key}>
                  <label className="block text-zinc-700 font-semibold mb-1">
                    {field.label}
                    {field.required ? ' *' : ''}
                  </label>
                  <input
                    type={field.type || 'text'}
                    placeholder={
                      field.placeholder ||
                      (configuringItem.config_masked?.[field.key]
                        ? String(configuringItem.config_masked[field.key])
                        : 'Paste value…')
                    }
                    value={configForm[field.key] || ''}
                    onChange={(e) => setConfigForm((prev) => ({ ...prev, [field.key]: e.target.value }))}
                    className="w-full px-3 py-2 bg-zinc-50 border border-zinc-200 rounded-lg text-zinc-900 focus:outline-none focus:ring-2 focus:ring-zinc-900/10 font-mono"
                  />
                </div>
              ))}
              <p className="text-[10px] text-zinc-400">
                Leave a field blank to keep the existing value. New secrets are masked after save.
              </p>

              <div className="flex items-center justify-between p-3 bg-zinc-50 rounded-xl border border-zinc-200">
                <span className="font-semibold text-zinc-800">Integration Active</span>
                <input
                  type="checkbox"
                  checked={configEnabled}
                  onChange={() => setConfigEnabled(!configEnabled)}
                  className="w-4 h-4 rounded text-zinc-900 cursor-pointer"
                />
              </div>

              <div className="flex justify-end gap-2 pt-3 border-t border-zinc-100">
                <button
                  type="button"
                  onClick={() => setConfiguringItem(null)}
                  className="px-4 py-2 bg-zinc-100 hover:bg-zinc-200 text-zinc-700 rounded-xl font-medium transition"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={updating}
                  className="px-5 py-2 bg-zinc-900 hover:bg-zinc-800 text-white rounded-xl font-bold transition disabled:opacity-60"
                >
                  {updating ? 'Saving…' : 'Save & Integrate'}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
};
