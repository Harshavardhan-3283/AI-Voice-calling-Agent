import React, { useState, useEffect, useCallback, useMemo, useRef } from 'react';
import {
  Zap,
  User,
  Phone,
  Bot,
  Search,
  RefreshCw,
  Eye,
  AlertCircle,
  CheckCircle2,
  Upload,
  Download,
  FileSpreadsheet,
  Clock,
  RotateCcw,
} from 'lucide-react';
import { api } from '../services/api';
import { CallSession } from '../types';
import { CallStatusBadge, normalizeCallStatus } from '../components/calls/CallStatusBadge';
import { useCallingSettings, CALLING_SETTINGS_UPDATED_EVENT } from '../context/CallingSettingsContext';
import {
  getClientOrganizationId,
  formatCallDuration,
  formatDateTime,
  formatBillAmount,
} from '../services/clientContext';
import { clientHasBilling, getAuthUser } from '../services/authContext';
import { canBulkCall, DENIED_BULK, maxBulkCalling } from '../services/platformAccess';
import { SubscriptionExpiredNotice } from '../components/subscription/SubscriptionExpiredNotice';
import {
  downloadExcel,
  downloadExcelTemplate,
  parseExcelOrCsv,
  phoneDigits,
  pickField,
} from '../utils/excel';
import { SUPPORTED_LANGUAGES } from '../utils/languages';

interface InstantDialerPageProps {
  onSelectCall: (call: CallSession) => void;
  initialOption?: 'auto' | 'manual';
  activePage?: string;
  onOptionChange?: (option: 'auto' | 'manual') => void;
}

function pad2(n: number) {
  return String(n).padStart(2, '0');
}

function localYMD(d = new Date()) {
  return `${d.getFullYear()}-${pad2(d.getMonth() + 1)}-${pad2(d.getDate())}`;
}

function callDay(iso?: string): string {
  if (!iso) return '';
  try {
    const dt = new Date(iso);
    if (!Number.isNaN(dt.getTime())) return localYMD(dt);
  } catch {
    /* fall through */
  }
  return iso.slice(0, 10);
}

/**
 * Instant Call → Auto: website/form webhooks → INSTANT_AUTO outbound AI calls
 * Instant Call → Manual: CRM form → Firebase + INSTANT_MANUAL outbound AI call
 */
