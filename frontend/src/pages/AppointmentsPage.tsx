import React, { useState, useEffect, useCallback, useMemo } from 'react';
import {
  CalendarCheck,
  RefreshCw,
  Search,
  Eye,
  PhoneIncoming,
  Zap,
  Bot,
  User,
  AlertCircle,
  Download,
} from 'lucide-react';
import { Appointment, CallSession } from '../types';
import { api } from '../services/api';
import { CallOutputBadge, CallStatusBadge } from '../components/calls/CallStatusBadge';
import {
  getClientOrganizationId,
  formatCallDuration,
  formatDateTime,
  formatBillAmount,
} from '../services/clientContext';
import { clientHasBilling } from '../services/authContext';
import { downloadExcel } from '../utils/excel';

interface AppointmentsPageProps {
  onSelectCall?: (call: CallSession | string) => void;
  onSelectLead?: (leadId: string) => void;
  activeTab?: 'number' | 'instant';
  onTabChange?: (tab: 'number' | 'instant') => void;
  onDurationChange?: (seconds: number, count: number) => void;
}

function pad2(n: number) {
  return String(n).padStart(2, '0');
}

function localYMD(d = new Date()) {
  return `${d.getFullYear()}-${pad2(d.getMonth() + 1)}-${pad2(d.getDate())}`;
}

