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
  Building2,
} from 'lucide-react';
import { CallSession, MasterClientItem } from '../../types';
import { api } from '../../services/api';
import {
  CallOutputBadge,
  CallStatusBadge,
  CALL_OUTPUT_FILTER_OPTIONS,
  CALL_STATUS_FILTER_OPTIONS,
  normalizeCallOutput,
  normalizeCallStatus,
  PlatformCallOutput,
  PlatformCallStatus,
} from '../../components/calls/CallStatusBadge';
import { CallDetailDrawer } from '../../components/calls/CallDetailDrawer';
import { SearchableSelect } from '../../components/ui/SearchableSelect';
import {
  callSourceLabel,
  formatCallDuration,
  formatDateTime,
  calculateBillAmount,
  formatBillAmount,
} from '../../services/clientContext';

type PeriodMode = 'daily' | 'monthly' | 'yearly';
type PaymentStatus = 'PAID' | 'PENDING' | 'OVERDUE';

/** Empty list until clients load from API — never invent clients. */
const EMPTY_CLIENTS: MasterClientItem[] = [];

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
 * Admin Revision & Billing — same layout as client Calls,
 * but payment is read-only and client is selected via dropdown.
 */
export const RevisionBillingPage: React.FC = () => {
  const [clients, setClients] = useState<MasterClientItem[]>(EMPTY_CLIENTS);
  const [selectedClientId, setSelectedClientId] = useState('');
  const [rawCalls, setRawCalls] = useState<CallSession[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [paymentMap, setPaymentMap] = useState<Record<string, PaymentStatus>>({});
  const [selectedCallId, setSelectedCallId] = useState<string | null>(null);
  const [selectedCallData, setSelectedCallData] = useState<CallSession | null>(null);

  const [periodMode, setPeriodMode] = useState<PeriodMode>('monthly');
  const [selectedYear, setSelectedYear] = useState(2026);
  const [selectedMonth, setSelectedMonth] = useState<number | null>(() => new Date().getMonth() + 1);
  const [selectedDay, setSelectedDay] = useState(() => localYMD());
  const [sourceFilter, setSourceFilter] = useState('ALL');
  const [statusFilter, setStatusFilter] = useState<'ALL' | PlatformCallStatus>('ALL');
  const [outputFilter, setOutputFilter] = useState<'ALL' | PlatformCallOutput>('ALL');
  const [paymentFilter, setPaymentFilter] = useState<'ALL' | PaymentStatus>('ALL');
  const [searchQuery, setSearchQuery] = useState('');

  const orgId = selectedClientId;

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
  const selectedClient = clients.find((c) => c.id === selectedClientId);

  const selectedMonthKey =
    selectedMonth != null ? `${selectedYear}-${pad2(selectedMonth)}` : null;

  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        const list = await api.getMasterClients({ status: 'ALL' });
        if (cancelled) return;
        const items = Array.isArray(list) ? list.filter((c) => c.id && c.id !== 'ALL') : [];
        setClients(items);
        if (items.length > 0 && !items.some((c) => c.id === selectedClientId)) {
          setSelectedClientId(items[0].id);
        }
      } catch (e: any) {
        if (!cancelled) {
          setError(e?.message || 'Failed to load clients');
          setClients([]);
        }
      }
    })();
    return () => {
      cancelled = true;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    if (!orgId) return;
    let cancelled = false;
    (async () => {
      try {
        const rows = await api.getPaymentPeriods(orgId);
        if (cancelled) return;
        const next: Record<string, PaymentStatus> = {};
        for (const r of rows || []) {
          const st = (r.status || '').toUpperCase();
          if (st === 'PAID' || st === 'PENDING' || st === 'OVERDUE') {
            next[paymentMapKey(r.organization_id, r.period_mode as PeriodMode, r.period_key)] = st;
          }
        }
        setPaymentMap(next);
    } catch {
        /* keep prior map */
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [orgId]);

  const fetchRange = useMemo(() => {
    if (periodMode === 'daily') {
      return { from: selectedDay, to: selectedDay };
    }
    if (periodMode === 'monthly') {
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
    if (!orgId) {
      setRawCalls([]);
      setLoading(false);
      return;
    }
    setLoading(true);
    setError(null);
    try {
      const data = await api.getAdminClientCalls(orgId, {
        search: searchQuery || undefined,
        call_source: sourceFilter !== 'ALL' ? sourceFilter : undefined,
        date_from: fetchRange.from,
        date_to: fetchRange.to,
        limit: 200,
      });
      setRawCalls(Array.isArray(data) ? data : []);
    } catch (e: any) {
      setRawCalls([]);
      setError(e?.message || 'Failed to load calls');
    } finally {
      setLoading(false);
    }
  }, [orgId, searchQuery, sourceFilter, fetchRange.from, fetchRange.to]);

  const handleRefresh = () => {
    // Keep month selection on refresh so payment demo stays visible
    loadCalls();
  };

  useEffect(() => {
    const t = setTimeout(loadCalls, 150);
    return () => clearTimeout(t);
  }, [loadCalls]);

  const handlePeriodModeChange = (mode: PeriodMode) => {
    setPeriodMode(mode);
    const n = new Date();
    setSelectedMonth(null);
    if (mode !== 'monthly') setPaymentFilter('ALL');
    if (mode === 'daily') setSelectedDay(localYMD(n));
    if (mode === 'monthly' || mode === 'yearly') setSelectedYear(n.getFullYear());
  };

  const handleSelectCall = (call: CallSession) => {
    setSelectedCallId(call.id);
    setSelectedCallData(call);
  };

  const scopedCalls = useMemo(() => {
    let list: CallSession[] = [];
    if (periodMode === 'daily') {
      list = rawCalls.filter((c) => callDay(c.started_at) === selectedDay);
    } else if (periodMode === 'monthly') {
      if (selectedMonth == null || !selectedMonthKey) list = [];
      else list = rawCalls.filter((c) => callDay(c.started_at).startsWith(selectedMonthKey));
        } else {
      list = rawCalls;
    }
    return list.filter((c) => matchesStatus(c) && matchesOutput(c));
  }, [rawCalls, periodMode, selectedDay, selectedMonth, selectedMonthKey, statusFilter, outputFilter]);

  const monthlyOverviewRows: PeriodAggregate[] = useMemo(() => {
    if (!orgId || periodMode !== 'monthly' || selectedMonth != null) return [];
    const nowD = new Date();
    const currentKey = `${nowD.getFullYear()}-${pad2(nowD.getMonth() + 1)}`;
    const byMonth = new Map<string, CallSession[]>();
    for (let m = 1; m <= 12; m++) byMonth.set(`${selectedYear}-${pad2(m)}`, []);
    for (const c of rawCalls) {
      if (!matchesStatus(c) || !matchesOutput(c)) continue;
      const day = callDay(c.started_at);
      if (!day.startsWith(String(selectedYear))) continue;
      const key = day.slice(0, 7);
      if (!byMonth.has(key)) byMonth.set(key, []);
      byMonth.get(key)!.push(c);
    }
    return Array.from(byMonth.keys())
      .sort()
      .reverse()
      .map((key) => {
        const list = byMonth.get(key) || [];
        const [y, m] = key.split('-').map(Number);
        const durationSeconds = list.reduce((a, c) => a + (c.duration_seconds || 0), 0);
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
      })
      .filter((row) => {
        if (row.allCalls === 0 && row.key !== currentKey) return false;
        if (paymentFilter !== 'ALL' && row.payment !== paymentFilter) return false;
      return true;
    });
  }, [rawCalls, periodMode, selectedMonth, selectedYear, orgId, statusFilter, paymentFilter, paymentMap]);

  const monthStats = useMemo(() => {
    const list = scopedCalls;
    const secs = list.reduce((a, c) => a + (c.duration_seconds || 0), 0);
    const bill = Math.round(list.reduce((a, c) => a + calculateBillAmount(c.duration_seconds), 0) * 100) / 100;
    const nowD = new Date();
    const isCurrentMonth =
      selectedMonth != null &&
      selectedYear === nowD.getFullYear() &&
      selectedMonth === nowD.getMonth() + 1;
    const isCurrentDay = selectedDay === localYMD();
    const paymentKey =
      periodMode === 'daily' ? selectedDay : selectedMonthKey || `${selectedYear}-00`;
    const payment = orgId
      ? readPaymentFromMap(
          paymentMap,
          orgId,
          periodMode === 'daily' ? 'daily' : 'monthly',
          paymentKey,
          periodMode === 'daily' ? isCurrentDay : isCurrentMonth
        )
      : ('PENDING' as PaymentStatus);
    const paymentHidden =
      periodMode === 'monthly' && paymentFilter !== 'ALL' && payment !== paymentFilter;
    return {
      all: list.length,
      number: list.filter(isNumberCall).length,
      instant: list.filter(isInstantCall).length,
      secs,
      bill,
      payment,
      paymentHidden,
      label:
        periodMode === 'daily'
          ? selectedDay
          : selectedMonth != null
            ? `${MONTH_NAMES[selectedMonth - 1]} ${selectedYear}`
            : `Select a month · ${selectedYear}`,
    };
  }, [
    scopedCalls,
    orgId,
    periodMode,
    selectedDay,
    selectedMonthKey,
    selectedYear,
    selectedMonth,
    paymentFilter,
    paymentMap,
  ]);

  const yearlyRows: PeriodAggregate[] = useMemo(() => {
    if (!orgId) return [];
    const nowY = new Date().getFullYear();
    const byYear = new Map<string, CallSession[]>();
    for (let y = nowY; y >= nowY - 5; y--) byYear.set(String(y), []);
    for (const c of rawCalls) {
      const y = callDay(c.started_at).slice(0, 4);
      if (!byYear.has(y)) byYear.set(y, []);
      byYear.get(y)!.push(c);
    }
    return Array.from(byYear.keys())
      .sort()
      .reverse()
      .map((key) => {
        const list = byYear.get(key) || [];
        const durationSeconds = list.reduce((a, c) => a + (c.duration_seconds || 0), 0);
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
  }, [rawCalls, orgId, paymentMap]);

  const renderPaymentBadge = (status: PaymentStatus) => (
    <span
      className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-md border text-[10px] font-semibold ${paymentBadgeCls(status)}`}
    >
      {status === 'PAID' ? (
        <CheckCircle2 className="w-3 h-3" />
      ) : status === 'OVERDUE' ? (
        <AlertTriangle className="w-3 h-3" />
      ) : (
        <CreditCard className="w-3 h-3" />
      )}
      {paymentLabel(status)}
    </span>
  );

  const renderCallRecords = (list: CallSession[], emptyMsg: string) => (
    <div className="overflow-x-auto">
      {list.length === 0 ? (
        <div className="p-12 text-center text-zinc-400 text-xs">{emptyMsg}</div>
      ) : (
        <table className="w-full text-left text-xs">
          <thead className="bg-[#f4ebe3] border-b border-[#eadfd8] text-[#716a65] uppercase tracking-wider text-[10px] font-bold">
            <tr>
              <th className="px-4 py-3 font-semibold">Type</th>
              <th className="px-4 py-3 font-semibold">Name</th>
              <th className="px-4 py-3 font-semibold">Num</th>
              <th className="px-4 py-3 font-semibold">Date &amp; time</th>
              <th className="px-4 py-3 font-semibold">Duration</th>
              <th className="px-4 py-3 font-semibold">Bill</th>
              <th className="px-4 py-3 font-semibold">Status</th>
              <th className="px-4 py-3 font-semibold">Output</th>
              <th className="px-4 py-3 font-semibold">Action</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-zinc-100">
            {list.map((call) => {
              const number = isNumberCall(call);
  return (
                <tr
                  key={call.id}
                  className="hover:bg-[#fbf7f4]/80 cursor-pointer"
                  onClick={() => handleSelectCall(call)}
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
                    {number ? '—' : call.lead_name || call.lead?.name || '—'}
                  </td>
                  <td className="px-4 py-3 font-mono font-semibold">
                    {call.lead_phone || call.lead?.phone || '—'}
                  </td>
                  <td className="px-4 py-3 text-zinc-600 whitespace-nowrap">
                    {formatDateTime(call.started_at)}
                  </td>
                  <td className="px-4 py-3 font-mono">{formatCallDuration(call.duration_seconds)}</td>
                  <td className="px-4 py-3 font-mono font-medium">
                    {formatBillAmount(call.duration_seconds)}
                  </td>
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
                        handleSelectCall(call);
                      }}
                      className="inline-flex items-center gap-1 px-2.5 py-1 rounded-md border border-zinc-200 text-zinc-700 hover:bg-zinc-100 text-[11px] font-medium"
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
      {/* Header + client switcher + payment status */}
      <div className="space-y-4">
        <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-4">
          <div>
            <div className="flex items-center gap-2 mb-1">
              <span className="px-2.5 py-0.5 rounded-full text-[10px] font-semibold uppercase tracking-wider bg-emerald-50 text-emerald-800 border border-emerald-200">
                Revision &amp; Billing
              </span>
            </div>
            <h2 className="text-xl font-bold text-zinc-950 tracking-tight flex items-center gap-2">
              <PhoneCall className="w-5 h-5 text-zinc-700" />
              Client Calls &amp; Payment Status
            </h2>
            <p className="text-xs text-zinc-600 mt-0.5">
              Same call view as the client portal. Switch clients from the dropdown — payment is
              view-only (monthly only).
            </p>
          </div>
          <div className="flex items-center gap-2 self-start">
                  <button
                    type="button"
              onClick={handleRefresh}
              className="flex items-center gap-1.5 text-xs font-bold text-[#111113] hover:text-[#554f4b] px-3.5 py-1.5 rounded-full bg-[#f4ebe3] border border-[#e6d8ce] transition cursor-pointer"
            >
              <RefreshCw className={`w-3.5 h-3.5 ${loading ? 'animate-spin' : ''}`} />
              Refresh
                  </button>
              </div>
          </div>

        <div className="flex flex-col sm:flex-row sm:items-center gap-3 flex-wrap">
          <label className="flex items-center gap-2 text-xs text-zinc-600 min-w-[240px] flex-1">
            <Building2 className="w-4 h-4 text-zinc-400 shrink-0" />
            <span className="font-semibold shrink-0">Client</span>
            <SearchableSelect
              value={selectedClientId}
              onChange={(id) => {
                setSelectedClientId(id);
                setSelectedMonth(null);
              }}
              placeholder={clients.length === 0 ? 'No clients' : 'Search client…'}
              disabled={clients.length === 0}
              options={clients.map((c) => ({
                value: c.id,
                label: c.business_name || c.client_name || c.name || 'Client',
              }))}
              className="flex-1"
            />
          </label>

          {periodMode === 'monthly' && selectedMonth != null && orgId && !monthStats.paymentHidden && (
            <div className="flex items-center gap-2 text-xs">
              <span className="font-semibold text-zinc-600">Payment status</span>
              <span
                className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border text-xs font-semibold ${paymentBadgeCls(monthStats.payment)}`}
              >
                {monthStats.payment === 'PAID' ? (
                  <CheckCircle2 className="w-3.5 h-3.5" />
                ) : monthStats.payment === 'OVERDUE' ? (
                  <AlertTriangle className="w-3.5 h-3.5" />
                ) : (
                  <CreditCard className="w-3.5 h-3.5" />
                )}
                {paymentLabel(monthStats.payment)}
              </span>
              <span className="text-[10px] text-zinc-400">
                {selectedClient?.business_name || selectedClient?.client_name || 'Client'} · view only
              </span>
            </div>
          )}
        </div>
          </div>

      {/* Filter bar — search left, filters right (mirrors client Calls) */}
      <div className="space-y-3">
        <div className="flex flex-col lg:flex-row lg:items-center gap-3 justify-between">
          <div className="relative flex-1 min-w-0 max-w-xs">
            <Search className="w-3.5 h-3.5 text-zinc-400 absolute left-2.5 top-1/2 -translate-y-1/2" />
            <input
              type="text"
              placeholder="Search…"
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              className="w-full pl-8 pr-3 py-1.5 rounded-full bg-[#f4ebe3] border border-[#e6d8ce] text-xs text-[#111113] placeholder:text-[#9c9189] focus:bg-white focus:border-[#111113] focus:outline-none font-medium"
            />
          </div>

          <div className="flex flex-wrap items-center justify-end gap-2 shrink-0">
            <CalendarDays className="w-4 h-4 text-zinc-400" />
            {(['daily', 'monthly', 'yearly'] as PeriodMode[]).map((mode) => (
            <button
                key={mode}
              type="button"
                onClick={() => handlePeriodModeChange(mode)}
                className={`px-3.5 py-1.5 rounded-full text-xs font-bold capitalize transition ${
                  periodMode === mode
                    ? 'bg-[#111113] text-white shadow-xs'
                    : 'bg-[#f4ebe3] text-[#716a65] hover:text-[#111113]'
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
                className="px-3 py-1.5 rounded-full border border-[#e6d8ce] bg-[#f4ebe3] text-[#111113] text-xs font-semibold outline-none"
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
                  className="px-3 py-1.5 rounded-full border border-[#e6d8ce] bg-[#f4ebe3] text-[#111113] text-xs font-semibold outline-none"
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
                  className="px-3 py-1.5 rounded-full border border-[#e6d8ce] bg-[#f4ebe3] text-[#111113] text-xs font-semibold outline-none min-w-[130px]"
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

            <select
              value={sourceFilter}
              onChange={(e) => setSourceFilter(e.target.value)}
              className="px-3 py-1.5 rounded-full border border-[#e6d8ce] bg-[#f4ebe3] text-[#111113] text-xs font-semibold outline-none"
            >
              <option value="ALL">All call types</option>
              <option value="NUMBER_CALL">Number Calls</option>
              <option value="INSTANT_AUTO">Instant Auto</option>
              <option value="INSTANT_MANUAL">Instant Manual</option>
            </select>

            <select
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value as 'ALL' | PlatformCallStatus)}
              className="px-3 py-1.5 rounded-full border border-[#e6d8ce] bg-[#f4ebe3] text-[#111113] text-xs font-semibold outline-none"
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
              className="px-3 py-1.5 rounded-full border border-[#e6d8ce] bg-[#f4ebe3] text-[#111113] text-xs font-semibold outline-none"
              title="Filter by call output"
            >
              <option value="ALL">All outputs</option>
              {CALL_OUTPUT_FILTER_OPTIONS.map((o) => (
                <option key={o} value={o}>
                  {o}
                </option>
              ))}
            </select>

            {periodMode === 'monthly' && (
              <select
                value={paymentFilter}
                onChange={(e) => setPaymentFilter(e.target.value as 'ALL' | PaymentStatus)}
                className="px-3 py-1.5 rounded-full border border-[#e6d8ce] bg-[#f4ebe3] text-[#111113] text-xs font-semibold outline-none"
                title="Filter by payment status"
              >
                <option value="ALL">All payments</option>
                <option value="PAID">Paid</option>
                <option value="PENDING">Pending</option>
                <option value="OVERDUE">Overdue</option>
              </select>
            )}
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
          {periodMode === 'yearly' && (
            <>Select a year row and click View to open that year (month resets to None)</>
          )}
        </div>
      </div>

      {/* TOP stats — like client Calls */}
      {(periodMode === 'daily' ||
        (periodMode === 'monthly' && selectedMonth != null && !monthStats.paymentHidden)) && (
        <div className="space-y-2">
          <div className="text-xs font-semibold text-zinc-700 px-0.5">
            {periodMode === 'monthly' ? 'Month stats' : 'Day stats'} — {monthStats.label}
            {selectedClient && (
              <span className="font-normal text-zinc-500">
                {' '}
                · {selectedClient.business_name || selectedClient.client_name}
            </span>
            )}
          </div>
          <div
            className={`grid grid-cols-2 md:grid-cols-3 gap-3 ${
              periodMode === 'monthly' ? 'lg:grid-cols-6' : 'lg:grid-cols-5'
            }`}
          >
            <div className="bg-[#fdfaf7] border border-[#e6d8ce] rounded-3xl p-5 shadow-xs">
              <div className="text-[10px] uppercase tracking-wider text-[#716a65] font-bold flex items-center gap-1">
                <PhoneCall className="w-3 h-3" /> All calls
              </div>
              <div className="mt-1 text-lg font-bold text-[#111113] font-bold">{monthStats.all}</div>
            </div>
            <div className="bg-[#fdfaf7] border border-[#e6d8ce] rounded-3xl p-5 shadow-xs">
              <div className="text-[10px] uppercase tracking-wider text-[#716a65] font-bold flex items-center gap-1">
                <PhoneIncoming className="w-3 h-3" /> Number
              </div>
              <div className="mt-1 text-lg font-bold text-[#111113] font-bold">{monthStats.number}</div>
            </div>
            <div className="bg-[#fdfaf7] border border-[#e6d8ce] rounded-3xl p-5 shadow-xs">
              <div className="text-[10px] uppercase tracking-wider text-[#716a65] font-bold flex items-center gap-1">
                <PhoneOutgoing className="w-3 h-3" /> Instant
              </div>
              <div className="mt-1 text-lg font-bold text-[#111113] font-bold">{monthStats.instant}</div>
            </div>
            <div className="bg-[#fdfaf7] border border-[#e6d8ce] rounded-3xl p-5 shadow-xs">
              <div className="text-[10px] uppercase tracking-wider text-[#716a65] font-bold flex items-center gap-1">
                <Clock className="w-3 h-3" /> Duration
              </div>
              <div className="mt-1 text-lg font-bold text-[#111113] font-bold">
                {formatCallDuration(monthStats.secs)}
              </div>
            </div>
            <div className="bg-[#fdfaf7] border border-[#e6d8ce] rounded-3xl p-5 shadow-xs">
              <div className="text-[10px] uppercase tracking-wider text-[#716a65] font-bold flex items-center gap-1">
                <IndianRupee className="w-3 h-3" /> Bill
              </div>
              <div className="mt-1 text-lg font-bold text-[#111113] font-bold">
                ₹{monthStats.bill.toFixed(2)}
              </div>
            </div>
            {periodMode === 'monthly' && (
              <div className="bg-[#fdfaf7] border border-[#e6d8ce] rounded-3xl p-5 shadow-xs">
                <div className="text-[10px] uppercase tracking-wider text-[#716a65] font-bold">
                  Payment
                </div>
                <div className="mt-1.5 flex flex-col gap-2">
                  {renderPaymentBadge(monthStats.payment)}
                  {orgId && selectedMonthKey && (
                    <select
                      value={monthStats.payment}
                      onChange={async (e) => {
                        const status = e.target.value as PaymentStatus;
                        try {
                          await api.upsertPaymentPeriod({
                            organization_id: orgId,
                            period_mode: 'monthly',
                            period_key: selectedMonthKey,
                            status,
                          });
                          setPaymentMap((prev) => ({
                            ...prev,
                            [paymentMapKey(orgId, 'monthly', selectedMonthKey)]: status,
                          }));
                        } catch (err: any) {
                          setError(err?.message || 'Failed to update payment status');
                        }
                      }}
                      className="px-2 py-1 rounded-md border border-zinc-200 bg-zinc-50 text-[11px] font-medium"
                      title="Update payment status (persisted server-side)"
                    >
                      <option value="PENDING">Pending</option>
                      <option value="PAID">Paid</option>
                      <option value="OVERDUE">Overdue</option>
                    </select>
              )}
            </div>
            </div>
            )}
          </div>
        </div>
      )}

      {/* Records */}
      <div className="bg-[#fdfaf7] border border-[#e6d8ce] rounded-3xl shadow-xs overflow-hidden">
        <div className="px-5 py-3.5 border-b border-[#eadfd8] text-xs font-bold text-[#111113]">
          {periodMode === 'monthly' && selectedMonth == null && (
            <>Month-wise overview — {selectedYear} (call records listed below each month)</>
          )}
          {periodMode === 'monthly' && selectedMonth != null && (
            <>All call records — {monthStats.label}</>
          )}
          {periodMode === 'daily' && <>All call records — {selectedDay}</>}
          {periodMode === 'yearly' && <>Year-wise summary</>}
        </div>

        {!orgId ? (
          <div className="p-12 text-center text-zinc-400 text-xs">Select a client to view calls.</div>
        ) : loading ? (
          <div className="p-12 text-center text-zinc-400 text-xs">Loading…</div>
        ) : error ? (
          <div className="p-12 text-center text-xs text-red-600 flex flex-col items-center gap-2">
            <AlertCircle className="w-5 h-5" />
            {error}
            <button
              type="button"
              onClick={handleRefresh}
              className="mt-2 px-3 py-1.5 rounded-lg border border-zinc-200"
            >
              Retry
            </button>
          </div>
        ) : periodMode === 'yearly' ? (
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
              <thead className="bg-[#f4ebe3] border-b border-[#eadfd8] text-[#716a65] uppercase tracking-wider text-[10px] font-bold">
                <tr>
                  <th className="px-4 py-3 font-semibold">Year</th>
                  <th className="px-4 py-3 font-semibold">All calls</th>
                  <th className="px-4 py-3 font-semibold">Number</th>
                  <th className="px-4 py-3 font-semibold">Instant</th>
                  <th className="px-4 py-3 font-semibold">Duration</th>
                  <th className="px-4 py-3 font-semibold">Bill</th>
                  <th className="px-4 py-3 font-semibold">Action</th>
              </tr>
            </thead>
              <tbody className="divide-y divide-zinc-100">
                {yearlyRows.map((row) => (
                  <tr key={row.key} className="hover:bg-[#fbf7f4]/80">
                    <td className="px-4 py-3 font-semibold">{row.label}</td>
                    <td className="px-4 py-3 font-mono">{row.allCalls}</td>
                    <td className="px-4 py-3 font-mono">{row.numberCalls}</td>
                    <td className="px-4 py-3 font-mono">{row.instantCalls}</td>
                    <td className="px-4 py-3 font-mono">{formatCallDuration(row.durationSeconds)}</td>
                    <td className="px-4 py-3 font-mono font-medium">₹{row.bill.toFixed(2)}</td>
                    <td className="px-4 py-3">
                        <button
                          type="button"
                        onClick={() => {
                          setSelectedYear(Number(row.key));
                          setSelectedMonth(null);
                          setPeriodMode('monthly');
                        }}
                        className="inline-flex items-center gap-1 px-2.5 py-1 rounded-md border border-zinc-200 text-zinc-700 hover:bg-zinc-100 text-[11px] font-medium"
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
                    <thead className="bg-[#f4ebe3] border-b border-[#eadfd8] text-[#716a65] uppercase tracking-wider text-[10px] font-bold">
                      <tr>
                        <th className="px-4 py-3 font-semibold">Month</th>
                        <th className="px-4 py-3 font-semibold">All calls</th>
                        <th className="px-4 py-3 font-semibold">Number</th>
                        <th className="px-4 py-3 font-semibold">Instant</th>
                        <th className="px-4 py-3 font-semibold">Duration</th>
                        <th className="px-4 py-3 font-semibold">Bill</th>
                        <th className="px-4 py-3 font-semibold">Payment</th>
                        <th className="px-4 py-3 font-semibold">Action</th>
              </tr>
            </thead>
                    <tbody className="divide-y divide-zinc-100">
                      {monthlyOverviewRows.map((row) => {
                        const mNum = Number(row.key.split('-')[1]);
                  return (
                          <tr key={row.key} className="hover:bg-[#fbf7f4]/80">
                            <td className="px-4 py-3 font-semibold">{row.label}</td>
                            <td className="px-4 py-3 font-mono">{row.allCalls}</td>
                            <td className="px-4 py-3 font-mono">{row.numberCalls}</td>
                            <td className="px-4 py-3 font-mono">{row.instantCalls}</td>
                            <td className="px-4 py-3 font-mono">
                              {formatCallDuration(row.durationSeconds)}
                      </td>
                            <td className="px-4 py-3 font-mono font-medium">₹{row.bill.toFixed(2)}</td>
                            <td className="px-4 py-3">{renderPaymentBadge(row.payment)}</td>
                            <td className="px-4 py-3">
                        <button
                          type="button"
                                onClick={() => setSelectedMonth(mNum)}
                                className="inline-flex items-center gap-1 px-2.5 py-1 rounded-md border border-zinc-200 text-zinc-700 hover:bg-zinc-100 text-[11px] font-medium"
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

                {monthlyOverviewRows
                  .filter((row) => row.calls.length > 0)
                  .map((row) => (
                    <div key={`calls-${row.key}`} className="border-t border-zinc-200">
                      <div className="px-4 py-3 bg-zinc-50/80 text-xs font-semibold text-zinc-800 flex items-center justify-between">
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
        ) : periodMode === 'monthly' && monthStats.paymentHidden ? (
          <div className="p-12 text-center text-zinc-400 text-xs">
            {monthStats.label} does not match the selected payment filter (
            {paymentLabel(paymentFilter as PaymentStatus)}).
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

      <CallDetailDrawer
        callId={selectedCallId}
        callData={selectedCallData}
        onClose={() => {
          setSelectedCallId(null);
          setSelectedCallData(null);
        }}
      />
    </div>
  );
};

export default RevisionBillingPage;
