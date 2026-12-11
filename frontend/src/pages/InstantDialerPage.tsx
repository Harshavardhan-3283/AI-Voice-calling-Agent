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
  Pencil,
  X,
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
import { ATTEMPT_DEFAULT_EVENT, AttemptDefaultDetail } from '../components/calls/CallDetailDrawer';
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

function sheetRowId(row: { id?: string; phone?: string; uploadedAt?: string }, index = 0) {
  return row.id || `upl-${phoneTail(row.phone)}-${row.uploadedAt || index}`;
}

function rowAttemptIds(row: { attemptIds?: string[]; callSessionId?: string | null }) {
  if (row.attemptIds?.length) return row.attemptIds;
  return row.callSessionId ? [row.callSessionId] : [];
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
  const [callCache, setCallCache] = useState<Record<string, CallSession>>({});
  const [manualDefaults, setManualDefaults] = useState<Record<string, string>>({});
  const [manualDefaultsReady, setManualDefaultsReady] = useState(false);
  const manualDefaultKey = `instant-manual-default:${orgId}:${getApiProjectId() || 'ALL'}`;
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [searchQuery, setSearchQuery] = useState('');
  const [statusFilter, setStatusFilter] = useState('ALL');
  const [outputFilter, setOutputFilter] = useState('ALL');
  const [dateSort, setDateSort] = useState<'desc' | 'asc'>('desc');
  /** YYYY-MM-DD or 'ALL'. All days so a refresh does not hide older calls. */
  const [dayFilter, setDayFilter] = useState<string>('ALL');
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
      id?: string;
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
      defaultCallId?: string | null;
      activeBatchId?: string | null;
      attemptCount?: number;
      attemptIds?: string[];
      uploadedAt?: string;
      calledAt?: string;
    }[] | null
  >(null);
  const [selectedUploadIds, setSelectedUploadIds] = useState<Set<string>>(new Set());
  const [recordPanel, setRecordPanel] = useState<{ id: string; editing: boolean } | null>(null);
  const [recordDraft, setRecordDraft] = useState({
    name: '',
    phone: '',
    email: '',
    city: '',
    lead_context: '',
  });
  const [recordError, setRecordError] = useState<string | null>(null);
  const [callingRowIds, setCallingRowIds] = useState<Set<string>>(new Set());
  const bulkRowsRef = useRef(bulkRows);
  bulkRowsRef.current = bulkRows;
  const [isCallingUploads, setIsCallingUploads] = useState(false);
  const [bulkBatchId, setBulkBatchId] = useState<string | null>(null);
  const [recentFormLeads, setRecentFormLeads] = useState<import('../types').RecentApiSubmissionItem[]>([]);
  const [loadingFormLeads, setLoadingFormLeads] = useState(false);
  const [callingFormLeadId, setCallingFormLeadId] = useState<string | null>(null);
  const [formDefaults, setFormDefaults] = useState<Record<string, string>>({});
  const [bulkHydrated, setBulkHydrated] = useState(false);
  const bulkStorageKey = `instant-bulk-sheet-cleared:${orgId}:${getApiProjectId() || 'ALL'}`;

  useEffect(() => {
    let cancelled = false;
    setBulkHydrated(false);
    (async () => {
      try {
        const raw = localStorage.getItem(bulkStorageKey);
        const saved = raw
          ? (JSON.parse(raw) as {
              confirm?: typeof bulkConfirm;
              rows?: typeof bulkRows;
              batchId?: string | null;
            })
          : null;
        const savedRows = Array.isArray(saved?.rows) ? saved.rows : [];
        let apiRows: typeof savedRows = [];
        let apiConfirm: typeof bulkConfirm = null;
        let apiBatch: string | null = null;
        try {
          const latest = await api.getLatestBulkUpload(getApiProjectId());
          if (latest?.rows?.length) {
            apiRows = latest.rows;
            apiConfirm = latest.confirm || null;
            apiBatch = latest.batch_id || null;
          }
        } catch {
          /* local sheet still restores */
        }
        const stamp = (list: typeof savedRows) =>
          list.map((row, index) => ({ ...row, id: sheetRowId(row, index) }));
        const savedStamped = stamp(savedRows);
        const savedPhones = new Set(savedStamped.map((row) => phoneTail(row.phone)));
        const apiStamped = stamp(apiRows).filter((row) => !savedPhones.has(phoneTail(row.phone)));
        const rows = [...savedStamped, ...apiStamped];
        if (!cancelled && rows.length) {
          const confirm = saved?.confirm || apiConfirm;
          setBulkConfirm(
            confirm
              ? {
                  ...confirm,
                  extracted: rows.length,
                  rowsInFile: Math.max(confirm.rowsInFile || 0, rows.length),
                }
              : null
          );
          setBulkRows(rows);
          setBulkBatchId(saved?.batchId || apiBatch);
        }
      } catch {
        /* keep the in-memory sheet */
      }
      if (!cancelled) setBulkHydrated(true);
    })();
    return () => {
      cancelled = true;
    };
  }, [bulkStorageKey]);

  useEffect(() => {
    if (!bulkHydrated) return;
    try {
      if (!bulkConfirm && !bulkRows?.length) {
        localStorage.removeItem(bulkStorageKey);
        return;
      }
      localStorage.setItem(
        bulkStorageKey,
        JSON.stringify({ confirm: bulkConfirm, rows: bulkRows, batchId: bulkBatchId })
      );
    } catch {
      /* storage full or blocked */
    }
  }, [bulkHydrated, bulkConfirm, bulkRows, bulkBatchId, bulkStorageKey]);

  const callSource = activeOption === 'auto' ? 'INSTANT_AUTO' : 'INSTANT_MANUAL';

  const loadCalls = useCallback(async (opts?: { silent?: boolean }) => {
    if (!opts?.silent) setLoading(true);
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
    let timer = 0;

    const pollBatch = async () => {
      try {
        const res = await api.getBulkBatchStatus(bulkBatchId);
        if (cancelled || !Array.isArray(res?.jobs)) return;
        const ownsBatch = (bulkRowsRef.current || []).some((row) => row.activeBatchId === bulkBatchId);
        if (!ownsBatch) {
          window.clearInterval(timer);
          return;
        }
        const byTail = new Map(res.jobs.map((j) => [phoneTail(j.phone), j]));
        const finishedIds: string[] = [];
        setBulkRows((prev) =>
          (prev || []).map((row) => {
            // Only the row that was just clicked for this batch may change.
            if (row.activeBatchId !== bulkBatchId) return row;
            const job = byTail.get(phoneTail(row.phone));
            if (!job) return row;
            const next = {
              ...row,
              jobStatus: job.job_status,
              callStatus: job.call_status,
              outcome: job.outcome,
              error: job.last_error,
              callSessionId: job.call_session_id,
            };
            if (
              next.jobStatus === row.jobStatus &&
              next.callStatus === row.callStatus &&
              next.outcome === row.outcome &&
              next.error === row.error &&
              next.callSessionId === row.callSessionId
            ) {
              return row;
            }
            const js = (next.jobStatus || '').toUpperCase();
            const cs = (next.callStatus || '').toUpperCase();
            const settled =
              ['FAILED', 'DEAD', 'CANCELLED', 'COMPLETED'].includes(js) &&
              (!cs || !BULK_STILL_RUNNING.has(cs));
            if (settled) finishedIds.push(sheetRowId(row));
            return next;
          })
        );
        if (finishedIds.length) {
          setCallingRowIds((prev) => {
            const next = new Set(prev);
            finishedIds.forEach((id) => next.delete(id));
            return next;
          });
        }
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
        setBulkConfirm((prev) => {
          if (!prev) return prev;
          if (anyRunning) {
            if (prev.status === 'Queued') return prev;
            return { ...prev, status: 'Queued' };
          }
          if (prev.status === 'Queued' || prev.status === 'Processing') {
            const status = jobFailures > 0 ? (jobPlaced > 0 ? 'Partial' : 'Failed') : 'Completed';
            if (prev.status === status) return prev;
            return { ...prev, status };
          }
          return prev;
        });
        if (!anyRunning) {
          window.clearInterval(timer);
          await loadCalls({ silent: true });
        }
      } catch {
        /* retry next tick */
      }
    };

    void pollBatch();
    timer = window.setInterval(() => {
      void pollBatch();
    }, 4000);
    return () => {
      cancelled = true;
      window.clearInterval(timer);
    };
  }, [bulkBatchId, shouldPollBulk, loadCalls]);

  const loadFormSubmissions = useCallback(async (silent = false) => {
    if (!silent) setLoadingFormLeads(true);
    try {
      const items = await api.getRecentApiSubmissions(200);
      setRecentFormLeads(Array.isArray(items) ? items : []);
    } catch {
      if (!silent) setRecentFormLeads([]);
    } finally {
      if (!silent) setLoadingFormLeads(false);
    }
  }, []);

  useEffect(() => {
    if (activeOption === 'auto' && autoSubMode === 'form') {
      void loadFormSubmissions();
      const timer = window.setInterval(() => {
        void loadFormSubmissions(true);
        void loadCalls({ silent: true });
      }, 4000);
      return () => window.clearInterval(timer);
    }
  }, [activeOption, autoSubMode, loadFormSubmissions, loadCalls]);

  const handleCallFormSubmissionLead = async (item: import('../types').RecentApiSubmissionItem) => {
    setCallingFormLeadId(item.id);
    setBanner(null);
    setFormError(null);
    const attempts = item.attempts || [];
    const previous = attempts.length ? attempts[attempts.length - 1].id : undefined;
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
        previous_call_id: previous,
        event_id: `form_call_${item.id}_${Date.now()}`,
      });
      if (res.call_id) {
        setFormDefaults((prev) => ({ ...prev, [item.id]: res.call_id }));
      }
      setBanner(
        previous
          ? `Attempt ${attempts.length + 1} started for ${item.name}.`
          : `Attempt 1 started for ${item.name}.`
      );
      await Promise.all([loadCalls({ silent: true }), loadFormSubmissions(true)]);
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

  useEffect(() => {
    if (!calls.length) return;
    setCallCache((prev) => {
      let changed = false;
      const next = { ...prev };
      for (const call of calls) {
        if (next[call.id] !== call) {
          next[call.id] = call;
          changed = true;
        }
      }
      return changed ? next : prev;
    });
  }, [calls]);

  useEffect(() => {
    const onDefault = (event: Event) => {
      const detail = (event as CustomEvent<AttemptDefaultDetail>).detail;
      if (!detail?.callId) return;
      setCallCache((prev) => {
        const existing = prev[detail.callId];
        const nextCall: CallSession = {
          ...(existing || {
            id: detail.callId,
            call_code: '',
            organization_id: '',
            lead_id: '',
            direction: 'OUTBOUND',
            started_at: '',
            duration_seconds: 0,
            customer_speaking_seconds: 0,
            ai_speaking_seconds: 0,
            status: '',
            outcome: '',
            ai_participated: false,
            created_at: '',
          }),
          id: detail.callId,
          status: detail.status || existing?.status || '',
          outcome: detail.outcome ?? existing?.outcome ?? '',
          duration_seconds: detail.duration_seconds ?? existing?.duration_seconds ?? 0,
          started_at: detail.started_at || existing?.started_at || '',
        };
        return { ...prev, [detail.callId]: nextCall };
      });
      const chain = (detail.chainIds || []).filter(Boolean);
      const root = chain[0] || detail.callId;
      setManualDefaults((prev) => (prev[root] === detail.callId ? prev : { ...prev, [root]: detail.callId }));
      setFormDefaults((prev) => {
        const owner = recentFormLeads.find((item) =>
          (item.attempts || []).some((attempt) => attempt.id === detail.callId || chain.includes(attempt.id))
        );
        if (!owner || prev[owner.id] === detail.callId) return prev;
        return { ...prev, [owner.id]: detail.callId };
      });
      setBulkRows((prev) => {
        if (!prev) return prev;
        let changed = false;
        const next = prev.map((row) => {
          const ids = rowAttemptIds(row);
          const owns =
            ids.includes(detail.callId) || chain.some((id) => ids.includes(id));
          if (!owns) return row;
          const attemptIds = chain.length >= ids.length ? chain : ids;
          if (row.defaultCallId === detail.callId && attemptIds.join() === ids.join()) return row;
          changed = true;
          return {
            ...row,
            defaultCallId: detail.callId,
            attemptIds,
            attemptCount: attemptIds.length,
          };
        });
        return changed ? next : prev;
      });
    };
    window.addEventListener(ATTEMPT_DEFAULT_EVENT, onDefault);
    return () => window.removeEventListener(ATTEMPT_DEFAULT_EVENT, onDefault);
  }, [recentFormLeads]);

  useEffect(() => {
    try {
      const raw = localStorage.getItem(manualDefaultKey);
      const parsed = raw ? (JSON.parse(raw) as Record<string, string>) : {};
      setManualDefaults(parsed && typeof parsed === 'object' ? parsed : {});
    } catch {
      setManualDefaults({});
    }
    setManualDefaultsReady(true);
  }, [manualDefaultKey]);

  useEffect(() => {
    if (!manualDefaultsReady) return;
    try {
      localStorage.setItem(manualDefaultKey, JSON.stringify(manualDefaults));
    } catch {
      /* storage full or blocked */
    }
  }, [manualDefaults, manualDefaultsReady, manualDefaultKey]);

  useEffect(() => {
    if (!calls.length) return;
    setBulkRows((prev) => {
      if (!prev?.length) return prev;
      let changed = false;
      const next = prev.map((row) => {
        const ids = rowAttemptIds(row);
        if (!ids.length) return row;
        const roots = new Set(ids);
        const uploaded = Date.parse(row.uploadedAt || '');
        const linked = calls.filter((call) => {
          if (ids.includes(call.id)) return true;
          if (!call.original_call_id || !roots.has(call.original_call_id)) return false;
          const started = Date.parse(call.started_at || call.created_at || '');
          return Number.isNaN(uploaded) || Number.isNaN(started) || started >= uploaded - 5000;
        });
        if (!linked.length) return row;
        linked.sort(
          (a, b) => Date.parse(a.started_at || a.created_at || '') - Date.parse(b.started_at || b.created_at || '')
        );
        const attemptIds = linked.map((call) => call.id);
        ids.forEach((id) => {
          if (!attemptIds.includes(id)) attemptIds.push(id);
        });
        const latest = attemptIds[attemptIds.length - 1] || row.callSessionId || null;
        const grew = attemptIds.length > ids.length;
        if (!grew && attemptIds.join() === ids.join() && row.callSessionId === latest) return row;
        if (!grew && row.attemptIds?.join() === attemptIds.join() && row.callSessionId === latest) return row;
        changed = true;
        return {
          ...row,
          attemptIds,
          attemptCount: attemptIds.length,
          callSessionId: latest,
          defaultCallId: grew ? latest : row.defaultCallId || latest,
        };
      });
      return changed ? next : prev;
    });
  }, [calls]);

  // Replace a stored QUEUED label with the call's real status once the session is loaded.
  // A finished call must not stay QUEUED, and a number's older attempts stay as their own rows.
  useEffect(() => {
    const LIVE = new Set(['QUEUED', 'PENDING', 'RINGING', 'IN_PROGRESS', 'CALLING', 'RUNNING']);
    setBulkRows((prev) => {
      if (!prev?.length || !calls.length) return prev;
      const claimed = new Set<string>();
      let changed = false;
      const withKnown = prev.map((row) => {
        const matched = row.callSessionId ? calls.find((call) => call.id === row.callSessionId) : undefined;
        if (!matched) return row;
        claimed.add(matched.id);
        const status = matched.status || row.jobStatus;
        if (
          row.jobStatus === status &&
          row.callStatus === status &&
          (row.outcome || null) === (matched.outcome || null)
        ) {
          return row;
        }
        changed = true;
        return {
          ...row,
          jobStatus: status,
          callStatus: status,
          outcome: matched.outcome || row.outcome,
        };
      });
      const next = withKnown.map((row) => {
        if (
          row.callSessionId &&
          claimed.has(row.callSessionId) &&
          calls.some((call) => call.id === row.callSessionId)
        ) {
          return row;
        }
        const js = (row.jobStatus || 'UPLOADED').toUpperCase();
        if (!LIVE.has(js)) return row;
        if (callingRowIds.has(sheetRowId(row))) return row;
        if (row.callSessionId) return row;
        const started = Date.parse(row.calledAt || '');
        if (!Number.isNaN(started) && Date.now() - started < 45000) return row;
        changed = true;
        if (row.error) return { ...row, jobStatus: 'FAILED', callStatus: 'FAILED' };
        return { ...row, jobStatus: 'UPLOADED', callStatus: null, outcome: null, callSessionId: null };
      });
      return changed ? next : prev;
    });
  }, [calls, callingRowIds]);

  useEffect(() => {
    const LIVE = new Set(['QUEUED', 'PENDING', 'RINGING', 'IN_PROGRESS', 'CALLING', 'RUNNING']);
    const pending = (bulkRows || []).some((row) => {
      if (callingRowIds.has(sheetRowId(row))) return true;
      const matched = row.callSessionId ? calls.find((call) => call.id === row.callSessionId) : undefined;
      if (!matched) {
        const started = Date.parse(row.calledAt || '');
        return LIVE.has((row.jobStatus || '').toUpperCase()) && !Number.isNaN(started) && Date.now() - started < 45000;
      }
      const raw = (matched.status || '').toUpperCase();
      if (!LIVE.has(raw)) return false;
      const started = Date.parse(row.calledAt || matched.started_at || matched.created_at || '');
      return Number.isNaN(started) || Date.now() - started < 120000;
    });
    if (!pending) return;
    const timer = window.setInterval(() => {
      void loadCalls({ silent: true });
    }, 4000);
    return () => window.clearInterval(timer);
  }, [bulkRows, calls, callingRowIds, loadCalls]);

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

  const manualAttemptMode = activeOption === 'auto' && autoSubMode === 'manual_entry';

  const manualEntryRows = useMemo(() => {
    if (!manualAttemptMode) return [];
    const groups = new Map<string, CallSession[]>();
    for (const call of calls) {
      if (!isManualEntryRecord(call)) continue;
      const root = call.original_call_id || call.id;
      const bucket = groups.get(root);
      if (bucket) bucket.push(call);
      else groups.set(root, [call]);
    }
    const rows: {
      rootId: string;
      attempts: CallSession[];
      latest: CallSession;
      display: CallSession;
      attemptNo: number;
    }[] = [];
    groups.forEach((list, rootId) => {
      const attempts = [...list].sort(
        (a, b) => Date.parse(a.started_at || a.created_at || '') - Date.parse(b.started_at || b.created_at || '')
      );
      const latest = attempts[attempts.length - 1];
      const display = attempts.find((item) => item.id === manualDefaults[rootId]) || latest;
      rows.push({
        rootId,
        attempts,
        latest,
        display,
        attemptNo: attempts.findIndex((item) => item.id === display.id) + 1,
      });
    });
    return rows.sort((a, b) => compareCallsByTime(a.display, b.display, dateSort));
  }, [manualAttemptMode, calls, manualDefaults, dateSort]);

  const visibleManualRows = useMemo(() => {
    return manualEntryRows.filter(({ display }) => {
      if (dayFilter !== 'ALL' && callDay(display.started_at || display.created_at) !== dayFilter) return false;
      if (
        statusFilter !== 'ALL' &&
        normalizeCallStatus(display.status, display.outcome, display.duration_seconds) !== statusFilter
      ) {
        return false;
      }
      if (
        outputFilter !== 'ALL' &&
        normalizeCallOutput(display.outcome, display.status, display.duration_seconds) !== outputFilter
      ) {
        return false;
      }
      return true;
    });
  }, [manualEntryRows, dayFilter, statusFilter, outputFilter]);

  const listedRows = useMemo(() => {
    if (manualAttemptMode) {
      return visibleManualRows.map((row) => ({
        key: row.rootId,
        selectId: row.rootId,
        call: row.display,
        latest: row.latest,
        attemptNo: row.attemptNo,
        showAttempt: true,
      }));
    }
    return filtered.map((call) => ({
      key: call.id,
      selectId: call.id,
      call,
      latest: call,
      attemptNo: (call.retry_attempt || 0) + 1,
      showAttempt: false,
    }));
  }, [manualAttemptMode, visibleManualRows, filtered]);

  const showingSheet = activeOption === 'manual' && (bulkRows?.length || 0) > 0;
  const visibleSheetRows = useMemo(() => {
    if (!showingSheet || !bulkRows) return [];
    const q = searchQuery.trim().toLowerCase();
    return bulkRows.filter((row) => {
      if (!q) return true;
      return `${row.name} ${row.phone}`.toLowerCase().includes(q);
    });
  }, [showingSheet, bulkRows, searchQuery]);

  const historyCalls = useMemo(() => {
    // A call on an uploaded number stays on that row. It must not appear as a new table row.
    if (showingSheet) return [];
    const shownIds = new Set<string>();
    const sheetPhones = new Set<string>();
    (bulkRows || []).forEach((row) => {
      if (row.callSessionId) shownIds.add(row.callSessionId);
      (row.attemptIds || []).forEach((id) => shownIds.add(id));
      const tail = phoneTail(row.phone);
      if (tail) sheetPhones.add(tail);
    });
    const rows = calls.filter((call) => {
      if (shownIds.has(call.id)) return false;
      if (sheetPhones.has(phoneTail(call.lead_phone || call.lead?.phone || call.called_number))) return false;
      if (dayFilter !== 'ALL' && callDay(call.started_at || call.created_at) !== dayFilter) return false;
      if (
        statusFilter !== 'ALL' &&
        normalizeCallStatus(call.status, call.outcome, call.duration_seconds) !== statusFilter
      ) {
        return false;
      }
      if (
        outputFilter !== 'ALL' &&
        normalizeCallOutput(call.outcome, call.status, call.duration_seconds) !== outputFilter
      ) {
        return false;
      }
      return isBulkUploadRecord(call);
    });
    return [...rows].sort((a, b) => compareCallsByTime(a, b, dateSort));
  }, [bulkRows, calls, dayFilter, statusFilter, outputFilter, dateSort, showingSheet]);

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
  const [duplicatePhones, setDuplicatePhones] = useState<string[] | null>(null);
  const fileInputRef = useRef<HTMLInputElement>(null);

  // Automatically clear row selections whenever status, output, day, tab, sub-mode, or search filter changes
  useEffect(() => {
    setSelectedCallIds(new Set());
  }, [statusFilter, outputFilter, dayFilter, activeOption, autoSubMode, searchQuery]);

  const isAllSelected = useMemo(() => {
    return listedRows.length > 0 && listedRows.every((row) => selectedCallIds.has(row.selectId));
  }, [listedRows, selectedCallIds]);

  const toggleSelectAll = () => {
    if (isAllSelected) {
      setSelectedCallIds(new Set());
    } else {
      setSelectedCallIds(new Set(listedRows.map((row) => row.selectId)));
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

  const placeManualFollowUp = async (latest: CallSession) => {
    const targetName = latest.lead_name || latest.lead?.name || 'Customer';
    const targetPhone = latest.lead_phone || latest.lead?.phone || latest.called_number || '';
    const result = await api.triggerInstantCall({
      name: targetName,
      phone: targetPhone,
      email: latest.lead?.email || undefined,
      city: latest.lead_company || latest.lead?.company || 'Hyderabad',
      lead_context: latest.lead_requirement || latest.lead?.requirement || 'Direct service introduction call',
      target_goal: 'Book Site Visit',
      organization_id: orgId,
      call_source: 'INSTANT_AUTO',
      call_type: 'manual_entry',
      platform_source: 'Manual Lead Entry',
      preferred_language: latest.language || latest.lead?.preferred_language || undefined,
      event_id: `manual_call_${latest.id}_${Date.now()}`,
      consent_given: true,
      consent_text: 'I confirm this person agreed to receive a call, including from an AI voice agent.',
      consent_captured_by: 'CRM user',
      previous_call_id: latest.id,
    });
    const root = latest.original_call_id || latest.id;
    if (result?.call_id) {
      setManualDefaults((prev) => ({ ...prev, [root]: result.call_id }));
    }
    return result;
  };

  const handleManualRetry = async (call: CallSession) => {
    setRetryingCallId(call.id);
    setBanner(null);
    try {
      if (manualAttemptMode) {
        await placeManualFollowUp(call);
        const targetName = call.lead_name || call.lead?.name || 'Customer';
        setBanner(`Call started for ${targetName}.`);
        setTimeout(() => setBanner(null), 5000);
        await loadCalls({ silent: true });
        return;
      }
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

  const handleManualCallSelected = async () => {
    const chosen = visibleManualRows.filter((row) => selectedCallIds.has(row.rootId));
    if (chosen.length === 0) return;
    setIsBulkCalling(true);
    setBulkCallProgress({ current: 0, total: chosen.length });
    setBanner(null);
    let placed = 0;
    let failed = 0;
    try {
      for (const row of chosen) {
        setBulkCallProgress({ current: placed + failed + 1, total: chosen.length });
        try {
          await placeManualFollowUp(row.latest);
          placed += 1;
        } catch {
          failed += 1;
        }
      }
      setBanner(
        placed > 0
          ? `Call started for ${placed} lead${placed === 1 ? '' : 's'}.`
          : 'No calls were placed.'
      );
    } finally {
      setIsBulkCalling(false);
      setBulkCallProgress(null);
      setSelectedCallIds(new Set());
      await loadCalls({ silent: true });
      setTimeout(() => setBanner(null), 5000);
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
    const rows = listedRows.map(({ call }) => {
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
    setDuplicatePhones(null);
    setBulkUploading(true);
    setBulkProgress('Reading file…');

    try {
      const rows = await parseExcelOrCsv(file);
      if (rows.length === 0) {
        setFormError('File has no data rows. Put headers in row 1 and leads from row 2.');
        if (!bulkRows?.length) {
          setBulkConfirm({
            fileName: file.name,
            rowsInFile: 0,
            extracted: 0,
            placed: 0,
            failed: 0,
            skipped: 0,
            status: 'Failed',
          });
        }
        return;
      }

      const parsed = rows.map((row) => {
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
      });

      const seenNumbers = new Set<string>();
      const duplicated = new Set<string>();
      const leads: typeof parsed = [];
      for (const lead of parsed) {
        if (lead.digits.length < 10 || !lead.name) continue;
        const key = lead.digits.slice(-10);
        // A duplicate is a second copy inside this file. A number already saved is still valid.
        if (seenNumbers.has(key)) {
          duplicated.add(key);
          continue;
        }
        seenNumbers.add(key);
        leads.push(lead);
      }

      if (duplicated.size > 0) {
        setDuplicatePhones(Array.from(duplicated));
      }

      const dedupedLeads: typeof leads = [];
      const seenTails = new Set<string>();
      for (const l of leads) {
        const tail = phoneTail(l.phone);
        if (seenTails.has(tail)) continue;
        seenTails.add(tail);
        dedupedLeads.push(l);
      }

      const skipped = rows.length - leads.length;

      if (leads.length === 0) {
        if (duplicated.size > 0) {
          setBanner('Mobile numbers are duplicated. Existing rows were kept.');
          setTimeout(() => setBanner(null), 7000);
          return;
        }
        const sample = rows[0] || {};
        const cols = Object.keys(sample).join(', ') || '(none)';
        const sampleName = pickField(sample, 'name', 'lead_name', 'customer_name', 'full_name');
        const samplePhone = pickField(sample, 'phone', 'mobile', 'phone_number', 'contact');
        const sampleDigits = phoneDigits(samplePhone);
        if (!bulkRows?.length) {
          setBulkConfirm({
            fileName: file.name,
            rowsInFile: rows.length,
            extracted: 0,
            placed: 0,
            failed: 0,
            skipped: rows.length,
            status: 'Failed',
          });
        }
        setFormError(
          `No valid leads found. Columns seen: ${cols}. ` +
            `Row 1 → name="${sampleName || '(empty)'}", phone="${samplePhone || '(empty)'}"` +
            (sampleDigits ? ` (${sampleDigits.length} digits)` : '') +
            `. Tip: format Phone column as Text in Excel (not Number), min 10 digits.`
        );
        return;
      }

      setSelectedUploadIds(new Set());
      const uploadedAt = new Date().toISOString();
      setBulkRows((prev) => {
        const existing = (prev || []).map((row, index) => ({ ...row, id: sheetRowId(row, index) }));
        const fresh = leads.map((lead, index) => ({
          id: `upl-${uploadedAt}-${index}-${lead.digits.slice(-10)}`,
          name: lead.name,
          phone: lead.phone,
          email: lead.email,
          city: lead.city,
          lead_context: lead.lead_context,
          target_goal: lead.target_goal,
          language: lead.language || bulkLanguage || undefined,
          jobStatus: 'UPLOADED' as const,
          uploadedAt,
        }));
        return [...fresh, ...existing];
      });
      setBulkProgress(`Saving ${leads.length} leads…`);
      const shownAfterUpload = (bulkRows?.length || 0) + leads.length;
      setBulkConfirm((prev) => ({
        fileName: file.name,
        rowsInFile: (prev?.rowsInFile || 0) + rows.length,
        extracted: shownAfterUpload,
        placed: prev?.placed || 0,
        failed: prev?.failed || 0,
        skipped: (prev?.skipped || 0) + skipped,
        status: 'Processing',
      }));
      const saved = await api.bulkImportLeads({
        queue_calls: false,
        project_id: getApiProjectId(),
        language: bulkLanguage || undefined,
        file_name: file.name,
        rows_in_file: rows.length,
        skipped_count: skipped,
        leads: leads.map((lead) => ({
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
      setBulkConfirm((prev) => ({
        fileName: file.name,
        rowsInFile: prev?.rowsInFile || rows.length,
        extracted: prev?.extracted || shownAfterUpload,
        placed: prev?.placed || 0,
        failed: (prev?.failed || 0) + (saved.invalid_count || 0),
        skipped: prev?.skipped || skipped,
        status: 'Uploaded',
      }));
      setBanner(`${leads.length} leads uploaded. Select the rows you want, then click Call all.`);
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

  const openRecordPanel = (rowKey: string, editing: boolean) => {
    const row = (bulkRowsRef.current || []).find((item) => sheetRowId(item) === rowKey);
    if (!row) return;
    setRecordDraft({
      name: row.name || '',
      phone: row.phone || '',
      email: row.email || '',
      city: row.city || '',
      lead_context: row.lead_context || '',
    });
    setRecordError(null);
    setRecordPanel({ id: rowKey, editing });
  };

  const saveRecordEdit = () => {
    if (!recordPanel) return;
    const name = recordDraft.name.trim();
    const email = recordDraft.email.trim();
    const digits = recordDraft.phone.replace(/\D/g, '');
    if (!name) {
      setRecordError('Name is required');
      return;
    }
    if (!/^(?:91)?[6-9]\d{9}$/.test(digits)) {
      setRecordError('Enter a valid Indian mobile number');
      return;
    }
    if (email && !/^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$/.test(email)) {
      setRecordError('Enter a valid email address');
      return;
    }
    const phone = digits.length === 10 ? `+91${digits}` : `+91${digits.slice(-10)}`;
    setBulkRows((prev) =>
      (prev || []).map((row) =>
        sheetRowId(row) === recordPanel.id
          ? {
              ...row,
              name,
              phone,
              email,
              city: recordDraft.city.trim() || row.city,
              lead_context: recordDraft.lead_context.trim() || row.lead_context,
            }
          : row
      )
    );
    setRecordError(null);
    setRecordPanel(null);
  };

  const uploadKey = (phone: string) => phoneTail(phone);

  const toggleUploadRow = (id: string) => {
    setSelectedUploadIds((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  };

  const allUploadsSelected =
    visibleSheetRows.length > 0 && visibleSheetRows.every((row) => selectedUploadIds.has(sheetRowId(row)));

  const toggleAllUploads = () => {
    if (!visibleSheetRows.length) return;
    if (allUploadsSelected) {
      setSelectedUploadIds(new Set());
      return;
    }
    setSelectedUploadIds(new Set(visibleSheetRows.map((row) => sheetRowId(row))));
  };

  const placeBulkInstantCall = (lead: {
    name: string;
    phone: string;
    email?: string;
    city?: string;
    lead_context?: string;
    target_goal?: string;
    language?: string;
    eventKey: string;
    previousCallId?: string;
  }) =>
    api.triggerInstantCall({
      name: lead.name,
      phone: lead.phone,
      email: lead.email || undefined,
      city: lead.city || 'Hyderabad',
      lead_context: lead.lead_context || 'Bulk Excel upload',
      target_goal: lead.target_goal || 'Book Site Visit',
      organization_id: orgId,
      call_source: 'INSTANT_MANUAL',
      call_type: 'bulk_call',
      platform_source: 'Bulk Excel',
      preferred_language: lead.language,
      language_mode: lead.language,
      event_id: `bulk_call_${lead.eventKey}_${Date.now()}`,
      previous_call_id: lead.previousCallId,
      consent_given: true,
      consent_text:
        'I confirm this person agreed to receive a call, including from an AI voice agent, and post-call WhatsApp messages if requested.',
      consent_captured_by: 'Bulk Excel',
    });

  const callExistingBulkRecord = async (call: CallSession) => {
    if (retryingCallId === call.id) return;
    const phone = call.lead_phone || call.lead?.phone || call.called_number || '';
    const name = call.lead_name || call.lead?.name || 'Customer';
    setRetryingCallId(call.id);
    setFormError(null);
    try {
      const owner = (bulkRowsRef.current || []).find(
        (row) => phoneTail(row.phone) === phoneTail(phone)
      );
      const result = await placeBulkInstantCall({
        name: owner?.name || name,
        phone: owner?.phone || phone,
        email: owner?.email,
        city: owner?.city,
        lead_context: owner?.lead_context,
        target_goal: owner?.target_goal,
        eventKey: owner ? sheetRowId(owner) : call.id,
        language: owner?.language || bulkLanguage || undefined,
        previousCallId: owner?.callSessionId || call.id,
      });
      if (owner && result?.call_id) {
        const ownerId = sheetRowId(owner);
        setBulkRows((prev) =>
          (prev || []).map((row) => {
            if (sheetRowId(row) !== ownerId) return row;
            const priorIds = rowAttemptIds(row);
            const attemptIds = priorIds.includes(result.call_id) ? priorIds : [...priorIds, result.call_id];
            return {
              ...row,
              callSessionId: result.call_id,
              defaultCallId: result.call_id,
              attemptIds,
              attemptCount: attemptIds.length,
              calledAt: new Date().toISOString(),
              jobStatus: result.status || row.jobStatus,
              callStatus: result.status || row.callStatus,
              outcome: result.outcome || row.outcome,
            };
          })
        );
      }
      setBanner(`Call started for ${name}.`);
      setTimeout(() => setBanner(null), 5000);
      await loadCalls({ silent: true });
    } catch (err: any) {
      setFormError(err?.message || 'Could not place call');
    } finally {
      setRetryingCallId(null);
    }
  };

  const handleCallAllUploaded = async (onlyId?: string) => {
    if (!bulkRows || (!onlyId && isCallingUploads)) return;
    if (onlyId && callingRowIds.has(onlyId)) return;
    const chosen = bulkRows.filter((row) =>
      onlyId ? sheetRowId(row) === onlyId : selectedUploadIds.has(sheetRowId(row))
    );
    if (chosen.length === 0) return;
    if (bulkLimit > 0 && chosen.length > bulkLimit) {
      setFormError(
        `You can call at most ${bulkLimit} lead${bulkLimit === 1 ? '' : 's'} at a time. ${chosen.length} are selected.`
      );
      return;
    }
    const single = Boolean(onlyId);
    if (!single) {
      setIsCallingUploads(true);
      setBulkProgress(`Calling ${chosen.length} selected lead${chosen.length === 1 ? '' : 's'}…`);
    }
    setFormError(null);
    setCallingRowIds((prev) => {
      const next = new Set(prev);
      chosen.forEach((row) => next.add(sheetRowId(row)));
      return next;
    });
    let placed = 0;
    let failed = 0;
    try {
      for (const lead of chosen) {
        const id = sheetRowId(lead);
        const language = lead.language || bulkLanguage || undefined;
        try {
          const result = await placeBulkInstantCall({
            name: lead.name,
            phone: lead.phone,
            email: lead.email,
            city: lead.city,
            lead_context: lead.lead_context,
            target_goal: lead.target_goal,
            language,
            eventKey: id,
            previousCallId: lead.callSessionId || undefined,
          });
          placed += 1;
          setBulkRows((prev) =>
            (prev || []).map((row) => {
              if (sheetRowId(row) !== id) return row;
              const priorIds = row.attemptIds?.length
                ? row.attemptIds
                : row.callSessionId
                  ? [row.callSessionId]
                  : [];
              const nextId = result.call_id || row.callSessionId || '';
              const attemptIds = nextId && !priorIds.includes(nextId) ? [...priorIds, nextId] : priorIds;
              return {
                ...row,
                jobStatus: result.status || 'QUEUED',
                callStatus: result.status || 'QUEUED',
                callSessionId: nextId || row.callSessionId,
                defaultCallId: nextId || row.defaultCallId || row.callSessionId,
                outcome: result.outcome || 'PENDING',
                error: null,
                activeBatchId: null,
                calledAt: new Date().toISOString(),
                attemptIds,
                attemptCount: attemptIds.length,
              };
            })
          );
        } catch (err: any) {
          failed += 1;
          const message = err?.message || 'Could not place call';
          setFormError(message);
          setBulkRows((prev) =>
            (prev || []).map((row) =>
              sheetRowId(row) === id ? { ...row, jobStatus: 'FAILED', activeBatchId: null, error: message } : row
            )
          );
        } finally {
          setCallingRowIds((prev) => {
            const next = new Set(prev);
            next.delete(id);
            return next;
          });
        }
      }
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
      setSelectedUploadIds(new Set());
      setBanner(
        placed > 0
          ? `Call started for ${placed} lead${placed === 1 ? '' : 's'}.`
          : 'No calls were placed. Check the row status.'
      );
      setTimeout(() => setBanner(null), 7000);
      await loadCalls({ silent: true });
    } finally {
      if (!single) setIsCallingUploads(false);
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
                    <code className="font-mono bg-zinc-100 px-1 rounded">/api/v1/applications/submit</code> with an API key appear here and dial immediately as Attempt 1.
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

              <div className="grid grid-cols-2 sm:grid-cols-4 gap-2">
                {[
                  {
                    label: 'Forms submitted',
                    value: recentFormLeads[0]?.submitted_count ?? recentFormLeads.length,
                  },
                  {
                    label: 'Called',
                    value: recentFormLeads.filter((item) => (item.attempts || []).length > 0).length,
                  },
                  {
                    label: 'Answered',
                    value: recentFormLeads.filter((item) => {
                      const attempts = item.attempts || [];
                      const shown =
                        attempts.find((attempt) => attempt.id === formDefaults[item.id]) ||
                        attempts[attempts.length - 1];
                      return shown
                        ? normalizeCallStatus(shown.status || '', shown.outcome || '', shown.duration_seconds) ===
                            'Answered'
                        : false;
                    }).length,
                  },
                  {
                    label: 'Failed',
                    value: recentFormLeads.filter((item) => {
                      const attempts = item.attempts || [];
                      const shown = attempts[attempts.length - 1];
                      const status = shown
                        ? normalizeCallStatus(shown.status || '', shown.outcome || '', shown.duration_seconds)
                        : '';
                      return status === 'Failed' || (item.call_status || '').toUpperCase() === 'BLOCKED';
                    }).length,
                  },
                ].map((stat) => (
                  <div
                    key={stat.label}
                    className="bg-white border border-[#e6d8ce] rounded-xl px-3 py-2 text-center"
                  >
                    <div className="text-sm font-bold text-[#111113] tabular-nums">{stat.value}</div>
                    <div className="text-[10px] uppercase tracking-wider text-[#716a65] font-semibold mt-0.5">
                      {stat.label}
                    </div>
                  </div>
                ))}
              </div>

              {formError && (
                <div className="text-xs text-red-600 flex items-center gap-1">
                  <AlertCircle className="w-3.5 h-3.5" />
                  {formError}
                </div>
              )}

              {recentFormLeads.length === 0 ? (
                <div className="rounded-2xl border border-dashed border-[#e6d8ce] bg-white/70 p-4 text-xs text-[#716a65]">
                  {loadingFormLeads
                    ? 'Loading recent form submissions…'
                    : 'No incoming website form submissions yet. Connect your website form using API & Forms or submit a test lead there.'}
                </div>
              ) : (
                <div className="overflow-x-auto border border-[#e6d8ce] rounded-2xl bg-white">
                  <table className="w-full text-left text-xs">
                    <thead className="bg-[#f7efe8]/70 text-[11px] text-[#716a65] uppercase tracking-wider font-semibold">
                      <tr>
                        <th className="px-4 py-3 font-semibold">Name</th>
                        <th className="px-4 py-3 font-semibold">Num</th>
                        <th className="px-4 py-3 font-semibold">Date &amp; time</th>
                        <th className="px-4 py-3 font-semibold">Duration</th>
                        <th className="px-4 py-3 font-semibold">Status</th>
                        <th className="px-4 py-3 font-semibold">Output</th>
                        <th className="px-4 py-3 font-semibold">Action</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-[#ede0d5]/60">
                      {recentFormLeads.map((item) => {
                        const attempts = item.attempts || [];
                        const display =
                          attempts.find((attempt) => attempt.id === formDefaults[item.id]) ||
                          attempts[attempts.length - 1];
                        const attemptNo = display
                          ? attempts.findIndex((attempt) => attempt.id === display.id) + 1
                          : 0;
                        const live = ['QUEUED', 'PENDING', 'RINGING', 'IN_PROGRESS', 'CALLING', 'RUNNING'].includes(
                          (display?.status || item.job_status || item.call_status || '').toUpperCase()
                        );
                        const calling = callingFormLeadId === item.id || (Boolean(display) && live);
                        return (
                          <tr key={item.id} className="hover:bg-[#f9f3ee]/80 transition">
                            <td className="px-4 py-3 font-medium text-zinc-900">
                              <div className="flex items-center gap-1.5">
                                <span>{item.name}</span>
                                {attemptNo > 0 ? (
                                  <span className="px-1.5 py-0.5 rounded text-[9px] font-mono font-bold bg-amber-50 text-amber-800 border border-amber-200">
                                    Attempt {attemptNo}
                                  </span>
                                ) : null}
                              </div>
                              <div className="text-[10px] text-[#716a65]">{item.source || 'Website Form'}</div>
                            </td>
                            <td className="px-4 py-3 font-mono font-semibold text-zinc-900">{item.phone}</td>
                            <td className="px-4 py-3 text-zinc-600 whitespace-nowrap">
                              {formatDateTime(display?.started_at || item.created_at)}
                            </td>
                            <td className="px-4 py-3 font-mono text-zinc-700">
                              {display ? formatCallDuration(display.duration_seconds) : '—'}
                            </td>
                            <td className="px-4 py-3">
                              {calling ? (
                                <span className="inline-flex px-2 py-0.5 rounded-full border text-[10px] font-semibold bg-amber-50 text-amber-800 border-amber-200">
                                  Calling
                                </span>
                              ) : display ? (
                                <CallStatusBadge
                                  status={display.status || ''}
                                  outcome={display.outcome || undefined}
                                  duration_seconds={display.duration_seconds}
                                  size="sm"
                                />
                              ) : (
                                <span className="inline-flex px-2 py-0.5 rounded-full border text-[10px] font-semibold bg-zinc-100 text-zinc-700 border-zinc-200">
                                  {item.call_status || 'Submitted'}
                                </span>
                              )}
                              {item.call_skip_reason && !display ? (
                                <div className="text-[10px] text-rose-600 mt-0.5">{item.call_skip_reason}</div>
                              ) : null}
                            </td>
                            <td className="px-4 py-3">
                              {display ? (
                                <CallOutputBadge
                                  outcome={display.outcome || undefined}
                                  status={display.status || undefined}
                                  duration_seconds={display.duration_seconds}
                                  size="sm"
                                />
                              ) : (
                                '—'
                              )}
                            </td>
                            <td className="px-4 py-3">
                              {calling ? (
                                <span className="inline-flex items-center gap-1 px-2.5 py-1 rounded-md bg-amber-50 border border-amber-200 text-amber-800 text-[11px] font-semibold animate-pulse">
                                  <RefreshCw className="w-3 h-3 animate-spin" />
                                  Calling…
                                </span>
                              ) : (
                                <div className="flex items-center gap-1.5">
                                  <button
                                    type="button"
                                    onClick={() => void handleCallFormSubmissionLead(item)}
                                    disabled={callingFormLeadId === item.id || subscriptionExpired}
                                    className="inline-flex items-center gap-1 px-2.5 py-1 rounded-md bg-emerald-600 hover:bg-emerald-700 text-white text-[11px] font-bold transition cursor-pointer shadow-2xs disabled:opacity-50"
                                  >
                                    <Phone className="w-3 h-3" />
                                    Call
                                  </button>
                                  {display ? (
                                    <button
                                      type="button"
                                      onClick={() => onSelectCall({ id: display.id } as CallSession)}
                                      className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full border border-[#e6d8ce] bg-[#f4ebe3] text-[#111113] hover:bg-[#111113] hover:text-white text-[11px] font-medium transition shadow-2xs cursor-pointer"
                                      title="View attempts"
                                    >
                                      <Eye className="w-3.5 h-3.5" />
                                      View
                                    </button>
                                  ) : null}
                                </div>
                              )}
                            </td>
                          </tr>
                        );
                      })}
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
                {bulkUploading ? 'Uploading…' : 'Upload Excel / CSV'}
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
            </div>
          )}
        </div>
      )}

      {/* Records table */}
      {!(activeOption === 'auto' && autoSubMode === 'form') && (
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
              disabled={listedRows.length === 0}
              className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-full border border-[#e6d8ce] bg-[#fdfaf7] text-[#111113] hover:bg-[#f4ebe3] disabled:opacity-40 text-[11px] font-semibold shadow-2xs cursor-pointer"
              title="Download Excel"
            >
              <Download className="w-3.5 h-3.5" />
              Excel
            </button>
            <button
              type="button"
              onClick={() => loadCalls()}
              className="p-1.5 rounded-full border border-[#e6d8ce] bg-[#fdfaf7] text-[#716a65] hover:bg-[#f4ebe3] hover:text-[#111113] shadow-2xs cursor-pointer"
              title="Refresh records (resets to today)"
            >
              <RefreshCw className={`w-3.5 h-3.5 ${loading ? 'animate-spin' : ''}`} />
            </button>
          </div>
        </div>

        {(showingSheet ? selectedUploadIds.size : selectedCallIds.size) > 0 && (
          <div className="bg-emerald-50 border-b border-emerald-200 px-4 py-2.5 flex items-center justify-between gap-3 text-xs">
            <div className="flex items-center gap-2 text-emerald-900 font-semibold">
              <span className="inline-flex items-center justify-center w-5 h-5 rounded-full bg-emerald-600 text-white text-[11px] font-bold">
                {showingSheet ? selectedUploadIds.size : selectedCallIds.size}
              </span>
              <span>
                {(showingSheet ? selectedUploadIds.size : selectedCallIds.size)}{' '}
                {(showingSheet ? selectedUploadIds.size : selectedCallIds.size) === 1 ? 'record' : 'records'} selected
              </span>
            </div>
            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={showingSheet ? () => setSelectedUploadIds(new Set()) : clearSelection}
                disabled={showingSheet ? isCallingUploads : isBulkCalling}
                className="px-2.5 py-1 rounded-md text-[11px] font-medium text-zinc-600 hover:text-zinc-900 hover:bg-emerald-100/60 transition cursor-pointer"
              >
                Clear selection
              </button>
              <button
                type="button"
                onClick={
                  showingSheet
                    ? () => handleCallAllUploaded()
                    : manualAttemptMode
                      ? handleManualCallSelected
                      : handleBulkCallSelected
                }
                disabled={showingSheet ? isCallingUploads : isBulkCalling}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-emerald-600 hover:bg-emerald-700 text-white text-xs font-bold transition shadow-xs cursor-pointer disabled:opacity-50"
              >
                {(showingSheet ? isCallingUploads : isBulkCalling) ? (
                  <>
                    <RefreshCw className="w-3.5 h-3.5 animate-spin" />
                    <span>
                      {showingSheet
                        ? 'Calling…'
                        : `Calling ${bulkCallProgress ? `${bulkCallProgress.current} of ${bulkCallProgress.total}` : '...'}`}
                    </span>
                  </>
                ) : (
                  <>
                    <Phone className="w-3.5 h-3.5" />
                    <span>
                      {showingSheet
                        ? `Call all (${selectedUploadIds.size})`
                        : `Call Selected (${selectedCallIds.size})`}
                    </span>
                  </>
                )}
              </button>
            </div>
          </div>
        )}

        {loading && !showingSheet ? (
          <div className="p-12 text-center text-zinc-400 text-xs">Loading Instant Calls…</div>
        ) : showingSheet ? (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="bg-[#f7efe8]/70 border-b border-[#e6d8ce] text-[#716a65] uppercase tracking-wider text-[11px] font-semibold">
                <tr>
                  <th className="w-10 px-3 py-3 text-center">
                    <input
                      type="checkbox"
                      checked={allUploadsSelected}
                      onChange={toggleAllUploads}
                      disabled={isCallingUploads}
                      className="rounded border-zinc-300 text-emerald-600 focus:ring-emerald-500 cursor-pointer"
                      title={allUploadsSelected ? 'Deselect all' : 'Select all'}
                    />
                  </th>
                  <th className="px-4 py-3 font-semibold">Name</th>
                  <th className="px-4 py-3 font-semibold">Num</th>
                  <th className="px-4 py-3 font-semibold">Date &amp; time</th>
                  <th className="px-4 py-3 font-semibold">Duration</th>
                  {hasBilling && <th className="px-4 py-3 font-semibold">Bill</th>}
                  <th className="px-4 py-3 font-semibold">Status</th>
                  <th className="px-4 py-3 font-semibold">Output</th>
                  <th className="px-4 py-3 font-semibold">Action</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#ede0d5]/60">
                {visibleSheetRows.map((row) => {
                  const rowKey = sheetRowId(row);
                  const selected = selectedUploadIds.has(rowKey);
                  const ids = rowAttemptIds(row);
                  const displayId =
                    row.defaultCallId && ids.includes(row.defaultCallId)
                      ? row.defaultCallId
                      : ids[ids.length - 1] || null;
                  const matched = displayId
                    ? callCache[displayId] || calls.find((call) => call.id === displayId)
                    : undefined;
                  const rawStatus = (matched?.status || '').toUpperCase();
                  const inFlight = ['QUEUED', 'PENDING', 'RINGING', 'IN_PROGRESS', 'CALLING'].includes(rawStatus);
                  const startedMs = Date.parse(row.calledAt || matched?.started_at || matched?.created_at || '');
                  const queuedTooLong = inFlight && !Number.isNaN(startedMs) && Date.now() - startedMs > 120000;
                  const waitingForSession =
                    !matched &&
                    Boolean(displayId) &&
                    displayId === row.callSessionId &&
                    ['QUEUED', 'PENDING', 'RINGING', 'IN_PROGRESS', 'CALLING', 'RUNNING'].includes(
                      (row.jobStatus || '').toUpperCase()
                    ) &&
                    !Number.isNaN(Date.parse(row.calledAt || '')) &&
                    Date.now() - Date.parse(row.calledAt || '') < 120000;
                  const stillUploaded =
                    (row.jobStatus || 'UPLOADED').toUpperCase() === 'UPLOADED' && !matched && !displayId;
                  const attemptIndex = displayId ? ids.indexOf(displayId) : -1;
                  const attemptNo = attemptIndex >= 0 ? attemptIndex + 1 : 0;
                  const failedRow = !matched && ((row.jobStatus || '').toUpperCase() === 'FAILED' || Boolean(row.error));
                  const isCalling = Boolean(
                    callingRowIds.has(rowKey) ||
                      waitingForSession ||
                      (matched && (retryingCallId === matched.id || (inFlight && !queuedTooLong)))
                  );
                  return (
                    <tr key={sheetRowId(row)} className="hover:bg-[#f9f3ee]/80 transition">
                      <td className="w-10 px-3 py-3 text-center">
                        <input
                          type="checkbox"
                          checked={selected}
                          onChange={() => toggleUploadRow(rowKey)}
                          disabled={callingRowIds.has(rowKey)}
                          className="rounded border-zinc-300 text-emerald-600 focus:ring-emerald-500 cursor-pointer"
                          title="Select this lead"
                        />
                      </td>
                      <td className="px-4 py-3 font-medium text-zinc-900">
                        <div className="flex items-center gap-1.5">
                          <span>{row.name}</span>
                          {attemptNo > 0 ? (
                            <span
                              className="px-1.5 py-0.5 rounded text-[9px] font-mono font-bold bg-amber-50 text-amber-800 border border-amber-200"
                              title={`Attempt ${attemptNo}`}
                            >
                              Attempt {attemptNo}
                            </span>
                          ) : null}
                        </div>
                      </td>
                      <td className="px-4 py-3 font-mono font-semibold text-zinc-900">{row.phone}</td>
                      <td className="px-4 py-3 text-zinc-600 whitespace-nowrap">
                        {formatDateTime(matched ? matched.started_at || matched.created_at : row.uploadedAt)}
                      </td>
                      <td className="px-4 py-3 font-mono text-zinc-700">
                        {matched ? formatCallDuration(matched.duration_seconds) : '—'}
                      </td>
                      {hasBilling && (
                        <td className="px-4 py-3 font-mono font-medium text-zinc-900">
                          {matched ? formatBillAmount(matched.duration_seconds) : '—'}
                        </td>
                      )}
                      <td className="px-4 py-3">
                        {isCalling ? (
                          <span className="inline-flex px-2 py-0.5 rounded-full border text-[10px] font-semibold bg-amber-50 text-amber-800 border-amber-200">
                            Calling
                          </span>
                        ) : stillUploaded ? (
                          <span className="inline-flex px-2 py-0.5 rounded-full border text-[10px] font-semibold bg-zinc-100 text-zinc-700 border-zinc-200">
                            Uploaded
                          </span>
                        ) : matched ? (
                          <CallStatusBadge
                            status={queuedTooLong ? 'NO_ANSWER' : matched.status}
                            outcome={matched.outcome}
                            duration_seconds={matched.duration_seconds}
                            size="sm"
                          />
                        ) : failedRow ? (
                          <CallStatusBadge status="FAILED" outcome={row.outcome || undefined} size="sm" />
                        ) : (
                          <span className="inline-flex px-2 py-0.5 rounded-full border text-[10px] font-semibold bg-zinc-100 text-zinc-700 border-zinc-200">
                            Uploaded
                          </span>
                        )}
                      </td>
                      <td className="px-4 py-3">
                        {stillUploaded ? (
                          '—'
                        ) : matched && (matched.outcome || '').toUpperCase().includes('NOT_ALLOWLISTED') ? (
                          'This number is not on the test allowlist.'
                        ) : matched ? (
                          <CallOutputBadge
                            outcome={matched.outcome}
                            status={matched.status}
                            duration_seconds={matched.duration_seconds}
                            size="sm"
                          />
                        ) : (
                          row.outcome || (row.error ? row.error : '—')
                        )}
                      </td>
                      <td className="px-4 py-3">
                        {isCalling ? (
                          <span className="inline-flex items-center gap-1 px-2.5 py-1 rounded-md bg-amber-50 border border-amber-200 text-amber-800 text-[11px] font-semibold animate-pulse">
                            <RefreshCw className="w-3 h-3 animate-spin" />
                            Calling…
                          </span>
                        ) : (
                          <div className="flex items-center gap-1.5">
                            <button
                              type="button"
                              onClick={() => handleCallAllUploaded(rowKey)}
                              disabled={callingRowIds.has(rowKey)}
                              className="inline-flex items-center gap-1 px-2.5 py-1 rounded-md bg-emerald-600 hover:bg-emerald-700 text-white text-[11px] font-bold transition cursor-pointer shadow-2xs disabled:opacity-50"
                              title="Call this record"
                            >
                              <Phone className="w-3 h-3" />
                              Call
                            </button>
                            <button
                              type="button"
                              onClick={() => {
                                if (displayId) onSelectCall(matched || ({ id: displayId } as CallSession));
                                else openRecordPanel(rowKey, false);
                              }}
                              className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full border border-[#e6d8ce] bg-[#f4ebe3] text-[#111113] hover:bg-[#111113] hover:text-white text-[11px] font-medium transition shadow-2xs cursor-pointer"
                              title={displayId ? 'View the default attempt' : 'View uploaded details'}
                            >
                              <Eye className="w-3.5 h-3.5" />
                              View
                            </button>
                            <button
                              type="button"
                              onClick={() => openRecordPanel(rowKey, true)}
                              disabled={callingRowIds.has(rowKey)}
                              className="inline-flex items-center gap-1 px-2.5 py-1 rounded-md border border-[#e6d8ce] bg-white text-[#111113] hover:bg-[#f4ebe3] text-[11px] font-semibold transition cursor-pointer disabled:opacity-50"
                              title="Edit name, number, and email"
                            >
                              <Pencil className="w-3 h-3" />
                              Edit
                            </button>
                          </div>
                        )}
                      </td>
                    </tr>
                  );
                })}
                {historyCalls.map((call) => (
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
                        {(call.retry_attempt || 0) > 0 ? (
                        <span
                          className="px-1.5 py-0.5 rounded text-[9px] font-mono font-bold bg-amber-50 text-amber-800 border border-amber-200"
                          title={`Attempt ${(call.retry_attempt || 0) + 1}`}
                        >
                          Attempt {(call.retry_attempt || 0) + 1}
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
                      {(call.outcome || '').toUpperCase().includes('NOT_ALLOWLISTED') ? (
                        'This number is not on the test allowlist.'
                      ) : (
                        <CallOutputBadge
                          outcome={call.outcome}
                          status={call.status}
                          duration_seconds={call.duration_seconds}
                          size="sm"
                        />
                      )}
                    </td>
                    <td className="px-4 py-3" onClick={(e) => e.stopPropagation()}>
                      {(() => {
                        const norm = normalizeCallStatus(call.status, call.outcome, call.duration_seconds);
                        const isFinal = ['Answered', 'Failed', 'Not answered', 'Busy'].includes(norm);
                        const isCalling =
                          retryingCallId === call.id ||
                          (!isFinal &&
                            (call.status === 'IN_PROGRESS' ||
                              call.status === 'RINGING' ||
                              call.status === 'QUEUED' ||
                              call.retry_status === 'CALLING'));
                        if (isCalling) {
                          return (
                            <span className="inline-flex items-center gap-1 px-2.5 py-1 rounded-md bg-amber-50 border border-amber-200 text-amber-800 text-[11px] font-semibold animate-pulse">
                              <RefreshCw className="w-3 h-3 animate-spin" />
                              Calling…
                            </span>
                          );
                        }
                        return (
                          <div className="flex items-center gap-1.5">
                            <button
                              type="button"
                              onClick={() => callExistingBulkRecord(call)}
                              disabled={retryingCallId === call.id || isBulkCalling}
                              className="inline-flex items-center gap-1 px-2.5 py-1 rounded-md bg-emerald-600 hover:bg-emerald-700 text-white text-[11px] font-bold transition cursor-pointer shadow-2xs disabled:opacity-50"
                              title="Call this record"
                            >
                              <Phone className="w-3 h-3" />
                              Call
                            </button>
                            <button
                              type="button"
                              onClick={() => onSelectCall(call)}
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
        ) : error ? (
          <div className="p-12 text-center text-xs text-red-600 flex flex-col items-center gap-2">
            <AlertCircle className="w-5 h-5" />
            {error}
            <button onClick={loadCalls} className="mt-2 px-3 py-1.5 rounded-lg border border-zinc-200">
              Retry
            </button>
          </div>
        ) : listedRows.length === 0 ? (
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
                      checked={showingSheet ? allUploadsSelected : isAllSelected}
                      onChange={showingSheet ? toggleAllUploads : toggleSelectAll}
                      className="rounded border-zinc-300 text-emerald-600 focus:ring-emerald-500 cursor-pointer"
                      title={
                        (showingSheet ? allUploadsSelected : isAllSelected) ? 'Deselect all' : 'Select all'
                      }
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
                {listedRows.map((row) => {
                  const call = row.call;
                  const latest = row.latest;
                  return (
                  <tr
                    key={row.key}
                    className="hover:bg-[#f9f3ee]/80 cursor-pointer transition"
                    onClick={() => onSelectCall(call)}
                  >
                    <td className="w-10 px-3 py-3 text-center" onClick={(e) => e.stopPropagation()}>
                      <input
                        type="checkbox"
                        checked={selectedCallIds.has(row.selectId)}
                        onChange={() => toggleSelectCall(row.selectId)}
                        className="rounded border-zinc-300 text-emerald-600 focus:ring-emerald-500 cursor-pointer"
                      />
                    </td>
                    <td className="px-4 py-3 font-medium text-zinc-900">
                      <div className="flex items-center gap-1.5">
                        <span>{call.lead_name || call.lead?.name || '—'}</span>
                        {row.showAttempt ? (
                          <span
                            className="px-1.5 py-0.5 rounded text-[9px] font-mono font-bold bg-amber-50 text-amber-800 border border-amber-200"
                            title={`Attempt ${row.attemptNo}`}
                          >
                            Attempt {row.attemptNo}
                          </span>
                        ) : call.retry_attempt && call.retry_attempt > 0 ? (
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
                        const isFinal = ['Answered', 'Failed', 'Not answered', 'Busy'].includes(norm);
                        const isCalling = retryingCallId === call.id || retryingCallId === latest.id || (!isFinal && (call.status === 'IN_PROGRESS' || call.status === 'RINGING' || call.status === 'QUEUED' || call.retry_status === 'CALLING'));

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
                                if (activeOption === 'manual') callExistingBulkRecord(latest);
                                else handleManualRetry(latest);
                              }}
                              disabled={retryingCallId === latest.id || isBulkCalling}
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
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </div>
      )}

      {recordPanel && (() => {
        const row = (bulkRows || []).find((item) => sheetRowId(item) === recordPanel.id);
        if (!row) return null;
        const editing = recordPanel.editing;
        const called = Boolean(row.callSessionId || row.attemptIds?.length);
        const fieldClass =
          'w-full px-3 py-2 text-xs border border-[#e6d8ce] rounded-lg bg-white text-[#111113] focus:outline-none focus:border-[#111113]';
        return (
          <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 p-4">
            <div
              role="dialog"
              aria-modal="true"
              aria-labelledby="uploaded-record-title"
              className="w-full max-w-lg rounded-2xl bg-[#fdfaf7] border border-[#e6d8ce] shadow-xl p-5"
            >
              <div className="flex items-start justify-between gap-3">
                <div>
                  <h3 id="uploaded-record-title" className="text-sm font-bold text-[#111113]">
                    {editing ? 'Edit record' : 'Record details'}
                  </h3>
                  <p className="mt-0.5 text-[11px] text-[#716a65]">
                    {called ? 'Uploaded details for this row' : 'Uploaded. No call has been placed yet.'}
                  </p>
                </div>
                <button
                  type="button"
                  onClick={() => setRecordPanel(null)}
                  className="p-1.5 rounded-full text-[#716a65] hover:text-[#111113] hover:bg-[#f4ebe3] cursor-pointer"
                  title="Close"
                >
                  <X className="w-4 h-4" />
                </button>
              </div>

              <div className="mt-4 grid grid-cols-1 sm:grid-cols-2 gap-3">
                <label className="text-[11px] font-semibold text-[#716a65]">
                  Name
                  {editing ? (
                    <input
                      className={`${fieldClass} mt-1`}
                      value={recordDraft.name}
                      onChange={(e) => setRecordDraft((prev) => ({ ...prev, name: e.target.value }))}
                    />
                  ) : (
                    <p className="mt-1 text-xs font-medium text-[#111113]">{row.name || '—'}</p>
                  )}
                </label>
                <label className="text-[11px] font-semibold text-[#716a65]">
                  Number
                  {editing ? (
                    <input
                      className={`${fieldClass} mt-1 font-mono`}
                      value={recordDraft.phone}
                      onChange={(e) => setRecordDraft((prev) => ({ ...prev, phone: e.target.value }))}
                    />
                  ) : (
                    <p className="mt-1 text-xs font-mono font-medium text-[#111113]">{row.phone || '—'}</p>
                  )}
                </label>
                <label className="text-[11px] font-semibold text-[#716a65] sm:col-span-2">
                  Email
                  {editing ? (
                    <input
                      className={`${fieldClass} mt-1`}
                      value={recordDraft.email}
                      onChange={(e) => setRecordDraft((prev) => ({ ...prev, email: e.target.value }))}
                    />
                  ) : (
                    <p className="mt-1 text-xs font-medium text-[#111113]">{row.email || '—'}</p>
                  )}
                </label>
                <label className="text-[11px] font-semibold text-[#716a65]">
                  City
                  {editing ? (
                    <input
                      className={`${fieldClass} mt-1`}
                      value={recordDraft.city}
                      onChange={(e) => setRecordDraft((prev) => ({ ...prev, city: e.target.value }))}
                    />
                  ) : (
                    <p className="mt-1 text-xs font-medium text-[#111113]">{row.city || '—'}</p>
                  )}
                </label>
                <label className="text-[11px] font-semibold text-[#716a65]">
                  Status
                  <p className="mt-1 text-xs font-medium text-[#111113]">
                    {called ? row.callStatus || row.jobStatus || 'Called' : 'Uploaded'}
                  </p>
                </label>
                <label className="text-[11px] font-semibold text-[#716a65] sm:col-span-2">
                  Context
                  {editing ? (
                    <input
                      className={`${fieldClass} mt-1`}
                      value={recordDraft.lead_context}
                      onChange={(e) => setRecordDraft((prev) => ({ ...prev, lead_context: e.target.value }))}
                    />
                  ) : (
                    <p className="mt-1 text-xs font-medium text-[#111113]">{row.lead_context || '—'}</p>
                  )}
                </label>
              </div>

              {!called && (
                <div className="mt-4 space-y-2">
                  <div className="rounded-xl border border-[#e6d8ce] bg-white p-3 text-xs text-[#716a65]">
                    Audio recording is empty. No call has been placed for this record.
                  </div>
                  <div className="rounded-xl border border-[#e6d8ce] bg-white p-3 text-xs text-[#716a65]">
                    Transcript is empty. No call has been placed for this record.
                  </div>
                </div>
              )}

              {recordError && <p className="mt-3 text-xs text-red-600">{recordError}</p>}

              <div className="mt-4 flex items-center justify-end gap-2">
                {editing ? (
                  <button
                    type="button"
                    onClick={saveRecordEdit}
                    className="px-3 py-1.5 rounded-full bg-[#111113] text-white text-xs font-semibold cursor-pointer"
                  >
                    Save
                  </button>
                ) : (
                  <>
                    <button
                      type="button"
                      onClick={() => openRecordPanel(recordPanel.id, true)}
                      className="inline-flex items-center gap-1 px-3 py-1.5 rounded-full border border-[#e6d8ce] text-xs font-semibold text-[#111113] cursor-pointer"
                    >
                      <Pencil className="w-3 h-3" />
                      Edit
                    </button>
                    <button
                      type="button"
                      onClick={() => setRecordPanel(null)}
                      className="px-3 py-1.5 rounded-full bg-[#111113] text-white text-xs font-semibold cursor-pointer"
                    >
                      Close
                    </button>
                  </>
                )}
              </div>
            </div>
          </div>
        );
      })()}

      {duplicatePhones && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4">
          <div
            role="dialog"
            aria-modal="true"
            aria-labelledby="duplicate-mobiles-title"
            className="w-full max-w-md rounded-2xl bg-white border border-[#e6d8ce] shadow-xl p-5"
          >
            <h3 id="duplicate-mobiles-title" className="text-sm font-bold text-[#111113]">
              Mobile numbers are duplicated
            </h3>
            <p className="mt-2 text-xs text-[#716a65]">
              Each mobile number can be in the file only once. The extra copies were not added. The first row for each number was kept.
            </p>
            <ul className="mt-3 max-h-40 overflow-auto rounded-lg border border-zinc-200 bg-zinc-50 px-3 py-2 text-xs font-mono text-[#111113] space-y-1">
              {duplicatePhones.map((phone) => (
                <li key={phone}>{phone}</li>
              ))}
            </ul>
            <button
              type="button"
              onClick={() => setDuplicatePhones(null)}
              className="mt-4 w-full rounded-full bg-[#111113] text-white text-xs font-semibold py-2 cursor-pointer"
            >
              OK
            </button>
          </div>
        </div>
      )}
    </div>
  );
};

export default InstantDialerPage;
