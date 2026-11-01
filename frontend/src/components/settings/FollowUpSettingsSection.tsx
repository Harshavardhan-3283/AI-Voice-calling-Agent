import React, { useCallback, useEffect, useRef, useState } from 'react';
import {
  MessageSquare,
  RefreshCw,
  CheckCircle2,
  AlertCircle,
  FileText,
  Link2,
  MapPin,
  Type,
  Send,
} from 'lucide-react';
import { api } from '../../services/api';
import type { FollowUpSettings } from '../../types';

const DEFAULT_MESSAGE_NAME = 'Post-call brochure';
const DEFAULT_MESSAGE_TEXT =
  'Hi {{name}}, thanks for speaking with {{org}} about {{requirement}}.\nWebsite: {{website}}\nBrochure: {{brochure}}';

const TEMPLATE_VARS = [
  { key: '{{name}}', label: 'name' },
  { key: '{{org}}', label: 'org' },
  { key: '{{requirement}}', label: 'requirement' },
  { key: '{{website}}', label: 'website' },
  { key: '{{brochure}}', label: 'brochure' },
  { key: '{{maps}}', label: 'maps' },
  { key: '{{appointment}}', label: 'appointment' },
] as const;

/**
 * WhatsApp follow-up settings: content sent to leads from the platform WhatsApp number.
 */
