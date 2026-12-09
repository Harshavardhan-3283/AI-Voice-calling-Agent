import React, { useState, useEffect } from 'react';
import {
  Key,
  Copy,
  Check,
  RefreshCw,
  Eye,
  EyeOff,
  CheckCircle2,
  Building2,
  AlertCircle,
} from 'lucide-react';
import { api } from '../services/api';

interface FormsPageProps {
  onSelectCall?: (call: any) => void;
  onNavigateToCalls?: () => void;
}

export const FormsPage: React.FC<FormsPageProps> = () => {
  const [apiKeyInfo, setApiKeyInfo] = useState<{
    api_key: string;
    endpoint_url: string;
    organization_name: string;
  } | null>(null);

  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [activeCodeTab, setActiveCodeTab] = useState<'html' | 'js' | 'curl'>('html');
  const [copiedKey, setCopiedKey] = useState(false);
  const [copiedEndpoint, setCopiedEndpoint] = useState(false);
  const [copiedCode, setCopiedCode] = useState(false);
  const [isKeyVisible, setIsKeyVisible] = useState(false);

  const loadApiKeyData = async () => {
    try {
      setLoading(true);
      setError(null);
      const keyData = await api.getApiKeyInfo();
      if (!keyData?.api_key) {
        setApiKeyInfo(null);
        setError('No API key assigned for this client yet.');
        return;
      }
      setApiKeyInfo({
        api_key: keyData.api_key,
        endpoint_url: keyData.endpoint_url || `${window.location.origin}/api/v1/applications/submit`,
        organization_name: keyData.organization_name || 'Your organization',
      });
    } catch (e: any) {
      setApiKeyInfo(null);
      setError(e?.message || 'Failed to load API key from server');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadApiKeyData();
  }, []);

  const handleCopyKey = () => {
    if (!apiKeyInfo?.api_key) return;
    navigator.clipboard.writeText(apiKeyInfo.api_key);
    setCopiedKey(true);
    setTimeout(() => setCopiedKey(false), 2000);
  };

  const handleCopyEndpoint = () => {
    if (!apiKeyInfo?.endpoint_url) return;
    navigator.clipboard.writeText(apiKeyInfo.endpoint_url);
    setCopiedEndpoint(true);
    setTimeout(() => setCopiedEndpoint(false), 2000);
  };

  const maskedKey = apiKeyInfo?.api_key
    ? `${apiKeyInfo.api_key.slice(0, 12)}${'•'.repeat(Math.max(8, apiKeyInfo.api_key.length - 16))}${apiKeyInfo.api_key.slice(-4)}`
    : '';

  const htmlSnippet = apiKeyInfo
    ? `<!-- ${apiKeyInfo.organization_name} website form -->
<form action="${apiKeyInfo.endpoint_url}" method="POST">
  <input type="hidden" name="api_key" value="${apiKeyInfo.api_key}" />
  <input type="text" name="customer_name" required />
  <input type="tel" name="phone" required />
  <button type="submit">Submit</button>
</form>`
    : '';

  const jsSnippet = apiKeyInfo
    ? `fetch('${apiKeyInfo.endpoint_url}', {
  method: 'POST',
  headers: {
    'Content-Type': 'application/json',
    'X-API-Key': '${apiKeyInfo.api_key}'
  },
  body: JSON.stringify({
    customer_name: 'Lead Name',
    phone: '+919876543210',
    form_name: 'Website Contact',
    auto_call: true
  })
});`
    : '';

  const curlSnippet = apiKeyInfo
    ? `curl -X POST "${apiKeyInfo.endpoint_url}" \\
  -H "Content-Type: application/json" \\
  -H "X-API-Key: ${apiKeyInfo.api_key}" \\
  -d '{"customer_name":"Lead Name","phone":"+919876543210","form_name":"Website Contact","auto_call":true}'`
    : '';

  const codeMap = {
    html: htmlSnippet,
    js: jsSnippet,
    curl: curlSnippet,
  };

  if (loading) {
    return (
      <div className="py-20 text-center text-zinc-400 text-xs">
        <RefreshCw className="w-6 h-6 animate-spin mx-auto mb-2" />
        Loading API key…
      </div>
    );
  }

  return (
    <div className="space-y-6 max-w-4xl">
      <div className="flex flex-col sm:flex-row sm:items-start sm:justify-between gap-3">
        <div>
          <div className="flex items-center gap-2 mb-1">
            <span className="px-2.5 py-0.5 rounded-full text-[10px] font-semibold uppercase tracking-wider bg-emerald-50 text-emerald-800 border border-emerald-200">
              Website Forms
            </span>
          </div>
          <h1 className="text-xl font-bold text-[#111113] tracking-tight">Form integration</h1>
          <p className="text-xs text-[#716a65] mt-0.5">
            Server-issued API key for your organization only — no mock or shared keys.
          </p>
        </div>
      </div>

      {error && (
        <div className="px-3 py-2 rounded-xl bg-rose-50 border border-rose-200 text-rose-700 text-xs flex items-center gap-2">
          <AlertCircle className="w-3.5 h-3.5" />
          {error}
        </div>
      )}

      {apiKeyInfo && (
        <>
          <div className="bg-[#fdfaf7] p-6 rounded-3xl border border-[#e6d8ce] shadow-xs space-y-4">
            <div className="flex items-center gap-2 text-sm font-bold text-[#111113]">
              <Building2 className="w-4 h-4" />
              {apiKeyInfo.organization_name}
            </div>
            <div>
              <div className="text-[10px] uppercase tracking-wider text-[#716a65] font-semibold mb-1 flex items-center gap-1">
                <Key className="w-3 h-3" /> API Key
              </div>
              <div className="flex items-center gap-2">
                <code className="flex-1 px-3.5 py-2 rounded-xl bg-[#f4ebe3]/60 border border-[#e6d8ce] text-xs font-mono text-[#111113] truncate">
                  {isKeyVisible ? apiKeyInfo.api_key : maskedKey}
                </code>
                <button
                  type="button"
                  onClick={() => setIsKeyVisible((v) => !v)}
                  className="p-2 rounded-full border border-[#e6d8ce] bg-[#fdfaf7] text-[#716a65] hover:bg-[#f4ebe3] hover:text-[#111113] shadow-2xs cursor-pointer"
                >
                  {isKeyVisible ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
                </button>
                <button
                  type="button"
                  onClick={handleCopyKey}
                  className="p-2 rounded-full border border-[#e6d8ce] bg-[#fdfaf7] text-[#716a65] hover:bg-[#f4ebe3] hover:text-[#111113] shadow-2xs cursor-pointer"
                >
                  {copiedKey ? <Check className="w-4 h-4 text-emerald-600" /> : <Copy className="w-4 h-4" />}
                </button>
              </div>
            </div>
            <div>
              <div className="text-[10px] uppercase tracking-wider text-[#716a65] font-semibold mb-1">
                Submit endpoint
              </div>
              <div className="flex items-center gap-2">
                <code className="flex-1 px-3.5 py-2 rounded-xl bg-[#f4ebe3]/60 border border-[#e6d8ce] text-xs font-mono text-[#111113] truncate">
                  {apiKeyInfo.endpoint_url}
                </code>
                <button
                  type="button"
                  onClick={handleCopyEndpoint}
                  className="p-2 rounded-full border border-[#e6d8ce] bg-[#fdfaf7] text-[#716a65] hover:bg-[#f4ebe3] hover:text-[#111113] shadow-2xs cursor-pointer"
                >
                  {copiedEndpoint ? <Check className="w-4 h-4 text-emerald-600" /> : <Copy className="w-4 h-4" />}
                </button>
              </div>
            </div>
          </div>

          <div className="bg-white p-5 rounded-2xl border border-zinc-200">
            <div className="flex gap-2 mb-3">
              {(['html', 'js', 'curl'] as const).map((tab) => (
                <button
                  key={tab}
                  type="button"
                  onClick={() => setActiveCodeTab(tab)}
                  className={`px-3 py-1.5 rounded-lg text-xs font-semibold ${
                    activeCodeTab === tab ? 'bg-zinc-900 text-white' : 'bg-zinc-100 text-[#716a65]'
                  }`}
                >
                  {tab.toUpperCase()}
                </button>
              ))}
            </div>
            <pre className="text-[11px] font-mono bg-zinc-950 text-zinc-100 p-4 rounded-xl overflow-x-auto whitespace-pre-wrap">
              {codeMap[activeCodeTab]}
            </pre>
            <button
              type="button"
              onClick={() => {
                navigator.clipboard.writeText(codeMap[activeCodeTab]);
                setCopiedCode(true);
                setTimeout(() => setCopiedCode(false), 2000);
              }}
              className="mt-3 inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-zinc-200 text-xs font-medium"
            >
              {copiedCode ? <CheckCircle2 className="w-3.5 h-3.5 text-emerald-600" /> : <Copy className="w-3.5 h-3.5" />}
              Copy snippet
            </button>
          </div>
        </>
      )}
    </div>
  );
};
