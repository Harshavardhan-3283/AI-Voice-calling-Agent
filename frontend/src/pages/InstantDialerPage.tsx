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
import {
  CallOutputBadge,
  CallStatusBadge,
  CALL_OUTPUT_FILTER_OPTIONS,
  CALL_STATUS_FILTER_OPTIONS,
  isRetryableCallStatus,
  normalizeCallOutput,
  normalizeCallStatus,
} from '../components/calls/CallStatusBadge';
import { useCallingSettings, CALLING_SETTINGS_UPDATED_EVENT } from '../context/CallingSettingsContext';
import {
  getApiProjectId,
  getClientOrganizationId,
  formatCallDuration,
  formatDateTime,
  formatBillAmount,
  compareCallsByTime,
} from '../services/clientContext';
import { clientHasBilling, getAuthUser } from '../services/authContext';
import { maxBulkCalling, canBulkCall } from '../services/platformAccess';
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
  onAutoSubModeChange?: (mode: 'form' | 'manual_entry') => void;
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

const BULK_STILL_RUNNING = new Set([
  '',
  'QUEUED',
  'PENDING',
  'RINGING',
  'CALLING',
  'INITIATED',
  'ANSWERED',
  'IN_PROGRESS',
  'UNKNOWN',
  'SCHEDULED',
]);

function phoneTail(value?: string) {
  return (value || '').replace(/\D/g, '').slice(-10);
}

/**
 * Instant Call → Auto: website integrations + CRM lead form → INSTANT_AUTO
 * Instant Call → Bulk: Excel/CSV bulk upload → INSTANT_MANUAL
 */
