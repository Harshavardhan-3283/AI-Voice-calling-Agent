import React, { useState, useEffect, useCallback, useMemo, useRef } from 'react';
import {
  PhoneCall,
  PhoneIncoming,
  PhoneOutgoing,
  Search,
  RefreshCw,
  AlertCircle,
  Eye,
  IndianRupee,
  Clock,
  CheckCircle2,
  AlertTriangle,
  CreditCard,
  CalendarDays,
} from 'lucide-react';
import { CallSession, OverallDashboardResponse } from '../types';
import { api } from '../services/api';
import {
  CallOutputBadge,
  CallStatusBadge,
  CALL_OUTPUT_FILTER_OPTIONS,
  CALL_STATUS_FILTER_OPTIONS,
  normalizeCallOutput,
  normalizeCallStatus,
  PlatformCallStatus,
  PlatformCallOutput,
} from '../components/calls/CallStatusBadge';
import { CALL_RECORD_UPDATED_EVENT, CallRecordUpdate } from '../components/calls/CallDetailDrawer';
import {
  getClientOrganizationId,
  callSourceLabel,
  formatCallDuration,
  formatDateTime,
  calculateBillAmount,
  formatBillAmount,
  compareCallsByTime,
} from '../services/clientContext';
import { clientHasBilling, getAuthUser } from '../services/authContext';

interface CallsPageProps {
  onSelectCall?: (call: CallSession) => void;
  onOpenSimulator?: () => void;
  onNavigateTab?: (tab: 'number' | 'forms') => void;
  activeTab?: 'number' | 'forms';
}

type PeriodMode = 'daily' | 'monthly' | 'yearly';
type PaymentStatus = 'ONGOING' | 'PAID' | 'PENDING' | 'OVERDUE';

interface PeriodAggregate {
  key: string;
  label: string;
  allCalls: number;
  numberCalls: number;
  instantCalls: number;
  durationSeconds: number;
  bill: number;
  payment: PaymentStatus;
  calls: CallSession[];
}

const MONTH_NAMES = [
  'January', 'February', 'March', 'April', 'May', 'June',
  'July', 'August', 'September', 'October', 'November', 'December',
];

function pad2(n: number) {
  return String(n).padStart(2, '0');
}

function localYMD(d = new Date()) {
  return `${d.getFullYear()}-${pad2(d.getMonth() + 1)}-${pad2(d.getDate())}`;
}

function paymentMapKey(orgId: string, mode: PeriodMode, key: string) {
  return `${orgId}|${mode}|${key}`;
}

function periodAgeCount(mode: PeriodMode, key: string): number {
  const now = new Date();
  if (mode === 'daily') {
    const today = localYMD(now);
    if (!key || key >= today) return 0;
    const diffMs = new Date(`${today}T00:00:00`).getTime() - new Date(`${key}T00:00:00`).getTime();
    return Math.max(1, Math.round(diffMs / 86400000));
  }
  if (mode === 'yearly') {
    const yr = Number(key);
    if (!Number.isFinite(yr) || yr >= now.getFullYear()) return 0;
    return now.getFullYear() - yr;
  }
  const [yStr, mStr] = key.split('-');
  const yr = Number(yStr);
  const mo = Number(mStr);
  if (!Number.isFinite(yr) || !Number.isFinite(mo) || mo < 1 || mo > 12) return 0;
  const age = (now.getFullYear() - yr) * 12 + (now.getMonth() + 1 - mo);
  return Math.max(0, age);
}

