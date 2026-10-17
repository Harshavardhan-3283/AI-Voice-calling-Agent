import React, { useState, useEffect } from 'react';
import {
  Building2,
  Calendar,
  PhoneCall,
  Clock,
  CalendarCheck,
  Users,
  RefreshCw,
  TrendingUp,
  BarChart3,
  PhoneForwarded,
  PhoneOff,
  PhoneMissed,
  AlertOctagon,
  UserCheck,
  CheckCircle2,
  CalendarX,
  Layers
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
  Legend
} from 'recharts';
import { api } from '../../services/api';
import { RevisionDataResponse, MasterClientItem } from '../../types';

interface RevisionPageProps {
  initialClientId?: string;
}

export const RevisionPage: React.FC<RevisionPageProps> = ({ initialClientId = 'ALL' }) => {
  const [selectedClientId, setSelectedClientId] = useState<string>(initialClientId);
  const [dateRange, setDateRange] = useState<string>('this_month');
  const [clients, setClients] = useState<MasterClientItem[]>([]);
  const [data, setData] = useState<RevisionDataResponse | null>(null);
  const [loading, setLoading] = useState<boolean>(false);

  // Fetch client list for dropdown
  useEffect(() => {
    const loadClients = async () => {
      try {
        const list = await api.getMasterClients();
        setClients(Array.isArray(list) ? list : []);
      } catch {
        setClients([]);
      }
    };
    loadClients();
  }, []);

  const fetchRevision = async () => {
    try {
      const res = await api.getRevisionData(selectedClientId, dateRange);
      setData(res && res.general_stats ? res : null);
    } catch {
      setData(null);
    }
  };

  useEffect(() => {
    fetchRevision();
  }, [selectedClientId, dateRange]);

  const general = data?.general_stats;
  const calls = data?.call_statistics;
  const leads = data?.lead_statistics;
  const appts = data?.appointment_statistics;
  const dayTrends = data?.day_wise_performance || [];
  const monthTrends = data?.month_wise_performance || [];

  return (
    <div className="space-y-6">
      {/* Header & Controls Toolbar */}
      <div className="flex flex-col md:flex-row md:items-center justify-between gap-4 bg-white p-6 rounded-2xl border border-zinc-200/90 shadow-xs">
        <div>
          <div className="flex items-center gap-2 mb-1">
            <span className="px-2.5 py-0.5 rounded-full text-[10px] font-semibold uppercase tracking-wider bg-purple-50 text-purple-800 border border-purple-200">
              Revision Module
            </span>
            <span className="text-xs text-zinc-400 font-mono">Performance & Telemetry Review</span>
          </div>
          <h1 className="text-xl font-bold tracking-tight text-zinc-900">
            Client-wise Performance & Usage Audit
          </h1>
          <p className="text-xs text-zinc-500 mt-0.5">
            Evaluate individual client performance, AI conversation time, lead conversion rates, and appointment attribution.
          </p>
        </div>

        {/* Client & Date Selectors */}
        <div className="flex flex-wrap items-center gap-3">
          {/* Client Selector */}
          <div className="flex items-center gap-2 bg-zinc-50 border border-zinc-200 rounded-xl px-3 py-2 text-xs">
            <Building2 className="w-3.5 h-3.5 text-zinc-500" />
            <select
              value={selectedClientId}
              onChange={(e) => setSelectedClientId(e.target.value)}
              className="bg-transparent text-xs font-semibold text-zinc-800 focus:outline-none cursor-pointer"
            >
              <option value="ALL">All Clients (Platform Wide)</option>
              {clients.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.client_name} ({c.client_id})
                </option>
              ))}
            </select>
          </div>

          {/* Date Selector */}
          <div className="flex items-center gap-2 bg-zinc-50 border border-zinc-200 rounded-xl px-3 py-2 text-xs">
            <Calendar className="w-3.5 h-3.5 text-zinc-500" />
            <select
              value={dateRange}
              onChange={(e) => setDateRange(e.target.value)}
              className="bg-transparent text-xs font-semibold text-zinc-800 focus:outline-none cursor-pointer"
            >
              <option value="today">Today</option>
              <option value="this_week">This Week</option>
              <option value="this_month">This Month</option>
              <option value="last_month">Last Month</option>
              <option value="custom">Custom Range</option>
            </select>
          </div>

          <button
            onClick={fetchRevision}
            disabled={loading}
            className="p-2 bg-zinc-100 hover:bg-zinc-200 text-zinc-700 rounded-xl transition"
            title="Refresh Revision Metrics"
          >
            <RefreshCw className={`w-4 h-4 ${loading ? 'animate-spin' : ''}`} />
          </button>
        </div>
      </div>

      {/* SECTION 1: GENERAL OVERVIEW STATS */}
      <div className="bg-white rounded-2xl border border-zinc-200/90 p-5 shadow-xs space-y-3">
        <h2 className="text-xs font-bold uppercase tracking-wider text-zinc-500">
          General Usage & Telemetrics
        </h2>

        <div className="grid grid-cols-2 md:grid-cols-3 lg:grid-cols-5 gap-3">
          <div className="p-3.5 bg-zinc-50 rounded-xl border border-zinc-200">
            <div className="text-[10px] text-zinc-500 uppercase font-semibold">Total Leads</div>
            <div className="text-xl font-bold text-zinc-900 mt-0.5">{loading ? '—' : general?.total_leads ?? 0}</div>
            <div className="text-[10px] text-blue-600 font-medium">Inquiries queued</div>
          </div>

          <div className="p-3.5 bg-zinc-50 rounded-xl border border-zinc-200">
            <div className="text-[10px] text-zinc-500 uppercase font-semibold">Total AI Calls</div>
            <div className="text-xl font-bold text-emerald-700 mt-0.5">{loading ? '—' : general?.total_ai_calls ?? 0}</div>
            <div className="text-[10px] text-emerald-600 font-medium">Autonomous calls</div>
          </div>

          <div className="p-3.5 bg-zinc-50 rounded-xl border border-zinc-200">
            <div className="text-[10px] text-zinc-500 uppercase font-semibold">Calling Minutes</div>
            <div className="text-xl font-bold text-purple-700 mt-0.5">{loading ? '—' : `${general?.total_calling_minutes ?? 0}m`}</div>
            <div className="text-[10px] text-purple-600 font-medium">Spoken Telugu</div>
          </div>

          <div className="p-3.5 bg-zinc-50 rounded-xl border border-zinc-200">
            <div className="text-[10px] text-zinc-500 uppercase font-semibold">Appointments</div>
            <div className="text-xl font-bold text-amber-700 mt-0.5">{loading ? '—' : general?.total_appointments ?? 0}</div>
            <div className="text-[10px] text-amber-600 font-medium">Booked by AI</div>
          </div>

          <div className="p-3.5 bg-blue-50/60 rounded-xl border border-blue-100">
            <div className="text-[10px] text-blue-700 uppercase font-semibold">Callbacks Scheduled</div>
            <div className="text-xl font-bold text-blue-900 mt-0.5">{loading ? '—' : general?.scheduled_callbacks ?? 0}</div>
            <div className="text-[10px] text-blue-600 font-medium">Follow-ups queued</div>
          </div>
        </div>

        {/* Outcome Badges Row */}
        <div className="grid grid-cols-2 md:grid-cols-4 gap-2.5 pt-2">
          <div className="p-2.5 bg-zinc-50 rounded-lg border border-zinc-200 flex items-center justify-between text-xs">
            <span className="text-zinc-600 font-medium flex items-center gap-1.5">
              <PhoneOff className="w-3.5 h-3.5 text-zinc-400" /> Not Interested
            </span>
            <span className="font-bold text-zinc-800">{general?.not_interested ?? 0}</span>
          </div>

          <div className="p-2.5 bg-amber-50/50 rounded-lg border border-amber-100 flex items-center justify-between text-xs">
            <span className="text-amber-800 font-medium flex items-center gap-1.5">
              <PhoneMissed className="w-3.5 h-3.5 text-amber-600" /> No Answer
            </span>
            <span className="font-bold text-amber-900">{general?.no_answer ?? 0}</span>
          </div>

          <div className="p-2.5 bg-orange-50/50 rounded-lg border border-orange-100 flex items-center justify-between text-xs">
            <span className="text-orange-800 font-medium flex items-center gap-1.5">
              <PhoneMissed className="w-3.5 h-3.5 text-orange-600" /> Busy
            </span>
            <span className="font-bold text-orange-900">{general?.busy ?? 0}</span>
          </div>

          <div className="p-2.5 bg-red-50/50 rounded-lg border border-red-100 flex items-center justify-between text-xs">
            <span className="text-red-800 font-medium flex items-center gap-1.5">
              <AlertOctagon className="w-3.5 h-3.5 text-red-600" /> Call Failed
            </span>
            <span className="font-bold text-red-900">{general?.call_failed ?? 0}</span>
          </div>
        </div>
      </div>

      {/* SECTION 2: CLIENT-WISE 3-COLUMN METRICS (CALL STATS, LEAD STATS, APPOINTMENTS) */}
      <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
        {/* 1. Call Statistics */}
        <div className="bg-white rounded-2xl border border-zinc-200/90 p-5 shadow-xs space-y-3">
          <div className="flex items-center gap-2 text-zinc-900 font-bold text-xs uppercase tracking-wider">
            <PhoneCall className="w-4 h-4 text-emerald-600" />
            <span>Client Call Statistics</span>
          </div>

          <div className="space-y-2 text-xs divide-y divide-zinc-100">
            <div className="flex justify-between py-2">
              <span className="text-zinc-500">AI Calls</span>
              <span className="font-bold text-zinc-900">{calls?.ai_calls ?? 0}</span>
            </div>
            <div className="flex justify-between py-2">
              <span className="text-zinc-500">Calling Minutes</span>
              <span className="font-bold text-purple-700">{calls?.calling_minutes ?? 0}m</span>
            </div>
            <div className="flex justify-between py-2">
              <span className="text-zinc-500">Avg Call Duration</span>
              <span className="font-bold text-zinc-900 font-mono">
                {calls?.average_call_duration_seconds ? `${Math.floor(calls.average_call_duration_seconds / 60)}m ${Math.round(calls.average_call_duration_seconds % 60)}s` : '0s'}
              </span>
            </div>
          </div>
        </div>

        {/* 2. Lead Statistics */}
        <div className="bg-white rounded-2xl border border-zinc-200/90 p-5 shadow-xs space-y-3">
          <div className="flex items-center gap-2 text-zinc-900 font-bold text-xs uppercase tracking-wider">
            <Users className="w-4 h-4 text-blue-600" />
            <span>Lead Progression Stats</span>
          </div>

          <div className="space-y-2 text-xs divide-y divide-zinc-100">
            <div className="flex justify-between py-1.5">
              <span className="text-zinc-500">Total Leads</span>
              <span className="font-bold text-zinc-900">{leads?.total_leads ?? 0}</span>
            </div>
            <div className="flex justify-between py-1.5">
              <span className="text-zinc-500">New Leads</span>
              <span className="font-semibold text-blue-600">{leads?.new_leads ?? 0}</span>
            </div>
            <div className="flex justify-between py-1.5">
              <span className="text-zinc-500">Called Leads</span>
              <span className="font-semibold text-zinc-800">{leads?.called_leads ?? 0}</span>
            </div>
            <div className="flex justify-between py-1.5">
              <span className="text-zinc-500">Appointment Leads</span>
              <span className="font-semibold text-emerald-700">{leads?.appointment_leads ?? 0}</span>
            </div>
            <div className="flex justify-between py-1.5">
              <span className="text-zinc-500">Callback Leads</span>
              <span className="font-semibold text-amber-700">{leads?.callback_leads ?? 0}</span>
            </div>
            <div className="flex justify-between py-1.5">
              <span className="text-zinc-500">Not Interested Leads</span>
              <span className="font-semibold text-zinc-500">{leads?.not_interested_leads ?? 0}</span>
            </div>
          </div>
        </div>

        {/* 3. Appointment Statistics */}
        <div className="bg-white rounded-2xl border border-zinc-200/90 p-5 shadow-xs space-y-3">
          <div className="flex items-center gap-2 text-zinc-900 font-bold text-xs uppercase tracking-wider">
            <CalendarCheck className="w-4 h-4 text-amber-600" />
            <span>Appointment Outcomes</span>
          </div>

          <div className="space-y-2 text-xs divide-y divide-zinc-100">
            <div className="flex justify-between py-2">
              <span className="text-zinc-500">Total Appointments</span>
              <span className="font-bold text-zinc-900">{appts?.total_appointments ?? 0}</span>
            </div>
            <div className="flex justify-between py-2">
              <span className="text-zinc-500">Upcoming Appointments</span>
              <span className="font-semibold text-amber-700">{appts?.upcoming_appointments ?? 0}</span>
            </div>
            <div className="flex justify-between py-2">
              <span className="text-zinc-500">Completed Appointments</span>
              <span className="font-semibold text-emerald-700">{appts?.completed_appointments ?? 0}</span>
            </div>
            <div className="flex justify-between py-2">
              <span className="text-zinc-500">Cancelled Appointments</span>
              <span className="font-semibold text-red-600">{appts?.cancelled_appointments ?? 0}</span>
            </div>
          </div>
        </div>
      </div>

      {/* SECTION 3: VISUAL CHARTS (DAY-WISE & MONTH-WISE) */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        {/* Day-wise Performance */}
        <div className="bg-white rounded-2xl border border-zinc-200/90 p-5 shadow-xs space-y-4">
          <div>
            <h3 className="text-sm font-bold text-zinc-900">Day-wise Performance Trends</h3>
            <p className="text-xs text-zinc-500">Daily Leads, AI Calls, Minutes, and Appointments</p>
          </div>

          <div className="h-64 w-full">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={dayTrends} margin={{ top: 10, right: 10, left: -20, bottom: 0 }}>
                <CartesianGrid strokeDasharray="3 3" stroke="#f4f4f5" vertical={false} />
                <XAxis dataKey="label" tick={{ fontSize: 11, fill: '#71717a' }} axisLine={false} tickLine={false} />
                <YAxis tick={{ fontSize: 11, fill: '#71717a' }} axisLine={false} tickLine={false} />
                <Tooltip
                  contentStyle={{
                    backgroundColor: '#18181b',
                    borderRadius: '8px',
                    border: 'none',
                    fontSize: '11px',
                    color: '#fff',
                  }}
                />
                <Legend wrapperStyle={{ fontSize: '11px' }} />
                <Bar dataKey="ai_calls" name="AI Calls" fill="#10b981" radius={[4, 4, 0, 0]} />
                <Bar dataKey="leads" name="Leads" fill="#3b82f6" radius={[4, 4, 0, 0]} />
                <Bar dataKey="appointments" name="Appointments" fill="#f59e0b" radius={[4, 4, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>

        {/* Month-wise Performance */}
        <div className="bg-white rounded-2xl border border-zinc-200/90 p-5 shadow-xs space-y-4">
          <div>
            <h3 className="text-sm font-bold text-zinc-900">Month-wise Performance Progression</h3>
            <p className="text-xs text-zinc-500">Monthly aggregate calling volume & outcomes</p>
          </div>

          <div className="h-64 w-full">
            <ResponsiveContainer width="100%" height="100%">
              <AreaChart data={monthTrends} margin={{ top: 10, right: 10, left: -20, bottom: 0 }}>
                <defs>
                  <linearGradient id="monthMins" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="5%" stopColor="#8b5cf6" stopOpacity={0.3} />
                    <stop offset="95%" stopColor="#8b5cf6" stopOpacity={0.0} />
                  </linearGradient>
                  <linearGradient id="monthCalls" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="5%" stopColor="#10b981" stopOpacity={0.3} />
                    <stop offset="95%" stopColor="#10b981" stopOpacity={0.0} />
                  </linearGradient>
                </defs>
                <CartesianGrid strokeDasharray="3 3" stroke="#f4f4f5" vertical={false} />
                <XAxis dataKey="label" tick={{ fontSize: 11, fill: '#71717a' }} axisLine={false} tickLine={false} />
                <YAxis tick={{ fontSize: 11, fill: '#71717a' }} axisLine={false} tickLine={false} />
                <Tooltip
                  contentStyle={{
                    backgroundColor: '#18181b',
                    borderRadius: '8px',
                    border: 'none',
                    fontSize: '11px',
                    color: '#fff',
                  }}
                />
                <Legend wrapperStyle={{ fontSize: '11px' }} />
                <Area type="monotone" dataKey="calling_minutes" name="Minutes" stroke="#8b5cf6" strokeWidth={2} fillOpacity={1} fill="url(#monthMins)" />
                <Area type="monotone" dataKey="ai_calls" name="AI Calls" stroke="#10b981" strokeWidth={2} fillOpacity={1} fill="url(#monthCalls)" />
              </AreaChart>
            </ResponsiveContainer>
          </div>
        </div>
      </div>
    </div>
  );
};