export const FollowUpSettingsSection: React.FC = () => {
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [okMsg, setOkMsg] = useState<string | null>(null);
  const [settings, setSettings] = useState<FollowUpSettings | null>(null);

  const [messageName, setMessageName] = useState(DEFAULT_MESSAGE_NAME);
  const [messageText, setMessageText] = useState(DEFAULT_MESSAGE_TEXT);
  const [linkUrl, setLinkUrl] = useState('');
  const [address, setAddress] = useState('');

  const [testPhone, setTestPhone] = useState('');
  const [testing, setTesting] = useState(false);
  const [testMsg, setTestMsg] = useState<{ ok: boolean; text: string } | null>(null);

  const messageRef = useRef<HTMLTextAreaElement>(null);

  const applySettings = (s: FollowUpSettings) => {
    setSettings(s);
    const tpl = s.templates || {};
    setTestPhone(String(s.test_phone || ''));
    const savedName = String(tpl.message_name || '').trim();
    const savedBody = String(tpl.message_text || tpl.interested_text || '').trim();
    setMessageName(savedName || DEFAULT_MESSAGE_NAME);
    setMessageText(savedBody || DEFAULT_MESSAGE_TEXT);
    setLinkUrl(String(s.brochure_pdf_url || s.website_url || '').trim());
    setAddress(String(s.site_visit_address || s.maps_url || '').trim());
  };

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const s = await api.getFollowUpSettings();
      applySettings(s);
    } catch (err: any) {
      setError(err?.message || 'Failed to load WhatsApp settings');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  const insertVar = (token: string) => {
    const el = messageRef.current;
    if (!el) {
      setMessageText((prev) => `${prev}${token}`);
      return;
    }
    const start = el.selectionStart ?? messageText.length;
    const end = el.selectionEnd ?? start;
    const next = messageText.slice(0, start) + token + messageText.slice(end);
    setMessageText(next);
    requestAnimationFrame(() => {
      el.focus();
      const pos = start + token.length;
      el.setSelectionRange(pos, pos);
    });
  };

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    setSaving(true);
    setError(null);
    setOkMsg(null);

    const name = messageName.trim();
    const body = messageText.trim();
    const link = linkUrl.trim();
    const addr = address.trim();

    if (!name) {
      setError('Message name is required.');
      setSaving(false);
      return;
    }
    if (!body) {
      setError('Message text is required.');
      setSaving(false);
      return;
    }

    try {
      const isAddrLink = /^https?:\/\//i.test(addr);
      const payload: Record<string, unknown> = {
        enabled: true,
        preferred_channel: 'WHATSAPP',
        brochure_pdf_url: link || null,
        website_url: link || null,
        maps_url: isAddrLink ? addr : null,
        site_visit_address: addr || null,
        templates: {
          ...(settings?.templates || {}),
          message_name: name,
          message_text: body,
          interested_text: body,
        },
        test_phone: testPhone.trim() || null,
      };

      const res = await api.updateFollowUpSettings(payload as any);
      applySettings(res.settings);
      setOkMsg('WhatsApp settings saved.');
      setTimeout(() => setOkMsg(null), 3000);
    } catch (err: any) {
      setError(err?.message || 'Failed to save WhatsApp message');
    } finally {
      setSaving(false);
    }
  };

  const handleSendTest = async () => {
    const to = testPhone.trim();
    if (!to) {
      setTestMsg({ ok: false, text: 'Enter a phone number for the test message.' });
      return;
    }
    setTesting(true);
    setTestMsg(null);
    try {
      const res = await api.sendFollowUpTest({ channel: 'WHATSAPP', to_phone: to });
      const first = (res.results || [])[0];
      setTestMsg(
        res.success
          ? { ok: true, text: 'Test message sent from platform WhatsApp number.' }
          : { ok: false, text: first?.error || res.error || 'Test message failed.' }
      );
    } catch (err: any) {
      setTestMsg({ ok: false, text: err?.message || 'Test message failed.' });
    } finally {
      setTesting(false);
    }
  };

  const connected = Boolean(settings?.whatsapp?.configured);

  const inputClass =
    'w-full px-3.5 py-2.5 rounded-xl border border-zinc-200 bg-white text-sm text-zinc-900 placeholder:text-zinc-400 focus:outline-none focus:ring-1 focus:ring-zinc-900 focus:border-zinc-900 transition';

  return (
    <div className="bg-white rounded-2xl border border-zinc-200/90 shadow-xs overflow-hidden">
      <div className="px-5 py-4 border-b border-zinc-100 flex items-start justify-between gap-3">
        <div className="flex items-start gap-3">
          <div className="w-9 h-9 rounded-xl bg-emerald-50 text-emerald-700 flex items-center justify-center shrink-0">
            <MessageSquare className="w-4 h-4" />
          </div>
          <div>
            <h3 className="text-sm font-bold text-zinc-900 tracking-tight">
              WhatsApp Follow-up Message
            </h3>
            <p className="text-xs text-zinc-500 mt-0.5">
              Message content sent to leads after a call. Keep it short and clear.
            </p>
          </div>
        </div>
        <button
          type="button"
          onClick={load}
          disabled={loading}
          className="p-2 text-zinc-400 hover:text-zinc-700 hover:bg-zinc-100 rounded-lg transition disabled:opacity-50"
          title="Refresh"
        >
          <RefreshCw className={`w-3.5 h-3.5 ${loading ? 'animate-spin' : ''}`} />
        </button>
      </div>

      <form onSubmit={handleSave} className="p-5 space-y-4">
        {error && (
          <div className="px-3 py-2.5 rounded-xl border border-rose-200 bg-rose-50 text-rose-800 flex items-start gap-2 text-xs">
            <AlertCircle className="w-3.5 h-3.5 shrink-0 mt-0.5" />
            <span>{error}</span>
          </div>
        )}
        {okMsg && (
          <div className="px-3 py-2.5 rounded-xl border border-emerald-200 bg-emerald-50 text-emerald-800 flex items-start gap-2 text-xs">
            <CheckCircle2 className="w-3.5 h-3.5 shrink-0 mt-0.5" />
            <span>{okMsg}</span>
          </div>
        )}

        {loading && !settings ? (
          <div className="py-10 text-center text-xs text-zinc-400">Loading…</div>
        ) : (
          <>
            {/* Send a Test Message — matches Settings template layout */}
            <div className="rounded-xl border border-zinc-200 bg-zinc-50/60 p-4 space-y-3">
              <div className="flex items-start justify-between gap-3">
                <div>
                  <h4 className="flex items-center gap-1.5 text-xs font-bold text-zinc-900">
                    <Send className="w-3.5 h-3.5 text-zinc-400" />
                    Send a test message
                  </h4>
                  <p className="text-[11px] text-zinc-500 mt-0.5">
                    Sent from our platform WhatsApp number to verify message content and delivery.
                  </p>
                </div>
                <span
                  className={`shrink-0 px-2.5 py-1 rounded-full text-[10px] font-semibold border ${
                    connected
                      ? 'bg-emerald-50 text-emerald-800 border-emerald-200'
                      : 'bg-zinc-100 text-zinc-600 border-zinc-200'
                  }`}
                >
                  {connected ? 'SERVICE READY' : 'SERVICE OFFLINE'}
                </span>
              </div>

              <div className="flex flex-col sm:flex-row sm:items-center gap-2">
                <input
                  value={testPhone}
                  onChange={(e) => setTestPhone(e.target.value)}
                  placeholder="Test number, e.g. +91 98480 12345"
                  className={`${inputClass} sm:max-w-xs font-mono`}
                />
                <button
                  type="button"
                  onClick={handleSendTest}
                  disabled={testing || !connected}
                  title={connected ? 'Send a test message' : 'WhatsApp platform service is not configured'}
                  className="inline-flex items-center justify-center gap-1.5 px-3.5 py-2.5 rounded-xl border border-zinc-200 bg-white hover:bg-zinc-50 text-zinc-800 text-xs font-semibold transition disabled:opacity-50"
                >
                  <Send className="w-3.5 h-3.5" />
                  {testing ? 'Sending...' : 'Send test message'}
                </button>
              </div>
              {testMsg && (
                <p className={`text-[11px] ${testMsg.ok ? 'text-emerald-700' : 'text-rose-700'}`}>
                  {testMsg.text}
                </p>
              )}
            </div>

            <div className="space-y-1.5">
              <label className="flex items-center gap-1.5 text-xs font-semibold text-zinc-700">
                <Type className="w-3.5 h-3.5 text-zinc-400" />
                Message Name <span className="text-emerald-600">*</span>
              </label>
              <input
                value={messageName}
                onChange={(e) => setMessageName(e.target.value)}
                placeholder="e.g. Post-call brochure"
                className={inputClass}
                maxLength={120}
                required
              />
            </div>

            <div className="space-y-1.5">
              <label className="flex items-center gap-1.5 text-xs font-semibold text-zinc-700">
                <FileText className="w-3.5 h-3.5 text-zinc-400" />
                Message Text <span className="text-emerald-600">*</span>
              </label>
              <textarea
                ref={messageRef}
                value={messageText}
                onChange={(e) => setMessageText(e.target.value)}
                placeholder={DEFAULT_MESSAGE_TEXT}
                rows={5}
                className={`${inputClass} resize-y min-h-[120px] font-mono text-[13px]`}
                required
              />
              <div className="flex flex-wrap items-center gap-1.5">
                <span className="text-[10px] font-semibold uppercase tracking-wider text-zinc-400 mr-0.5">
                  Insert
                </span>
                {TEMPLATE_VARS.map((v) => (
                  <button
                    key={v.key}
                    type="button"
                    onClick={() => insertVar(v.key)}
                    className="px-2 py-0.5 rounded-md border border-zinc-200 bg-zinc-50 hover:bg-zinc-100 text-[10px] font-mono font-semibold text-zinc-700 transition"
                    title={`Insert ${v.key}`}
                  >
                    {v.key}
                  </button>
                ))}
              </div>
              <p className="text-[11px] text-zinc-400">
                Placeholders are filled after each call. Brochure and address links below are also attached when present.
              </p>
            </div>

            <div className="space-y-1.5">
              <label className="flex items-center gap-1.5 text-xs font-semibold text-zinc-700">
                <Link2 className="w-3.5 h-3.5 text-zinc-400" />
                Brochure / App &amp; Website Link
              </label>
              <input
                value={linkUrl}
                onChange={(e) => setLinkUrl(e.target.value)}
                placeholder="https://example.com/brochure.pdf or https://yourapp.com"
                className={inputClass}
                type="text"
                inputMode="url"
              />
            </div>

            <div className="space-y-1.5">
              <label className="flex items-center gap-1.5 text-xs font-semibold text-zinc-700">
                <MapPin className="w-3.5 h-3.5 text-zinc-400" />
                Address Link or Text
              </label>
              <input
                value={address}
                onChange={(e) => setAddress(e.target.value)}
                placeholder="Plot 42, Jubilee Hills… or https://maps.google.com/…"
                className={inputClass}
              />
            </div>

            <div className="flex items-center justify-end pt-2 border-t border-zinc-100">
              <button
                type="submit"
                disabled={saving}
                className="inline-flex items-center gap-2 px-4 py-2.5 rounded-xl bg-zinc-900 hover:bg-zinc-800 text-white text-xs font-semibold transition disabled:opacity-50"
              >
                {saving ? (
                  <>
                    <RefreshCw className="w-3.5 h-3.5 animate-spin" />
                    Saving…
                  </>
                ) : (
                  <>
                    <CheckCircle2 className="w-3.5 h-3.5" />
                    Save WhatsApp Settings
                  </>
                )}
              </button>
            </div>
          </>
        )}
      </form>
    </div>
  );
};

export default FollowUpSettingsSection;
