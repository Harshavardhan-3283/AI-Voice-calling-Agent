import React, { useCallback, useEffect, useState } from 'react';
import {
  MessageSquare,
  Send,
  RefreshCw,
  CheckCircle2,
  AlertCircle,
  ShieldCheck,
  FileText,
  MapPin,
  Globe,
  Smartphone,
} from 'lucide-react';
import { api } from '../../services/api';
import type { FollowUpMessageItem, FollowUpSettings } from '../../types';

const emptyTemplates = {
  interested_text: '',
  appointment_text: '',
  site_visit_text: '',
  wa_template_interested: '',
  wa_template_appointment: '',
  wa_template_site_visit: '',
};

export const FollowUpSettingsSection: React.FC = () => {
  const [settings, setSettings] = useState<FollowUpSettings | null>(null);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [testing, setTesting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [okMsg, setOkMsg] = useState<string | null>(null);
  const [messages, setMessages] = useState<FollowUpMessageItem[]>([]);

  // Local editable fields
  const [enabled, setEnabled] = useState(false);
  const [channel, setChannel] = useState('WHATSAPP');
  const [brochure, setBrochure] = useState('');
  const [website, setWebsite] = useState('');
  const [maps, setMaps] = useState('');
  const [siteAddress, setSiteAddress] = useState('');
  const [ruleInterested, setRuleInterested] = useState(true);
  const [ruleAppointment, setRuleAppointment] = useState(true);
  const [ruleSiteVisit, setRuleSiteVisit] = useState(true);
  const [requireConsent, setRequireConsent] = useState(true);
  const [templates, setTemplates] = useState<Record<string, string>>(emptyTemplates);
  const [waPhoneId, setWaPhoneId] = useState('');
  const [waWabaId, setWaWabaId] = useState('');
  const [waToken, setWaToken] = useState('');
  const [smsProvider, setSmsProvider] = useState('MSG91');
  const [smsSender, setSmsSender] = useState('');
  const [smsAuthKey, setSmsAuthKey] = useState('');
  const [twilioSid, setTwilioSid] = useState('');
  const [twilioToken, setTwilioToken] = useState('');
  const [testPhone, setTestPhone] = useState('');
  const [testChannel, setTestChannel] = useState('WHATSAPP');

  const applySettings = (s: FollowUpSettings) => {
    setSettings(s);
    setEnabled(!!s.enabled);
    setChannel(s.preferred_channel || 'WHATSAPP');
    setBrochure(s.brochure_pdf_url || '');
    setWebsite(s.website_url || '');
    setMaps(s.maps_url || '');
    setSiteAddress(s.site_visit_address || '');
    setRuleInterested(!!s.rule_interested_send_brochure);
    setRuleAppointment(!!s.rule_appointment_send_confirmation);
    setRuleSiteVisit(!!s.rule_site_visit_send_location);
    setRequireConsent(!!s.require_messaging_consent);
    setTemplates({ ...emptyTemplates, ...(s.templates || {}) });
    setWaPhoneId(s.whatsapp?.phone_number_id || '');
    setWaWabaId(s.whatsapp?.business_account_id || '');
    setSmsProvider(s.sms?.provider || 'MSG91');
    setSmsSender(s.sms?.sender_id || '');
    setTestPhone(s.test_phone || '');
  };

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [s, hist] = await Promise.all([
        api.getFollowUpSettings(),
        api.getFollowUpMessages(40).catch(() => []),
      ]);
      applySettings(s);
      setMessages(Array.isArray(hist) ? hist : []);
    } catch (err: any) {
      setError(err?.message || 'Failed to load follow-up settings');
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
    try {
      const payload: any = {
        enabled,
        preferred_channel: channel,
        brochure_pdf_url: brochure || null,
        website_url: website || null,
        maps_url: maps || null,
        site_visit_address: siteAddress || null,
        rule_interested_send_brochure: ruleInterested,
        rule_appointment_send_confirmation: ruleAppointment,
        rule_site_visit_send_location: ruleSiteVisit,
        require_messaging_consent: requireConsent,
        templates,
        whatsapp_phone_number_id: waPhoneId || null,
        whatsapp_business_account_id: waWabaId || null,
        sms_provider: smsProvider,
        sms_sender_id: smsSender || null,
        test_phone: testPhone || null,
      };
      if (waToken.trim()) payload.whatsapp_access_token = waToken.trim();
      if (smsAuthKey.trim()) payload.sms_auth_key = smsAuthKey.trim();
      if (twilioSid.trim()) payload.twilio_account_sid = twilioSid.trim();
      if (twilioToken.trim()) payload.twilio_auth_token = twilioToken.trim();

      const res = await api.updateFollowUpSettings(payload);
      applySettings(res.settings);
      setWaToken('');
      setSmsAuthKey('');
      setTwilioToken('');
      setOkMsg(res.message || 'Follow-up settings saved');
    } catch (err: any) {
      setError(err?.message || 'Save failed');
    } finally {
      setSaving(false);
    }
  };

  const handleTest = async () => {
    setTesting(true);
    setError(null);
    setOkMsg(null);
    try {
      const res = await api.sendFollowUpTest({
        channel: testChannel,
        to_phone: testPhone || undefined,
        include_pdf: true,
      });
      const lines = (res.results || [])
        .map((r: any) => `${r.channel}: ${r.status}${r.error ? ` (${r.error})` : ''}`)
        .join(' · ');
      setOkMsg(res.success ? `Test sent — ${lines}` : `Test incomplete — ${lines || res.error}`);
      const hist = await api.getFollowUpMessages(40);
      setMessages(hist);
    } catch (err: any) {
      setError(err?.message || 'Test send failed');
    } finally {
      setTesting(false);
    }
  };

  const statusTone = (status: string) => {
    const s = (status || '').toUpperCase();
    if (s === 'DELIVERED' || s === 'READ') return 'bg-emerald-50 text-emerald-800 border-emerald-200';
    if (s === 'SENT') return 'bg-sky-50 text-sky-800 border-sky-200';
    if (s === 'FAILED') return 'bg-rose-50 text-rose-800 border-rose-200';
    if (s === 'SKIPPED') return 'bg-zinc-50 text-zinc-600 border-zinc-200';
    return 'bg-amber-50 text-amber-800 border-amber-200';
  };

  return (
    <div className="bg-white rounded-2xl border border-zinc-200/80 shadow-subtle overflow-hidden">
      <div className="px-5 py-4 border-b border-zinc-100 flex items-start justify-between gap-3">
        <div>
          <h3 className="text-sm font-bold text-zinc-900 flex items-center gap-2">
            <MessageSquare className="w-4 h-4 text-emerald-600" />
            Post-Call Follow-up
          </h3>
          <p className="text-[11px] text-zinc-500 mt-0.5 max-w-xl">
            Automatically send WhatsApp / SMS after AI calls — brochure, website, maps, and appointment
            details. Credentials stay on the server.
          </p>
        </div>
        <button
          type="button"
          onClick={load}
          disabled={loading}
          className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg bg-zinc-100 hover:bg-zinc-200 text-zinc-700 text-[11px] font-semibold"
        >
          <RefreshCw className={`w-3 h-3 ${loading ? 'animate-spin' : ''}`} />
          Refresh
        </button>
      </div>

      <form onSubmit={handleSave} className="p-5 space-y-5">
        {error && (
          <div className="px-3 py-2 rounded-xl border border-rose-200 bg-rose-50 text-rose-800 text-[11px] flex items-center gap-2">
            <AlertCircle className="w-3.5 h-3.5 shrink-0" />
            {error}
          </div>
        )}
        {okMsg && (
          <div className="px-3 py-2 rounded-xl border border-emerald-200 bg-emerald-50 text-emerald-900 text-[11px] flex items-center gap-2">
            <CheckCircle2 className="w-3.5 h-3.5 shrink-0" />
            {okMsg}
          </div>
        )}

        {loading && !settings ? (
          <p className="text-xs text-zinc-400">Loading follow-up settings…</p>
        ) : (
          <>
            {/* Master toggle + channel */}
            <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 p-3 rounded-xl bg-zinc-50 border border-zinc-200">
              <label className="flex items-center gap-2 text-xs font-semibold text-zinc-800 cursor-pointer">
                <input
                  type="checkbox"
                  checked={enabled}
                  onChange={(e) => setEnabled(e.target.checked)}
                  className="rounded"
                />
                Enable automatic post-call follow-up
              </label>
              <div className="flex items-center gap-2 text-xs">
                <span className="text-zinc-500 font-medium">Channel</span>
                <select
                  value={channel}
                  onChange={(e) => setChannel(e.target.value)}
                  className="px-2.5 py-1.5 rounded-lg border border-zinc-200 bg-white text-zinc-900 font-semibold"
                >
                  <option value="WHATSAPP">WhatsApp</option>
                  <option value="SMS">SMS</option>
                  <option value="BOTH">Both</option>
                </select>
              </div>
            </div>

            {/* Content */}
            <div className="space-y-3">
              <p className="text-[10px] font-semibold uppercase tracking-wider text-zinc-400">
                Business content
              </p>
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 text-xs">
                <label className="block sm:col-span-2">
                  <span className="flex items-center gap-1 text-zinc-600 font-semibold mb-1">
                    <FileText className="w-3 h-3" /> Brochure PDF URL (Firebase Storage / HTTPS)
                  </span>
                  <input
                    value={brochure}
                    onChange={(e) => setBrochure(e.target.value)}
                    placeholder="https://…/brochure.pdf"
                    className="w-full px-3 py-2 rounded-xl border border-zinc-200 bg-zinc-50 font-mono text-[11px]"
                  />
                </label>
                <label className="block">
                  <span className="flex items-center gap-1 text-zinc-600 font-semibold mb-1">
                    <Globe className="w-3 h-3" /> Website URL
                  </span>
                  <input
                    value={website}
                    onChange={(e) => setWebsite(e.target.value)}
                    placeholder="https://yourbusiness.com"
                    className="w-full px-3 py-2 rounded-xl border border-zinc-200 bg-zinc-50"
                  />
                </label>
                <label className="block">
                  <span className="flex items-center gap-1 text-zinc-600 font-semibold mb-1">
                    <MapPin className="w-3 h-3" /> Google Maps / site-visit link
                  </span>
                  <input
                    value={maps}
                    onChange={(e) => setMaps(e.target.value)}
                    placeholder="https://maps.google.com/?q=…"
                    className="w-full px-3 py-2 rounded-xl border border-zinc-200 bg-zinc-50"
                  />
                </label>
                <label className="block sm:col-span-2">
                  <span className="text-zinc-600 font-semibold mb-1 block">Site-visit address (text)</span>
                  <input
                    value={siteAddress}
                    onChange={(e) => setSiteAddress(e.target.value)}
                    placeholder="Office / project address"
                    className="w-full px-3 py-2 rounded-xl border border-zinc-200 bg-zinc-50"
                  />
                </label>
              </div>
            </div>

            {/* Rules */}
            <div className="space-y-2">
              <p className="text-[10px] font-semibold uppercase tracking-wider text-zinc-400">
                Automatic rules
              </p>
              <label className="flex items-start gap-2 text-xs text-zinc-800">
                <input type="checkbox" checked={ruleInterested} onChange={(e) => setRuleInterested(e.target.checked)} className="mt-0.5" />
                Send brochure + website after an interested / qualified call
              </label>
              <label className="flex items-start gap-2 text-xs text-zinc-800">
                <input type="checkbox" checked={ruleAppointment} onChange={(e) => setRuleAppointment(e.target.checked)} className="mt-0.5" />
                Send appointment confirmation + location when booked
              </label>
              <label className="flex items-start gap-2 text-xs text-zinc-800">
                <input type="checkbox" checked={ruleSiteVisit} onChange={(e) => setRuleSiteVisit(e.target.checked)} className="mt-0.5" />
                Send site-visit address when a site visit is arranged
              </label>
              <label className="flex items-start gap-2 text-xs text-zinc-800">
                <input type="checkbox" checked={requireConsent} onChange={(e) => setRequireConsent(e.target.checked)} className="mt-0.5" />
                Require lead messaging consent (opt-in) before sending
              </label>
            </div>

            {/* Templates */}
            <div className="space-y-2">
              <p className="text-[10px] font-semibold uppercase tracking-wider text-zinc-400">
                Message templates
              </p>
              <p className="text-[10px] text-zinc-400">
                Placeholders: {'{{name}}'}, {'{{org}}'}, {'{{requirement}}'}, {'{{appointment}}'},{' '}
                {'{{brochure}}'}, {'{{website}}'}, {'{{maps}}'}
              </p>
              {(
                [
                  ['interested_text', 'Interested lead message'],
                  ['appointment_text', 'Appointment confirmation'],
                  ['site_visit_text', 'Site-visit message'],
                  ['wa_template_interested', 'WhatsApp approved template name (interested)'],
                  ['wa_template_appointment', 'WhatsApp approved template name (appointment)'],
                  ['wa_template_site_visit', 'WhatsApp approved template name (site visit)'],
                ] as const
              ).map(([key, label]) => (
                <label key={key} className="block text-xs">
                  <span className="font-semibold text-zinc-700 mb-1 block">{label}</span>
                  <textarea
                    rows={key.startsWith('wa_') ? 1 : 3}
                    value={templates[key] || ''}
                    onChange={(e) => setTemplates((t) => ({ ...t, [key]: e.target.value }))}
                    className="w-full px-3 py-2 rounded-xl border border-zinc-200 bg-zinc-50 font-mono text-[11px]"
                  />
                </label>
              ))}
            </div>

            {/* WhatsApp connection */}
            <div className="space-y-2 p-3 rounded-xl border border-zinc-200 bg-zinc-50/80">
              <div className="flex items-center justify-between">
                <p className="text-xs font-bold text-zinc-900 flex items-center gap-1.5">
                  <Smartphone className="w-3.5 h-3.5 text-emerald-600" />
                  WhatsApp Business Cloud API
                </p>
                <span
                  className={`text-[10px] px-2 py-0.5 rounded-full border font-semibold ${
                    settings?.whatsapp?.configured
                      ? 'bg-emerald-50 text-emerald-800 border-emerald-200'
                      : 'bg-amber-50 text-amber-800 border-amber-200'
                  }`}
                >
                  {settings?.whatsapp?.configured ? 'Connected' : 'Not connected'}
                </span>
              </div>
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-2 text-xs">
                <label className="block">
                  <span className="text-zinc-600 font-semibold mb-1 block">Phone Number ID</span>
                  <input
                    value={waPhoneId}
                    onChange={(e) => setWaPhoneId(e.target.value)}
                    className="w-full px-3 py-2 rounded-xl border border-zinc-200 bg-white font-mono text-[11px]"
                  />
                </label>
                <label className="block">
                  <span className="text-zinc-600 font-semibold mb-1 block">WABA ID (optional)</span>
                  <input
                    value={waWabaId}
                    onChange={(e) => setWaWabaId(e.target.value)}
                    className="w-full px-3 py-2 rounded-xl border border-zinc-200 bg-white font-mono text-[11px]"
                  />
                </label>
                <label className="block sm:col-span-2">
                  <span className="text-zinc-600 font-semibold mb-1 block flex items-center gap-1">
                    <ShieldCheck className="w-3 h-3" />
                    Access token (write-only
                    {settings?.whatsapp?.access_token_masked
                      ? ` · saved ${settings.whatsapp.access_token_masked}`
                      : ''}
                    )
                  </span>
                  <input
                    type="password"
                    value={waToken}
                    onChange={(e) => setWaToken(e.target.value)}
                    placeholder="Paste new token to rotate…"
                    className="w-full px-3 py-2 rounded-xl border border-zinc-200 bg-white font-mono text-[11px]"
                  />
                </label>
              </div>
            </div>

            {/* SMS connection */}
            <div className="space-y-2 p-3 rounded-xl border border-zinc-200 bg-zinc-50/80">
              <div className="flex items-center justify-between">
                <p className="text-xs font-bold text-zinc-900">SMS provider</p>
                <span
                  className={`text-[10px] px-2 py-0.5 rounded-full border font-semibold ${
                    settings?.sms?.configured
                      ? 'bg-emerald-50 text-emerald-800 border-emerald-200'
                      : 'bg-amber-50 text-amber-800 border-amber-200'
                  }`}
                >
                  {settings?.sms?.configured ? 'Connected' : 'Not connected'}
                </span>
              </div>
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-2 text-xs">
                <label className="block">
                  <span className="text-zinc-600 font-semibold mb-1 block">Provider</span>
                  <select
                    value={smsProvider}
                    onChange={(e) => setSmsProvider(e.target.value)}
                    className="w-full px-3 py-2 rounded-xl border border-zinc-200 bg-white"
                  >
                    <option value="MSG91">MSG91 (India / DLT)</option>
                    <option value="TWILIO">Twilio</option>
                  </select>
                </label>
                <label className="block">
                  <span className="text-zinc-600 font-semibold mb-1 block">Sender ID / From</span>
                  <input
                    value={smsSender}
                    onChange={(e) => setSmsSender(e.target.value)}
                    placeholder={smsProvider === 'TWILIO' ? '+1…' : 'KARNIP'}
                    className="w-full px-3 py-2 rounded-xl border border-zinc-200 bg-white font-mono text-[11px]"
                  />
                </label>
                {smsProvider === 'MSG91' ? (
                  <label className="block sm:col-span-2">
                    <span className="text-zinc-600 font-semibold mb-1 block">
                      MSG91 Auth Key (write-only
                      {settings?.sms?.auth_key_masked ? ` · ${settings.sms.auth_key_masked}` : ''})
                    </span>
                    <input
                      type="password"
                      value={smsAuthKey}
                      onChange={(e) => setSmsAuthKey(e.target.value)}
                      placeholder="Paste auth key…"
                      className="w-full px-3 py-2 rounded-xl border border-zinc-200 bg-white font-mono text-[11px]"
                    />
                  </label>
                ) : (
                  <>
                    <label className="block">
                      <span className="text-zinc-600 font-semibold mb-1 block">Twilio Account SID</span>
                      <input
                        value={twilioSid}
                        onChange={(e) => setTwilioSid(e.target.value)}
                        className="w-full px-3 py-2 rounded-xl border border-zinc-200 bg-white font-mono text-[11px]"
                      />
                    </label>
                    <label className="block">
                      <span className="text-zinc-600 font-semibold mb-1 block">Twilio Auth Token</span>
                      <input
                        type="password"
                        value={twilioToken}
                        onChange={(e) => setTwilioToken(e.target.value)}
                        className="w-full px-3 py-2 rounded-xl border border-zinc-200 bg-white font-mono text-[11px]"
                      />
                    </label>
                  </>
                )}
              </div>
              <p className="text-[10px] text-zinc-400">
                SMS sends text + links only (no PDF attachments). For India, use DLT-approved templates and
                registered sender IDs.
              </p>
            </div>

            {/* Test */}
            <div className="flex flex-col sm:flex-row sm:items-end gap-2 p-3 rounded-xl border border-dashed border-zinc-300">
              <label className="block flex-1 text-xs">
                <span className="font-semibold text-zinc-700 mb-1 block">Test phone (+91…)</span>
                <input
                  value={testPhone}
                  onChange={(e) => setTestPhone(e.target.value)}
                  placeholder="+9198XXXXXXXX"
                  className="w-full px-3 py-2 rounded-xl border border-zinc-200 bg-white"
                />
              </label>
              <select
                value={testChannel}
                onChange={(e) => setTestChannel(e.target.value)}
                className="px-3 py-2 rounded-xl border border-zinc-200 bg-white text-xs font-semibold"
              >
                <option value="WHATSAPP">WhatsApp</option>
                <option value="SMS">SMS</option>
                <option value="BOTH">Both</option>
              </select>
              <button
                type="button"
                onClick={handleTest}
                disabled={testing}
                className="inline-flex items-center justify-center gap-1.5 px-4 py-2 rounded-xl bg-emerald-600 hover:bg-emerald-700 text-white text-xs font-semibold disabled:opacity-50"
              >
                <Send className="w-3.5 h-3.5" />
                {testing ? 'Sending…' : 'Send test'}
              </button>
            </div>

            <button
              type="submit"
              disabled={saving}
              className="px-4 py-2.5 rounded-xl bg-zinc-900 hover:bg-zinc-800 text-white text-xs font-semibold transition disabled:opacity-50"
            >
              {saving ? 'Saving…' : 'Save follow-up settings'}
            </button>
          </>
        )}
      </form>

      {/* History */}
      <div className="border-t border-zinc-100 px-5 py-4">
        <h4 className="text-xs font-bold text-zinc-900 mb-2">Message history & delivery status</h4>
        {messages.length === 0 ? (
          <p className="text-[11px] text-zinc-400">No follow-up messages yet.</p>
        ) : (
          <div className="overflow-x-auto rounded-xl border border-zinc-200">
            <table className="w-full text-[11px] text-left">
              <thead className="bg-zinc-50 text-zinc-500 uppercase tracking-wider">
                <tr>
                  <th className="px-3 py-2 font-semibold">When</th>
                  <th className="px-3 py-2 font-semibold">Channel</th>
                  <th className="px-3 py-2 font-semibold">Rule</th>
                  <th className="px-3 py-2 font-semibold">To</th>
                  <th className="px-3 py-2 font-semibold">Status</th>
                </tr>
              </thead>
              <tbody>
                {messages.map((m) => (
                  <tr key={m.id} className="border-t border-zinc-100 align-top">
                    <td className="px-3 py-2 text-zinc-600 whitespace-nowrap">
                      {m.created_at ? new Date(m.created_at).toLocaleString() : '—'}
                    </td>
                    <td className="px-3 py-2 font-medium text-zinc-800">{m.channel}</td>
                    <td className="px-3 py-2 text-zinc-600">{m.rule_type}</td>
                    <td className="px-3 py-2 font-mono text-zinc-800">{m.to_phone}</td>
                    <td className="px-3 py-2">
                      <span className={`inline-flex px-2 py-0.5 rounded-full border font-semibold ${statusTone(m.status)}`}>
                        {m.status}
                      </span>
                      {m.error_detail && (
                        <p className="text-rose-600 mt-1 max-w-[220px]">{m.error_detail}</p>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
};
