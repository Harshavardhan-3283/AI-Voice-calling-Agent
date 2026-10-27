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

const defaultTemplates = {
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

  // Local editable fields (WhatsApp-only)
  const [enabled, setEnabled] = useState(false);
  const [brochure, setBrochure] = useState('');
  const [website, setWebsite] = useState('');
  const [maps, setMaps] = useState('');
  const [siteAddress, setSiteAddress] = useState('');
  const [ruleInterested, setRuleInterested] = useState(true);
  const [ruleAppointment, setRuleAppointment] = useState(true);
  const [ruleSiteVisit, setRuleSiteVisit] = useState(true);
  const [requireConsent, setRequireConsent] = useState(true);
  const [templates, setTemplates] = useState<Record<string, string>>(defaultTemplates);
  const [waPhoneId, setWaPhoneId] = useState('');
  const [waWabaId, setWaWabaId] = useState('');
  const [waToken, setWaToken] = useState('');
  const [testPhone, setTestPhone] = useState('');

  const applySettings = (s: FollowUpSettings) => {
    setSettings(s);
    setEnabled(!!s.enabled);
    setBrochure(s.brochure_pdf_url || '');
    setWebsite(s.website_url || '');
    setMaps(s.maps_url || '');
    setSiteAddress(s.site_visit_address || '');
    setRuleInterested(!!s.rule_interested_send_brochure);
    setRuleAppointment(!!s.rule_appointment_send_confirmation);
    setRuleSiteVisit(!!s.rule_site_visit_send_location);
    setRequireConsent(!!s.require_messaging_consent);
    setTemplates({ ...defaultTemplates, ...(s.templates || {}) });
    setWaPhoneId(s.whatsapp?.phone_number_id || '');
    setWaWabaId(s.whatsapp?.business_account_id || '');
    setTestPhone(s.test_phone || '');
  };

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [s, hist] = await Promise.all([
        api.getFollowUpSettings(),
        api.getFollowUpMessages(30).catch(() => []),
      ]);
      applySettings(s);
      setMessages(Array.isArray(hist) ? hist : []);
    } catch (err: any) {
      setError(err?.message || 'Failed to load WhatsApp follow-up settings');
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
        preferred_channel: 'WHATSAPP',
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
        test_phone: testPhone || null,
      };
      if (waToken.trim()) payload.whatsapp_access_token = waToken.trim();

      const res = await api.updateFollowUpSettings(payload);
      applySettings(res.settings);
      setWaToken('');
      setOkMsg('WhatsApp follow-up configuration saved successfully.');
      setTimeout(() => setOkMsg(null), 3000);
    } catch (err: any) {
      setError(err?.message || 'Failed to save follow-up settings');
    } finally {
      setSaving(false);
    }
  };

  const handleTest = async () => {
    if (!testPhone) {
      setError('Please provide a phone number with country code (+91...) for the test message');
      return;
    }
    setTesting(true);
    setError(null);
    setOkMsg(null);
    try {
      const res = await api.sendFollowUpTest({
        channel: 'WHATSAPP',
        to_phone: testPhone,
        include_pdf: true,
      });
      const lines = (res.results || [])
        .map((r: any) => `${r.channel}: ${r.status}${r.error ? ` (${r.error})` : ''}`)
        .join(' · ');
      setOkMsg(res.success ? `Test WhatsApp sent! (${lines})` : `Test: ${lines || res.error}`);
      const hist = await api.getFollowUpMessages(30);
      setMessages(hist);
      setTimeout(() => setOkMsg(null), 3500);
    } catch (err: any) {
      setError(err?.message || 'Failed to send test WhatsApp message');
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

  const isConnected = Boolean(settings?.whatsapp?.configured);

  return (
    <div className="bg-white rounded-xl border border-zinc-200/80 shadow-subtle overflow-hidden">
      {/* Header */}
      <div className="px-4 py-3 border-b border-zinc-100 flex items-center justify-between">
        <div className="flex items-center gap-2.5">
          <div className="w-7 h-7 rounded-lg bg-emerald-50 text-emerald-700 flex items-center justify-center font-bold shadow-2xs">
            <MessageSquare className="w-3.5 h-3.5 text-emerald-600" />
          </div>
          <div>
            <div className="flex items-center gap-2">
              <h3 className="text-xs font-bold text-zinc-900 tracking-tight">
                Post-Call WhatsApp Follow-up
              </h3>
              <span
                className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] font-semibold border ${
                  isConnected
                    ? 'bg-emerald-50 text-emerald-800 border-emerald-200'
                    : 'bg-zinc-100 text-zinc-600 border-zinc-200'
                }`}
              >
                <span
                  className={`w-1.5 h-1.5 rounded-full ${
                    isConnected ? 'bg-emerald-500' : 'bg-zinc-400'
                  }`}
                />
                {isConnected ? 'API Connected' : 'Configuration Required'}
              </span>
            </div>
            <p className="text-[11px] text-zinc-500">
              Send verified WhatsApp confirmations, brochures, and site visit locations after AI calls
            </p>
          </div>
        </div>

        <button
          type="button"
          onClick={load}
          disabled={loading}
          className="p-1.5 text-zinc-400 hover:text-zinc-700 hover:bg-zinc-100 rounded-lg transition disabled:opacity-50 cursor-pointer"
          title="Refresh follow-up settings"
        >
          <RefreshCw className={`w-3.5 h-3.5 ${loading ? 'animate-spin' : ''}`} />
        </button>
      </div>

      <form onSubmit={handleSave} className="p-4 space-y-4">
        {error && (
          <div className="p-2.5 rounded-lg border border-rose-200 bg-rose-50 text-rose-900 flex items-center gap-2 text-xs">
            <AlertCircle className="w-3.5 h-3.5 shrink-0 text-rose-600" />
            <span className="font-medium">{error}</span>
          </div>
        )}

        {okMsg && (
          <div className="p-2.5 rounded-lg border border-emerald-200 bg-emerald-50 text-emerald-900 flex items-center gap-2 text-xs animate-in fade-in">
            <CheckCircle2 className="w-3.5 h-3.5 shrink-0 text-emerald-600" />
            <span className="font-medium">{okMsg}</span>
          </div>
        )}

        {loading && !settings ? (
          <div className="py-6 text-center text-xs text-zinc-400">Loading follow-up settings…</div>
        ) : (
          <>
            {/* 1. Master Toggle Row */}
            <div className="p-3 rounded-lg border border-zinc-200/80 bg-zinc-50/50 flex flex-col sm:flex-row sm:items-center justify-between gap-3">
              <div className="space-y-0.5">
                <div className="flex items-center gap-2">
                  <span className="font-bold text-zinc-900 text-xs">
                    Automatic WhatsApp Delivery
                  </span>
                  <span className="px-1.5 py-0.5 rounded text-[9px] font-semibold bg-emerald-100 text-emerald-800">
                    Meta Verified
                  </span>
                </div>
                <p className="text-zinc-600 text-[11px] leading-relaxed">
                  Dispatches tailored WhatsApp messages to customers immediately after AI conversations conclude.
                </p>
              </div>

              <label className="relative inline-flex items-center cursor-pointer shrink-0">
                <input
                  type="checkbox"
                  checked={enabled}
                  onChange={(e) => setEnabled(e.target.checked)}
                  className="sr-only peer"
                />
                <div className="w-9 h-5 bg-zinc-300 peer-focus:outline-none rounded-full peer peer-checked:after:translate-x-full peer-checked:after:border-white after:content-[''] after:absolute after:top-[2px] after:left-[2px] after:bg-white after:border-zinc-300 after:border after:rounded-full after:h-4 after:w-4 after:transition-all peer-checked:bg-emerald-600" />
              </label>
            </div>

            {/* 2. Business Content & Attachments */}
            <div className="space-y-2.5">
              <div className="flex items-center justify-between">
                <h4 className="text-[10px] font-bold uppercase tracking-wider text-zinc-500">
                  Business Links &amp; Collateral
                </h4>
                <span className="text-[10px] text-zinc-400">Embedded in WhatsApp messages</span>
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5 text-xs">
                <div className="sm:col-span-2 space-y-1">
                  <label className="font-medium text-zinc-700 flex items-center gap-1.5 text-[11px]">
                    <FileText className="w-3 h-3 text-emerald-600" />
                    <span>Brochure PDF URL</span>
                  </label>
                  <input
                    value={brochure}
                    onChange={(e) => setBrochure(e.target.value)}
                    placeholder="https://storage.googleapis.com/.../brochure.pdf"
                    className="w-full px-2.5 py-1.5 rounded-lg border border-zinc-200 bg-zinc-50/50 focus:bg-white focus:outline-none focus:ring-1 focus:ring-zinc-900 font-mono text-[11px] text-zinc-800 transition"
                  />
                </div>

                <div className="space-y-1">
                  <label className="font-medium text-zinc-700 flex items-center gap-1.5 text-[11px]">
                    <Globe className="w-3 h-3 text-emerald-600" />
                    <span>Website URL</span>
                  </label>
                  <input
                    value={website}
                    onChange={(e) => setWebsite(e.target.value)}
                    placeholder="https://tradingrealestate.com"
                    className="w-full px-2.5 py-1.5 rounded-lg border border-zinc-200 bg-zinc-50/50 focus:bg-white focus:outline-none focus:ring-1 focus:ring-zinc-900 text-xs text-zinc-800 transition"
                  />
                </div>

                <div className="space-y-1">
                  <label className="font-medium text-zinc-700 flex items-center gap-1.5 text-[11px]">
                    <MapPin className="w-3 h-3 text-emerald-600" />
                    <span>Google Maps Location Link</span>
                  </label>
                  <input
                    value={maps}
                    onChange={(e) => setMaps(e.target.value)}
                    placeholder="https://maps.google.com/?q=Jubilee+Hills"
                    className="w-full px-2.5 py-1.5 rounded-lg border border-zinc-200 bg-zinc-50/50 focus:bg-white focus:outline-none focus:ring-1 focus:ring-zinc-900 text-xs text-zinc-800 transition"
                  />
                </div>

                <div className="sm:col-span-2 space-y-1">
                  <label className="font-medium text-zinc-700 block text-[11px]">
                    Site Visit Address (Physical Location)
                  </label>
                  <input
                    value={siteAddress}
                    onChange={(e) => setSiteAddress(e.target.value)}
                    placeholder="Plot 42, Road No 36, Jubilee Hills, Hyderabad"
                    className="w-full px-2.5 py-1.5 rounded-lg border border-zinc-200 bg-zinc-50/50 focus:bg-white focus:outline-none focus:ring-1 focus:ring-zinc-900 text-xs text-zinc-800 transition"
                  />
                </div>
              </div>
            </div>

            {/* 3. Automatic Trigger Rules */}
            <div className="space-y-2 pt-1">
              <h4 className="text-[10px] font-bold uppercase tracking-wider text-zinc-500">
                Trigger Rules
              </h4>
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-2 text-xs">
                <label className="flex items-start gap-2 p-2.5 rounded-lg border border-zinc-200/80 bg-zinc-50/40 hover:bg-zinc-50 transition cursor-pointer">
                  <input
                    type="checkbox"
                    checked={ruleInterested}
                    onChange={(e) => setRuleInterested(e.target.checked)}
                    className="mt-0.5 rounded text-emerald-600 focus:ring-emerald-500 w-3.5 h-3.5"
                  />
                  <div>
                    <span className="font-semibold text-zinc-800 block text-xs">Brochure on Interest</span>
                    <span className="text-[10px] text-zinc-500">
                      Send brochure PDF &amp; website link when call outcome is interested.
                    </span>
                  </div>
                </label>

                <label className="flex items-start gap-2 p-2.5 rounded-lg border border-zinc-200/80 bg-zinc-50/40 hover:bg-zinc-50 transition cursor-pointer">
                  <input
                    type="checkbox"
                    checked={ruleAppointment}
                    onChange={(e) => setRuleAppointment(e.target.checked)}
                    className="mt-0.5 rounded text-emerald-600 focus:ring-emerald-500 w-3.5 h-3.5"
                  />
                  <div>
                    <span className="font-semibold text-zinc-800 block text-xs">Appointment Confirmation</span>
                    <span className="text-[10px] text-zinc-500">
                      Send calendar confirmation with date, time, and agent notes when booked.
                    </span>
                  </div>
                </label>

                <label className="flex items-start gap-2 p-2.5 rounded-lg border border-zinc-200/80 bg-zinc-50/40 hover:bg-zinc-50 transition cursor-pointer">
                  <input
                    type="checkbox"
                    checked={ruleSiteVisit}
                    onChange={(e) => setRuleSiteVisit(e.target.checked)}
                    className="mt-0.5 rounded text-emerald-600 focus:ring-emerald-500 w-3.5 h-3.5"
                  />
                  <div>
                    <span className="font-semibold text-zinc-800 block text-xs">Site Visit Location</span>
                    <span className="text-[10px] text-zinc-500">
                      Send physical address and interactive Google Maps pin when a visit is agreed.
                    </span>
                  </div>
                </label>

                <label className="flex items-start gap-2 p-2.5 rounded-lg border border-zinc-200/80 bg-zinc-50/40 hover:bg-zinc-50 transition cursor-pointer">
                  <input
                    type="checkbox"
                    checked={requireConsent}
                    onChange={(e) => setRequireConsent(e.target.checked)}
                    className="mt-0.5 rounded text-emerald-600 focus:ring-emerald-500 w-3.5 h-3.5"
                  />
                  <div>
                    <span className="font-semibold text-zinc-800 block text-xs">Consent Verification</span>
                    <span className="text-[10px] text-zinc-500">
                      Require lead consent before dispatching post-call automation.
                    </span>
                  </div>
                </label>
              </div>
            </div>

            {/* 4. WhatsApp Business Cloud API Connection */}
            <div className="p-3 rounded-lg border border-zinc-200/80 bg-zinc-50/40 space-y-2.5">
              <div className="flex items-center justify-between">
                <div className="flex items-center gap-1.5">
                  <Smartphone className="w-3.5 h-3.5 text-emerald-600" />
                  <span className="text-xs font-bold text-zinc-900">
                    WhatsApp Business Cloud API Credentials
                  </span>
                </div>
                <span className="text-[9px] text-zinc-400 font-mono">Meta Graph API v21.0</span>
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5 text-xs">
                <div className="space-y-1">
                  <label className="text-zinc-600 font-medium text-[11px]">Phone Number ID</label>
                  <input
                    value={waPhoneId}
                    onChange={(e) => setWaPhoneId(e.target.value)}
                    placeholder="e.g. 104859123456789"
                    className="w-full px-2.5 py-1.5 rounded-lg border border-zinc-200 bg-white font-mono text-[11px] text-zinc-800"
                  />
                </div>

                <div className="space-y-1">
                  <label className="text-zinc-600 font-medium text-[11px]">WABA Account ID</label>
                  <input
                    value={waWabaId}
                    onChange={(e) => setWaWabaId(e.target.value)}
                    placeholder="e.g. 209876543210987"
                    className="w-full px-2.5 py-1.5 rounded-lg border border-zinc-200 bg-white font-mono text-[11px] text-zinc-800"
                  />
                </div>

                <div className="sm:col-span-2 space-y-1">
                  <label className="text-zinc-600 font-medium flex items-center justify-between text-[11px]">
                    <span className="flex items-center gap-1">
                      <ShieldCheck className="w-3 h-3 text-emerald-600" />
                      <span>Permanent Access Token</span>
                    </span>
                    {settings?.whatsapp?.access_token_masked && (
                      <span className="text-[9px] font-mono text-zinc-400">
                        Saved: {settings.whatsapp.access_token_masked}
                      </span>
                    )}
                  </label>
                  <input
                    type="password"
                    value={waToken}
                    onChange={(e) => setWaToken(e.target.value)}
                    placeholder="Paste new token to rotate..."
                    className="w-full px-2.5 py-1.5 rounded-lg border border-zinc-200 bg-white font-mono text-[11px] text-zinc-800"
                  />
                </div>
              </div>
            </div>

            {/* 5. Live Test Dispatch */}
            <div className="p-3 rounded-lg border border-dashed border-zinc-300 bg-white flex flex-col sm:flex-row sm:items-end justify-between gap-2.5">
              <div className="space-y-0.5 flex-1">
                <label className="text-xs font-bold text-zinc-800">
                  Send Test WhatsApp Message
                </label>
                <p className="text-[10px] text-zinc-500">
                  Verify WhatsApp Cloud API connection with an immediate test confirmation.
                </p>
                <input
                  value={testPhone}
                  onChange={(e) => setTestPhone(e.target.value)}
                  placeholder="+9198XXXXXXXX"
                  className="w-full max-w-xs px-2.5 py-1.5 rounded-lg border border-zinc-200 bg-zinc-50 text-xs font-mono"
                />
              </div>

              <button
                type="button"
                onClick={handleTest}
                disabled={testing}
                className="inline-flex items-center justify-center gap-1.5 px-3 py-1.5 rounded-lg bg-emerald-600 hover:bg-emerald-700 text-white text-xs font-semibold transition disabled:opacity-50 shrink-0 cursor-pointer shadow-xs"
              >
                {testing ? (
                  <>
                    <RefreshCw className="w-3 h-3 animate-spin" />
                    <span>Dispatching...</span>
                  </>
                ) : (
                  <>
                    <Send className="w-3 h-3" />
                    <span>Send Test WhatsApp</span>
                  </>
                )}
              </button>
            </div>

            {/* Footer Save Button */}
            <div className="flex items-center justify-end pt-2 border-t border-zinc-100">
              <button
                type="submit"
                disabled={saving}
                className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-lg bg-zinc-900 hover:bg-zinc-800 text-white text-xs font-medium transition disabled:opacity-50 cursor-pointer shadow-xs"
              >
                {saving ? (
                  <>
                    <RefreshCw className="w-3 h-3 animate-spin" />
                    <span>Saving...</span>
                  </>
                ) : (
                  <>
                    <CheckCircle2 className="w-3 h-3" />
                    <span>Save WhatsApp Follow-up</span>
                  </>
                )}
              </button>
            </div>
          </>
        )}
      </form>

      {/* 6. Message History & Delivery Status Table */}
      <div className="border-t border-zinc-100 px-4 py-3.5 bg-zinc-50/30">
        <div className="flex items-center justify-between mb-2.5">
          <div>
            <h4 className="text-xs font-bold text-zinc-900 tracking-tight">
              Recent WhatsApp Delivery Log
            </h4>
            <p className="text-[10px] text-zinc-500">
              Real-time delivery receipts from Meta WhatsApp Cloud API
            </p>
          </div>
          <span className="text-[10px] font-mono text-zinc-400">
            {messages.length} Dispatched
          </span>
        </div>

        {messages.length === 0 ? (
          <div className="py-4 text-center text-xs text-zinc-400 bg-white rounded-lg border border-zinc-200">
            No WhatsApp messages dispatched yet.
          </div>
        ) : (
          <div className="overflow-x-auto rounded-lg border border-zinc-200 bg-white shadow-2xs">
            <table className="w-full text-xs text-left">
              <thead className="bg-zinc-50/80 text-zinc-500 uppercase tracking-wider text-[10px] border-b border-zinc-100">
                <tr>
                  <th className="px-3 py-2 font-semibold">Timestamp</th>
                  <th className="px-3 py-2 font-semibold">Recipient</th>
                  <th className="px-3 py-2 font-semibold">Trigger Rule</th>
                  <th className="px-3 py-2 font-semibold">Status</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-zinc-100">
                {messages.map((m) => (
                  <tr key={m.id} className="hover:bg-zinc-50/50 transition">
                    <td className="px-3 py-2 text-zinc-600 whitespace-nowrap text-[11px]">
                      {m.created_at ? new Date(m.created_at).toLocaleString('en-IN', {
                        day: '2-digit',
                        month: 'short',
                        hour: '2-digit',
                        minute: '2-digit',
                      }) : '—'}
                    </td>
                    <td className="px-3 py-2 font-mono font-medium text-zinc-900 text-[11px]">
                      {m.to_phone}
                    </td>
                    <td className="px-3 py-2 text-zinc-600 text-[11px]">
                      {m.rule_type?.replace(/_/g, ' ') || 'Post-Call Automation'}
                    </td>
                    <td className="px-3 py-2">
                      <span
                        className={`inline-flex px-1.5 py-0.5 rounded-full border text-[9px] font-bold font-mono ${statusTone(
                          m.status
                        )}`}
                      >
                        {m.status}
                      </span>
                      {m.error_detail && (
                        <p className="text-rose-600 text-[9px] mt-0.5 max-w-xs">{m.error_detail}</p>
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

export default FollowUpSettingsSection;
