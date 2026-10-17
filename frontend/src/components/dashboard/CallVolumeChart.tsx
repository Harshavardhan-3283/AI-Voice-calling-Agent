import React, { useState } from 'react';
import {
  AreaChart,
  Area,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  ResponsiveContainer,
  BarChart,
  Bar,
  Legend,
} from 'recharts';
import { TimeSeriesPoint } from '../../types';

interface CallVolumeChartProps {
  timeSeries: TimeSeriesPoint[];
}

export const CallVolumeChart: React.FC<CallVolumeChartProps> = ({ timeSeries }) => {
  const [metricType, setMetricType] = useState<'calls' | 'conversations' | 'minutes'>('calls');

  const getMetricData = () => {
    return timeSeries.map((d) => ({
      date: d.date,
      'Total Calls': d.total_calls,
      'AI Handled': d.ai_handled,
      'No Answer / Failed': d.failed_unanswered,
      'Minutes': d.conversation_minutes,
      'Appointments': d.appointments,
    }));
  };

  return (
    <div className="bg-white border border-zinc-200/80 rounded-xl p-5 shadow-card">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 mb-6">
        <div>
          <h3 className="text-sm font-semibold text-zinc-900 tracking-tight">Call Activity</h3>
          <p className="text-xs text-zinc-600">Daily outbound volume & AI resolution velocity</p>
        </div>

        {/* Metric Switcher */}
        <div className="inline-flex rounded-lg border border-zinc-200 bg-zinc-50 p-0.5 text-xs font-medium text-zinc-600">
          <button
            onClick={() => setMetricType('calls')}
            className={`px-3 py-1 rounded-md transition ${
              metricType === 'calls'
                ? 'bg-white text-zinc-900 font-semibold shadow-sm'
                : 'hover:text-zinc-900'
            }`}
          >
            Calls
          </button>
          <button
            onClick={() => setMetricType('conversations')}
            className={`px-3 py-1 rounded-md transition ${
              metricType === 'conversations'
                ? 'bg-white text-zinc-900 font-semibold shadow-sm'
                : 'hover:text-zinc-900'
            }`}
          >
            Conversations
          </button>
          <button
            onClick={() => setMetricType('minutes')}
            className={`px-3 py-1 rounded-md transition ${
              metricType === 'minutes'
                ? 'bg-white text-zinc-900 font-semibold shadow-sm'
                : 'hover:text-zinc-900'
            }`}
          >
            Minutes
          </button>
        </div>
      </div>

      {/* Chart Canvas */}
      <div className="h-64 w-full">
        <ResponsiveContainer width="100%" height="100%">
          {metricType === 'minutes' ? (
            <AreaChart data={getMetricData()} margin={{ top: 10, right: 10, left: -20, bottom: 0 }}>
              <defs>
                <linearGradient id="colorMinutes" x1="0" y1="0" x2="0" y2="1">
                  <stop offset="5%" stopColor="#10b981" stopOpacity={0.2} />
                  <stop offset="95%" stopColor="#10b981" stopOpacity={0.0} />
                </linearGradient>
              </defs>
              <CartesianGrid strokeDasharray="3 3" vertical={false} stroke="#f4f4f5" />
              <XAxis dataKey="date" tick={{ fontSize: 11, fill: '#71717a' }} axisLine={false} tickLine={false} />
              <YAxis tick={{ fontSize: 11, fill: '#71717a' }} axisLine={false} tickLine={false} />
              <Tooltip
                content={({ active, payload, label }) => {
                  if (active && payload && payload.length) {
                    return (
                      <div className="bg-zinc-900 text-white px-3 py-2 rounded-lg text-xs shadow-lg">
                        <div className="font-semibold mb-1">{label}</div>
                        <div className="text-emerald-400 font-mono">
                          {payload[0].value} Total Minutes
                        </div>
                      </div>
                    );
                  }
                  return null;
                }}
              />
              <Area type="monotone" dataKey="Minutes" stroke="#10b981" strokeWidth={2} fillOpacity={1} fill="url(#colorMinutes)" />
            </AreaChart>
          ) : (
            <AreaChart data={getMetricData()} margin={{ top: 10, right: 10, left: -20, bottom: 0 }}>
              <defs>
                <linearGradient id="colorTotal" x1="0" y1="0" x2="0" y2="1">
                  <stop offset="5%" stopColor="#18181b" stopOpacity={0.15} />
                  <stop offset="95%" stopColor="#18181b" stopOpacity={0.0} />
                </linearGradient>
                <linearGradient id="colorHandled" x1="0" y1="0" x2="0" y2="1">
                  <stop offset="5%" stopColor="#10b981" stopOpacity={0.25} />
                  <stop offset="95%" stopColor="#10b981" stopOpacity={0.0} />
                </linearGradient>
              </defs>
              <CartesianGrid strokeDasharray="3 3" vertical={false} stroke="#f4f4f5" />
              <XAxis dataKey="date" tick={{ fontSize: 11, fill: '#71717a' }} axisLine={false} tickLine={false} />
              <YAxis tick={{ fontSize: 11, fill: '#71717a' }} axisLine={false} tickLine={false} />
              <Tooltip
                content={({ active, payload, label }) => {
                  if (active && payload && payload.length) {
                    return (
                      <div className="bg-zinc-900 text-white px-3 py-2 rounded-lg text-xs shadow-lg space-y-1">
                        <div className="font-semibold border-b border-zinc-700 pb-1">{label}</div>
                        {payload.map((entry, idx) => (
                          <div key={idx} className="flex items-center justify-between gap-4 font-mono">
                            <span className="text-zinc-300">{entry.name}:</span>
                            <span style={{ color: entry.color }} className="font-bold">{entry.value}</span>
                          </div>
                        ))}
                      </div>
                    );
                  }
                  return null;
                }}
              />
              <Area type="monotone" dataKey="Total Calls" stroke="#27272a" strokeWidth={2} fillOpacity={1} fill="url(#colorTotal)" />
              <Area type="monotone" dataKey="AI Handled" stroke="#10b981" strokeWidth={2} fillOpacity={1} fill="url(#colorHandled)" />
              <Area type="monotone" dataKey="No Answer / Failed" stroke="#fb923c" strokeWidth={1.5} fillOpacity={0} />
            </AreaChart>
          )}
        </ResponsiveContainer>
      </div>

      {/* Legend */}
      <div className="flex items-center justify-center gap-6 mt-3 text-xs text-zinc-600">
        <div className="flex items-center gap-2">
          <div className="w-2.5 h-2.5 rounded-full bg-zinc-800" />
          <span>Total Calls</span>
        </div>
        <div className="flex items-center gap-2">
          <div className="w-2.5 h-2.5 rounded-full bg-emerald-500" />
          <span>AI Handled</span>
        </div>
        <div className="flex items-center gap-2">
          <div className="w-2.5 h-2.5 rounded-full bg-orange-400" />
          <span>No Answer / Failed</span>
        </div>
      </div>
    </div>
  );
};
