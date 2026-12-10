import React, { useState, useEffect, useCallback, useMemo } from 'react';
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
type PaymentStatus = 'PAID' | 'PENDING' | 'OVERDUE';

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

function readPaymentFromMap(
  map: Record<string, PaymentStatus>,
  orgId: string,
  mode: PeriodMode,
  key: string,
  isCurrent: boolean
): PaymentStatus {
  const saved = map[paymentMapKey(orgId, mode, key)];
  if (saved === 'PAID' || saved === 'PENDING' || saved === 'OVERDUE') return saved;
  return isCurrent ? 'PENDING' : 'PENDING';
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

function paymentBadgeCls(status: PaymentStatus) {
  if (status === 'PAID') return 'bg-emerald-50 text-emerald-800 border-emerald-200';
  if (status === 'OVERDUE') return 'bg-red-50 text-red-800 border-red-200';
  return 'bg-amber-50 text-amber-800 border-amber-200';
}

function paymentLabel(status: PaymentStatus) {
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
  const [official, setOfficial] = useState<OverallDashboardResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const now = new Date();
  const [periodMode, setPeriodMode] = useState<PeriodMode>('monthly');
  const [selectedYear, setSelectedYear] = useState(now.getFullYear());
  /** null = None (no month selected) */
  const [selectedMonth, setSelectedMonth] = useState<number | null>(null);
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
      const [data, dash] = await Promise.all([
        api.getCalls({
          organization_id: orgId,
          search: searchQuery || undefined,
          call_source: sourceFilter !== 'ALL' ? sourceFilter : undefined,
          date_from: fetchRange.from,
          date_to: fetchRange.to,
          limit: 200,
        }),
        api.getOverallDashboard(projectId).catch(() => null),
      ]);
      setRawCalls(Array.isArray(data) ? data : []);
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
    setSelectedDay(localYMD());
    loadCalls();
  };

  useEffect(() => {
    const t = setTimeout(loadCalls, 150);
    return () => clearTimeout(t);
  }, [loadCalls]);


  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        const rows = await api.getClientPaymentPeriods();
        if (cancelled) return;
        const next: Record<string, PaymentStatus> = {};
        for (const r of rows || []) {
          const st = (r.status || '').toUpperCase();
          if (st === 'PAID' || st === 'PENDING' || st === 'OVERDUE') {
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
    if (mode === 'daily') setSelectedDay(localYMD(n));
    if (mode === 'monthly' || mode === 'yearly') setSelectedYear(n.getFullYear());
  };

  const setPaymentForKey = (_mode: PeriodMode, _key: string, _status: PaymentStatus) => {
    /* Payment status is admin-managed via Revision & Billing — clients read only */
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
          payment: readPaymentFromMap(paymentMap, orgId, 'monthly', key, key === currentKey),
          calls: list,
        };
      });
  }, [rawCalls, periodMode, selectedMonth, selectedYear, orgId, paymentTick, statusFilter, outputFilter, official, unfiltered, sourceFilter, searchQuery]);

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
        periodMode === 'daily' ? isCurrentDay : isCurrentMonth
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
          payment: readPaymentFromMap(paymentMap, orgId, 'yearly', key, key === String(nowY)),
          calls: list,
        };
      });
  }, [rawCalls, orgId, paymentTick, official, unfiltered, sourceFilter, searchQuery, statusFilter, outputFilter]);

  const renderCallRecords = (list: CallSession[], emptyMsg: string) => (
    <div className="overflow-x-auto">
      {list.length === 0 ? (
        <div className="p-12 text-center text-zinc-400 text-xs">{emptyMsg}</div>
      ) : (
        <table className="w-full text-left text-xs">
          <thead className="bg-[#f7efe8]/70 border-b border-[#e6d8ce] text-[#716a65] uppercase tracking-wider text-[11px] font-semibold">
            <tr>
              <th className="px-4 py-3 font-semibold">Type</th>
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
            {list.map((call) => {
              const number = isNumberCall(call);
              return (
                <tr
                  key={call.id}
                  className="hover:bg-[#f9f3ee]/80 cursor-pointer transition"
                  onClick={() => onSelectCall?.(call)}
                >
                  <td className="px-4 py-3">
                    <span
                      className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-md text-[10px] font-semibold ${
                        number
                          ? 'bg-emerald-50 text-emerald-800'
                          : call.call_source === 'INSTANT_AUTO'
                            ? 'bg-violet-50 text-violet-800'
                            : 'bg-sky-50 text-sky-800'
                      }`}
                    >
                      {number ? <PhoneIncoming className="w-3 h-3" /> : <PhoneOutgoing className="w-3 h-3" />}
                      {callSourceLabel(call.call_source || (number ? 'NUMBER_CALL' : 'INSTANT_MANUAL'))}
                    </span>
              </td>
                  <td className="px-4 py-3 font-medium">
                    <div className="flex items-center gap-1.5">
                      <span>{number ? '—' : call.lead_name || call.lead?.name || '—'}</span>
                      {call.retry_attempt && call.retry_attempt > 0 ? (
                        <span
                          className="px-1.5 py-0.5 rounded text-[9px] font-mono font-bold bg-amber-50 text-amber-800 border border-amber-200"
                          title={`Attempt #${call.retry_attempt + 1}`}
                        >
                          Attempt {call.retry_attempt + 1}
                        </span>
                      ) : null}
                    </div>
                  </td>
                  <td className="px-4 py-3 font-mono font-semibold">
                    {call.lead_phone || call.lead?.phone || '—'}
                  </td>
                  <td className="px-4 py-3 text-zinc-600 whitespace-nowrap">
                    {formatDateTime(call.started_at)}
                  </td>
                  <td className="px-4 py-3 font-mono">{formatCallDuration(call.duration_seconds)}</td>
                  {hasBilling && (
                  <td className="px-4 py-3 font-mono font-medium">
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
                    <button
                      type="button"
                      onClick={(e) => {
                        e.stopPropagation();
                        onSelectCall?.(call);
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
      )}
        </div>
  );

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
            {(['daily', 'monthly', 'yearly'] as PeriodMode[]).map((mode) => (
              <button
                key={mode}
                type="button"
                onClick={() => handlePeriodModeChange(mode)}
                className={`px-3 py-1.5 rounded-full text-xs font-semibold capitalize transition shadow-2xs cursor-pointer ${
                  periodMode === mode
                    ? 'bg-[#111113] text-white'
                    : 'bg-[#fdfaf7] border border-[#e6d8ce] text-[#716a65] hover:bg-[#f4ebe3]'
                }`}
              >
                {mode}
              </button>
            ))}

            {periodMode === 'daily' && (
              <input
                type="date"
                value={selectedDay}
                onChange={(e) => setSelectedDay(e.target.value)}
                className="px-3 py-1.5 rounded-full border border-[#e6d8ce] bg-[#fdfaf7] text-[#111113] text-xs shadow-2xs"
              />
            )}

            {periodMode === 'monthly' && (
              <>
                <select
                  value={selectedYear}
                  onChange={(e) => {
                    setSelectedYear(Number(e.target.value));
                    setSelectedMonth(null);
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

            {periodMode === 'yearly' && (
              <span className="text-[11px] text-zinc-500 px-1">
                Year-wise summary · View opens that year&apos;s months
                          </span>
            )}

            {hasBilling && (periodMode === 'daily' || (periodMode === 'monthly' && selectedMonth != null)) && (
              <label className="flex items-center gap-2 text-xs text-zinc-600">
                <CreditCard className="w-3.5 h-3.5" />
                <span className="font-medium">Payment</span>
                <select
                  value={monthStats.payment}
                  onChange={(e) =>
                    setPaymentForKey(
                      periodMode === 'daily' ? 'daily' : 'monthly',
                      periodMode === 'daily' ? selectedDay : selectedMonthKey!,
                      e.target.value as PaymentStatus
                    )
                  }
                  className={`px-2.5 py-1.5 rounded-lg border text-xs font-semibold min-w-[140px] ${paymentBadgeCls(monthStats.payment)}`}
                >
                  <option value="PENDING">Mark pending</option>
                  <option value="PAID">Mark paid</option>
                  <option value="OVERDUE">Mark overdue</option>
                </select>
              </label>
            )}

            <select
              value={sourceFilter}
              onChange={(e) => setSourceFilter(e.target.value)}
              className="px-3 py-1.5 rounded-full border border-[#e6d8ce] bg-[#fdfaf7] text-[#111113] text-xs shadow-2xs"
            >
              <option value="ALL">All call types</option>
              <option value="INSTANT_AUTO">Instant Auto</option>
              <option value="INSTANT_MANUAL">Instant Manual</option>
            </select>
            <select
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value as 'ALL' | PlatformCallStatus)}
              className="px-3 py-1.5 rounded-full border border-[#e6d8ce] bg-[#fdfaf7] text-[#111113] text-xs shadow-2xs"
              title="Filter by call status"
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
              onChange={(e) => setOutputFilter(e.target.value as 'ALL' | PlatformCallOutput)}
              className="px-3 py-1.5 rounded-full border border-[#e6d8ce] bg-[#fdfaf7] text-[#111113] text-xs shadow-2xs"
              title="Filter by call output"
            >
              <option value="ALL">All outputs</option>
              {CALL_OUTPUT_FILTER_OPTIONS.map((o) => (
                <option key={o} value={o}>
                  {o}
                </option>
              ))}
            </select>
                            </div>
                        </div>

        <div className="text-[11px] text-zinc-500">
          {periodMode === 'monthly' && selectedMonth == null && (
            <>
              Month filter: <span className="font-semibold text-zinc-800">None</span>
              {' · '}Month summary above; each month&apos;s call records appear below ({selectedYear})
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
              Daily records for <span className="font-semibold text-zinc-800">{selectedDay}</span>
            </>
          )}
          {periodMode === 'yearly' && <>Select a year row and click View to open that year (month resets to None)</>}
        </div>
      </div>

      {/* TOP: selected month / day stats (hidden when month = None) */}
      {(periodMode === 'daily' || (periodMode === 'monthly' && selectedMonth != null)) && (
        <div className="space-y-2">
          <div className="text-xs font-bold text-[#111113] px-0.5">
            {periodMode === 'monthly' ? 'Month stats' : 'Day stats'} — {monthStats.label}
                </div>
          <div className="grid grid-cols-2 md:grid-cols-3 lg:grid-cols-6 gap-3">
            <div className="bg-[#fdfaf7] border border-[#e6d8ce] rounded-2xl md:rounded-3xl p-4 shadow-xs">
              <div className="text-[10px] uppercase tracking-wider text-[#716a65] font-semibold flex items-center gap-1">
                <PhoneCall className="w-3 h-3" /> All calls
                </div>
              <div className="mt-1 text-lg font-bold text-[#111113] font-mono">{monthStats.all}</div>
              </div>
            <div className="bg-[#fdfaf7] border border-[#e6d8ce] rounded-2xl md:rounded-3xl p-4 shadow-xs">
              <div className="text-[10px] uppercase tracking-wider text-[#716a65] font-semibold flex items-center gap-1">
                <PhoneIncoming className="w-3 h-3" /> Number
            </div>
              <div className="mt-1 text-lg font-bold text-[#111113] font-mono">{monthStats.number}</div>
                  </div>
            <div className="bg-[#fdfaf7] border border-[#e6d8ce] rounded-2xl md:rounded-3xl p-4 shadow-xs">
              <div className="text-[10px] uppercase tracking-wider text-[#716a65] font-semibold flex items-center gap-1">
                <PhoneOutgoing className="w-3 h-3" /> Instant
                  </div>
              <div className="mt-1 text-lg font-bold text-[#111113] font-mono">{monthStats.instant}</div>
                    </div>
            <div className="bg-[#fdfaf7] border border-[#e6d8ce] rounded-2xl md:rounded-3xl p-4 shadow-xs">
              <div className="text-[10px] uppercase tracking-wider text-[#716a65] font-semibold flex items-center gap-1">
                <Clock className="w-3 h-3" /> Duration
                    </div>
              <div className="mt-1 text-lg font-bold text-[#111113] font-mono">
                {formatCallDuration(monthStats.secs)}
                    </div>
                    </div>
            {hasBilling && (
            <div className="bg-[#fdfaf7] border border-[#e6d8ce] rounded-2xl md:rounded-3xl p-4 shadow-xs">
              <div className="text-[10px] uppercase tracking-wider text-[#716a65] font-semibold flex items-center gap-1">
                <IndianRupee className="w-3 h-3" /> Bill
                  </div>
              <div className="mt-1 text-lg font-bold text-[#111113] font-mono">
                ₹{monthStats.bill.toFixed(2)}
                  </div>
                </div>
            )}
            {hasBilling ? (
            <div className="bg-[#fdfaf7] border border-[#e6d8ce] rounded-2xl md:rounded-3xl p-4 shadow-xs">
              <div className="text-[10px] uppercase tracking-wider text-[#716a65] font-semibold">Payment</div>
              <div
                className={`mt-1.5 inline-flex items-center gap-1 px-2 py-0.5 rounded-md border text-xs font-semibold ${paymentBadgeCls(monthStats.payment)}`}
              >
                {monthStats.payment === 'PAID' ? (
                  <CheckCircle2 className="w-3.5 h-3.5" />
                ) : monthStats.payment === 'OVERDUE' ? (
                  <AlertTriangle className="w-3.5 h-3.5" />
                ) : (
                  <CreditCard className="w-3.5 h-3.5" />
                )}
                {paymentLabel(monthStats.payment)}
                    </div>
                    </div>
            ) : (
            <div className="bg-[#fdfaf7] border border-[#e6d8ce] rounded-2xl md:rounded-3xl p-4 shadow-xs">
              <div className="text-[10px] uppercase tracking-wider text-[#716a65] font-semibold">Plan</div>
              <div className="mt-1 text-sm font-bold text-[#111113]">
                {authUser?.plan_tier || 'Subscription'} · no billing
              </div>
              <div className="text-[11px] text-zinc-500 mt-0.5">
                {(authUser?.minutes_used ?? 0).toFixed(0)} / {authUser?.included_minutes ?? '—'} min used
              </div>
            </div>
            )}
                    </div>
                    </div>
      )}

      {/* BOTTOM: records */}
      <div className="bg-[#fdfaf7] border border-[#e6d8ce] rounded-2xl md:rounded-3xl shadow-xs overflow-hidden">
        <div className="px-4 py-3 border-b border-[#e6d8ce] text-xs font-bold text-[#111113]">
          {periodMode === 'monthly' && selectedMonth == null && (
            <>Month-wise overview — {selectedYear} (call records listed below each month)</>
          )}
          {periodMode === 'monthly' && selectedMonth != null && (
            <>All call records — {monthStats.label}</>
          )}
          {periodMode === 'daily' && <>All call records — {selectedDay}</>}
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
                  <th className="px-4 py-3 font-semibold">Number</th>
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
                    <td className="px-4 py-3 font-mono">{row.numberCalls}</td>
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
                      <select
                        value={row.payment}
                        onChange={(e) => setPaymentForKey('yearly', row.key, e.target.value as PaymentStatus)}
                        className={`px-2 py-1 rounded-md border text-[11px] font-semibold ${paymentBadgeCls(row.payment)}`}
                      >
                        <option value="PENDING">Mark pending</option>
                        <option value="PAID">Mark paid</option>
                        <option value="OVERDUE">Mark overdue</option>
                      </select>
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
                <div className="overflow-x-auto">
                  <table className="w-full text-left text-xs">
                    <thead className="bg-[#f7efe8]/70 border-b border-[#e6d8ce] text-[#716a65] uppercase tracking-wider text-[11px] font-semibold">
                      <tr>
                        <th className="px-4 py-3 font-semibold">Month</th>
                        <th className="px-4 py-3 font-semibold">All calls</th>
                        <th className="px-4 py-3 font-semibold">Number</th>
                        <th className="px-4 py-3 font-semibold">Instant</th>
                        <th className="px-4 py-3 font-semibold">Duration</th>
                        {hasBilling && <th className="px-4 py-3 font-semibold">Bill</th>}
                        {hasBilling && <th className="px-4 py-3 font-semibold">Status</th>}
                        {hasBilling && <th className="px-4 py-3 font-semibold">Payment</th>}
                        <th className="px-4 py-3 font-semibold">Action</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-[#ede0d5]/60">
                      {monthlyOverviewRows.map((row) => {
                        const mNum = Number(row.key.split('-')[1]);
                        return (
                          <tr key={row.key} className="hover:bg-[#f9f3ee]/80 transition">
                            <td className="px-4 py-3 font-semibold">{row.label}</td>
                            <td className="px-4 py-3 font-mono">{row.allCalls}</td>
                            <td className="px-4 py-3 font-mono">{row.numberCalls}</td>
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
                              <select
                                value={row.payment}
                                onChange={(e) => setPaymentForKey('monthly', row.key, e.target.value as PaymentStatus)}
                                className={`px-2 py-1 rounded-md border text-[11px] font-semibold ${paymentBadgeCls(row.payment)}`}
                              >
                                <option value="PENDING">Mark pending</option>
                                <option value="PAID">Mark paid</option>
                                <option value="OVERDUE">Mark overdue</option>
                              </select>
                            </td>
                            )}
                            <td className="px-4 py-3">
                          <button
                                type="button"
                                onClick={() => setSelectedMonth(mNum)}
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

                {/* Below each month summary: that month's full call list */}
                {monthlyOverviewRows
                  .filter((row) => row.calls.length > 0)
                  .map((row) => (
                    <div key={`calls-${row.key}`} className="border-t border-zinc-200">
                      <div className="px-4 py-3 bg-[#f7efe8]/70 text-xs font-bold text-[#111113] border-b border-[#e6d8ce] flex items-center justify-between">
                        <span>All call records — {row.label}</span>
                        <span className="text-[10px] font-medium text-zinc-500">
                          {row.allCalls} call{row.allCalls === 1 ? '' : 's'}
                        </span>
                      </div>
                      {renderCallRecords(row.calls, `No calls in ${row.label}.`)}
                        </div>
                  ))}
                        </>
                      )}
                    </div>
        ) : (
          renderCallRecords(
            scopedCalls,
            periodMode === 'monthly'
              ? `No calls in ${monthStats.label}.`
              : `No calls on ${selectedDay}.`
          )
              )}
            </div>
    </div>
  );
};

export default CallsPage;