export const InstantDialerPage: React.FC<InstantDialerPageProps> = ({
  onSelectCall,
  initialOption = 'auto',
  activePage,
  onOptionChange,
}) => {
  const orgId = getClientOrganizationId();
  const hasBilling = clientHasBilling();
  const { autoCallingEnabled, loading: settingsLoading } = useCallingSettings();
  const [activeOption, setActiveOption] = useState<'auto' | 'manual'>(initialOption);

  useEffect(() => {
    if (activePage === 'instant-call-manual') setActiveOption('manual');
    else if (activePage === 'instant-call-auto' || activePage === 'instant-call') setActiveOption('auto');
    else if (initialOption) setActiveOption(initialOption);
  }, [activePage, initialOption]);

  const handleOptionChange = (opt: 'auto' | 'manual') => {
    setActiveOption(opt);
    onOptionChange?.(opt);
  };

  const isBulkUploadRecord = (c: CallSession) => {
    const src = (c.platform_source || '').toLowerCase();
    const form = (
      c.form_submission?.platform_source ||
      c.form_submission?.form_name ||
      ''
    ).toLowerCase();
    const key = (c.idempotency_key || c.form_submission_id || '').toLowerCase();
    const req = (c.lead_requirement || c.lead?.requirement || '').toLowerCase();
    return (
      src.includes('excel') ||
      src.includes('bulk') ||
      form.includes('excel') ||
      form.includes('bulk') ||
      key.includes('manual_bulk') ||
      req.includes('bulk excel')
    );
  };

  // Shared list state
  const [calls, setCalls] = useState<CallSession[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [searchQuery, setSearchQuery] = useState('');
  const [statusFilter, setStatusFilter] = useState('ALL');
  /** YYYY-MM-DD or 'ALL' for every day — defaults to Today on load/refresh */
  const [dayFilter, setDayFilter] = useState<string>(() => localYMD());
  /** Manual tab only: All | Direct form | Bulk Excel */
  const [manualSourceFilter, setManualSourceFilter] = useState<'ALL' | 'DIRECT' | 'BULK'>('ALL');
  const [banner, setBanner] = useState<string | null>(null);
  /** Last bulk upload confirmation (rows / extracted / placed / failed) */
  const [bulkConfirm, setBulkConfirm] = useState<{
    fileName: string;
    rowsInFile: number;
    extracted: number;
    placed: number;
    failed: number;
    skipped: number;
    status: 'Completed' | 'Partial' | 'Failed' | 'Processing';
  } | null>(null);

  const callSource = activeOption === 'auto' ? 'INSTANT_AUTO' : 'INSTANT_MANUAL';

  const loadCalls = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await api.getCalls({
        organization_id: orgId,
        call_source: callSource,
        direction: 'OUTBOUND',
        search: searchQuery || undefined,
        date_from: dayFilter !== 'ALL' ? dayFilter : undefined,
        date_to: dayFilter !== 'ALL' ? dayFilter : undefined,
        limit: 200,
      });
      setCalls(Array.isArray(data) ? data : []);
    } catch (err: any) {
      setError(err?.message || 'Failed to load Instant Calls');
      setCalls([]);
    } finally {
      setLoading(false);
    }
  }, [orgId, callSource, searchQuery, dayFilter]);

  useEffect(() => {
    const t = setTimeout(loadCalls, 200);
    return () => clearTimeout(t);
  }, [loadCalls]);

  useEffect(() => {
    const onSettingsUpdate = () => {
      loadCalls();
    };
    window.addEventListener(CALLING_SETTINGS_UPDATED_EVENT, onSettingsUpdate);
    return () => {
      window.removeEventListener(CALLING_SETTINGS_UPDATED_EVENT, onSettingsUpdate);
    };
  }, [loadCalls]);

  const filtered = useMemo(() => {
    return calls.filter((c) => {
      if (dayFilter !== 'ALL' && callDay(c.started_at) !== dayFilter) return false;
      if (activeOption === 'manual' && manualSourceFilter !== 'ALL') {
        const bulk = isBulkUploadRecord(c);
        if (manualSourceFilter === 'BULK' && !bulk) return false;
        if (manualSourceFilter === 'DIRECT' && bulk) return false;
      }
      if (statusFilter === 'ALL') return true;
      return normalizeCallStatus(c.status, c.outcome, c.duration_seconds) === statusFilter;
    });
  }, [calls, statusFilter, dayFilter, activeOption, manualSourceFilter]);

  // —— Manual form ——
  const [name, setName] = useState('');
  const [phone, setPhone] = useState('');
  const [email, setEmail] = useState('');
  const [city, setCity] = useState('Hyderabad');
  const [leadContext, setLeadContext] = useState('');
  const [targetGoal, setTargetGoal] = useState<string>('Book Site Visit');
  const [selectedLanguage, setSelectedLanguage] = useState('');
  const [bulkLanguage, setBulkLanguage] = useState('');
  const [callConsent, setCallConsent] = useState(false);
  const [isCalling, setIsCalling] = useState(false);
  const [retryingCallId, setRetryingCallId] = useState<string | null>(null);
  const [formError, setFormError] = useState<string | null>(null);
  const [bulkUploading, setBulkUploading] = useState(false);
  const [bulkProgress, setBulkProgress] = useState<string | null>(null);
  const fileInputRef = useRef<HTMLInputElement>(null);

  const handleManualRetry = async (call: CallSession) => {
    setRetryingCallId(call.id);
    setBanner(null);
    try {
      const result = await api.retryCall(call.id);
      const targetName = call.lead_name || call.lead?.name || 'Customer';
      const targetPhone = call.lead_phone || call.lead?.phone || call.called_number || '';
      setBanner(
        `Manual AI retry placed to ${targetName} (${targetPhone}). Call initiated.`
      );
      setTimeout(() => setBanner(null), 6000);
      await loadCalls();
      if (result.call_id) {
        try {
          const detail = await api.getCallDetails(result.call_id);
          onSelectCall(detail);
        } catch {
          /* fallback */
        }
      }
    } catch (err: any) {
      setBanner(`Retry failed: ${err?.message || 'Unable to place retry call'}`);
      setTimeout(() => setBanner(null), 6000);
    } finally {
      setRetryingCallId(null);
    }
  };

  const exportInstantCalls = () => {
    const rows = filtered.map((call) => {
      const base: Record<string, string> = {
        Name: call.lead_name || call.lead?.name || '',
        Num: call.lead_phone || call.lead?.phone || '',
        'Date & time': formatDateTime(call.started_at),
        Duration: formatCallDuration(call.duration_seconds),
        Status: normalizeCallStatus(call.status, call.outcome, call.duration_seconds),
        Source: activeOption === 'auto' ? 'Instant Auto' : 'Instant Manual',
      };
      if (hasBilling) base.Bill = formatBillAmount(call.duration_seconds);
      return base;
    });
    downloadExcel(
      `Instant_${activeOption === 'auto' ? 'Auto' : 'Manual'}_Calls_${new Date().toISOString().slice(0, 10)}`,
      rows,
      'Instant Calls'
    );
  };

  const downloadLeadTemplate = () => {
    downloadExcelTemplate(
      'Instant_Manual_Leads_Template.xlsx',
      ['Lead name', 'Phone', 'email', 'City', 'lead_context', 'target_goal'],
      {
        'Lead name': 'Ravi Kumar',
        Phone: '+919848012345',
        email: 'ravi@example.com',
        City: 'Hyderabad',
        lead_context: 'Interested in product demo',
        target_goal: 'Book Site Visit',
      },
      'Leads'
    );
  };

  const bulkAllowed = canBulkCall(getAuthUser());
  const bulkLimit = maxBulkCalling(getAuthUser());

  const handleBulkUpload = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    e.target.value = '';
    if (!file) return;

    if (getAuthUser()?.subscription_expired) {
      setFormError(
        'Subscription expired. Inbound and outbound AI calling are paused until renewal. CRM data remains available.'
      );
      return;
    }
    if (!bulkAllowed) {
      setFormError(DENIED_BULK);
      return;
    }

    const lower = file.name.toLowerCase();
    if (!lower.endsWith('.xlsx') && !lower.endsWith('.xls') && !lower.endsWith('.csv')) {
      setFormError('Upload a .xlsx or .csv file');
      return;
    }

    setFormError(null);
    setBulkUploading(true);
    setBulkProgress('Reading file…');
    setBulkConfirm({
      fileName: file.name,
      rowsInFile: 0,
      extracted: 0,
      placed: 0,
      failed: 0,
      skipped: 0,
      status: 'Processing',
    });
    setManualSourceFilter('BULK');

    try {
      const rows = await parseExcelOrCsv(file);
      if (rows.length === 0) {
        setFormError('File has no data rows. Put headers in row 1 and leads from row 2.');
        setBulkConfirm({
          fileName: file.name,
          rowsInFile: 0,
          extracted: 0,
          placed: 0,
          failed: 0,
          skipped: 0,
          status: 'Failed',
        });
        return;
      }

      const leads = rows
        .map((row) => {
          const name = pickField(
            row,
            'name',
            'lead_name',
            'leadname',
            'customer_name',
            'full_name',
            'contact_name'
          );
          const phoneRaw = pickField(
            row,
            'phone',
            'mobile',
            'mobile_number',
            'phone_number',
            'contact',
            'contact_number',
            'num',
            'whatsapp'
          );
          const digits = phoneDigits(phoneRaw);
          const phone =
            digits.length === 10 ? `+91${digits}` : digits.length >= 10 ? `+${digits}` : phoneRaw;
          return {
            name,
            phone,
            digits,
            email: pickField(row, 'email', 'mail', 'e_mail'),
            city: pickField(row, 'city', 'location', 'town') || 'Hyderabad',
            lead_context:
              pickField(
                row,
                'lead_context',
                'enquiry',
                'enquiry_details',
                'notes',
                'context',
                'requirement'
              ) || 'Bulk Excel upload',
            target_goal: pickField(row, 'target_goal', 'goal') || 'Book Site Visit',
            language: pickField(row, 'language', 'lang', 'preferred_language', 'language_code'),
          };
        })
        .filter((l) => l.name && l.digits.length >= 10);

      const skipped = rows.length - leads.length;

      if (leads.length === 0) {
        const sample = rows[0] || {};
        const cols = Object.keys(sample).join(', ') || '(none)';
        const sampleName = pickField(sample, 'name', 'lead_name', 'customer_name', 'full_name');
        const samplePhone = pickField(sample, 'phone', 'mobile', 'phone_number', 'contact');
        const sampleDigits = phoneDigits(samplePhone);
        setBulkConfirm({
          fileName: file.name,
          rowsInFile: rows.length,
          extracted: 0,
          placed: 0,
          failed: 0,
          skipped: rows.length,
          status: 'Failed',
        });
        setFormError(
          `No valid leads found. Columns seen: ${cols}. ` +
            `Row 1 → name="${sampleName || '(empty)'}", phone="${samplePhone || '(empty)'}"` +
            (sampleDigits ? ` (${sampleDigits.length} digits)` : '') +
            `. Tip: format Phone column as Text in Excel (not Number), min 10 digits.`
        );
        return;
      }

      if (bulkLimit > 0 && leads.length > bulkLimit) {
        setFormError(
          `Bulk calling allows at most ${bulkLimit} leads at a time. Your file has ${leads.length} valid leads.`
        );
        setBulkConfirm({
          fileName: file.name,
          rowsInFile: rows.length,
          extracted: leads.length,
          placed: 0,
          failed: 0,
          skipped,
          status: 'Failed',
        });
        return;
      }

      let ok = 0;
      let fail = 0;
      for (let i = 0; i < leads.length; i++) {
        const lead = leads[i];
        setBulkProgress(`Calling ${i + 1} of ${leads.length}: ${lead.name}`);
        setBulkConfirm({
          fileName: file.name,
          rowsInFile: rows.length,
          extracted: leads.length,
          placed: ok,
          failed: fail,
          skipped,
          status: 'Processing',
            });
            try {
          const eventId = `manual_bulk_${orgId}_${lead.phone}_${Date.now()}_${i}`;
          await api.triggerInstantCall({
            name: lead.name,
            phone: lead.phone,
            email: lead.email || undefined,
            city: lead.city,
            lead_context: lead.lead_context,
            target_goal: lead.target_goal,
            organization_id: orgId,
            call_source: 'INSTANT_MANUAL',
            platform_source: 'Excel Upload',
            preferred_language: (lead as any).language || bulkLanguage || undefined,
            language_mode: (lead as any).language || bulkLanguage || undefined,
            event_id: eventId,
          });
          ok += 1;
        } catch {
          fail += 1;
        }
      }

      const finalStatus =
        fail === 0 ? 'Completed' : ok === 0 ? 'Failed' : 'Partial';
      setBulkConfirm({
        fileName: file.name,
        rowsInFile: rows.length,
        extracted: leads.length,
        placed: ok,
        failed: fail,
        skipped,
        status: finalStatus,
      });
      setBanner(null);
      await loadCalls();
    } catch (err: any) {
      setFormError(err?.message || 'Failed to read Excel/CSV file');
      setBulkConfirm((prev) =>
        prev
          ? { ...prev, status: 'Failed' }
          : {
              fileName: file.name,
              rowsInFile: 0,
              extracted: 0,
              placed: 0,
              failed: 0,
              skipped: 0,
              status: 'Failed',
            }
      );
    } finally {
      setBulkUploading(false);
      setBulkProgress(null);
    }
  };

  const handlePhoneChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    const raw = e.target.value;
    const hasPlus = raw.startsWith('+');
    const digits = raw.replace(/\D/g, '');
    setPhone(hasPlus ? `+${digits}` : digits);
  };

  const handleManualSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setFormError(null);
    if (getAuthUser()?.subscription_expired) {
      setFormError(
        'Subscription expired. Inbound and outbound AI calling are paused until renewal. CRM data remains available.'
      );
      return;
    }
    if (!name.trim()) {
      setFormError('Lead name is required');
      return;
    }
    const digits = phone.replace(/\D/g, '');
    if (!/^(?:91)?[6-9]\d{9}$/.test(digits)) {
      setFormError('Enter a valid Indian mobile number');
      return;
    }
    if (email.trim()) {
      const emailOk = /^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$/.test(email.trim());
      if (!emailOk) {
        setFormError('Enter a valid email address (e.g. name@company.com)');
        return;
      }
    }
    if (!leadContext.trim()) {
      setFormError('Enquiry details are required');
      return;
    }
    if (!callConsent) {
      setFormError('Confirm call consent before placing an AI call');
      return;
    }

    setIsCalling(true);
    try {
      const eventId = `manual_${orgId}_${phone}_${Date.now()}`;
      const result = await api.triggerInstantCall({
        name: name.trim(),
        phone: phone.trim(),
        email: email.trim() || undefined,
        city: city.trim() || 'Hyderabad',
        lead_context: leadContext.trim(),
        target_goal: targetGoal,
        organization_id: orgId,
        call_source: 'INSTANT_MANUAL',
        platform_source: 'Manual Dialer',
        preferred_language: selectedLanguage || undefined,
        language_mode: selectedLanguage || undefined,
        event_id: eventId,
        consent_given: true,
        consent_text: 'I confirm this person agreed to receive a call, including from an AI voice agent.',
        consent_captured_by: 'CRM user',
      });

      setBanner(
        result.duplicate
          ? 'Duplicate submit ignored — existing Manual call already placed'
          : `Manual Instant Call placed to ${name}. Outcome: ${result.outcome || '—'}`
      );
      setTimeout(() => setBanner(null), 5000);

    setName('');
    setPhone('');
    setEmail('');
    setLeadContext('');
      setCallConsent(false);
      await loadCalls();

      if (result.call_id) {
        try {
          const detail = await api.getCallDetails(result.call_id);
          onSelectCall(detail);
    } catch {
          /* list refresh is enough */
        }
      }
    } catch (err: any) {
      setFormError(err?.message || 'Failed to place Instant Manual call');
    } finally {
      setIsCalling(false);
    }
  };

  const subscriptionExpired = Boolean(getAuthUser()?.subscription_expired);

  return (
    <div className="space-y-6 pb-12">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <h2 className="text-xl font-bold text-zinc-950 tracking-tight flex items-center gap-2">
            <Zap className="w-5 h-5 text-amber-500" />
            Instant Call
          </h2>
          <p className="text-xs text-zinc-600 mt-0.5">
            {activeOption === 'auto'
              ? 'Auto: enquiry forms & platforms trigger an outgoing AI call'
              : 'Manual: enter a lead or upload Excel — use Direct / Bulk filters on the list'}
          </p>
        </div>
        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={() => handleOptionChange('auto')}
            className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-semibold ${
              activeOption === 'auto' ? 'bg-zinc-900 text-white' : 'bg-zinc-100 text-zinc-600'
            }`}
          >
            <Bot className="w-3.5 h-3.5" /> Auto
          </button>
          <button
            type="button"
            onClick={() => handleOptionChange('manual')}
            className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-semibold ${
              activeOption === 'manual' ? 'bg-zinc-900 text-white' : 'bg-zinc-100 text-zinc-600'
            }`}
          >
            <User className="w-3.5 h-3.5" /> Manual
          </button>
        </div>
      </div>

      <SubscriptionExpiredNotice />

      {banner && (
        <div className="text-xs text-emerald-800 bg-emerald-50 border border-emerald-100 px-4 py-2.5 rounded-xl flex items-center gap-2">
          <CheckCircle2 className="w-4 h-4 shrink-0" />
          {banner}
          </div>
      )}

      {/* Auto panel */}
      {activeOption === 'auto' && (
        <div className="bg-white border border-zinc-200/80 rounded-xl p-5 shadow-sm space-y-3">
          <div className="flex items-center gap-2 text-sm font-semibold text-zinc-900">
            <Bot className="w-4 h-4 text-emerald-600" />
            Website & platform form integrations
            </div>
          <p className="text-[11px] text-zinc-500">
            Valid enquiry submissions hit <code className="font-mono bg-zinc-100 px-1 rounded">/applications/submit</code> with
            your API key, save the lead, and trigger an Instant Auto call. Webhook retries use{' '}
            <code className="font-mono bg-zinc-100 px-1 rounded">event_id</code> for idempotency. Configure your key under Forms.
                </p>
              </div>
      )}

      {/* Manual form + Excel upload */}
      {activeOption === 'manual' && (
        <form
          onSubmit={handleManualSubmit}
          className="bg-white border border-zinc-200/80 rounded-xl p-5 shadow-sm space-y-4"
        >
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
            <div className="flex items-center gap-2 text-sm font-semibold text-zinc-900">
              <User className="w-4 h-4 text-sky-600" />
              Manual lead entry
            </div>
            <div className="flex flex-wrap items-center gap-2">
              {bulkAllowed && (
                <>
              <select
                value={bulkLanguage}
                onChange={(e) => setBulkLanguage(e.target.value)}
                className="px-2.5 py-1.5 rounded-lg border border-zinc-200 text-zinc-700 bg-white text-[11px] font-medium focus:outline-none"
                title="Batch Spoken Language (e.g., Telugu for 100 people, Hindi for 100, or Kannada)"
              >
                <option value="">Batch Language: Agent Default</option>
                {SUPPORTED_LANGUAGES.map((l) => (
                  <option key={l.code} value={l.code}>
                    Batch: {l.name} ({l.nativeName})
                  </option>
                ))}
              </select>
                <button
                  type="button"
                onClick={downloadLeadTemplate}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-zinc-200 text-zinc-700 hover:bg-zinc-50 text-[11px] font-medium"
                >
                <Download className="w-3.5 h-3.5" />
                Download template
                </button>
                          <button
                            type="button"
                disabled={bulkUploading}
                onClick={() => fileInputRef.current?.click()}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-zinc-900 text-white hover:bg-zinc-800 disabled:opacity-50 text-[11px] font-medium"
              >
                <Upload className={`w-3.5 h-3.5 ${bulkUploading ? 'animate-pulse' : ''}`} />
                {bulkUploading ? 'Uploading…' : `Upload Excel / CSV (max ${bulkLimit} at a time)`}
                          </button>
              <input
                ref={fileInputRef}
                type="file"
                accept=".xlsx,.xls,.csv,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet,text/csv"
                className="hidden"
                onChange={handleBulkUpload}
              />
                </>
              )}
            </div>
          </div>
          <p className="text-[11px] text-zinc-500 flex items-start gap-1.5">
            <FileSpreadsheet className="w-3.5 h-3.5 mt-0.5 shrink-0 text-emerald-600" />
            {bulkAllowed
              ? 'Single lead below, or bulk upload Excel/CSV. After upload, confirmation shows rows uploaded, extracted, and call status — use the Bulk filter on the list to review those records.'
              : 'Single lead entry only. Bulk calling is not enabled for your account.'}
          </p>
          {bulkProgress && (
            <div className="text-[11px] text-sky-800 bg-sky-50 border border-sky-100 px-3 py-2 rounded-lg">
              {bulkProgress}
        </div>
      )}
          {bulkConfirm && (
            <div className="rounded-xl border border-zinc-200 bg-zinc-50/80 p-4 space-y-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <p className="text-xs font-semibold text-zinc-900 flex items-center gap-1.5">
                  <FileSpreadsheet className="w-3.5 h-3.5 text-violet-600" />
                  Bulk upload confirmation
                </p>
                <span
                  className={`text-[10px] font-semibold uppercase tracking-wide px-2 py-0.5 rounded-lg border ${
                    bulkConfirm.status === 'Completed'
                      ? 'bg-emerald-50 text-emerald-800 border-emerald-200'
                      : bulkConfirm.status === 'Partial'
                        ? 'bg-amber-50 text-amber-900 border-amber-200'
                        : bulkConfirm.status === 'Processing'
                          ? 'bg-sky-50 text-sky-800 border-sky-200'
                          : 'bg-red-50 text-red-800 border-red-200'
                  }`}
                >
                  {bulkConfirm.status}
                </span>
                </div>
              <p className="text-[10px] text-zinc-500 truncate">File: {bulkConfirm.fileName}</p>
              <div className="grid grid-cols-2 sm:grid-cols-5 gap-2">
                {[
                  { label: 'Rows in file', value: bulkConfirm.rowsInFile },
                  { label: 'Extracted', value: bulkConfirm.extracted },
                  { label: 'Calls placed', value: bulkConfirm.placed },
                  { label: 'Failed', value: bulkConfirm.failed },
                  { label: 'Skipped', value: bulkConfirm.skipped },
                ].map((s) => (
                  <div
                    key={s.label}
                    className="bg-white border border-zinc-200 rounded-lg px-2.5 py-2 text-center"
                  >
                    <div className="text-sm font-bold text-zinc-900 tabular-nums">{s.value}</div>
                    <div className="text-[9px] uppercase tracking-wider text-zinc-500 font-semibold mt-0.5">
                      {s.label}
            </div>
                  </div>
                ))}
              </div>
            </div>
          )}
          <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
            <label className="text-xs space-y-1">
              <span className="text-zinc-600 font-medium">Lead name *</span>
                    <input
                      value={name}
                      onChange={(e) => setName(e.target.value)}
                className="w-full px-3 py-2 border border-zinc-200 rounded-lg text-sm focus:outline-none focus:border-zinc-900"
                placeholder="Ravi Kumar"
                required
              />
                  </label>
            <label className="md:col-span-2 flex items-start gap-3 rounded-lg border border-zinc-200 bg-zinc-50 px-3 py-3 text-sm text-zinc-800 cursor-pointer">
              <input
                type="checkbox"
                checked={callConsent}
                onChange={(e) => setCallConsent(e.target.checked)}
                className="mt-0.5 h-4 w-4 shrink-0 accent-zinc-900"
                required
              />
              <span>I confirm this person agreed to receive a call, including from an AI voice agent.</span>
            </label>
            <label className="text-xs space-y-1">
              <span className="text-zinc-600 font-medium">Phone *</span>
                    <input
                      value={phone}
                onChange={handlePhoneChange}
                className="w-full px-3 py-2 border border-zinc-200 rounded-lg text-sm font-mono focus:outline-none focus:border-zinc-900"
                placeholder="+919848012345"
                required
              />
                  </label>
            <label className="text-xs space-y-1">
              <span className="text-zinc-600 font-medium">Email</span>
                  <input
                type="email"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                className="w-full px-3 py-2 border border-zinc-200 rounded-lg text-sm focus:outline-none focus:border-zinc-900"
                placeholder="lead@example.com"
              />
            </label>
            <label className="text-xs space-y-1">
              <span className="text-zinc-600 font-medium">City</span>
              <input
                    value={city}
                    onChange={(e) => setCity(e.target.value)}
                className="w-full px-3 py-2 border border-zinc-200 rounded-lg text-sm focus:outline-none focus:border-zinc-900"
              />
                  </label>
            <label className="text-xs space-y-1">
              <span className="text-zinc-600 font-medium">Spoken Language</span>
              <select
                value={selectedLanguage}
                onChange={(e) => setSelectedLanguage(e.target.value)}
                className="w-full px-3 py-2 border border-zinc-200 rounded-lg text-sm focus:outline-none focus:border-zinc-900 bg-white"
              >
                <option value="">Default (Agent Setting)</option>
                {SUPPORTED_LANGUAGES.map((l) => (
                  <option key={l.code} value={l.code}>
                    {l.label}
                  </option>
                ))}
              </select>
            </label>
            <label className="text-xs space-y-1 md:col-span-2">
              <span className="text-zinc-600 font-medium">Enquiry details *</span>
              <textarea
                value={leadContext}
                onChange={(e) => setLeadContext(e.target.value)}
                rows={3}
                className="w-full px-3 py-2 border border-zinc-200 rounded-lg text-sm focus:outline-none focus:border-zinc-900"
                placeholder="3BHK consultation / GST filing / site visit…"
                required
              />
            </label>
            <label className="text-xs space-y-1">
              <span className="text-zinc-600 font-medium">Target goal</span>
                  <select
                    value={targetGoal}
                    onChange={(e) => setTargetGoal(e.target.value)}
                className="w-full px-3 py-2 border border-zinc-200 rounded-lg text-sm focus:outline-none focus:border-zinc-900"
              >
                <option>Book Site Visit</option>
                <option>Book Consultation</option>
                <option>Lead Qualification</option>
                <option>Book Demo Slot</option>
                  </select>
                  </label>
                </div>
          {formError && (
            <div className="text-xs text-red-600 flex items-center gap-1">
              <AlertCircle className="w-3.5 h-3.5" />
              {formError}
                </div>
          )}
                <button
                  type="submit"
                  disabled={isCalling || subscriptionExpired}
            className="inline-flex items-center gap-1.5 px-5 py-2.5 rounded-lg bg-zinc-900 text-white text-xs font-semibold hover:bg-zinc-800 disabled:opacity-50"
          >
            <Phone className={`w-3.5 h-3.5 ${isCalling ? 'animate-pulse' : ''}`} />
            {subscriptionExpired
              ? 'Calling paused — subscription expired'
              : isCalling
                ? 'Placing AI call…'
                : 'Call now'}
                </button>
            </form>
      )}

      {/* Records table */}
      <div className="bg-white border border-zinc-200/80 rounded-xl shadow-sm overflow-hidden">
        <div className="p-4 border-b border-zinc-100 flex flex-col sm:flex-row sm:items-center gap-3 justify-between">
          <div className="relative flex-1 min-w-0 max-w-xs">
            <Search className="w-3.5 h-3.5 text-zinc-400 absolute left-2.5 top-1/2 -translate-y-1/2" />
            <input
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              placeholder="Search…"
              className="w-full pl-8 pr-3 py-1.5 text-xs border border-zinc-200 rounded-lg bg-zinc-50 focus:outline-none focus:border-zinc-900"
            />
          </div>
          <div className="flex flex-wrap items-center justify-end gap-2 shrink-0">
            {activeOption === 'manual' && (
              <label className="inline-flex items-center gap-1.5">
                <span className="text-[10px] font-semibold uppercase tracking-wider text-zinc-500">
                  Source
                </span>
                <select
                  value={manualSourceFilter}
                  onChange={(e) => setManualSourceFilter(e.target.value as 'ALL' | 'DIRECT' | 'BULK')}
                  className="px-2 py-1.5 text-xs font-semibold border border-zinc-200 rounded-lg bg-zinc-50 text-zinc-700 focus:outline-none focus:border-zinc-900 cursor-pointer"
                  aria-label="Filter by source"
                >
                  <option value="ALL">All</option>
                  <option value="DIRECT">Direct</option>
                  <option value="BULK">Bulk</option>
                </select>
              </label>
            )}
            <span className="text-[10px] font-semibold uppercase tracking-wider text-zinc-500">Day</span>
            <button
              type="button"
              onClick={() => setDayFilter('ALL')}
              className={`px-2.5 py-1 rounded-lg text-[11px] font-semibold border transition cursor-pointer ${
                dayFilter === 'ALL'
                  ? 'bg-zinc-900 text-white border-zinc-900 shadow-2xs'
                  : 'bg-zinc-50 text-zinc-600 border-zinc-200 hover:bg-zinc-100'
              }`}
            >
              All days
            </button>
            <input
              type="date"
              value={dayFilter === 'ALL' ? '' : dayFilter}
              onChange={(e) => setDayFilter(e.target.value || 'ALL')}
              className="px-2 py-1 rounded-lg border border-zinc-200 bg-white text-xs focus:outline-none focus:ring-1 focus:ring-zinc-400"
            />
            <select
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value)}
              className="px-2 py-1.5 text-xs border border-zinc-200 rounded-lg bg-zinc-50 font-medium text-zinc-700 cursor-pointer"
            >
              <option value="ALL">All statuses</option>
              <option value="Not Answered">Not Answered</option>
              <option value="Busy">Busy</option>
              <option value="Call Failed">Call Failed</option>
              <option value="Connection Issue">Connection Issue</option>
              <option value="Answered">Answered</option>
              <option value="Appointment Booked">Appointment Booked</option>
            </select>
                <button
              type="button"
              onClick={exportInstantCalls}
              disabled={filtered.length === 0}
              className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg border border-zinc-200 text-zinc-700 hover:bg-zinc-50 disabled:opacity-40 text-[11px] font-medium"
              title="Download Excel"
            >
              <Download className="w-3.5 h-3.5" />
              Excel
            </button>
            <button
              type="button"
              onClick={() => {
                setDayFilter(localYMD());
                loadCalls();
              }}
              className="p-1.5 rounded-lg border border-zinc-200 text-zinc-500 hover:bg-zinc-50 cursor-pointer"
              title="Refresh records (resets to today)"
            >
              <RefreshCw className={`w-3.5 h-3.5 ${loading ? 'animate-spin' : ''}`} />
            </button>
          </div>
        </div>

        {loading ? (
          <div className="p-12 text-center text-zinc-400 text-xs">Loading Instant Calls…</div>
        ) : error ? (
          <div className="p-12 text-center text-xs text-red-600 flex flex-col items-center gap-2">
            <AlertCircle className="w-5 h-5" />
            {error}
            <button onClick={loadCalls} className="mt-2 px-3 py-1.5 rounded-lg border border-zinc-200">
              Retry
            </button>
          </div>
        ) : filtered.length === 0 ? (
          <div className="p-12 text-center text-zinc-400 text-xs">
            {dayFilter !== 'ALL'
              ? `No Instant Calls on ${dayFilter}${
                  manualSourceFilter === 'BULK'
                    ? ' (Bulk)'
                    : manualSourceFilter === 'DIRECT'
                      ? ' (Direct)'
                      : ''
                }. Try another day or All days.`
              : manualSourceFilter === 'BULK'
                ? 'No bulk Excel uploads yet. Upload a file above to place Instant Manual calls.'
                : `No ${activeOption === 'auto' ? 'Auto' : 'Manual'} Instant Calls yet.`}
          </div>
        ) : (
            <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="bg-zinc-50 border-b border-zinc-200 text-zinc-500 uppercase tracking-wider text-[10px]">
                <tr>
                  <th className="px-4 py-3 font-semibold">Name</th>
                  <th className="px-4 py-3 font-semibold">Num</th>
                  <th className="px-4 py-3 font-semibold">Date &amp; time</th>
                  <th className="px-4 py-3 font-semibold">Duration</th>
                  {hasBilling && <th className="px-4 py-3 font-semibold">Bill</th>}
                  <th className="px-4 py-3 font-semibold">Status</th>
                  <th className="px-4 py-3 font-semibold">Action</th>
                  </tr>
                </thead>
              <tbody className="divide-y divide-zinc-100">
                {filtered.map((call) => (
                  <tr
                    key={call.id}
                    className="hover:bg-zinc-50/80 cursor-pointer"
                    onClick={() => onSelectCall(call)}
                  >
                    <td className="px-4 py-3 font-medium text-zinc-900">
                      <div className="flex items-center gap-1.5">
                        <span>{call.lead_name || call.lead?.name || '—'}</span>
                        {call.retry_attempt && call.retry_attempt > 0 ? (
                          <span
                            className="px-1.5 py-0.5 rounded text-[9px] font-mono font-bold bg-amber-50 text-amber-800 border border-amber-200"
                            title={`Retry attempt #${call.retry_attempt} (${call.retry_source || 'AUTO'})`}
                          >
                            Retry #{call.retry_attempt}
                          </span>
                        ) : null}
                      </div>
                    </td>
                    <td className="px-4 py-3 font-mono font-semibold text-zinc-900">
                      {call.lead_phone || call.lead?.phone || '—'}
                    </td>
                    <td className="px-4 py-3 text-zinc-600 whitespace-nowrap">
                      {formatDateTime(call.started_at)}
                    </td>
                    <td className="px-4 py-3 font-mono text-zinc-700">
                      {formatCallDuration(call.duration_seconds)}
                    </td>
                    {hasBilling && (
                    <td className="px-4 py-3 font-mono font-medium text-zinc-900">
                      {formatBillAmount(call.duration_seconds)}
                    </td>
                    )}
                    <td className="px-4 py-3">
                      <CallStatusBadge
                        status={call.status}
                        outcome={call.outcome}
                        duration_seconds={call.duration_seconds}
                        size="sm"
                      />
                    </td>
                    <td className="px-4 py-3">
                      {(() => {
                        const norm = normalizeCallStatus(call.status, call.outcome, call.duration_seconds);
                        const isRetryable =
                          norm === 'Not Answered' ||
                          norm === 'Busy' ||
                          norm === 'Call Failed' ||
                          norm === 'Connection Issue';
                        const isCalling = call.retry_status === 'CALLING' || retryingCallId === call.id;
                        const isScheduled = call.retry_status === 'SCHEDULED';
                        const isMaxReached = call.retry_status === 'MAX_RETRIES_REACHED';
                        const isCompleted = call.retry_status === 'COMPLETED';

                        // 1. Loading safety: Never render Call button while settings are resolving
                        if (settingsLoading) {
                          return (
                            <button
                              type="button"
                              onClick={(e) => {
                                e.stopPropagation();
                                onSelectCall(call);
                              }}
                              className="inline-flex items-center gap-1 px-2.5 py-1 rounded-md border border-zinc-200 text-zinc-700 hover:bg-zinc-100 text-[11px] font-medium"
                              title="View details"
                            >
                              <Eye className="w-3.5 h-3.5" />
                              View
                            </button>
                          );
                        }

                        // 2. Call in progress
                        if (isCalling) {
                          return (
                            <span className="inline-flex items-center gap-1 px-2.5 py-1 rounded-md bg-amber-50 border border-amber-200 text-amber-800 text-[11px] font-semibold animate-pulse">
                              <RefreshCw className="w-3 h-3 animate-spin" />
                              Calling…
                            </span>
                          );
                        }

                        // 3. WHEN AUTO-CALLING IS ENABLED: Hide manual Call button completely
                        if (autoCallingEnabled) {
                          if (isScheduled) {
                            return (
                              <div className="flex items-center gap-1.5">
                                <span
                                  className="inline-flex items-center gap-1 px-2 py-0.5 rounded text-[10px] font-semibold bg-sky-50 text-sky-800 border border-sky-200 font-mono"
                                  title={`Retry Scheduled for ${
                                    call.next_retry_at ? new Date(call.next_retry_at).toLocaleTimeString() : 'soon'
                                  }`}
                                >
                                  <Clock className="w-3 h-3 text-sky-600" />
                                  Retry Scheduled
                                </span>
                                <button
                                  type="button"
                                  onClick={(e) => {
                                    e.stopPropagation();
                                    onSelectCall(call);
                                  }}
                                  className="inline-flex items-center gap-1 px-2 py-1 rounded-md border border-zinc-200 text-zinc-700 hover:bg-zinc-100 text-[11px] font-medium"
                                  title="View details"
                                >
                                  <Eye className="w-3.5 h-3.5" />
                                  View
                                </button>
                              </div>
                            );
                          }

                          if (isMaxReached) {
                            return (
                              <div className="flex items-center gap-1.5">
                                <span className="px-1.5 py-0.5 rounded text-[10px] font-mono text-zinc-500 bg-zinc-100 border border-zinc-200">
                                  Retry Limit Reached
                                </span>
                                <button
                                  type="button"
                                  onClick={(e) => {
                                    e.stopPropagation();
                                    onSelectCall(call);
                                  }}
                                  className="inline-flex items-center gap-1 px-2 py-1 rounded-md border border-zinc-200 text-zinc-700 hover:bg-zinc-100 text-[11px] font-medium"
                                  title="View details"
                                >
                                  <Eye className="w-3.5 h-3.5" />
                                  View
                                </button>
                              </div>
                            );
                          }

                          if (isCompleted) {
                            return (
                              <div className="flex items-center gap-1.5">
                                <span className="px-1.5 py-0.5 rounded text-[10px] font-semibold bg-emerald-50 text-emerald-800 border border-emerald-200">
                                  Completed
                                </span>
                                <button
                                  type="button"
                                  onClick={(e) => {
                                    e.stopPropagation();
                                    onSelectCall(call);
                                  }}
                                  className="inline-flex items-center gap-1 px-2 py-1 rounded-md border border-zinc-200 text-zinc-700 hover:bg-zinc-100 text-[11px] font-medium"
                                  title="View details"
                                >
                                  <Eye className="w-3.5 h-3.5" />
                                  View
                                </button>
                              </div>
                            );
                          }

                          if (isRetryable) {
                            return (
                              <div className="flex items-center gap-1.5">
                                <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded text-[10px] font-semibold bg-sky-50 text-sky-800 border border-sky-200 font-mono">
                                  <Clock className="w-3 h-3 text-sky-600" />
                                  Retry Scheduled
                                </span>
                                <button
                                  type="button"
                                  onClick={(e) => {
                                    e.stopPropagation();
                                    onSelectCall(call);
                                  }}
                                  className="inline-flex items-center gap-1 px-2 py-1 rounded-md border border-zinc-200 text-zinc-700 hover:bg-zinc-100 text-[11px] font-medium"
                                  title="View details"
                                >
                                  <Eye className="w-3.5 h-3.5" />
                                  View
                                </button>
                              </div>
                            );
                          }

                          return (
                            <button
                              type="button"
                              onClick={(e) => {
                                e.stopPropagation();
                                onSelectCall(call);
                              }}
                              className="inline-flex items-center gap-1 px-2.5 py-1 rounded-md border border-zinc-200 text-zinc-700 hover:bg-zinc-100 text-[11px] font-medium"
                              title="View details"
                            >
                              <Eye className="w-3.5 h-3.5" />
                              View
                            </button>
                          );
                        }

                        // 4. WHEN AUTO-CALLING IS DISABLED: Show manual Call button only for eligible records
                        if (isRetryable && !isMaxReached) {
                          return (
                            <div className="flex items-center gap-1.5">
                              <button
                                type="button"
                                onClick={(e) => {
                                  e.stopPropagation();
                                  handleManualRetry(call);
                                }}
                                disabled={retryingCallId === call.id}
                                className="inline-flex items-center gap-1 px-2.5 py-1 rounded-md bg-emerald-600 hover:bg-emerald-700 text-white text-[11px] font-bold transition cursor-pointer shadow-2xs disabled:opacity-50"
                                title="Manually retry AI call"
                              >
                                {retryingCallId === call.id ? (
                                  <>
                                    <RefreshCw className="w-3 h-3 animate-spin" />
                                    Calling…
                                  </>
                                ) : (
                                  <>
                                    <Phone className="w-3 h-3" />
                                    Call
                                  </>
                                )}
                              </button>
                              <button
                                type="button"
                                onClick={(e) => {
                                  e.stopPropagation();
                                  onSelectCall(call);
                                }}
                                className="inline-flex items-center gap-1 px-2 py-1 rounded-md border border-zinc-200 text-zinc-700 hover:bg-zinc-100 text-[11px] font-medium"
                                title="View details"
                              >
                                <Eye className="w-3.5 h-3.5" />
                                View
                              </button>
                            </div>
                          );
                        }

                        if (isMaxReached) {
                          return (
                            <div className="flex items-center gap-1.5">
                              <span className="px-1.5 py-0.5 rounded text-[10px] font-mono text-zinc-500 bg-zinc-100 border border-zinc-200">
                                Retry Limit Reached
                              </span>
                              <button
                                type="button"
                                onClick={(e) => {
                                  e.stopPropagation();
                                  onSelectCall(call);
                                }}
                                className="inline-flex items-center gap-1 px-2 py-1 rounded-md border border-zinc-200 text-zinc-700 hover:bg-zinc-100 text-[11px] font-medium"
                              >
                                <Eye className="w-3.5 h-3.5" />
                                View
                              </button>
                            </div>
                          );
                        }

                        return (
                          <button
                            type="button"
                            onClick={(e) => {
                              e.stopPropagation();
                              onSelectCall(call);
                            }}
                            className="inline-flex items-center gap-1 px-2.5 py-1 rounded-md border border-zinc-200 text-zinc-700 hover:bg-zinc-100 text-[11px] font-medium"
                          >
                            <Eye className="w-3.5 h-3.5" />
                            View
                          </button>
                        );
                      })()}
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

export default InstantDialerPage;