function readPaymentFromMap(
  map: Record<string, PaymentStatus>,
  orgId: string,
  mode: PeriodMode,
  key: string,
  isCurrent: boolean,
  bill = 0
): PaymentStatus {
  const saved = map[paymentMapKey(orgId, mode, key)];
  const age = isCurrent ? 0 : periodAgeCount(mode, key);
  if (age === 0) {
    if (saved === 'PAID' || (bill > 0 && (saved === 'PENDING' || saved === 'OVERDUE'))) {
      return saved;
    }
    return 'ONGOING';
  }
  if (bill <= 0) return 'PAID';
  if (saved === 'PAID' || saved === 'PENDING' || saved === 'OVERDUE') return saved;
  return age === 1 ? 'PENDING' : 'OVERDUE';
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

function callInstant(c: CallSession): string {
  return c.started_at || c.created_at || '';
}

function isNumberCall(c: CallSession) {
  return c.call_source === 'NUMBER_CALL' || c.direction === 'INBOUND';
}

function isInstantCall(c: CallSession) {
  return c.call_source === 'INSTANT_AUTO' || c.call_source === 'INSTANT_MANUAL';
}

function callKind(call: CallSession, byId: Map<string, CallSession>): 'quick' | 'enquiry' | 'bulk' {
  let current = call;
  const seen = new Set<string>();
  while (current.original_call_id && byId.has(current.original_call_id) && !seen.has(current.id)) {
    seen.add(current.id);
    current = byId.get(current.original_call_id)!;
  }
  const src = (current.platform_source || '').toLowerCase();
  const key = (current.idempotency_key || '').toLowerCase();
  const form = (
    current.form_submission?.form_name ||
    current.form_submission?.platform_source ||
    ''
  ).toLowerCase();
  if (
    src.includes('bulk') ||
    src.includes('excel') ||
    key.startsWith('bulk_') ||
    key.startsWith('bulk_call_') ||
    (current.call_source || '').toUpperCase() === 'INSTANT_MANUAL'
  ) {
    return 'bulk';
  }
  if (
    src.includes('manual') ||
    src === 'crm lead form' ||
    key.startsWith('manual_call_') ||
    key.startsWith('auto_form_') ||
    form.includes('manual')
  ) {
    return 'quick';
  }
  return 'enquiry';
}

function kindCounts(list: CallSession[], byId: Map<string, CallSession>) {
  const counts = { quick: 0, enquiry: 0, bulk: 0 };
  for (const call of list) counts[callKind(call, byId)] += 1;
  return counts;
}

function paymentBadgeCls(status: PaymentStatus) {
  if (status === 'ONGOING') return 'bg-sky-50 text-sky-700 border-sky-200';
  if (status === 'PAID') return 'bg-emerald-50 text-emerald-800 border-emerald-200';
  if (status === 'OVERDUE') return 'bg-red-50 text-red-800 border-red-200';
  return 'bg-amber-50 text-amber-800 border-amber-200';
}

function paymentLabel(status: PaymentStatus) {
  if (status === 'ONGOING') return 'Ongoing';
  if (status === 'PAID') return 'Paid';
  if (status === 'OVERDUE') return 'Overdue';
  return 'Pending';
}

function monthLastDay(year: number, month: number) {
  return new Date(year, month, 0).getDate();
}

/**
 * Calls page
 * - Daily: day stats + that day's call records
 * - Monthly: year + month dropdown → top = that month stats, bottom = that month's all calls
 * - Yearly: year-wise summary rows
 */
export const CallsPage: React.FC<CallsPageProps> = ({ onSelectCall }) => {
  const orgId = getClientOrganizationId();
  const authUser = getAuthUser();
  // Subscription plan clients: no ₹ bill / Paid-Pending-Overdue — only minute quotas
  const hasBilling = clientHasBilling(authUser);
  const [rawCalls, setRawCalls] = useState<CallSession[]>([]);
  const rawCallsRef = useRef(rawCalls);
  rawCallsRef.current = rawCalls;
  const [official, setOfficial] = useState<OverallDashboardResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const now = new Date();
  const [periodMode, setPeriodMode] = useState<PeriodMode>('monthly');
  const [selectedYear, setSelectedYear] = useState(now.getFullYear());
  /** null = None (no month selected) */
  const [selectedMonth, setSelectedMonth] = useState<number | null>(null);
  const [monthDetail, setMonthDetail] = useState<'month' | 'days'>('month');
  const [selectedDay, setSelectedDay] = useState(() => localYMD());
  const [sourceFilter, setSourceFilter] = useState('ALL');
  const [statusFilter, setStatusFilter] = useState<'ALL' | PlatformCallStatus>('ALL');
  const [outputFilter, setOutputFilter] = useState<'ALL' | PlatformCallOutput>('ALL');
  const [searchQuery, setSearchQuery] = useState('');
  const [paymentTick, setPaymentTick] = useState(0);
  const [paymentMap, setPaymentMap] = useState<Record<string, PaymentStatus>>({});

  const selectedMonthKey =
    selectedMonth != null ? `${selectedYear}-${pad2(selectedMonth)}` : null;

  const fetchRange = useMemo(() => {
    if (periodMode === 'daily') {
      return { from: selectedDay, to: selectedDay };
    }
    if (periodMode === 'monthly') {
      // None → whole year; specific month → that month only
      if (selectedMonth == null || !selectedMonthKey) {
        return { from: `${selectedYear}-01-01`, to: `${selectedYear}-12-31` };
      }
      const last = monthLastDay(selectedYear, selectedMonth);
    return {
        from: `${selectedMonthKey}-01`,
        to: `${selectedMonthKey}-${pad2(last)}`,
      };
    }
    const endY = new Date().getFullYear();
    return { from: `${endY - 5}-01-01`, to: `${endY}-12-31` };
  }, [periodMode, selectedDay, selectedYear, selectedMonth, selectedMonthKey]);

  const loadCalls = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const projectId = localStorage.getItem('client_project_id') || 'ALL';
      const pageSize = 200;
      const collected: CallSession[] = [];
      const loadPages = async () => {
        for (let offset = 0; offset < 10000; offset += pageSize) {
          const data = await api.getCalls({
            organization_id: orgId,
            search: searchQuery || undefined,
            call_source: sourceFilter !== 'ALL' ? sourceFilter : undefined,
            date_from: fetchRange.from,
            date_to: fetchRange.to,
            limit: pageSize,
            offset,
          });
          const chunk = Array.isArray(data) ? data : [];
          collected.push(...chunk);
          if (chunk.length < pageSize) break;
        }
        return collected;
      };
      const [data, dash] = await Promise.all([
        loadPages(),
        api.getOverallDashboard(projectId).catch(() => null),
      ]);
      setRawCalls(data);
      setOfficial(dash);
    } catch (err: any) {
      console.error(err);
      setError(err?.message || 'Failed to load calls');
      setRawCalls([]);
      setOfficial(null);
    } finally {
      setLoading(false);
    }
  }, [orgId, searchQuery, sourceFilter, fetchRange.from, fetchRange.to]);

  const handleRefresh = () => {
    // Reset filters to today / default on refresh
    setSelectedMonth(null);
    setMonthDetail('month');
    setSelectedDay(localYMD());
    loadCalls();
  };

  useEffect(() => {
    const t = setTimeout(loadCalls, 150);
    return () => clearTimeout(t);
  }, [loadCalls]);

  const applyLiveCall = useCallback((update: CallRecordUpdate) => {
    if (!update?.id || !update.status) return;
    setRawCalls((prev) => {
      let changed = false;
      const next = prev.map((call) => {
        if (call.id !== update.id) return call;
        if (
          call.status === update.status &&
          (call.outcome || '') === (update.outcome || '') &&
          (call.duration_seconds || 0) === (update.duration_seconds || 0)
        ) {
          return call;
        }
        changed = true;
        return {
          ...call,
          status: update.status || call.status,
          outcome: update.outcome ?? call.outcome,
          duration_seconds: update.duration_seconds ?? call.duration_seconds,
          retry_status: update.retry_status ?? call.retry_status,
        };
      });
      return changed ? next : prev;
    });
  }, []);

  useEffect(() => {
    const onUpdated = (event: Event) => {
      const detail = (event as CustomEvent<CallRecordUpdate>).detail;
      if (detail?.id) applyLiveCall(detail);
    };
    window.addEventListener(CALL_RECORD_UPDATED_EVENT, onUpdated);
    return () => window.removeEventListener(CALL_RECORD_UPDATED_EVENT, onUpdated);
  }, [applyLiveCall]);

  useEffect(() => {
    let cancelled = false;
    const tick = async () => {
      const pending = rawCallsRef.current
        .filter((call) => normalizeCallStatus(call.status, call.outcome, call.duration_seconds) === 'Calling')
        .slice(0, 8);
      if (!pending.length) return;
      const updates = await Promise.all(
        pending.map(async (call) => {
          try {
            const data = await api.getCallDetails(call.id);
            return {
              id: data.id,
              status: data.status,
              outcome: data.outcome,
              duration_seconds: data.duration_seconds,
              retry_status: data.retry_status,
            } satisfies CallRecordUpdate;
          } catch {
            return null;
          }
        })
      );
      if (cancelled) return;
      for (const update of updates) {
        if (update?.id) applyLiveCall(update);
      }
    };
    void tick();
    const timer = window.setInterval(() => void tick(), 3000);
    return () => {
      cancelled = true;
      window.clearInterval(timer);
    };
  }, [applyLiveCall]);


  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        const rows = await api.getClientPaymentPeriods();
        if (cancelled) return;
        const next: Record<string, PaymentStatus> = {};
        for (const r of rows || []) {
          const st = (r.status || '').toUpperCase();
          if (st === 'ONGOING' || st === 'PAID' || st === 'PENDING' || st === 'OVERDUE') {
            next[paymentMapKey(orgId, r.period_mode as PeriodMode, r.period_key)] = st;
          }
        }
        setPaymentMap(next);
      } catch {
        /* keep prior */
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [orgId, paymentTick]);

  const handlePeriodModeChange = (mode: PeriodMode) => {
    setPeriodMode(mode);
    const n = new Date();
    // Always reset month filter to None when switching Daily / Monthly / Yearly
    setSelectedMonth(null);
    setMonthDetail('month');
    if (mode === 'daily') setSelectedDay(localYMD(n));
    if (mode === 'monthly' || mode === 'yearly') setSelectedYear(n.getFullYear());
  };

  const hasCallTime = (c: CallSession) => Boolean(callInstant(c));
  const unfiltered = statusFilter === 'ALL' && outputFilter === 'ALL' && !searchQuery.trim() && sourceFilter === 'ALL';
  const officialMonthSeconds = (key: string): number | null => {
    if (!unfiltered || !official) return null;
    const row = official.monthly_records?.find((r) => r.period_key === key);
    return row ? Number(row.duration_seconds) || 0 : null;
  };
  const officialYearSeconds = (key: string): number | null => {
    if (!unfiltered || !official) return null;
    const row = official.yearly_records?.find((r) => r.period_key === key || r.year === key);
    return row ? Number(row.duration_seconds) || 0 : null;
  };

  const matchesStatus = (c: CallSession) => {
    if (statusFilter === 'ALL') return true;
    return (
      normalizeCallStatus(c.status, c.outcome, c.duration_seconds) === statusFilter
    );
  };

  const matchesOutput = (c: CallSession) => {
    if (outputFilter === 'ALL') return true;
    return normalizeCallOutput(c.outcome, c.status, c.duration_seconds) === outputFilter;
  };

  // Calls for the selected day / month — all statuses with a date/time (not appointments-only)
  const scopedCalls = useMemo(() => {
    let list: CallSession[] = [];
    if (periodMode === 'daily') {
      list = rawCalls.filter((c) => callDay(callInstant(c)) === selectedDay);
    } else if (periodMode === 'monthly') {
      if (selectedMonth == null || !selectedMonthKey) list = [];
      else list = rawCalls.filter((c) => callDay(callInstant(c)).startsWith(selectedMonthKey));
    } else {
      list = rawCalls;
    }
    return list
      .filter((c) => hasCallTime(c) && matchesStatus(c) && matchesOutput(c))
      .sort((a, b) => compareCallsByTime(a, b, 'desc'));
  }, [rawCalls, periodMode, selectedDay, selectedMonth, selectedMonthKey, statusFilter, outputFilter]);

  /** Month-wise rows when Monthly + month = None */
  const monthlyOverviewRows: PeriodAggregate[] = useMemo(() => {
    void paymentTick;
    if (periodMode !== 'monthly' || selectedMonth != null) return [];
    const nowD = new Date();
    const currentKey = `${nowD.getFullYear()}-${pad2(nowD.getMonth() + 1)}`;
    const byMonth = new Map<string, CallSession[]>();
    for (let m = 1; m <= 12; m++) byMonth.set(`${selectedYear}-${pad2(m)}`, []);
    for (const c of rawCalls) {
      if (!callInstant(c)) continue;
      if (
        statusFilter !== 'ALL' &&
        normalizeCallStatus(c.status, c.outcome, c.duration_seconds) !== statusFilter
      ) {
        continue;
      }
      if (
        outputFilter !== 'ALL' &&
        normalizeCallOutput(c.outcome, c.status, c.duration_seconds) !== outputFilter
      ) {
        continue;
      }
      const day = callDay(callInstant(c));
      if (!day.startsWith(String(selectedYear))) continue;
      const key = day.slice(0, 7);
      if (!byMonth.has(key)) byMonth.set(key, []);
      byMonth.get(key)!.push(c);
    }
    return Array.from(byMonth.keys())
      .sort()
      .reverse()
      .filter((key) => (byMonth.get(key)?.length || 0) > 0 || key === currentKey)
      .map((key) => {
        const list = byMonth.get(key) || [];
        const [y, m] = key.split('-').map(Number);
        const durationSeconds = officialMonthSeconds(key) ?? list.reduce((a, c) => a + (c.duration_seconds || 0), 0);
        const bill =
          Math.round(list.reduce((a, c) => a + calculateBillAmount(c.duration_seconds), 0) * 100) / 100;
        return {
          key,
          label: `${MONTH_NAMES[m - 1]} ${y}`,
          allCalls: list.length,
          numberCalls: list.filter(isNumberCall).length,
          instantCalls: list.filter(isInstantCall).length,
          durationSeconds,
          bill,
          payment: readPaymentFromMap(paymentMap, orgId, 'monthly', key, key === currentKey, bill),
          calls: list,
        };
      });
  }, [rawCalls, periodMode, selectedMonth, selectedYear, orgId, paymentTick, statusFilter, outputFilter, official, unfiltered, sourceFilter, searchQuery]);

  const callsById = useMemo(() => {
    const map = new Map<string, CallSession>();
    for (const call of rawCalls) map.set(call.id, call);
    return map;
  }, [rawCalls]);

  const monthDateRows = useMemo(() => {
    if (periodMode !== 'monthly' || selectedMonth == null || !selectedMonthKey) return [];
    const byDay = new Map<string, CallSession[]>();
    for (const call of rawCalls) {
      if (!callInstant(call)) continue;
      if (
        statusFilter !== 'ALL' &&
        normalizeCallStatus(call.status, call.outcome, call.duration_seconds) !== statusFilter
      ) {
        continue;
      }
      if (
        outputFilter !== 'ALL' &&
        normalizeCallOutput(call.outcome, call.status, call.duration_seconds) !== outputFilter
      ) {
        continue;
      }
      const day = callDay(callInstant(call));
      if (!day.startsWith(selectedMonthKey)) continue;
      if (!byDay.has(day)) byDay.set(day, []);
      byDay.get(day)!.push(call);
    }
    return Array.from(byDay.keys())
      .sort()
      .reverse()
      .map((day) => {
        const list = byDay.get(day) || [];
        const kinds = kindCounts(list, callsById);
        return {
          day,
          allCalls: list.length,
          quick: kinds.quick,
          enquiry: kinds.enquiry,
          bulk: kinds.bulk,
          durationSeconds: list.reduce((sum, call) => sum + (call.duration_seconds || 0), 0),
          bill: Math.round(list.reduce((sum, call) => sum + calculateBillAmount(call.duration_seconds), 0) * 100) / 100,
        };
      });
  }, [rawCalls, periodMode, selectedMonth, selectedMonthKey, statusFilter, outputFilter, callsById]);

  const monthStats = useMemo(() => {
    void paymentTick;
    const list = scopedCalls;
    const secs =
      (periodMode === 'monthly' && selectedMonthKey ? officialMonthSeconds(selectedMonthKey) : null) ??
      list.reduce((a, c) => a + (c.duration_seconds || 0), 0);
    const bill = Math.round(list.reduce((a, c) => a + calculateBillAmount(c.duration_seconds), 0) * 100) / 100;
    const nowD = new Date();
    const isCurrentMonth =
      selectedMonth != null &&
      selectedYear === nowD.getFullYear() &&
      selectedMonth === nowD.getMonth() + 1;
    const isCurrentDay = selectedDay === localYMD();
    const paymentKey =
      periodMode === 'daily' ? selectedDay : selectedMonthKey || `${selectedYear}-00`;
    return {
      all: list.length,
      number: list.filter(isNumberCall).length,
      instant: list.filter(isInstantCall).length,
      secs,
      bill,
      payment: readPaymentFromMap(
        paymentMap,
        orgId,
        periodMode === 'daily' ? 'daily' : 'monthly',
        paymentKey,
        periodMode === 'daily' ? isCurrentDay : isCurrentMonth,
        bill
      ),
      label:
        periodMode === 'daily'
          ? selectedDay
          : selectedMonth != null
            ? `${MONTH_NAMES[selectedMonth - 1]} ${selectedYear}`
            : `Select a month · ${selectedYear}`,
      hasMonth: selectedMonth != null,
    };
  }, [
    scopedCalls,
    paymentTick,
    orgId,
    periodMode,
    selectedDay,
    selectedMonthKey,
    selectedYear,
    selectedMonth,
    official,
    unfiltered,
    sourceFilter,
    searchQuery,
  ]);

  // Yearly summary rows
  const yearlyRows: PeriodAggregate[] = useMemo(() => {
    void paymentTick;
    const nowY = new Date().getFullYear();
    const byYear = new Map<string, CallSession[]>();
    for (let y = nowY; y >= nowY - 5; y--) byYear.set(String(y), []);
    for (const c of rawCalls) {
      if (!callInstant(c)) continue;
      const y = callDay(callInstant(c)).slice(0, 4);
      if (!byYear.has(y)) byYear.set(y, []);
      byYear.get(y)!.push(c);
    }
    return Array.from(byYear.keys())
      .sort()
      .reverse()
      .map((key) => {
        const list = byYear.get(key) || [];
        const durationSeconds = officialYearSeconds(key) ?? list.reduce((a, c) => a + (c.duration_seconds || 0), 0);
        const bill =
          Math.round(list.reduce((a, c) => a + calculateBillAmount(c.duration_seconds), 0) * 100) / 100;
        return {
          key,
          label: key,
          allCalls: list.length,
          numberCalls: list.filter(isNumberCall).length,
          instantCalls: list.filter(isInstantCall).length,
          durationSeconds,
          bill,
          payment: readPaymentFromMap(paymentMap, orgId, 'yearly', key, key === String(nowY), bill),
          calls: list,
        };
      });
  }, [rawCalls, orgId, paymentTick, official, unfiltered, sourceFilter, searchQuery, statusFilter, outputFilter]);

  const statusCounts = (list: CallSession[]) => {
    const counts: Record<PlatformCallStatus, number> = {
      Answered: 0,
      Failed: 0,
      'Not answered': 0,
      Busy: 0,
      Calling: 0,
    };
    for (const call of list) {
      counts[normalizeCallStatus(call.status, call.outcome, call.duration_seconds)] += 1;
    }
    return counts;
  };

  const outputCounts = (list: CallSession[]) => {
    const counts: Record<PlatformCallOutput, number> = {
      Followup: 0,
      Appointment: 0,
      'Not interested': 0,
    };
    for (const call of list) {
      const output = normalizeCallOutput(call.outcome, call.status, call.duration_seconds);
      if (output) counts[output] += 1;
    }
    return counts;
  };

  const renderStatusStats = (list: CallSession[]) => {
    const statuses = statusCounts(list);
    const outputs = outputCounts(list);
    const cards: { label: string; value: number }[] = [
      { label: 'Answered', value: statuses.Answered },
      { label: 'Followup', value: outputs.Followup },
      { label: 'Appointment', value: outputs.Appointment },
      { label: 'Not answered', value: statuses['Not answered'] },
    ];
    return (
      <div className="grid grid-cols-2 md:grid-cols-4 gap-3 p-4">
        {cards.map((card) => (
          <div key={card.label} className="bg-white border border-[#e6d8ce] rounded-2xl px-4 py-3">
            <div className="text-[10px] uppercase tracking-wider text-[#716a65] font-semibold">{card.label}</div>
            <div className="mt-1 text-lg font-bold text-[#111113] font-mono">{card.value}</div>
          </div>
        ))}
      </div>
    );
  };

  return (
    <div className="space-y-6 pb-12">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
      <div>
          <h2 className="text-xl font-bold text-[#111113] tracking-tight flex items-center gap-2">
            <PhoneCall className="w-5 h-5 text-emerald-600" />
            Dashboard
          </h2>
          <p className="text-xs text-[#716a65] mt-0.5">
            Call Status: Answered, Failed, Not answered, Busy · Call Output: Followup, Appointment, Not interested
          </p>
      </div>
        <button
          onClick={handleRefresh}
          className="flex items-center gap-1.5 text-xs text-[#111113] hover:bg-[#f4ebe3] px-3.5 py-1.5 rounded-full border border-[#e6d8ce] bg-[#fdfaf7] transition shadow-2xs cursor-pointer"
        >
          <RefreshCw className={`w-3.5 h-3.5 ${loading ? 'animate-spin' : ''}`} />
          Refresh
        </button>
        </div>

      {/* Filter bar — search left, filters right */}
      <div className="space-y-3">
        <div className="flex flex-col lg:flex-row lg:items-center gap-3 justify-between">
          <div className="relative flex-1 min-w-0 max-w-xs">
            <Search className="w-3.5 h-3.5 text-zinc-400 absolute left-2.5 top-1/2 -translate-y-1/2" />
            <input
              type="text"
              placeholder="Search…"
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              className="w-full pl-8 pr-3.5 py-1.5 text-xs border border-[#e6d8ce] rounded-full bg-[#fdfaf7] text-[#111113] placeholder-[#9c938c] focus:outline-none focus:border-[#111113]"
            />
          </div>

          <div className="flex flex-wrap items-center justify-end gap-2 shrink-0">
            <CalendarDays className="w-4 h-4 text-zinc-400" />
            {periodMode === 'monthly' && (
              <>
                <select
                  value={selectedYear}
                  onChange={(e) => {
                    setSelectedYear(Number(e.target.value));
                    setSelectedMonth(null);
                    setMonthDetail('month');
                  }}
                  className="px-3 py-1.5 rounded-full border border-[#e6d8ce] bg-[#fdfaf7] text-[#111113] text-xs shadow-2xs font-medium"
                  title="Select year"
                >
                  {Array.from({ length: 6 }, (_, i) => new Date().getFullYear() - i).map((y) => (
                    <option key={y} value={y}>
                      {y}
                    </option>
                  ))}
                </select>
                <select
                  value={selectedMonth == null ? '' : String(selectedMonth)}
                  onChange={(e) => {
                    const v = e.target.value;
                    setSelectedMonth(v === '' ? null : Number(v));
                    setMonthDetail('month');
                  }}
                  className="px-3 py-1.5 rounded-full border border-[#e6d8ce] bg-[#fdfaf7] text-[#111113] text-xs shadow-2xs font-medium min-w-[130px]"
                  title="Select month"
                >
                  <option value="">None</option>
                  {MONTH_NAMES.map((name, idx) => (
                    <option key={name} value={idx + 1}>
                      {name}
                    </option>
                  ))}
                </select>
              </>
            )}

                            </div>
                        </div>

        <div className="text-[11px] text-zinc-500">
          {periodMode === 'monthly' && selectedMonth == null && (
            <>
              Month filter: <span className="font-semibold text-zinc-800">None</span>
              {' · '}Month stats for {selectedYear}
            </>
          )}
          {periodMode === 'monthly' && selectedMonth != null && (
            <>
              Showing <span className="font-semibold text-zinc-800">{monthStats.label}</span>
              {' · '}
              {fetchRange.from} → {fetchRange.to}
            </>
          )}
          {periodMode === 'daily' && (
            <>
              Daily stats for <span className="font-semibold text-zinc-800">{selectedDay}</span>
            </>
          )}
        </div>
      </div>

      {/* BOTTOM: records */}
      <div className="bg-[#fdfaf7] border border-[#e6d8ce] rounded-2xl md:rounded-3xl shadow-xs overflow-hidden">
        <div className="px-4 py-3 border-b border-[#e6d8ce] text-xs font-bold text-[#111113]">
          {periodMode === 'monthly' && selectedMonth == null && (
            <>Month-wise stats — {selectedYear}</>
          )}
          {periodMode === 'monthly' && selectedMonth != null && (
            <>Month stats — {monthStats.label}</>
          )}
          {periodMode === 'daily' && <>Day stats — {selectedDay}</>}
          {periodMode === 'yearly' && <>Year-wise summary</>}
                  </div>

        {loading ? (
          <div className="p-12 text-center text-zinc-400 text-xs">Loading…</div>
        ) : error ? (
          <div className="p-12 text-center text-xs text-red-600 flex flex-col items-center gap-2">
            <AlertCircle className="w-5 h-5" />
            {error}
            <button onClick={handleRefresh} className="mt-2 px-3 py-1.5 rounded-lg border border-zinc-200">
              Retry
                      </button>
          </div>
        ) : periodMode === 'yearly' ? (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="bg-[#f7efe8]/70 border-b border-[#e6d8ce] text-[#716a65] uppercase tracking-wider text-[11px] font-semibold">
                <tr>
                  <th className="px-4 py-3 font-semibold">Year</th>
                  <th className="px-4 py-3 font-semibold">All calls</th>
                  <th className="px-4 py-3 font-semibold">Instant</th>
                  <th className="px-4 py-3 font-semibold">Duration</th>
                  {hasBilling && <th className="px-4 py-3 font-semibold">Bill</th>}
                  {hasBilling && <th className="px-4 py-3 font-semibold">Status</th>}
                  {hasBilling && <th className="px-4 py-3 font-semibold">Payment</th>}
                  <th className="px-4 py-3 font-semibold">Action</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#ede0d5]/60">
                {yearlyRows.map((row) => (
                  <tr key={row.key} className="hover:bg-[#f9f3ee]/80 transition">
                    <td className="px-4 py-3 font-semibold">{row.label}</td>
                    <td className="px-4 py-3 font-mono">{row.allCalls}</td>
                    <td className="px-4 py-3 font-mono">{row.instantCalls}</td>
                    <td className="px-4 py-3 font-mono">{formatCallDuration(row.durationSeconds)}</td>
                    {hasBilling && <td className="px-4 py-3 font-mono font-medium">₹{row.bill.toFixed(2)}</td>}
                    {hasBilling && (
                    <td className="px-4 py-3">
                      <span className={`inline-flex px-2 py-0.5 rounded-md border text-[10px] font-semibold ${paymentBadgeCls(row.payment)}`}>
                        {paymentLabel(row.payment)}
                      </span>
                    </td>
                    )}
                    {hasBilling && (
                    <td className="px-4 py-3">
                      <span className={`inline-flex px-2 py-0.5 rounded-md border text-[11px] font-semibold ${paymentBadgeCls(row.payment)}`}>
                        {paymentLabel(row.payment)}
                      </span>
                    </td>
                    )}
                    <td className="px-4 py-3">
                      <button
                        type="button"
                        onClick={() => {
                          setSelectedYear(Number(row.key));
                          setSelectedMonth(null); // reset to None
                          setPeriodMode('monthly');
                        }}
                        className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full border border-[#e6d8ce] bg-[#f4ebe3] text-[#111113] hover:bg-[#111113] hover:text-white text-[11px] font-medium transition shadow-2xs"
                      >
                        <Eye className="w-3.5 h-3.5" />
                        View months
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
                    </div>
        ) : periodMode === 'monthly' && selectedMonth == null ? (
          <div>
            {monthlyOverviewRows.length === 0 ? (
              <div className="p-12 text-center text-zinc-400 text-xs">
                No month data for {selectedYear}. Pick a month from the dropdown to load records.
                  </div>
                          ) : (
                            <>
                {renderStatusStats(monthlyOverviewRows.flatMap((row) => row.calls))}
                <div className="overflow-x-auto">
                  <table className="w-full text-left text-xs">
                    <thead className="bg-[#f7efe8]/70 border-b border-[#e6d8ce] text-[#716a65] uppercase tracking-wider text-[11px] font-semibold">
                      <tr>
                        <th className="px-4 py-3 font-semibold">Month</th>
                        <th className="px-4 py-3 font-semibold">All calls</th>
                        <th className="px-4 py-3 font-semibold">Quick</th>
                        <th className="px-4 py-3 font-semibold">Enquiry</th>
                        <th className="px-4 py-3 font-semibold">Bulk</th>
                        <th className="px-4 py-3 font-semibold">Total Duration</th>
                        <th className="px-4 py-3 font-semibold">Bill</th>
                        <th className="px-4 py-3 font-semibold">View</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-[#ede0d5]/60">
                      {monthlyOverviewRows.map((row) => {
                        const mNum = Number(row.key.split('-')[1]);
                        const kinds = kindCounts(row.calls, callsById);
                        return (
                          <tr key={row.key} className="hover:bg-[#f9f3ee]/80 transition">
                            <td className="px-4 py-3 font-semibold">{row.label}</td>
                            <td className="px-4 py-3 font-mono">{row.allCalls}</td>
                            <td className="px-4 py-3 font-mono">{kinds.quick}</td>
                            <td className="px-4 py-3 font-mono">{kinds.enquiry}</td>
                            <td className="px-4 py-3 font-mono">{kinds.bulk}</td>
                            <td className="px-4 py-3 font-mono">{formatCallDuration(row.durationSeconds)}</td>
                            <td className="px-4 py-3 font-mono font-medium">₹{row.bill.toFixed(2)}</td>
                            <td className="px-4 py-3">
                              <button
                                type="button"
                                onClick={() => {
                                  setSelectedMonth(mNum);
                                  setMonthDetail('days');
                                }}
                                className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full border border-[#e6d8ce] bg-[#f4ebe3] text-[#111113] hover:bg-[#111113] hover:text-white text-[11px] font-medium transition shadow-2xs"
                              >
                                <Eye className="w-3.5 h-3.5" />
                                View
                              </button>
                            </td>
                          </tr>
                        );
                      })}
                    </tbody>
                  </table>
                      </div>

                        </>
                      )}
                    </div>
        ) : periodMode === 'monthly' && selectedMonth != null && monthDetail === 'month' ? (
          <div>
            {renderStatusStats(scopedCalls)}
            <div className="px-4 pt-3 pb-2 flex items-center gap-3">
              <button
                type="button"
                onClick={() => {
                  setSelectedMonth(null);
                  setMonthDetail('month');
                }}
                className="text-[11px] font-semibold text-[#111113] hover:underline cursor-pointer"
              >
                All months
              </button>
            </div>
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="bg-[#f7efe8]/70 border-b border-[#e6d8ce] text-[#716a65] uppercase tracking-wider text-[11px] font-semibold">
                  <tr>
                    <th className="px-4 py-3 font-semibold">Month</th>
                    <th className="px-4 py-3 font-semibold">All calls</th>
                    <th className="px-4 py-3 font-semibold">Quick</th>
                    <th className="px-4 py-3 font-semibold">Enquiry</th>
                    <th className="px-4 py-3 font-semibold">Bulk</th>
                    <th className="px-4 py-3 font-semibold">Total Duration</th>
                    <th className="px-4 py-3 font-semibold">Bill</th>
                    <th className="px-4 py-3 font-semibold">View</th>
                  </tr>
                </thead>
                <tbody>
                  <tr>
                    <td className="px-4 py-3 font-semibold">{monthStats.label}</td>
                    <td className="px-4 py-3 font-mono">{scopedCalls.length}</td>
                    <td className="px-4 py-3 font-mono">{kindCounts(scopedCalls, callsById).quick}</td>
                    <td className="px-4 py-3 font-mono">{kindCounts(scopedCalls, callsById).enquiry}</td>
                    <td className="px-4 py-3 font-mono">{kindCounts(scopedCalls, callsById).bulk}</td>
                    <td className="px-4 py-3 font-mono">{formatCallDuration(scopedCalls.reduce((sum, call) => sum + (call.duration_seconds || 0), 0))}</td>
                    <td className="px-4 py-3 font-mono font-medium">
                      ₹{(Math.round(scopedCalls.reduce((sum, call) => sum + calculateBillAmount(call.duration_seconds), 0) * 100) / 100).toFixed(2)}
                    </td>
                    <td className="px-4 py-3">
                      <button
                        type="button"
                        onClick={() => setMonthDetail('days')}
                        className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full border border-[#e6d8ce] bg-[#f4ebe3] text-[#111113] hover:bg-[#111113] hover:text-white text-[11px] font-medium transition shadow-2xs"
                      >
                        <Eye className="w-3.5 h-3.5" />
                        View
                      </button>
                    </td>
                  </tr>
                </tbody>
              </table>
            </div>
          </div>
        ) : periodMode === 'monthly' && selectedMonth != null ? (
          <div>
            {renderStatusStats(scopedCalls)}
            <div className="px-4 pt-3">
              <button
                type="button"
                onClick={() => setMonthDetail('month')}
                className="text-[11px] font-semibold text-[#111113] hover:underline cursor-pointer"
              >
                Month overview
              </button>
            </div>
            {monthDateRows.length === 0 ? (
              <div className="p-12 text-center text-zinc-400 text-xs">No calls in {monthStats.label}.</div>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead className="bg-[#f7efe8]/70 border-b border-[#e6d8ce] text-[#716a65] uppercase tracking-wider text-[11px] font-semibold">
                    <tr>
                      <th className="px-4 py-3 font-semibold">Date</th>
                      <th className="px-4 py-3 font-semibold">All calls</th>
                      <th className="px-4 py-3 font-semibold">Quick</th>
                      <th className="px-4 py-3 font-semibold">Enquiry</th>
                      <th className="px-4 py-3 font-semibold">Bulk</th>
                      <th className="px-4 py-3 font-semibold">Duration</th>
                      <th className="px-4 py-3 font-semibold">Bill</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[#ede0d5]/60">
                    {monthDateRows.map((row) => (
                      <tr key={row.day} className="hover:bg-[#f9f3ee]/80 transition">
                        <td className="px-4 py-3 font-semibold">{row.day}</td>
                        <td className="px-4 py-3 font-mono">{row.allCalls}</td>
                        <td className="px-4 py-3 font-mono">{row.quick}</td>
                        <td className="px-4 py-3 font-mono">{row.enquiry}</td>
                        <td className="px-4 py-3 font-mono">{row.bulk}</td>
                        <td className="px-4 py-3 font-mono">{formatCallDuration(row.durationSeconds)}</td>
                        <td className="px-4 py-3 font-mono font-medium">₹{row.bill.toFixed(2)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        ) : (
          renderStatusStats(scopedCalls)
              )}
            </div>
    </div>
  );
};

export default CallsPage;
