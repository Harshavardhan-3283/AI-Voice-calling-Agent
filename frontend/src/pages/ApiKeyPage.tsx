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
} from 'lucide-react';
import { api } from '../services/api';
import { getAuthUser } from '../services/authContext';
import { canUseWebsiteIntegrations } from '../services/platformAccess';

/**
 * Client API Key page — authoritative source is Organization.api_key on the server.
 * localStorage is never used as the source of truth.
 */
export const ApiKeyPage: React.FC = () => {
  const [apiKey, setApiKey] = useState<string>('');
  const [orgName, setOrgName] = useState<string>('');
  const [endpoint, setEndpoint] = useState('http://localhost:8000/api/v1/applications/submit');
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [masked, setMasked] = useState(true);
  const [copied, setCopied] = useState(false);
  const [rotating, setRotating] = useState(false);
  const [guides, setGuides] = useState<Record<string, string>>({});
  const allowed = canUseWebsiteIntegrations(getAuthUser());

  const load = async () => {
    if (!allowed) {
      setLoading(false);
      setError('Website form / API key integrations are not included in your subscription plan.');
      return;
    }
    setLoading(true);
    setError(null);
    try {
      const info = await api.getApiKeyInfo();
      setApiKey(info.api_key);
      setOrgName(info.organization_name);
      setGuides(info.integration_guides || {});
      // Prefer relative path for same-origin proxy
      setEndpoint('/api/v1/applications/submit');
    } catch (err: any) {
      setError(err?.message || 'Failed to load API key');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    load();
  }, [allowed]);

  const handleCopy = async () => {
    try {
      await navigator.clipboard.writeText(apiKey);
      setCopied(true);
      setTimeout(() => setCopied(false), 1500);
    } catch {
      /* ignore */
    }
  };

  const handleRotate = async () => {
    if (!confirm('Rotate API key? The previous key will stop working immediately.')) return;
    setRotating(true);
    setError(null);
    try {
      const res = await api.regenerateApiKey();
      setApiKey(res.api_key);
      setMasked(false);
    } catch (err: any) {
      setError(err?.message || 'Failed to rotate key');
    } finally {
      setRotating(false);
    }
  };

  const displayKey = masked
    ? apiKey
      ? `${apiKey.slice(0, 12)}${'•'.repeat(16)}${apiKey.slice(-4)}`
      : '—'
    : apiKey || '—';

  return (
    <div className="space-y-6 pb-12 max-w-3xl">
      <div className="bg-white p-5 rounded-2xl border border-zinc-200/80 shadow-subtle">
        <h2 className="text-xl font-bold text-zinc-950 tracking-tight flex items-center gap-2">
          <Key className="w-5 h-5 text-emerald-600" />
          API Key
        </h2>
        <p className="text-xs text-zinc-500 mt-0.5">
          Website form integration key for {orgName || 'your organization'}. Authenticate requests with{' '}
          <code className="text-[11px] bg-zinc-100 px-1 rounded">X-API-Key</code>.
        </p>
      </div>

      {error && (
        <div className="px-3 py-2 rounded-xl border border-rose-200 bg-rose-50 text-rose-800 text-xs flex items-center gap-2">
          <AlertCircle className="w-3.5 h-3.5" />
          {error}
        </div>
      )}

      <div className="bg-white rounded-2xl border border-zinc-200/80 p-5 space-y-4">
        <div className="flex items-center gap-2 text-[11px] text-emerald-800">
          <ShieldCheck className="w-3.5 h-3.5" />
          Server-issued key — not stored in browser localStorage
        </div>

        {loading ? (
          <p className="text-xs text-zinc-400">Loading…</p>
        ) : (
          <>
            <div>
              <p className="text-[10px] uppercase tracking-wider text-zinc-400 font-semibold mb-1">
                Active production key
              </p>
              <div className="flex flex-wrap items-center gap-2">
                <code className="flex-1 min-w-0 px-3 py-2.5 rounded-xl bg-zinc-50 border border-zinc-200 font-mono text-xs break-all">
                  {displayKey}
                </code>
                <button
                  type="button"
                  onClick={() => setMasked(!masked)}
                  className="p-2 rounded-lg bg-zinc-100 hover:bg-zinc-200"
                  title={masked ? 'Show' : 'Hide'}
                >
                  {masked ? <Eye className="w-4 h-4" /> : <EyeOff className="w-4 h-4" />}
                </button>
                <button
                  type="button"
                  onClick={handleCopy}
                  className="p-2 rounded-lg bg-zinc-100 hover:bg-zinc-200"
                >
                  {copied ? <Check className="w-4 h-4 text-emerald-600" /> : <Copy className="w-4 h-4" />}
                </button>
                <button
                  type="button"
                  onClick={handleRotate}
                  disabled={rotating}
                  className="inline-flex items-center gap-1.5 px-3 py-2 rounded-xl bg-zinc-900 text-white text-xs font-semibold disabled:opacity-50"
                >
                  <RefreshCw className={`w-3.5 h-3.5 ${rotating ? 'animate-spin' : ''}`} />
                  Rotate
                </button>
              </div>
            </div>

            <div>
              <p className="text-[10px] uppercase tracking-wider text-zinc-400 font-semibold mb-1">
                Submit endpoint
              </p>
              <code className="block px-3 py-2 rounded-xl bg-zinc-900 text-emerald-300 font-mono text-[11px]">
                POST {endpoint}
              </code>
            </div>

            {guides.curl && (
              <div>
                <p className="text-[10px] uppercase tracking-wider text-zinc-400 font-semibold mb-1">
                  cURL example
                </p>
                <pre className="px-3 py-2 rounded-xl bg-zinc-50 border border-zinc-200 text-[10px] overflow-x-auto whitespace-pre-wrap">
                  {guides.curl}
                </pre>
              </div>
            )}
          </>
        )}
      </div>
    </div>
  );
};