function aptDay(iso?: string): string {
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
 * Appointments tables match Number Calls / Instant Call sidebar record formats:
 * - Number: Num | Call date & time | Duration | Bill | Status | Action
 * - Instant: Name | Num | Date & time | Duration | Bill | Status | Action
 */
export const AppointmentsPage: React.FC<AppointmentsPageProps> = ({
  onSelectCall,
  activeTab = 'number',
  onTabChange,
  onDurationChange,
}) => {
  const orgId = getClientOrganizationId();
  const hasBilling = clientHasBilling();
  const [currentTab, setCurrentTab] = useState<'number' | 'instant'>(activeTab);
  const [instantSubFilter, setInstantSubFilter] = useState<'ALL' | 'AUTO' | 'MANUAL'>('ALL');
  const [searchQuery, setSearchQuery] = useState('');
  /** YYYY-MM-DD or 'ALL' â€” defaults to Today on load/refresh */
  const [dayFilter, setDayFilter] = useState<string>(() => localYMD());
  const [appointments, setAppointments] = useState<Appointment[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    setCurrentTab(activeTab);
  }, [activeTab]);

  const handleTabClick = (tab: 'number' | 'instant') => {
    setCurrentTab(tab);
    onTabChange?.(tab);
  };

  const loadAppointments = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const params: {
        organization_id: string;
        call_flow: string;
        instant_source?: string;
      } = {
        organization_id: orgId,
        call_flow: currentTab === 'number' ? 'number' : 'instant',
      };
      if (currentTab === 'instant' && instantSubFilter !== 'ALL') {
        params.instant_source = instantSubFilter;
      }
      const data = await api.getAppointments(params);
      setAppointments(Array.isArray(data) ? data : []);
    } catch (err: any) {
      setError(err?.message || 'Failed to load appointments');
      setAppointments([]);
    } finally {
      setLoading(false);
    }
  }, [orgId, currentTab, instantSubFilter]);

  useEffect(() => {
    loadAppointments();
  }, [loadAppointments]);

  const filtered = useMemo(() => {
    const q = searchQuery.toLowerCase().trim();
    return appointments.filter((apt) => {
      const day = aptDay(apt.scheduled_at || apt.created_at);
      if (dayFilter !== 'ALL' && day !== dayFilter) return false;
      if (!q) return true;
      return (
        (apt.lead_name || '').toLowerCase().includes(q) ||
        (apt.lead_phone || '').includes(q) ||
        (apt.call_code || '').toLowerCase().includes(q) ||
        (apt.title || '').toLowerCase().includes(q) ||
        (apt.notes || '').toLowerCase().includes(q) ||
        (apt.lead_requirement || '').toLowerCase().includes(q)
      );
    });
  }, [appointments, searchQuery, dayFilter]);

  const totalSeconds = useMemo(() => {
    return filtered.reduce((acc, apt) => acc + (Number(apt.call_duration_seconds) || 0), 0);
  }, [filtered]);

  useEffect(() => {
    onDurationChange?.(totalSeconds, filtered.length);
  }, [totalSeconds, filtered.length, onDurationChange]);

  const openLinkedCall = async (apt: Appointment) => {
    if (!onSelectCall) return;
    if (apt.call_session_id) {
      try {
        const call = await api.getCallDetails(apt.call_session_id);
        onSelectCall(call);
        return;
      } catch {
        onSelectCall(apt.call_session_id);
        return;
      }
    }
  };

  const exportAppointments = () => {
    const stamp = new Date().toISOString().slice(0, 10);
    if (currentTab === 'number') {
      const rows = filtered.map((apt) => {
        const base: Record<string, string> = {
          Num: apt.lead_phone || '',
          'Call date & time': formatDateTime(apt.scheduled_at || apt.created_at),
          Duration: formatCallDuration(apt.call_duration_seconds),
          Status: 'Answered',
          Output: 'Appointment',
          Source: 'Number Call',
        };
        if (hasBilling) base.Bill = formatBillAmount(apt.call_duration_seconds);
        return base;
      });
      downloadExcel(`Appointments_Number_Calls_${stamp}`, rows, 'Appointments');
      return;
    }
    const rows = filtered.map((apt) => {
      const base: Record<string, string> = {
        Name: apt.lead_name || '',
        Num: apt.lead_phone || '',
        'Date & time': formatDateTime(apt.scheduled_at || apt.created_at),
        Duration: formatCallDuration(apt.call_duration_seconds),
        Status: 'Answered',
        Output: 'Appointment',
        Source:
          apt.call_flow_source === 'INSTANT_AUTO'
            ? 'Instant Auto'
            : apt.call_flow_source === 'INSTANT_MANUAL'
              ? 'Instant Bulk'
              : 'Instant Call',
      };
      if (hasBilling) base.Bill = formatBillAmount(apt.call_duration_seconds);
      return base;
    });
    downloadExcel(`Appointments_Instant_Call_${stamp}`, rows, 'Appointments');
  };

  return (
    <div className="space-y-6 pb-12">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <h2 className="text-xl font-bold text-zinc-950 tracking-tight flex items-center gap-2">
            <CalendarCheck className="w-5 h-5 text-emerald-600" />
            Appointments
          </h2>
          <p className="text-xs text-zinc-600 mt-0.5">
            Same record layout as Number Calls and Instant Call sidebars
          </p>
        </div>

        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={exportAppointments}
            disabled={filtered.length === 0}
            className="flex items-center gap-1.5 text-xs text-zinc-600 hover:text-zinc-900 px-3 py-1.5 rounded-lg border border-zinc-200 hover:bg-zinc-50 disabled:opacity-40"
            title="Download Excel"
          >
            <Download className="w-3.5 h-3.5" />
            Excel
          </button>
          <button
            onClick={() => {
              setDayFilter(localYMD());
              loadAppointments();
            }}
            className="flex items-center gap-1.5 text-xs text-zinc-600 hover:text-zinc-900 px-3 py-1.5 rounded-lg border border-zinc-200 hover:bg-zinc-50 cursor-pointer"
            title="Refresh records (resets to today)"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${loading ? 'animate-spin' : ''}`} />
            Refresh
          </button>
        </div>
      </div>

      {/* Search left, filters right */}
      <div className="flex flex-col sm:flex-row sm:items-center gap-3 justify-between">
        <div className="relative flex-1 min-w-0 max-w-md">
          <Search className="w-4 h-4 text-zinc-400 absolute left-3 top-1/2 -translate-y-1/2" />
          <input
            type="text"
            placeholder={
              currentTab === 'number'
                ? 'Search caller phoneâ€¦'
                : 'Search lead name, phoneâ€¦'
            }
            value={searchQuery}
            onChange={(e) => setSearchQuery(e.target.value)}
            className="w-full pl-9 pr-4 py-2 text-xs bg-zinc-50 border border-zinc-200 rounded-lg focus:outline-none focus:border-zinc-900"
          />
        </div>
        <div className="flex flex-wrap items-center justify-end gap-2 shrink-0">
          <button
            type="button"
            onClick={() => handleTabClick('number')}
            className={`inline-flex items-center gap-2 px-3 py-1.5 rounded-lg text-xs font-semibold transition ${
              currentTab === 'number'
                ? 'bg-zinc-900 text-white'
                : 'bg-zinc-50 border border-zinc-200 text-zinc-600 hover:bg-zinc-100'
            }`}
          >
            <PhoneIncoming className="w-3.5 h-3.5" />
            Number Calls
          </button>
          <button
            type="button"
            onClick={() => handleTabClick('instant')}
            className={`inline-flex items-center gap-2 px-3 py-1.5 rounded-lg text-xs font-semibold transition ${
              currentTab === 'instant'
                ? 'bg-zinc-900 text-white'
                : 'bg-zinc-50 border border-zinc-200 text-zinc-600 hover:bg-zinc-100'
            }`}
          >
            <Zap className="w-3.5 h-3.5" />
            Instant Call
          </button>
          {currentTab === 'instant' &&
            (['AUTO', 'MANUAL'] as const).map((f) => (
              <button
                key={f}
                type="button"
                onClick={() => setInstantSubFilter((prev) => (prev === f ? 'ALL' : f))}
                className={`px-2.5 py-1.5 rounded-lg text-[11px] font-semibold border transition ${
                  instantSubFilter === f
                    ? 'bg-zinc-900 text-white border-zinc-900'
                    : 'bg-zinc-50 text-zinc-600 border-zinc-200 hover:bg-zinc-100'
                }`}
              >
                {f === 'AUTO' ? (
                  <span className="inline-flex items-center gap-1">
                    <Bot className="w-3 h-3" /> Auto
                  </span>
                ) : (
                  <span className="inline-flex items-center gap-1">
                    <User className="w-3 h-3" /> Bulk
                  </span>
                )}
              </button>
            ))}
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
            className="px-2 py-1 rounded-lg border border-zinc-200 bg-white text-xs focus:outline-none focus:border-zinc-900"
          />
        </div>
      </div>

      <div className="bg-white border border-zinc-200/80 rounded-xl shadow-sm overflow-hidden">
        {loading ? (
          <div className="p-12 text-center text-zinc-400 text-xs">Loading appointmentsâ€¦</div>
        ) : error ? (
          <div className="p-12 text-center text-xs text-red-600 flex flex-col items-center gap-2">
            <AlertCircle className="w-5 h-5" />
            {error}
            <button onClick={loadAppointments} className="mt-2 px-3 py-1.5 rounded-lg border border-zinc-200">
              Retry
            </button>
          </div>
        ) : filtered.length === 0 ? (
          <div className="p-12 text-center text-zinc-400 text-xs">
            {dayFilter !== 'ALL'
              ? `No ${
                  currentTab === 'number' ? 'Number Call' : 'Instant Call'
                } appointments on ${dayFilter}. Try another day or All days.`
              : currentTab === 'number'
                ? 'No appointments booked from Number Calls yet.'
                : 'No appointments booked from Instant Calls yet.'}
          </div>
        ) : currentTab === 'number' ? (
          /* Same columns as Number Calls sidebar */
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
                {filtered.map((apt) => (
                  <tr
                    key={apt.id}
                    className="hover:bg-zinc-50/80 cursor-pointer"
                    onClick={() => openLinkedCall(apt)}
                  >
                    <td className="px-4 py-3 font-mono font-semibold text-zinc-900">
                      {apt.lead_phone || '—'}
                    </td>
                    <td className="px-4 py-3 text-zinc-600 whitespace-nowrap">
                      {formatDateTime(apt.scheduled_at || apt.created_at)}
                    </td>
                    <td className="px-4 py-3 font-mono text-zinc-700">
                      {formatCallDuration(apt.call_duration_seconds)}
                    </td>
                    {hasBilling && (<td className="px-4 py-3 font-mono font-medium text-zinc-900">{formatBillAmount(apt.call_duration_seconds)}</td>)}
                    <td className="px-4 py-3">
                      <CallStatusBadge
                        status="COMPLETED"
                        outcome="APPOINTMENT_BOOKED"
                        duration_seconds={apt.call_duration_seconds || 1}
                        size="sm"
                      />
                    </td>
                    <td className="px-4 py-3">
                      <CallOutputBadge outcome="APPOINTMENT_BOOKED" size="sm" />
                    </td>
                    <td className="px-4 py-3">
                      <button
                        type="button"
                        onClick={(e) => {
                          e.stopPropagation();
                          openLinkedCall(apt);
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
        ) : (
          /* Same columns as Instant Call sidebar */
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
                  <th className="px-4 py-3 font-semibold">Output</th>
                  <th className="px-4 py-3 font-semibold">Action</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-zinc-100">
                {filtered.map((apt) => (
                  <tr
                    key={apt.id}
                    className="hover:bg-zinc-50/80 cursor-pointer"
                    onClick={() => openLinkedCall(apt)}
                  >
                    <td className="px-4 py-3 font-medium text-zinc-900">
                      {apt.lead_name || '—'}
                    </td>
                    <td className="px-4 py-3 font-mono font-semibold text-zinc-900">
                      {apt.lead_phone || '—'}
                    </td>
                    <td className="px-4 py-3 text-zinc-600 whitespace-nowrap">
                      {formatDateTime(apt.scheduled_at || apt.created_at)}
                    </td>
                    <td className="px-4 py-3 font-mono text-zinc-700">
                      {formatCallDuration(apt.call_duration_seconds)}
                    </td>
                    {hasBilling && (<td className="px-4 py-3 font-mono font-medium text-zinc-900">{formatBillAmount(apt.call_duration_seconds)}</td>)}
                    <td className="px-4 py-3">
                      <CallStatusBadge
                        status="COMPLETED"
                        outcome="APPOINTMENT_BOOKED"
                        duration_seconds={apt.call_duration_seconds || 1}
                        size="sm"
                      />
                    </td>
                    <td className="px-4 py-3">
                      <CallOutputBadge outcome="APPOINTMENT_BOOKED" size="sm" />
                    </td>
                    <td className="px-4 py-3">
                      <button
                        type="button"
                        onClick={(e) => {
                          e.stopPropagation();
                          openLinkedCall(apt);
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

export default AppointmentsPage;
