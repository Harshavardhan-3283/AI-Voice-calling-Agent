import React, { useState, useEffect, useCallback, useMemo } from 'react';
import {
  PhoneIncoming,
  Phone,
  Save,
  Check,
  AlertCircle,
  Search,
  RefreshCw,
  Eye,
  Clock,
  CalendarCheck,
  Download,
} from 'lucide-react';
import { CallSession } from '../types';
import { api } from '../services/api';
import {
  CallOutputBadge,
  CallStatusBadge,
  CALL_OUTPUT_FILTER_OPTIONS,
  CALL_STATUS_FILTER_OPTIONS,
  normalizeCallOutput,
  normalizeCallStatus,
} from '../components/calls/CallStatusBadge';
import {
  getClientOrganizationId,
  formatCallDuration,
  formatDateTime,
  formatBillAmount,
  compareCallsByTime,
} from '../services/clientContext';
import { clientHasBilling } from '../services/authContext';
import { SubscriptionExpiredNotice } from '../components/subscription/SubscriptionExpiredNotice';
import { downloadExcel } from '../utils/excel';

interface DirectCallPageProps {
  onSelectCall?: (call: CallSession) => void;
  onNavigateToCalls?: () => void;
  onNavigateTab?: (tab: 'number' | 'forms') => void;
  initialTab?: string;
  activeTab?: 'number' | 'forms';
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
 * Number Calls — Incoming only.
 * Leads dial the company's receiving number; AI answers. Routed by DID → client Firebase/SQL records.
 */
export const DirectCallPage: React.FC<DirectCallPageProps> = ({ onSelectCall }) => {
  const orgId = getClientOrganizationId();
  const hasBilling = clientHasBilling();
  const [companyNumber, setCompanyNumber] = useState('');
  const [draftNumber, setDraftNumber] = useState('');
  const [isSaving, setIsSaving] = useState(false);
  const [savedSuccess, setSavedSuccess] = useState(false);
  const [savedMessage, setSavedMessage] = useState('');
  const [validationError, setValidationError] = useState('');

  const [calls, setCalls] = useState<CallSession[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [searchQuery, setSearchQuery] = useState('');
  const [statusFilter, setStatusFilter] = useState('ALL');
  const [outputFilter, setOutputFilter] = useState('ALL');
  /** YYYY-MM-DD or 'ALL' for every day — defaults to Today on load/refresh */
  const [dayFilter, setDayFilter] = useState<string>(() => localYMD());

  const loadReceivingNumber = useCallback(async () => {
    try {
      const info = await api.getReceivingNumber(orgId);
      const num = info.receiving_phone_number || '';
      setCompanyNumber(num);
      setDraftNumber(num);
      try {
        if (num) {
          localStorage.setItem('client_company_mobile_number', num);
        } else {
          localStorage.removeItem('client_company_mobile_number');
        }
      } catch {
        /* ignore */
      }
    } catch (e) {
      console.warn('Receiving number load failed', e);
    }
  }, [orgId]);

  const loadInboundCalls = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await api.getCalls({
        organization_id: orgId,
        direction: 'INBOUND',
        call_source: 'NUMBER_CALL',
        search: searchQuery || undefined,
        date_from: dayFilter !== 'ALL' ? dayFilter : undefined,
        date_to: dayFilter !== 'ALL' ? dayFilter : undefined,
        limit: 200,
      });
      setCalls(Array.isArray(data) ? data : []);
    } catch (err: any) {
      setError(err?.message || 'Failed to load Number Calls');
      setCalls([]);
    } finally {
      setLoading(false);
    }
  }, [orgId, searchQuery, dayFilter]);

  useEffect(() => {
    loadReceivingNumber();
  }, [loadReceivingNumber]);

  useEffect(() => {
    const t = setTimeout(loadInboundCalls, 200);
    return () => clearTimeout(t);
  }, [loadInboundCalls]);

  const handleSaveNumber = async () => {
    const raw = draftNumber.trim();
    const digits = raw.replace(/\D/g, '');
    if (digits.length < 10) {
      setValidationError('Enter a valid receiving phone number (min 10 digits)');
      return;
    }
    setValidationError('');
    setIsSaving(true);
    try {
      const res = await api.updateReceivingNumber({
        organization_id: orgId,
        receiving_phone_number: raw,
      });
      setCompanyNumber(res.receiving_phone_number || raw);
      setDraftNumber(res.receiving_phone_number || raw);
      localStorage.setItem('client_company_mobile_number', res.receiving_phone_number || raw);
      window.dispatchEvent(new Event('client_number_updated'));
      setSavedSuccess(true);
      setSavedMessage('Receiving number saved and linked to inbound telephony routing');
      setTimeout(() => setSavedSuccess(false), 3500);
    } catch (err: any) {
      setValidationError(err?.message || 'Failed to save number');
    } finally {
      setIsSaving(false);
    }
  };

  const filtered = useMemo(() => {
    const rows = calls.filter((c) => {
      if (dayFilter !== 'ALL' && callDay(c.started_at || c.created_at) !== dayFilter) return false;
      if (statusFilter !== 'ALL') {
        const norm = normalizeCallStatus(c.status, c.outcome, c.duration_seconds);
        if (norm !== statusFilter) return false;
      }
      if (outputFilter !== 'ALL') {
        if (normalizeCallOutput(c.outcome, c.status, c.duration_seconds) !== outputFilter) return false;
      }
      return true;
    });
    return [...rows].sort((a, b) => compareCallsByTime(a, b, 'desc'));
  }, [calls, statusFilter, outputFilter, dayFilter]);

  const exportNumberCalls = () => {
    const rows = filtered.map((call) => {
      const base: Record<string, string> = {
        Num: call.lead_phone || call.lead?.phone || '',
        'Call date & time': formatDateTime(call.started_at),
        Duration: formatCallDuration(call.duration_seconds),
        Status: normalizeCallStatus(call.status, call.outcome, call.duration_seconds),
        Output: normalizeCallOutput(call.outcome, call.status, call.duration_seconds) || '',
        DID: call.called_number || companyNumber || '',
      };
      if (hasBilling) base.Bill = formatBillAmount(call.duration_seconds);
      return base;
    });
    downloadExcel(
      `Number_Calls_${new Date().toISOString().slice(0, 10)}`,
      rows,
      'Number Calls'
    );
  };

  const stats = useMemo(() => {
    const total = filtered.length;
    const booked = filtered.filter(
      (c) => normalizeCallOutput(c.outcome, c.status, c.duration_seconds) === 'Appointment'
    ).length;
    const answered = filtered.filter(
      (c) => normalizeCallStatus(c.status, c.outcome, c.duration_seconds) === 'Answered'
    ).length;
    const secs = filtered.reduce((a, c) => a + (c.duration_seconds || 0), 0);
    return { total, booked, answered, secs };
  }, [filtered]);

  return (
    <div className="space-y-6 pb-12">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <h2 className="text-xl font-bold text-zinc-950 tracking-tight flex items-center gap-2">
            <PhoneIncoming className="w-5 h-5 text-emerald-600" />
            Number Calls
          </h2>
          <p className="text-xs text-zinc-600 mt-0.5">
            Incoming only — leads call your configured number; AI answers and books appointments
          </p>
        </div>
        <div className="flex items-center gap-2">
          <button
            onClick={loadInboundCalls}
            className="flex items-center gap-1.5 text-xs text-zinc-600 hover:text-zinc-900 px-3 py-1.5 rounded-lg border border-zinc-200 hover:bg-zinc-50"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${loading ? 'animate-spin' : ''}`} />
            Refresh
          </button>
        </div>
      </div>

      <SubscriptionExpiredNotice />

      {/* Receiving number config */}
      <div className="bg-white border border-zinc-200/80 rounded-xl p-5 shadow-sm space-y-3">
        <div className="flex items-center gap-2 text-sm font-semibold text-zinc-900">
          <Phone className="w-4 h-4" />
          Company receiving number
        </div>
        <p className="text-[11px] text-zinc-500">
          Linked to telephony inbound routing. Calls to this DID are associated with your Firebase / CRM records.
        </p>
        <div className="flex flex-col sm:flex-row gap-2">
          <input
            type="tel"
            value={draftNumber}
            onChange={(e) => setDraftNumber(e.target.value)}
            className="flex-1 px-3 py-2 text-sm border border-zinc-200 rounded-lg font-mono focus:outline-none focus:border-zinc-900"
            placeholder="Enter company receiving phone number (e.g. +91 98XXXXXXXX)"
          />
          <button
            onClick={handleSaveNumber}
            disabled={isSaving}
            className="inline-flex items-center justify-center gap-1.5 px-4 py-2 rounded-lg bg-zinc-900 text-white text-xs font-medium hover:bg-zinc-800 disabled:opacity-50"
          >
            {isSaving ? <RefreshCw className="w-3.5 h-3.5 animate-spin" /> : <Save className="w-3.5 h-3.5" />}
            Save number
          </button>
        </div>
        {validationError && (
          <div className="text-xs text-red-600 flex items-center gap-1">
            <AlertCircle className="w-3.5 h-3.5" />
            {validationError}
          </div>
        )}
        {savedSuccess && (
          <div className="text-xs text-emerald-700 flex items-center gap-1 bg-emerald-50 border border-emerald-100 px-3 py-2 rounded-lg">
            <Check className="w-3.5 h-3.5" />
            {savedMessage}
          </div>
        )}
        <div className="text-[11px] text-zinc-500 font-mono">
          Active DID:{' '}
          {companyNumber ? (
            <span className="text-zinc-900 font-semibold">{companyNumber}</span>
          ) : (
            <span className="text-amber-600 font-sans font-medium">
              Not configured yet — enter and save your receiving number above
            </span>
          )}
        </div>
      </div>

      {/* Stats */}
      <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
        {[
          { label: 'Inbound calls', value: stats.total, icon: PhoneIncoming },
          { label: 'Answered', value: stats.answered, icon: Phone },
          { label: 'Appointments', value: stats.booked, icon: CalendarCheck },
          { label: 'Talk time', value: formatCallDuration(stats.secs), icon: Clock },
        ].map((s) => (
          <div key={s.label} className="bg-white border border-zinc-200 rounded-xl p-4 shadow-sm">
            <div className="flex items-center gap-2 text-[10px] uppercase tracking-wider text-zinc-500 font-semibold">
              <s.icon className="w-3.5 h-3.5" />
              {s.label}
            </div>
            <div className="mt-1 text-lg font-bold text-zinc-950">{s.value}</div>
          </div>
        ))}
      </div>

      {/* Filters + table — search left, filters right */}
      <div className="bg-white border border-zinc-200/80 rounded-xl shadow-sm overflow-hidden">
        <div className="p-4 border-b border-zinc-100 flex flex-col sm:flex-row sm:items-center gap-3 justify-between">
          <div className="relative flex-1 min-w-0 max-w-md">
            <Search className="w-4 h-4 text-zinc-400 absolute left-3 top-1/2 -translate-y-1/2" />
            <input
              type="text"
              placeholder="Search caller phone or call code…"
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              className="w-full pl-9 pr-4 py-2 text-xs bg-zinc-50 border border-zinc-200 rounded-lg focus:outline-none focus:border-zinc-900"
            />
          </div>
          <div className="flex flex-wrap items-center justify-end gap-2 shrink-0">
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
            <label className="inline-flex items-center gap-1.5 text-[11px] text-zinc-600">
              <CalendarCheck className="w-3.5 h-3.5 text-zinc-400" />
              <input
                type="date"
                value={dayFilter === 'ALL' ? '' : dayFilter}
                onChange={(e) => setDayFilter(e.target.value || 'ALL')}
                className="px-2 py-1 rounded-lg border border-zinc-200 bg-white text-xs focus:outline-none focus:border-zinc-900"
              />
            </label>
            <select
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value)}
              className="px-2.5 py-1.5 rounded-lg border border-zinc-200 bg-zinc-50 text-xs cursor-pointer"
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
              className="px-2.5 py-1.5 rounded-lg border border-zinc-200 bg-zinc-50 text-xs cursor-pointer"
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
              onClick={exportNumberCalls}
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
                loadInboundCalls();
              }}
              className="p-1.5 rounded-lg border border-zinc-200 text-zinc-500 hover:bg-zinc-50 cursor-pointer"
              title="Refresh records (resets to today)"
            >
              <RefreshCw className={`w-3.5 h-3.5 ${loading ? 'animate-spin' : ''}`} />
            </button>
          </div>
        </div>

        {loading ? (
          <div className="p-12 text-center text-zinc-400 text-xs">Loading Number Calls…</div>
        ) : error ? (
          <div className="p-12 text-center text-xs text-red-600 flex flex-col items-center gap-2">
            <AlertCircle className="w-5 h-5" />
            {error}
            <button onClick={loadInboundCalls} className="mt-2 px-3 py-1.5 rounded-lg border border-zinc-200">
              Retry
            </button>
          </div>
        ) : filtered.length === 0 ? (
          <div className="p-12 text-center text-zinc-400 text-xs">
            {dayFilter !== 'ALL'
              ? `No Number Calls on ${dayFilter}. Try another day or All days.`
              : 'No incoming Number Calls yet. Configure your receiving number and wait for inbound traffic.'}
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="bg-zinc-50 border-b border-zinc-200 text-zinc-500 uppercase tracking-wider text-[10px]">
                <tr>
                  <th className="px-4 py-3 font-semibold">Num</th>
                  <th className="px-4 py-3 font-semibold">Call date &amp; time</th>
                  <th className="px-4 py-3 font-semibold">Duration</th>
                  {hasBilling && <th className="px-4 py-3 font-semibold">Bill</th>}
                  <th className="px-4 py-3 font-semibold">Status</th>
                  <th className="px-4 py-3 font-semibold">Output</th>
                  <th className="px-4 py-3 font-semibold">Action</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-zinc-100">
                {filtered.map((call) => (
                  <tr
                    key={call.id}
                    className="hover:bg-zinc-50/80 cursor-pointer"
                    onClick={() => onSelectCall?.(call)}
                  >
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
                        className="inline-flex items-center gap-1 px-2.5 py-1 rounded-md border border-zinc-200 text-zinc-700 hover:bg-zinc-100 text-[11px] font-medium"
                      >
                        <Eye className="w-3.5 h-3.5" />
                        View
                      </button>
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

export default DirectCallPage;
