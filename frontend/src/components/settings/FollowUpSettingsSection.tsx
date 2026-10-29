import React, { useCallback, useEffect, useState } from 'react';
import {
  MessageSquare,
  RefreshCw,
  CheckCircle2,
  AlertCircle,
  FileText,
  Link2,
  MapPin,
  Type,
} from 'lucide-react';
import { api } from '../../services/api';
import type { FollowUpSettings } from '../../types';

/**
 * Simplified WhatsApp follow-up content editor.
 * Only client-facing message fields — credentials & trigger rules stay server/admin-side.
 */
export const FollowUpSettingsSection: React.FC = () => {
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [okMsg, setOkMsg] = useState<string | null>(null);
  const [settings, setSettings] = useState<FollowUpSettings | null>(null);

  const [messageName, setMessageName] = useState('');
  const [messageText, setMessageText] = useState('');
  const [linkUrl, setLinkUrl] = useState('');
  const [address, setAddress] = useState('');

  const applySettings = (s: FollowUpSettings) => {
    setSettings(s);
    const tpl = s.templates || {};
    setMessageName(String(tpl.message_name || tpl.wa_template_interested || '').trim());
    setMessageText(
      String(tpl.message_text || tpl.interested_text || '').trim()
    );
    setLinkUrl(
      String(s.brochure_pdf_url || s.website_url || '').trim()
    );
    setAddress(
      String(s.site_visit_address || s.maps_url || '').trim()
    );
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
      };

      const res = await api.updateFollowUpSettings(payload as any);
      applySettings(res.settings);
      setOkMsg('WhatsApp message saved.');
      setTimeout(() => setOkMsg(null), 3000);
    } catch (err: any) {
      setError(err?.message || 'Failed to save WhatsApp message');
    } finally {
      setSaving(false);
    }
  };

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
                value={messageText}
                onChange={(e) => setMessageText(e.target.value)}
                placeholder="Write the WhatsApp message customers will receive after the call…"
                rows={5}
                className={`${inputClass} resize-y min-h-[120px]`}
                required
              />
              <p className="text-[11px] text-zinc-400">
                You can mention the brochure and address in the text; links below are attached automatically when present.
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
                    Save WhatsApp Message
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
