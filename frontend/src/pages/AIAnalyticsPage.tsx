import React, { useState, useEffect } from 'react';
import {
  BarChart3,
  RefreshCw,
  AlertCircle,
  PhoneCall,
  CalendarCheck,
  Clock,
  Target,
  Bot,
  Activity,
} from 'lucide-react';
import {
  AreaChart,
  Area,
  BarChart,
  Bar,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  ResponsiveContainer,
  Line,
} from 'recharts';
import { AIPerformanceData } from '../types';
import { api } from '../services/api';

export const AIAnalyticsPage: React.FC = () => {
  const [data, setData] = useState<AIPerformanceData | null>(null);
  const [monthlyData, setMonthlyData] = useState<AIPerformanceData | null>(null);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [timeRange, setTimeRange] = useState<'last_7_days' | 'last_30_days' | 'monthly'>(
    'last_30_days'
  );

  const loadAnalytics = () => {
    setLoading(true);
    setLoadError(null);
    Promise.all([
      api.getAIPerformance(timeRange),
      timeRange === 'monthly' ? Promise.resolve(null) : api.getAIPerformance('monthly'),
    ])
      .then(([res, monthlyRes]) => {
        setData(res);
        setMonthlyData(timeRange === 'monthly' ? res : monthlyRes);
      })
      .catch((err: any) => {
        console.error('Error fetching analytics:', err);
        setLoadError(err?.message || 'Could not load analytics');
      })
      .finally(() => setLoading(false));
  };

  useEffect(() => {
    loadAnalytics();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [timeRange]);

  const overview = data?.overview;
  const totalCalls = overview?.total_calls ?? 0;
  const answered = overview?.answered_calls ?? 0;
  const appointments = overview?.appointments_booked ?? 0;
  const minutes = overview?.total_conversation_minutes ?? 0;
  const conversion = overview?.appointment_booking_rate ?? 0;
  const connectedPct =
    totalCalls > 0 ? ((answered / totalCalls) * 100).toFixed(1) : '0.0';
  const bookingRate =
    totalCalls > 0 ? ((appointments / totalCalls) * 100).toFixed(1) : '0.0';

  // Day/month charts from API time_series only (empty DB → empty chart)
  const dayWisePerformance = (data?.time_series || []).map((p) => ({
    day: p.date,
    calls: p.total_calls,
    connected: p.ai_handled,
    booked: p.appointments,
  }));

  const monthWisePerformance = (monthlyData?.time_series || []).map((p) => ({
    month: p.date,
    calls: p.total_calls,
    minutes: Math.round(p.conversation_minutes || 0),
    appointments: p.appointments,
  }));

  const unreachedCount = (overview?.no_answer_calls ?? 0) + (overview?.busy_calls ?? 0);

  const dist = (data?.status_distribution || {}) as Record<string, number>;
  const outcomes = [
    { label: 'Appointment', value: appointments, pct: `${bookingRate}%` },
    { label: 'Answered / AI handled', value: Number(dist.ai_handled ?? answered), pct: `${connectedPct}%` },
    { label: 'Callbacks Scheduled', value: overview?.callbacks_scheduled ?? 0, pct: totalCalls ? `${(((overview?.callbacks_scheduled ?? 0) / totalCalls) * 100).toFixed(1)}%` : '0%' },
    { label: 'Qualified Leads', value: overview?.qualified_leads ?? 0, pct: totalCalls ? `${(((overview?.qualified_leads ?? 0) / totalCalls) * 100).toFixed(1)}%` : '0%' },
    { label: 'Not answered', value: Number(dist.no_answer ?? overview?.no_answer_calls ?? 0), pct: totalCalls ? `${(((dist.no_answer ?? overview?.no_answer_calls ?? 0) / totalCalls) * 100).toFixed(1)}%` : '0%' },
    { label: 'Busy', value: Number(dist.busy ?? overview?.busy_calls ?? 0), pct: totalCalls ? `${(((dist.busy ?? overview?.busy_calls ?? 0) / totalCalls) * 100).toFixed(1)}%` : '0%' },
    { label: 'Failed', value: Number(dist.failed ?? overview?.failed_calls ?? 0), pct: totalCalls ? `${(((dist.failed ?? overview?.failed_calls ?? 0) / totalCalls) * 100).toFixed(1)}%` : '0%' },
    { label: 'Not Interested', value: overview?.not_interested ?? 0, pct: totalCalls ? `${(((overview?.not_interested ?? 0) / totalCalls) * 100).toFixed(1)}%` : '0%' },
  ];

  return (
    <div className="space-y-6 pb-12">
      {/* Header — matches Client Profile */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
        <div>
          <h2 className="text-xl font-bold text-[#111113] tracking-tight flex items-center gap-2">
            <BarChart3 className="w-5 h-5 text-[#111113]" />
            AI Analytics
          </h2>
          <p className="text-xs text-[#716a65] mt-0.5">
            All calls are run by the AI voice agent — status, minutes, and booking conversion
          </p>
        </div>
        <div className="flex flex-wrap items-center justify-end gap-2 shrink-0">
          {(
            [
              { id: 'last_7_days' as const, label: '7 days' },
              { id: 'last_30_days' as const, label: '30 days' },
              { id: 'monthly' as const, label: 'Month-wise' },
            ]
          ).map((opt) => (
            <button
              key={opt.id}
              type="button"
              onClick={() => setTimeRange(opt.id)}
              className={`px-3.5 py-1.5 rounded-full text-[11px] font-semibold border transition cursor-pointer ${
                timeRange === opt.id
                  ? 'bg-[#111113] text-white border-[#111113] shadow-2xs'
                  : 'bg-[#fdfaf7] text-[#716a65] border-[#e6d8ce] hover:bg-[#f4ebe3]'
              }`}
            >
              {opt.label}
            </button>
          ))}
          <button
            type="button"
            onClick={loadAnalytics}
            disabled={loading}
            className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-full border border-[#e6d8ce] bg-[#fdfaf7] text-[#111113] hover:bg-[#f4ebe3] text-xs font-semibold transition disabled:opacity-50 cursor-pointer shadow-2xs"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${loading ? 'animate-spin' : ''}`} />
            Refresh
          </button>
        </div>
      </div>

      {loadError && (
        <div className="px-3 py-2 rounded-xl border border-amber-200 bg-amber-50 text-amber-900 text-xs flex items-center gap-2">
          <AlertCircle className="w-3.5 h-3.5 shrink-0" />
          {loadError}
        </div>
      )}

      {/* Overview metrics */}
      <div className="bg-[#fdfaf7] rounded-3xl border border-[#e6d8ce] shadow-xs overflow-hidden">
        <div className="px-5 py-4 border-b border-[#ede0d5]">
          <h3 className="text-sm font-bold text-[#111113] flex items-center gap-2">
            <Activity className="w-4 h-4 text-emerald-600" />
            Performance overview
          </h3>
          <p className="text-[11px] text-[#716a65] mt-0.5">
            Key calling metrics for the selected period
          </p>
        </div>
        <div className="p-5 grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-4 text-xs">
          <MetricField
            label="Total calls"
            value={String(totalCalls)}
            hint="All by AI voice agent"
            icon={<Bot className="w-3.5 h-3.5 text-zinc-400" />}
          />
          <MetricField
            label="Answered"
            value={String(answered)}
            hint={`${connectedPct}% connected`}
            icon={<PhoneCall className="w-3.5 h-3.5 text-zinc-400" />}
          />
          <MetricField
            label="Calling minutes"
            value={`${minutes.toLocaleString()}m`}
            hint="Talk time total"
            icon={<Clock className="w-3.5 h-3.5 text-zinc-400" />}
          />
          <MetricField
            label="Appointments"
            value={String(appointments)}
            hint={`${bookingRate}% of calls`}
            icon={<CalendarCheck className="w-3.5 h-3.5 text-zinc-400" />}
          />
          <MetricField
            label="Conversion"
            value={`${conversion}%`}
            hint="Lead → appointment"
            icon={<Target className="w-3.5 h-3.5 text-zinc-400" />}
          />
          <MetricField
            label="Not answered / busy"
            value={String(unreachedCount)}
            hint="Unreached outcomes"
            icon={<PhoneCall className="w-3.5 h-3.5 text-zinc-400" />}
          />
        </div>
        {!loading && totalCalls === 0 && (
          <div className="px-5 pb-4 text-xs text-[#716a65]">
            No calls recorded in the selected period yet. Place calls from Instant Call or connect an external form in API &amp; Forms to populate analytics.
          </div>
        )}
      </div>

      {/* Outcomes */}
      <div className="bg-[#fdfaf7] rounded-3xl border border-[#e6d8ce] shadow-xs overflow-hidden">
        <div className="px-5 py-4 border-b border-[#ede0d5]">
          <h3 className="text-sm font-bold text-[#111113] flex items-center gap-2">
            <Target className="w-4 h-4 text-emerald-600" />
            Call outcomes
          </h3>
          <p className="text-[11px] text-[#716a65] mt-0.5">
            Status: Answered, Failed, Not answered, Busy · Output: Followup, Appointment, Not interested
          </p>
        </div>
        <div className="p-5 grid grid-cols-2 sm:grid-cols-4 lg:grid-cols-4 gap-3">
          {outcomes.map((o) => (
            <div
              key={o.label}
              className="rounded-xl border border-zinc-200 bg-zinc-50/80 px-3 py-3"
            >
              <p className="text-[10px] font-semibold uppercase tracking-wider text-zinc-400">
                {o.label}
              </p>
              <p className="text-lg font-bold text-[#111113] mt-1 tabular-nums">{o.value}</p>
              <p className="text-[10px] text-[#716a65] mt-0.5">{o.pct}</p>
            </div>
          ))}
        </div>
      </div>

      {/* Day-wise chart */}
      <div className="bg-[#fdfaf7] rounded-3xl border border-[#e6d8ce] shadow-xs overflow-hidden">
        <div className="px-5 py-4 border-b border-[#ede0d5]">
          <h3 className="text-sm font-bold text-[#111113] flex items-center gap-2">
            <BarChart3 className="w-4 h-4 text-emerald-600" />
            Day-wise volume
          </h3>
          <p className="text-[11px] text-[#716a65] mt-0.5">
            Daily calls, connected, and appointments booked
          </p>
        </div>
        <div className="p-5 h-72">
          <ResponsiveContainer width="100%" height="100%">
            <BarChart data={dayWisePerformance}>
              <CartesianGrid strokeDasharray="3 3" vertical={false} stroke="#f4f4f5" />
              <XAxis dataKey="day" tick={{ fontSize: 11, fill: '#71717a' }} />
              <YAxis tick={{ fontSize: 11, fill: '#71717a' }} />
              <Tooltip
                contentStyle={{
                  backgroundColor: '#fff',
                  border: '1px solid #e4e4e7',
                  borderRadius: '12px',
                  fontSize: '11px',
                }}
              />
              <Bar dataKey="calls" name="Total calls" fill="#18181b" radius={[4, 4, 0, 0]} />
              <Bar dataKey="connected" name="Connected" fill="#059669" radius={[4, 4, 0, 0]} />
              <Bar dataKey="booked" name="Booked" fill="#71717a" radius={[4, 4, 0, 0]} />
            </BarChart>
          </ResponsiveContainer>
        </div>
      </div>

      {/* Month-wise chart */}
      <div className="bg-[#fdfaf7] rounded-3xl border border-[#e6d8ce] shadow-xs overflow-hidden">
        <div className="px-5 py-4 border-b border-[#ede0d5]">
          <h3 className="text-sm font-bold text-[#111113] flex items-center gap-2">
            <Clock className="w-4 h-4 text-emerald-600" />
            Month-wise minutes &amp; bookings
          </h3>
          <p className="text-[11px] text-[#716a65] mt-0.5">
            Voice minutes and appointments over recent months
          </p>
        </div>
        <div className="p-5 h-72">
          <ResponsiveContainer width="100%" height="100%">
            <AreaChart data={monthWisePerformance}>
              <defs>
                <linearGradient id="minutesGradProfile" x1="0" y1="0" x2="0" y2="1">
                  <stop offset="5%" stopColor="#18181b" stopOpacity={0.15} />
                  <stop offset="95%" stopColor="#18181b" stopOpacity={0} />
                </linearGradient>
              </defs>
              <CartesianGrid strokeDasharray="3 3" vertical={false} stroke="#f4f4f5" />
              <XAxis dataKey="month" tick={{ fontSize: 11, fill: '#71717a' }} />
              <YAxis tick={{ fontSize: 11, fill: '#71717a' }} />
              <Tooltip
                contentStyle={{
                  backgroundColor: '#fff',
                  border: '1px solid #e4e4e7',
                  borderRadius: '12px',
                  fontSize: '11px',
                }}
              />
              <Area
                type="monotone"
                dataKey="minutes"
                name="Voice minutes"
                stroke="#18181b"
                fillOpacity={1}
                fill="url(#minutesGradProfile)"
                strokeWidth={2}
              />
              <Line
                type="monotone"
                dataKey="appointments"
                name="Appointments"
                stroke="#059669"
                strokeWidth={2}
                dot={{ r: 3, fill: '#059669' }}
              />
            </AreaChart>
          </ResponsiveContainer>
        </div>
      </div>
    </div>
  );
};

const MetricField: React.FC<{
  label: string;
  value: string;
  hint?: string;
  icon?: React.ReactNode;
}> = ({ label, value, hint, icon }) => (
  <div>
    <p className="text-[10px] font-semibold uppercase tracking-wider text-zinc-400 mb-1">{label}</p>
    <p className="font-bold text-[#111113] text-lg tabular-nums flex items-center gap-1.5">
      {icon}
      <span>{value}</span>
    </p>
    {hint && <p className="text-[10px] text-[#716a65] mt-0.5">{hint}</p>}
  </div>
);

export default AIAnalyticsPage;