export const InstantDialerPage: React.FC<InstantDialerPageProps> = ({
  onSelectCall,
  initialOption = 'auto',
  activePage,
  onOptionChange,
  onAutoSubModeChange,
}) => {
  const orgId = getClientOrganizationId();
  const hasBilling = clientHasBilling();
  useCallingSettings();
  const [activeOption, setActiveOption] = useState<'auto' | 'manual'>(initialOption);
  const [autoSubMode, setAutoSubMode] = useState<'form' | 'manual_entry'>('manual_entry');

  useEffect(() => {
    if (activePage === 'instant-call-manual') setActiveOption('manual');
    else if (activePage === 'instant-call-form') {
      setActiveOption('auto');
      setAutoSubMode('form');
    } else if (activePage === 'instant-call-auto' || activePage === 'instant-call') {
      setActiveOption('auto');
      setAutoSubMode('manual_entry');
    } else if (initialOption) setActiveOption(initialOption);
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

  const isManualEntryRecord = (c: CallSession) => {
    const src = (c.platform_source || '').toLowerCase();
    const key = (c.idempotency_key || '').toLowerCase();
    const form = (c.form_submission?.form_name || '').toLowerCase();
    return (
      src.includes('manual') ||
      src === 'crm lead form' ||
      key.startsWith('manual_call_') ||
      key.startsWith('auto_form_') ||
      form.includes('manual')
    );
  };

  // Shared list state
  const [calls, setCalls] = useState<CallSession[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [searchQuery, setSearchQuery] = useState('');
  const [statusFilter, setStatusFilter] = useState('ALL');
  const [outputFilter, setOutputFilter] = useState('ALL');
  const [dateSort, setDateSort] = useState<'desc' | 'asc'>('desc');
  /** YYYY-MM-DD or 'ALL' for every day — defaults to Today on load/refresh */
  const [dayFilter, setDayFilter] = useState<string>(() => localYMD());
  const [banner, setBanner] = useState<string | null>(null);
  /** Last bulk upload confirmation (rows / extracted / placed / failed) */
  const [bulkConfirm, setBulkConfirm] = useState<{
    fileName: string;
    rowsInFile: number;
    extracted: number;
    placed: number;
    failed: number;
    skipped: number;
    status: 'Completed' | 'Partial' | 'Failed' | 'Processing' | 'Queued' | 'Uploaded';
  } | null>(null);
  const [bulkRows, setBulkRows] = useState<
    {
      name: string;
      phone: string;
      email?: string;
      city?: string;
      lead_context?: string;
      target_goal?: string;
      language?: string;
      jobStatus?: string;
      callStatus?: string | null;
      outcome?: string | null;
      error?: string | null;
      callSessionId?: string | null;
    }[] | null
  >(null);
  const [selectedUploadPhones, setSelectedUploadPhones] = useState<Set<string>>(new Set());
  const [isCallingUploads, setIsCallingUploads] = useState(false);
  const [bulkBatchId, setBulkBatchId] = useState<string | null>(null);
  const [recentFormLeads, setRecentFormLeads] = useState<import('../types').RecentApiSubmissionItem[]>([]);
  const [loadingFormLeads, setLoadingFormLeads] = useState(false);
  const [callingFormLeadId, setCallingFormLeadId] = useState<string | null>(null);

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

  const isTerminalBulkRow = (row: NonNullable<typeof bulkRows>[number]) => {
    const js = (row.jobStatus || 'UPLOADED').toUpperCase();
    if (js === 'UPLOADED') return true;
    if (js === 'FAILED' || js === 'DEAD' || js === 'CANCELLED') return true;
    if (js === 'COMPLETED') {
      const cs = (row.callStatus || '').toUpperCase();
      return !cs || !BULK_STILL_RUNNING.has(cs);
    }
    return false;
  };
  const shouldPollBulk = Boolean(bulkBatchId && bulkRows?.some((row) => !isTerminalBulkRow(row)));

  useEffect(() => {
    if (!bulkBatchId || !shouldPollBulk) return;

    let cancelled = false;
    const pollBatch = async () => {
      try {
        const res = await api.getBulkBatchStatus(bulkBatchId);
        if (cancelled || !Array.isArray(res?.jobs)) return;
        const byTail = new Map(res.jobs.map((j) => [phoneTail(j.phone), j]));
        setBulkRows((prev) =>
          (prev || []).map((row) => {
            const job = byTail.get(phoneTail(row.phone));
            if (!job) return row;
            return {
              ...row,
              jobStatus: job.job_status,
              callStatus: job.call_status,
              outcome: job.outcome,
              error: job.last_error,
              callSessionId: job.call_session_id,
            };
          })
        );
        const anyRunning = res.jobs.some((j) => {
          const js = (j.job_status || 'QUEUED').toUpperCase();
          if (js === 'QUEUED' || js === 'RUNNING') return true;
          if (js === 'COMPLETED') {
            const cs = (j.call_status || '').toUpperCase();
            return !cs || BULK_STILL_RUNNING.has(cs);
          }
          return false;
        });
        const jobFailures = res.jobs.filter((j) =>
          ['FAILED', 'DEAD', 'CANCELLED'].includes((j.job_status || '').toUpperCase())
        ).length;
        const jobPlaced = res.jobs.length - jobFailures;
        setBulkConfirm((prev) =>
          prev
            ? {
                ...prev,
                placed: jobPlaced,
                failed: jobFailures,
                status: anyRunning
                  ? 'Queued'
                  : jobPlaced === 0 && jobFailures > 0
                    ? 'Failed'
                    : jobFailures > 0
                      ? 'Partial'
                      : 'Completed',
              }
            : prev
        );
        await loadCalls();
      } catch {
        /* retry next tick */
      }
    };

    void pollBatch();
    const timer = window.setInterval(() => {
      void pollBatch();
    }, 4000);
    return () => {
      cancelled = true;
      window.clearInterval(timer);
    };
  }, [bulkBatchId, shouldPollBulk, loadCalls]);

  const loadFormSubmissions = useCallback(async () => {
    setLoadingFormLeads(true);
    try {
      const items = await api.getRecentApiSubmissions(20);
      setRecentFormLeads(Array.isArray(items) ? items : []);
    } catch {
      setRecentFormLeads([]);
    } finally {
      setLoadingFormLeads(false);
    }
  }, []);

  useEffect(() => {
    if (activeOption === 'auto' && autoSubMode === 'form') {
      void loadFormSubmissions();
    }
  }, [activeOption, autoSubMode, loadFormSubmissions]);

  const handleCallFormSubmissionLead = async (item: import('../types').RecentApiSubmissionItem) => {
    setCallingFormLeadId(item.id);
    setBanner(null);
    setFormError(null);
    try {
      const res = await api.triggerInstantCall({
        name: item.name,
        phone: item.phone,
        project_id: item.project_id || getApiProjectId(),
        lead_context: item.requirement || `Website enquiry (${item.source || 'Form'})`,
        call_source: 'INSTANT_AUTO',
        call_type: 'form_submission',
        platform_source: item.source || 'Website Form',
        consent_given: true,
        consent_text: 'Customer submitted enquiry form requesting callback from AI agent',
        consent_captured_by: item.source || 'Website Form',
      });
      setBanner(`AI call queued for form lead ${item.name} (${item.phone}).`);
      await Promise.all([loadCalls(), loadFormSubmissions()]);
      if (res.call_id) {
        try {
          const detail = await api.getCallDetails(res.call_id);
          onSelectCall(detail);
        } catch {
          /* refresh is enough */
        }
      }
    } catch (err: any) {
      setFormError(err?.message || 'Failed to place call for form submission lead');
    } finally {
      setCallingFormLeadId(null);
    }
  };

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
    const rows = calls.filter((c) => {
      if (dayFilter !== 'ALL' && callDay(c.started_at || c.created_at) !== dayFilter) return false;
      // Bulk tab: only Excel/CSV upload records
      if (activeOption === 'manual' && !isBulkUploadRecord(c)) return false;
      // Auto tab: divide Form Submission triggers from Manual Lead Entry calls
      if (activeOption === 'auto') {
        if (autoSubMode === 'form' && isManualEntryRecord(c)) return false;
        if (autoSubMode === 'manual_entry' && !isManualEntryRecord(c)) return false;
      }
      if (
        statusFilter !== 'ALL' &&
        normalizeCallStatus(c.status, c.outcome, c.duration_seconds) !== statusFilter
      ) {
        return false;
      }
      if (
        outputFilter !== 'ALL' &&
        normalizeCallOutput(c.outcome, c.status, c.duration_seconds) !== outputFilter
      ) {
        return false;
      }
      return true;
    });
    return [...rows].sort((a, b) => compareCallsByTime(a, b, dateSort));
  }, [calls, statusFilter, outputFilter, dayFilter, activeOption, autoSubMode, dateSort]);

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
  const [selectedCallIds, setSelectedCallIds] = useState<Set<string>>(new Set());
  const [isBulkCalling, setIsBulkCalling] = useState(false);
  const [bulkCallProgress, setBulkCallProgress] = useState<{ current: number; total: number } | null>(null);
  const [formError, setFormError] = useState<string | null>(null);
  const [bulkUploading, setBulkUploading] = useState(false);
  const [bulkProgress, setBulkProgress] = useState<string | null>(null);
  const fileInputRef = useRef<HTMLInputElement>(null);

  // Automatically clear row selections whenever status, output, day, tab, sub-mode, or search filter changes
  useEffect(() => {
    setSelectedCallIds(new Set());
  }, [statusFilter, outputFilter, dayFilter, activeOption, autoSubMode, searchQuery]);

  const isAllSelected = useMemo(() => {
    return filtered.length > 0 && filtered.every((c) => selectedCallIds.has(c.id));
  }, [filtered, selectedCallIds]);

  const toggleSelectAll = () => {
    if (isAllSelected) {
      setSelectedCallIds(new Set());
    } else {
      setSelectedCallIds(new Set(filtered.map((c) => c.id)));
    }
  };

  const toggleSelectCall = (callId: string) => {
    setSelectedCallIds((prev) => {
      const next = new Set(prev);
      if (next.has(callId)) {
        next.delete(callId);
      } else {
        next.add(callId);
      }
      return next;
    });
  };

  const clearSelection = () => {
    setSelectedCallIds(new Set());
  };

  const handleManualRetry = async (call: CallSession) => {
    setRetryingCallId(call.id);
    setBanner(null);
    try {
      const result = await api.retryCall(call.id);
      const targetName = call.lead_name || call.lead?.name || 'Customer';
      const targetPhone = call.lead_phone || call.lead?.phone || call.called_number || '';
      setBanner(
        `AI call placed to ${targetName} (${targetPhone}). Call initiated.`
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
      setBanner(`Call failed: ${err?.message || 'Unable to place call'}`);
      setTimeout(() => setBanner(null), 6000);
    } finally {
      setRetryingCallId(null);
    }
  };

  const handleBulkCallSelected = async () => {
    if (selectedCallIds.size === 0) return;
    const ids = Array.from(selectedCallIds);
    setIsBulkCalling(true);
    setBulkCallProgress({ current: 0, total: ids.length });
    setBanner(null);

    try {
      const res = await api.batchRetryCalls(ids);
      if (res.failed === 0) {
        setBanner(`Successfully initiated calls for all ${res.succeeded} selected records.`);
      } else if (res.succeeded > 0) {
        setBanner(`Initiated ${res.succeeded} calls (${res.failed} failed). Check call list for updates.`);
      } else {
        setBanner(`Could not initiate calls: all ${res.failed} attempts failed.`);
      }
    } catch (err: any) {
      setBanner(`Batch call error: ${err?.message || 'Unable to place batch calls'}`);
    } finally {
      setIsBulkCalling(false);
      setBulkCallProgress(null);
      setSelectedCallIds(new Set());
      await loadCalls();
      setTimeout(() => setBanner(null), 7000);
    }
  };

  const exportInstantCalls = () => {
    const rows = filtered.map((call) => {
      const base: Record<string, string> = {
        Name: call.lead_name || call.lead?.name || '',
        Num: call.lead_phone || call.lead?.phone || '',
        'Date & time': formatDateTime(call.started_at || call.created_at),
        Duration: formatCallDuration(call.duration_seconds),
        Status: normalizeCallStatus(call.status, call.outcome, call.duration_seconds),
        Output: normalizeCallOutput(call.outcome, call.status, call.duration_seconds) || '',
        Source: activeOption === 'auto' ? 'Instant Auto' : 'Instant Bulk',
      };
      if (hasBilling) base.Bill = formatBillAmount(call.duration_seconds);
      return base;
    });
    downloadExcel(
      `Instant_${activeOption === 'auto' ? 'Auto' : 'Bulk'}_Calls_${new Date().toISOString().slice(0, 10)}`,
      rows,
      'Instant Calls'
    );
  };

  const downloadLeadTemplate = () => {
    downloadExcelTemplate(
      'Instant_Bulk_Leads_Template.xlsx',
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

  const authUserNow = getAuthUser();
  const bulkLimit = maxBulkCalling(authUserNow);
  const bulkAllowed = canBulkCall(authUserNow);

  const handleBulkUpload = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    e.target.value = '';
    if (!file) return;
    setBulkRows(null);

    if (!bulkAllowed) {
      setFormError('Bulk Excel/CSV calling is disabled for your account.');
      return;
    }

    if (getAuthUser()?.subscription_expired) {
      setFormError(
        'Subscription expired. Inbound and outbound AI calling are paused until renewal. CRM data remains available.'
      );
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
            'num'
          );
          const digits = phoneDigits(phoneRaw);
          let normalizedDigits = digits;
          if (normalizedDigits.length === 11 && normalizedDigits.startsWith('0')) {
            normalizedDigits = normalizedDigits.slice(1);
          } else if (normalizedDigits.length === 12 && normalizedDigits.startsWith('91')) {
            normalizedDigits = normalizedDigits.slice(2);
          }
          const phone =
            normalizedDigits.length === 10
              ? `+91${normalizedDigits}`
              : normalizedDigits.length > 10
                ? `+${normalizedDigits}`
                : phoneRaw;
          return {
            name,
            phone,
            digits: normalizedDigits,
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
        .filter((l) => l.name && /^[6-9]\d{9}$/.test(l.digits));

      const dedupedLeads: typeof leads = [];
      const seenTails = new Set<string>();
      for (const l of leads) {
        const tail = phoneTail(l.phone);
        if (seenTails.has(tail)) continue;
        seenTails.add(tail);
        dedupedLeads.push(l);
      }

      const skipped = rows.length - dedupedLeads.length;

      if (dedupedLeads.length === 0) {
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

      if (bulkLimit > 0 && dedupedLeads.length > bulkLimit) {
        setFormError(
          `Bulk calling allows at most ${bulkLimit} leads at a time. Your file has ${dedupedLeads.length} valid leads.`
        );
        setBulkConfirm({
          fileName: file.name,
          rowsInFile: rows.length,
          extracted: dedupedLeads.length,
          placed: 0,
          failed: 0,
          skipped,
          status: 'Failed',
        });
        return;
      }

      setBulkBatchId(null);
      setSelectedUploadPhones(new Set());
      setBulkRows(
        dedupedLeads.map((lead) => ({
          name: lead.name,
          phone: lead.phone,
          email: lead.email,
          city: lead.city,
          lead_context: lead.lead_context,
          target_goal: lead.target_goal,
          language: lead.language || bulkLanguage || undefined,
          jobStatus: 'UPLOADED',
        }))
      );
      setBulkProgress(`Saving ${dedupedLeads.length} leads…`);
      setBulkConfirm({
        fileName: file.name,
        rowsInFile: rows.length,
        extracted: dedupedLeads.length,
        placed: 0,
        failed: 0,
        skipped,
        status: 'Processing',
      });
      const saved = await api.bulkImportLeads({
        queue_calls: false,
        project_id: getApiProjectId(),
        language: bulkLanguage || undefined,
        leads: dedupedLeads.map((lead) => ({
          name: lead.name,
          phone: lead.phone,
          email: lead.email || undefined,
          city: lead.city,
          company: lead.city,
          requirement: lead.lead_context,
          notes: lead.lead_context,
          target_goal: lead.target_goal,
          language: lead.language || bulkLanguage || undefined,
          source: 'Excel Upload',
        })),
      });
      setBulkConfirm({
        fileName: file.name,
        rowsInFile: rows.length,
        extracted: dedupedLeads.length,
        placed: 0,
        failed: saved.invalid_count || 0,
        skipped: skipped + (saved.skipped_duplicates || 0),
        status: 'Uploaded',
      });
      setBanner(`${dedupedLeads.length} leads uploaded. Select the rows you want, then click Call all.`);
      setTimeout(() => setBanner(null), 7000);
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

  const uploadKey = (phone: string) => phoneTail(phone);

  const toggleUploadRow = (phone: string) => {
    const key = uploadKey(phone);
    setSelectedUploadPhones((prev) => {
      const next = new Set(prev);
      if (next.has(key)) next.delete(key);
      else next.add(key);
      return next;
    });
  };

  const allUploadsSelected =
    !!bulkRows?.length && bulkRows.every((row) => selectedUploadPhones.has(uploadKey(row.phone)));

  const toggleAllUploads = () => {
    if (!bulkRows?.length) return;
    if (allUploadsSelected) {
      setSelectedUploadPhones(new Set());
      return;
    }
    setSelectedUploadPhones(new Set(bulkRows.map((row) => uploadKey(row.phone))));
  };

  const handleCallAllUploaded = async () => {
    if (!bulkRows || selectedUploadPhones.size === 0 || isCallingUploads) return;
    const chosen = bulkRows.filter((row) => selectedUploadPhones.has(uploadKey(row.phone)));
    if (chosen.length === 0) return;
    setIsCallingUploads(true);
    setFormError(null);
    setBulkProgress(`Calling ${chosen.length} selected lead${chosen.length === 1 ? '' : 's'}…`);
    try {
      const queued = await api.bulkImportLeads({
        queue_calls: true,
        project_id: getApiProjectId(),
        language: bulkLanguage || undefined,
        leads: chosen.map((lead) => ({
          name: lead.name,
          phone: lead.phone,
          email: lead.email || undefined,
          city: lead.city,
          company: lead.city,
          requirement: lead.lead_context,
          notes: lead.lead_context,
          target_goal: lead.target_goal,
          language: lead.language || bulkLanguage || undefined,
          source: 'Excel Upload',
        })),
      });
      const failedTails = new Set(
        (queued.invalid_rows || []).map((row) => phoneTail(row.phone)).filter(Boolean)
      );
      setBulkBatchId(queued.batch_id || null);
      setBulkRows((prev) =>
        (prev || []).map((row) => {
          if (!selectedUploadPhones.has(uploadKey(row.phone))) return row;
          if (failedTails.has(uploadKey(row.phone))) {
            const reason = queued.invalid_rows?.find((item) => phoneTail(item.phone) === uploadKey(row.phone));
            return { ...row, jobStatus: 'FAILED', error: reason?.reason || 'Could not place call' };
          }
          return { ...row, jobStatus: 'QUEUED', outcome: 'PENDING', error: null };
        })
      );
      const placed = queued.queued_for_call || 0;
      const failed = queued.queue_failed_count || failedTails.size;
      setBulkConfirm((prev) =>
        prev
          ? {
              ...prev,
              placed: prev.placed + placed,
              failed: prev.failed + failed,
              status: placed > 0 ? (failed > 0 ? 'Partial' : 'Queued') : 'Failed',
            }
          : prev
      );
      setSelectedUploadPhones(new Set());
      setBanner(
        placed > 0
          ? `Call all started for ${placed} selected lead${placed === 1 ? '' : 's'}.`
          : 'No calls were placed. Check the row status.'
      );
      setTimeout(() => setBanner(null), 7000);
      await loadCalls();
    } catch (err: any) {
      setFormError(err?.message || 'Could not call the selected leads');
    } finally {
      setIsCallingUploads(false);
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
    if (!callConsent) {
      setFormError('Confirm call consent before placing an AI call');
      return;
    }

    setIsCalling(true);
    try {
      const eventId = `manual_call_${orgId}_${phone}_${Date.now()}`;
      const result = await api.triggerInstantCall({
        name: name.trim(),
        phone: phone.trim(),
        email: email.trim() || undefined,
        city: city.trim() || 'Hyderabad',
        lead_context: leadContext.trim() || 'Direct service introduction call',
        target_goal: targetGoal,
        organization_id: orgId,
        call_source: 'INSTANT_AUTO',
        call_type: 'manual_entry',
        platform_source: 'Manual Lead Entry',
        preferred_language: selectedLanguage || undefined,
        language_mode: selectedLanguage || undefined,
        event_id: eventId,
        consent_given: true,
        consent_text: 'I confirm this person agreed to receive a call, including from an AI voice agent.',
        consent_captured_by: 'CRM user',
      });

      setBanner(
        result.duplicate
          ? 'Duplicate submit ignored — existing Instant call already placed'
          : `Instant Call placed to ${name}. Outcome: ${result.outcome || '—'}`
      );
      setTimeout(() => setBanner(null), 5000);

    setName('');
    setPhone('');
    setEmail('');
    setLeadContext('');
      setCallConsent(false);

      if (result.call_id) {
        try {
          const detail = await api.getCallDetails(result.call_id);
          onSelectCall(detail);
        } catch {
          /* list refresh is enough */
        }
      }
    } catch (err: any) {
      setFormError(err?.message || 'Failed to place Instant Call');
    } finally {
      setIsCalling(false);
      await loadCalls();
    }
  };

  const subscriptionExpired = Boolean(getAuthUser()?.subscription_expired);

  return (
    <div className="space-y-6 pb-12">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <h2 className="text-xl font-bold text-[#111113] tracking-tight flex items-center gap-2">
            <Zap className="w-5 h-5 text-amber-500" />
            Instant Call
          </h2>
          <p className="text-xs text-[#716a65] mt-0.5">
            {activeOption === 'auto'
              ? autoSubMode === 'form'
                ? 'Form Submissions: AI confirms the customer’s website/form enquiry and assists them'
                : 'Manual Call: AI introduces your company and services directly and asks how it can help'
              : 'Bulk: upload Excel/CSV, select the leads you want, then click Call all'}
          </p>
        </div>
        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={() => handleOptionChange('auto')}
            className={`inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-full text-xs font-semibold transition cursor-pointer ${
              activeOption === 'auto' ? 'bg-[#111113] text-white shadow-2xs' : 'bg-[#fdfaf7] border border-[#e6d8ce] text-[#716a65] hover:bg-[#f4ebe3]'
            }`}
          >
            <Bot className="w-3.5 h-3.5" /> Auto
          </button>
          <button
            type="button"
            onClick={() => handleOptionChange('manual')}
            className={`inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-full text-xs font-semibold transition cursor-pointer ${
              activeOption === 'manual' ? 'bg-[#111113] text-white shadow-2xs' : 'bg-[#fdfaf7] border border-[#e6d8ce] text-[#716a65] hover:bg-[#f4ebe3]'
            }`}
          >
            <FileSpreadsheet className="w-3.5 h-3.5" /> Bulk
          </button>
        </div>
      </div>

      {banner && (
        <div className="text-xs text-emerald-800 bg-emerald-50 border border-emerald-100 px-4 py-2.5 rounded-xl flex items-center gap-2">
          <CheckCircle2 className="w-4 h-4 shrink-0" />
          {banner}
          </div>
      )}

      {/* Auto: divided into Form Submissions (Auto) vs Manual Call Entry */}
      {activeOption === 'auto' && (
        <div className="space-y-4">
          <div className="inline-flex items-center gap-1.5 p-1 rounded-full bg-[#f4ebe3] border border-[#e6d8ce]">
            <button
              type="button"
              onClick={() => {
                setAutoSubMode('manual_entry');
                onAutoSubModeChange?.('manual_entry');
              }}
              className={`inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-full text-xs font-semibold transition cursor-pointer ${
                autoSubMode === 'manual_entry'
                  ? 'bg-[#111113] text-white shadow-2xs'
                  : 'text-[#716a65] hover:text-[#111113]'
              }`}
            >
              <User className="w-3.5 h-3.5" /> Manual Call
            </button>
            <button
              type="button"
              onClick={() => {
                setAutoSubMode('form');
                onAutoSubModeChange?.('form');
              }}
              className={`inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-full text-xs font-semibold transition cursor-pointer ${
                autoSubMode === 'form'
                  ? 'bg-[#111113] text-white shadow-2xs'
                  : 'text-[#716a65] hover:text-[#111113]'
              }`}
            >
              <Bot className="w-3.5 h-3.5" /> Form Submission Triggers
            </button>
          </div>

          {autoSubMode === 'form' && (
            <div className="bg-[#fdfaf7] border border-[#e6d8ce] rounded-2xl md:rounded-3xl p-6 shadow-xs space-y-4">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <div className="flex items-center gap-2 text-sm font-bold text-[#111113]">
                    <Bot className="w-4 h-4 text-emerald-600" />
                    Auto Form Submission Triggers (Website &amp; Platform Forms)
                  </div>
                  <p className="text-[11px] text-[#716a65] mt-1">
                    Leads submitted via <code className="font-mono bg-zinc-100 px-1 rounded">/api/v1/public/leads</code> or{' '}
                    <code className="font-mono bg-zinc-100 px-1 rounded">/api/v1/applications/submit</code> appear here and automatically queue AI calls when auto-calling is enabled.
                  </p>
                </div>
                <div className="flex items-center gap-2">
                  <button
                    type="button"
                    onClick={() => void loadFormSubmissions()}
                    disabled={loadingFormLeads}
                    className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-full border border-[#e6d8ce] bg-white text-[11px] font-semibold text-[#111113] hover:bg-[#f4ebe3] cursor-pointer"
                  >
                    <RefreshCw className={`w-3 h-3 ${loadingFormLeads ? 'animate-spin' : ''}`} />
                    Refresh
                  </button>
                  <button
                    type="button"
                    onClick={() => {
                      window.location.hash = 'api-key';
                    }}
                    className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-full bg-[#111113] text-white text-[11px] font-semibold hover:bg-black cursor-pointer"
                  >
                    API &amp; Forms Setup →
                  </button>
                </div>
              </div>

              {recentFormLeads.length === 0 ? (
                <div className="rounded-2xl border border-dashed border-[#e6d8ce] bg-white/70 p-4 text-xs text-[#716a65]">
                  {loadingFormLeads
                    ? 'Loading recent form submissions…'
                    : 'No incoming website form submissions yet. Connect your website form using API & Forms or submit a test lead there.'}
                </div>
              ) : (
                <div className="overflow-x-auto border border-[#e6d8ce] rounded-2xl bg-white">
                  <table className="w-full text-left text-xs">
                    <thead className="bg-[#f4ebe3]/70 text-[11px] text-[#716a65]">
                      <tr>
                        <th className="px-3 py-2 font-semibold">Lead</th>
                        <th className="px-3 py-2 font-semibold">Phone</th>
                        <th className="px-3 py-2 font-semibold">Source / Enquiry</th>
                        <th className="px-3 py-2 font-semibold">Status</th>
                        <th className="px-3 py-2 font-semibold text-right">Action</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-zinc-100">
                      {recentFormLeads.map((item) => (
                        <tr key={item.id} className="hover:bg-[#fdfaf7]">
                          <td className="px-3 py-2 font-semibold text-[#111113]">{item.name}</td>
                          <td className="px-3 py-2 font-mono text-[11px]">{item.phone}</td>
                          <td className="px-3 py-2 text-[#716a65]">
                            <div className="font-medium text-[#111113]">{item.source || 'Website Form'}</div>
                            {item.requirement && (
                              <div className="text-[11px] truncate max-w-xs">{item.requirement}</div>
                            )}
                          </td>
                          <td className="px-3 py-2">
                            <span className="inline-flex items-center px-2 py-0.5 rounded-full text-[10px] font-semibold bg-zinc-100 text-zinc-800 border border-zinc-200">
                              {item.call_status || 'IDLE'}
                            </span>
                            {item.call_skip_reason && (
                              <div className="text-[10px] text-rose-600 mt-0.5">{item.call_skip_reason}</div>
                            )}
                          </td>
                          <td className="px-3 py-2 text-right">
                            <button
                              type="button"
                              onClick={() => void handleCallFormSubmissionLead(item)}
                              disabled={callingFormLeadId === item.id || subscriptionExpired}
                              className="inline-flex items-center gap-1 px-2.5 py-1 rounded-md bg-emerald-600 hover:bg-emerald-700 text-white text-[11px] font-bold cursor-pointer disabled:opacity-50"
                            >
                              <Phone className="w-3 h-3" />
                              {callingFormLeadId === item.id ? 'Calling…' : 'Call Now'}
                            </button>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </div>
          )}

          {autoSubMode === 'manual_entry' && (
          <form
            onSubmit={handleManualSubmit}
            className="bg-[#fdfaf7] border border-[#e6d8ce] rounded-2xl md:rounded-3xl p-6 shadow-xs space-y-4"
          >
            <div className="flex items-center gap-2 text-sm font-bold text-[#111113]">
              <User className="w-4 h-4 text-sky-600" />
              Manual Call Entry
            </div>
            <p className="text-[11px] text-[#716a65]">
              Manually enter a contact to place an AI call. The AI introduces your company and services
              directly and asks what they need or if they have any doubts (without claiming they submitted a form).
            </p>
            <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
              <label className="text-xs space-y-1">
                <span className="text-[#716a65] font-semibold">Lead name *</span>
                <input
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  className="w-full px-3.5 py-2 border border-[#e6d8ce] rounded-xl text-xs bg-[#fdfaf7] text-[#111113] focus:outline-none focus:border-[#111113]"
                  placeholder="Ravi Kumar"
                  required
                />
              </label>
              <label className="md:col-span-2 flex items-start gap-3 rounded-2xl border border-[#e6d8ce] bg-[#f4ebe3]/60 px-4 py-3 text-xs text-[#111113] cursor-pointer">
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
                <span className="text-[#716a65] font-semibold">Phone *</span>
                <input
                  value={phone}
                  onChange={handlePhoneChange}
                  className="w-full px-3.5 py-2 border border-[#e6d8ce] rounded-xl text-xs font-mono bg-[#fdfaf7] text-[#111113] focus:outline-none focus:border-[#111113]"
                  placeholder="+919848012345"
                  required
                />
              </label>
              <label className="text-xs space-y-1">
                <span className="text-[#716a65] font-semibold">Email</span>
                <input
                  type="email"
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  className="w-full px-3.5 py-2 border border-[#e6d8ce] rounded-xl text-xs bg-[#fdfaf7] text-[#111113] focus:outline-none focus:border-[#111113]"
                  placeholder="lead@example.com"
                />
              </label>
              <label className="text-xs space-y-1">
                <span className="text-[#716a65] font-semibold">City</span>
                <input
                  value={city}
                  onChange={(e) => setCity(e.target.value)}
                  className="w-full px-3.5 py-2 border border-[#e6d8ce] rounded-xl text-xs bg-[#fdfaf7] text-[#111113] focus:outline-none focus:border-[#111113]"
                />
              </label>
              <label className="text-xs space-y-1">
                <span className="text-[#716a65] font-semibold">Spoken Language</span>
                <select
                  value={selectedLanguage}
                  onChange={(e) => setSelectedLanguage(e.target.value)}
                  className="w-full px-3.5 py-2 border border-[#e6d8ce] rounded-xl text-xs bg-[#fdfaf7] text-[#111113] focus:outline-none focus:border-[#111113] bg-white"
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
                <span className="text-[#716a65] font-semibold">Call notes / services to highlight (optional)</span>
                <textarea
                  value={leadContext}
                  onChange={(e) => setLeadContext(e.target.value)}
                  rows={3}
                  className="w-full px-3.5 py-2 border border-[#e6d8ce] rounded-xl text-xs bg-[#fdfaf7] text-[#111113] focus:outline-none focus:border-[#111113]"
                  placeholder="Optional notes or specific service to highlight on this call…"
                />
              </label>
              <label className="text-xs space-y-1">
                <span className="text-[#716a65] font-semibold">Target goal</span>
                <select
                  value={targetGoal}
                  onChange={(e) => setTargetGoal(e.target.value)}
                  className="w-full px-3.5 py-2 border border-[#e6d8ce] rounded-xl text-xs bg-[#fdfaf7] text-[#111113] focus:outline-none focus:border-[#111113]"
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
              className="inline-flex items-center gap-2 px-5 py-2.5 rounded-full bg-[#111113] text-white text-xs font-semibold hover:bg-black transition shadow-xs disabled:opacity-50 cursor-pointer"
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
        </div>
      )}

      {/* Bulk: Excel / CSV upload */}
      {activeOption === 'manual' && (
        <div className="bg-[#fdfaf7] border border-[#e6d8ce] rounded-2xl md:rounded-3xl p-6 shadow-xs space-y-4">
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
            <div className="flex items-center gap-2 text-sm font-bold text-[#111113]">
              <FileSpreadsheet className="w-4 h-4 text-emerald-600" />
              Bulk Excel / CSV upload
            </div>
            <div className="flex flex-wrap items-center gap-2">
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
                className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-full border border-[#e6d8ce] bg-[#fdfaf7] text-[#111113] hover:bg-[#f4ebe3] text-[11px] font-medium transition shadow-2xs cursor-pointer"
              >
                <Download className="w-3.5 h-3.5" />
                Download template
              </button>
              <button
                type="button"
                disabled={bulkUploading || !bulkAllowed}
                onClick={() => fileInputRef.current?.click()}
                className="inline-flex items-center gap-1.5 px-4 py-1.5 rounded-full bg-[#111113] text-white hover:bg-black disabled:opacity-50 text-[11px] font-semibold transition shadow-2xs cursor-pointer"
                title={!bulkAllowed ? 'Bulk calling is disabled for your account' : undefined}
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
            </div>
          </div>
          <p className="text-[11px] text-[#716a65] flex items-start gap-1.5">
            <FileSpreadsheet className="w-3.5 h-3.5 mt-0.5 shrink-0 text-emerald-600" />
            Upload Excel/CSV. Every row stays Uploaded until you select the leads and click Call all.
          </p>
          {formError && activeOption === 'manual' && (
            <div className="text-xs text-red-600 flex items-center gap-1">
              <AlertCircle className="w-3.5 h-3.5" />
              {formError}
            </div>
          )}
          {bulkProgress && (
            <div className="text-[11px] text-sky-800 bg-sky-50 border border-sky-100 px-3 py-2 rounded-lg">
              {bulkProgress}
            </div>
          )}
          {bulkConfirm && (
            <div className="rounded-2xl border border-[#e6d8ce] bg-[#f4ebe3]/50 p-5 space-y-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <p className="text-xs font-semibold text-zinc-900 flex items-center gap-1.5">
                  <FileSpreadsheet className="w-3.5 h-3.5 text-violet-600" />
                  Bulk upload confirmation
                </p>
                <span
                  className={`text-[10px] font-semibold uppercase tracking-wide px-2 py-0.5 rounded-lg border ${
                    bulkConfirm.status === 'Completed' || bulkConfirm.status === 'Queued'
                      ? 'bg-emerald-50 text-emerald-800 border-emerald-200'
                      : bulkConfirm.status === 'Uploaded'
                        ? 'bg-zinc-100 text-zinc-700 border-zinc-200'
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
              {bulkRows && bulkRows.length > 0 && (
                <div className="space-y-2">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <p className="text-[11px] text-zinc-600">
                      {selectedUploadPhones.size} of {bulkRows.length} selected
                    </p>
                    <button
                      type="button"
                      onClick={handleCallAllUploaded}
                      disabled={selectedUploadPhones.size === 0 || isCallingUploads || bulkUploading}
                      className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-full bg-emerald-600 hover:bg-emerald-700 text-white text-[11px] font-semibold transition shadow-2xs cursor-pointer disabled:opacity-50 disabled:cursor-not-allowed"
                      title={selectedUploadPhones.size === 0 ? 'Select at least one uploaded lead' : 'Call the selected leads'}
                    >
                      {isCallingUploads ? (
                        <RefreshCw className="w-3.5 h-3.5 animate-spin" />
                      ) : (
                        <Phone className="w-3.5 h-3.5" />
                      )}
                      {isCallingUploads
                        ? 'Calling…'
                        : `Call all${selectedUploadPhones.size ? ` (${selectedUploadPhones.size})` : ''}`}
                    </button>
                  </div>
                  <div className="max-h-80 overflow-auto rounded-lg border border-zinc-200 bg-white">
                    <table className="w-full text-left text-[11px]">
                      <thead className="sticky top-0 bg-zinc-50 text-zinc-500">
                        <tr>
                          <th className="w-10 px-2 py-1.5 text-center">
                            <input
                              type="checkbox"
                              checked={allUploadsSelected}
                              onChange={toggleAllUploads}
                              disabled={isCallingUploads}
                              className="rounded border-zinc-300 text-emerald-600 focus:ring-emerald-500 cursor-pointer"
                              title={allUploadsSelected ? 'Clear selection' : 'Select all uploaded rows'}
                            />
                          </th>
                          <th className="px-2 py-1.5 font-semibold">Name</th>
                          <th className="px-2 py-1.5 font-semibold">Phone</th>
                          <th className="px-2 py-1.5 font-semibold">Status</th>
                          <th className="px-2 py-1.5 font-semibold">Outcome</th>
                          <th className="px-2 py-1.5 font-semibold text-right">Call</th>
                        </tr>
                      </thead>
                      <tbody>
                        {bulkRows.map((row, idx) => {
                          const match = row.callSessionId
                            ? calls.find((call) => call.id === row.callSessionId)
                            : undefined;
                          const rawStatus = (row.jobStatus || 'UPLOADED').toUpperCase();
                          const stillUploaded = rawStatus === 'UPLOADED';
                          const selected = selectedUploadPhones.has(uploadKey(row.phone));
                          return (
                            <tr key={`${row.phone}-${idx}`} className="border-t border-zinc-100">
                              <td className="w-10 px-2 py-1.5 text-center">
                                <input
                                  type="checkbox"
                                  checked={selected}
                                  onChange={() => toggleUploadRow(row.phone)}
                                  disabled={isCallingUploads}
                                  className="rounded border-zinc-300 text-emerald-600 focus:ring-emerald-500 cursor-pointer"
                                  title="Select this lead"
                                />
                              </td>
                              <td className="px-2 py-1.5">{row.name}</td>
                              <td className="px-2 py-1.5 font-mono">{row.phone}</td>
                              <td className="px-2 py-1.5">
                                {stillUploaded ? (
                                  <span className="inline-flex items-center px-2 py-0.5 rounded-full text-[10px] font-semibold bg-zinc-100 text-zinc-700 border border-zinc-200">
                                    Uploaded
                                  </span>
                                ) : (
                                  <CallStatusBadge
                                    status={match?.status || row.callStatus || row.jobStatus || 'QUEUED'}
                                    outcome={match?.outcome || row.outcome || undefined}
                                    duration_seconds={match?.duration_seconds}
                                    size="sm"
                                  />
                                )}
                              </td>
                              <td className="px-2 py-1.5">
                                {stillUploaded ? (
                                  '—'
                                ) : row.error ? (
                                  <span className="text-rose-600 text-[11px]">{row.error}</span>
                                ) : (
                                  <CallOutputBadge
                                    outcome={match?.outcome || row.outcome || undefined}
                                    status={match?.status || row.callStatus || row.jobStatus}
                                    duration_seconds={match?.duration_seconds}
                                    size="sm"
                                  />
                                )}
                              </td>
                              <td className="px-2 py-1.5 text-right">
                                {row.callSessionId ? (
                                  <button
                                    type="button"
                                    onClick={async () => {
                                      try {
                                        const detail = await api.getCallDetails(row.callSessionId!);
                                        onSelectCall(detail);
                                      } catch {
                                        /* ignore */
                                      }
                                    }}
                                    className="inline-flex items-center gap-1 px-2 py-0.5 rounded-md border border-zinc-200 hover:bg-zinc-50 text-[10px] font-medium cursor-pointer"
                                  >
                                    <Eye className="w-3 h-3" /> View
                                  </button>
                                ) : (
                                  '—'
                                )}
                              </td>
                            </tr>
                          );
                        })}
                      </tbody>
                    </table>
                  </div>
                </div>
              )}
            </div>
          )}
        </div>
      )}

      {/* Records table */}
      <div className="bg-[#fdfaf7] border border-[#e6d8ce] rounded-2xl md:rounded-3xl shadow-xs overflow-hidden">
        <div className="p-4 border-b border-zinc-100 flex flex-col sm:flex-row sm:items-center gap-3 justify-between">
          <div className="relative flex-1 min-w-0 max-w-xs">
            <Search className="w-3.5 h-3.5 text-zinc-400 absolute left-2.5 top-1/2 -translate-y-1/2" />
            <input
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              placeholder="Search…"
              className="w-full pl-8 pr-3.5 py-1.5 text-xs border border-[#e6d8ce] rounded-full bg-[#fdfaf7] text-[#111113] placeholder-[#9c938c] focus:outline-none focus:border-[#111113]"
            />
          </div>
          <div className="flex flex-wrap items-center justify-end gap-2 shrink-0">
            <span className="text-[10px] font-semibold uppercase tracking-wider text-zinc-500">Day</span>
            <button
              type="button"
              onClick={() => setDayFilter('ALL')}
              className={`px-3 py-1 rounded-full text-[11px] font-semibold border transition cursor-pointer ${
                dayFilter === 'ALL'
                  ? 'bg-[#111113] text-white border-[#111113] shadow-2xs'
                  : 'bg-[#fdfaf7] text-[#716a65] border-[#e6d8ce] hover:bg-[#f4ebe3]'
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
              className="px-3 py-1.5 text-xs border border-[#e6d8ce] rounded-full bg-[#fdfaf7] font-semibold text-[#111113] shadow-2xs cursor-pointer"
            >
              <option value="ALL">All statuses</option>
              {CALL_STATUS_FILTER_OPTIONS.map((s) => (
                <option key={s} value={s}>
                  {s}
                </option>
              ))}
            </select>
            <select
              value={outputFilter}
              onChange={(e) => setOutputFilter(e.target.value)}
              className="px-3 py-1.5 text-xs border border-[#e6d8ce] rounded-full bg-[#fdfaf7] font-semibold text-[#111113] shadow-2xs cursor-pointer"
            >
              <option value="ALL">All outputs</option>
              {CALL_OUTPUT_FILTER_OPTIONS.map((o) => (
                <option key={o} value={o}>
                  {o}
                </option>
              ))}
            </select>
                <button
              type="button"
              onClick={exportInstantCalls}
              disabled={filtered.length === 0}
              className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-full border border-[#e6d8ce] bg-[#fdfaf7] text-[#111113] hover:bg-[#f4ebe3] disabled:opacity-40 text-[11px] font-semibold shadow-2xs cursor-pointer"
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
              className="p-1.5 rounded-full border border-[#e6d8ce] bg-[#fdfaf7] text-[#716a65] hover:bg-[#f4ebe3] hover:text-[#111113] shadow-2xs cursor-pointer"
              title="Refresh records (resets to today)"
            >
              <RefreshCw className={`w-3.5 h-3.5 ${loading ? 'animate-spin' : ''}`} />
            </button>
          </div>
        </div>

        {selectedCallIds.size > 0 && (
          <div className="bg-emerald-50 border-b border-emerald-200 px-4 py-2.5 flex items-center justify-between gap-3 text-xs">
            <div className="flex items-center gap-2 text-emerald-900 font-semibold">
              <span className="inline-flex items-center justify-center w-5 h-5 rounded-full bg-emerald-600 text-white text-[11px] font-bold">
                {selectedCallIds.size}
              </span>
              <span>{selectedCallIds.size} {selectedCallIds.size === 1 ? 'record' : 'records'} selected</span>
            </div>
            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={clearSelection}
                disabled={isBulkCalling}
                className="px-2.5 py-1 rounded-md text-[11px] font-medium text-zinc-600 hover:text-zinc-900 hover:bg-emerald-100/60 transition cursor-pointer"
              >
                Clear selection
              </button>
              <button
                type="button"
                onClick={handleBulkCallSelected}
                disabled={isBulkCalling}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-emerald-600 hover:bg-emerald-700 text-white text-xs font-bold transition shadow-xs cursor-pointer disabled:opacity-50"
              >
                {isBulkCalling ? (
                  <>
                    <RefreshCw className="w-3.5 h-3.5 animate-spin" />
                    <span>Calling {bulkCallProgress ? `${bulkCallProgress.current} of ${bulkCallProgress.total}` : '...'}</span>
                  </>
                ) : (
                  <>
                    <Phone className="w-3.5 h-3.5" />
                    <span>Call Selected ({selectedCallIds.size})</span>
                  </>
                )}
              </button>
            </div>
          </div>
        )}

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
                  activeOption === 'manual' ? ' (Bulk)' : ''
                }. Try another day or All days.`
              : activeOption === 'manual'
                ? 'No bulk calls yet. Upload a file, select leads, then click Call all.'
                : 'No Auto Instant Calls yet.'}
          </div>
        ) : (
            <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="bg-[#f7efe8]/70 border-b border-[#e6d8ce] text-[#716a65] uppercase tracking-wider text-[11px] font-semibold">
                <tr>
                  <th className="w-10 px-3 py-3 text-center">
                    <input
                      type="checkbox"
                      checked={isAllSelected}
                      onChange={toggleSelectAll}
                      className="rounded border-zinc-300 text-emerald-600 focus:ring-emerald-500 cursor-pointer"
                      title={isAllSelected ? 'Deselect all' : 'Select all'}
                    />
                  </th>
                  <th className="px-4 py-3 font-semibold">Name</th>
                  <th className="px-4 py-3 font-semibold">Num</th>
                  <th className="px-4 py-3 font-semibold">
                    <button
                      type="button"
                      onClick={() => setDateSort((current) => (current === 'desc' ? 'asc' : 'desc'))}
                      className="inline-flex items-center gap-1 uppercase tracking-wider hover:text-[#111113]"
                      title={dateSort === 'desc' ? 'Newest first. Click for oldest first.' : 'Oldest first. Click for newest first.'}
                    >
                      Date &amp; time
                      <span aria-hidden="true">{dateSort === 'desc' ? '↓' : '↑'}</span>
                    </button>
                  </th>
                  <th className="px-4 py-3 font-semibold">Duration</th>
                  {hasBilling && <th className="px-4 py-3 font-semibold">Bill</th>}
                  <th className="px-4 py-3 font-semibold">Status</th>
                  <th className="px-4 py-3 font-semibold">Output</th>
                  <th className="px-4 py-3 font-semibold">Action</th>
                  </tr>
                </thead>
              <tbody className="divide-y divide-[#ede0d5]/60">
                {filtered.map((call) => (
                  <tr
                    key={call.id}
                    className="hover:bg-[#f9f3ee]/80 cursor-pointer transition"
                    onClick={() => onSelectCall(call)}
                  >
                    <td className="w-10 px-3 py-3 text-center" onClick={(e) => e.stopPropagation()}>
                      <input
                        type="checkbox"
                        checked={selectedCallIds.has(call.id)}
                        onChange={() => toggleSelectCall(call.id)}
                        className="rounded border-zinc-300 text-emerald-600 focus:ring-emerald-500 cursor-pointer"
                      />
                    </td>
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
                      {formatDateTime(call.started_at || call.created_at)}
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
                      <CallOutputBadge
                        outcome={call.outcome}
                        status={call.status}
                        duration_seconds={call.duration_seconds}
                        size="sm"
                      />
                    </td>
                    <td className="px-4 py-3">
                      {(() => {
                        const norm = normalizeCallStatus(call.status, call.outcome, call.duration_seconds);
                        const isCalling = retryingCallId === call.id || norm === 'Calling' || call.retry_status === 'CALLING';

                        // Call in progress
                        if (isCalling) {
                          return (
                            <span className="inline-flex items-center gap-1 px-2.5 py-1 rounded-md bg-amber-50 border border-amber-200 text-amber-800 text-[11px] font-semibold animate-pulse">
                              <RefreshCw className="w-3 h-3 animate-spin" />
                              Calling…
                            </span>
                          );
                        }

                        // Always display Call and View buttons
                        return (
                          <div className="flex items-center gap-1.5">
                            <button
                              type="button"
                              onClick={(e) => {
                                e.stopPropagation();
                                handleManualRetry(call);
                              }}
                              disabled={retryingCallId === call.id || isBulkCalling}
                              className="inline-flex items-center gap-1 px-2.5 py-1 rounded-md bg-emerald-600 hover:bg-emerald-700 text-white text-[11px] font-bold transition cursor-pointer shadow-2xs disabled:opacity-50"
                              title="Call this record"
                            >
                              <Phone className="w-3 h-3" />
                              Call
                            </button>
                            <button
                              type="button"
                              onClick={(e) => {
                                e.stopPropagation();
                                onSelectCall(call);
                              }}
                              className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full border border-[#e6d8ce] bg-[#f4ebe3] text-[#111113] hover:bg-[#111113] hover:text-white text-[11px] font-medium transition shadow-2xs cursor-pointer"
                              title="View details"
                            >
                              <Eye className="w-3.5 h-3.5" />
                              View
                            </button>
                          </div>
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
