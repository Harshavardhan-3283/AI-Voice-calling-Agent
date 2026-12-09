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
    <div className="bg-[#fdfaf7] border border-[#e6d8ce] rounded-2xl md:rounded-3xl p-6 shadow-xs">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 mb-6">
        <div>
          <h3 className="text-sm font-bold text-[#111113] tracking-tight">Call Activity</h3>
          <p className="text-xs text-[#716a65]">Daily outbound volume & AI resolution velocity</p>
        </div>

        {/* Metric Switcher */}
        <div className="inline-flex rounded-full border border-[#e6d8ce] bg-[#f4ebe3] p-1 text-xs font-medium text-[#716a65]">
          <button
            onClick={() => setMetricType('calls')}
            className={`px-3 py-1 rounded-full transition ${
              metricType === 'calls'
                ? 'bg-[#111113] text-white font-semibold shadow-xs'
                : 'hover:text-[#111113]'
            }`}
          >
            Calls
          </button>
          <button
            onClick={() => setMetricType('conversations')}
            className={`px-3 py-1 rounded-full transition ${
              metricType === 'conversations'
                ? 'bg-[#111113] text-white font-semibold shadow-xs'
                : 'hover:text-[#111113]'
            }`}
          >
            Conversations
          </button>
          <button
            onClick={() => setMetricType('minutes')}
            className={`px-3 py-1 rounded-full transition ${
              metricType === 'minutes'
                ? 'bg-[#111113] text-white font-semibold shadow-xs'
                : 'hover:text-[#111113]'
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
                  <stop offset="5%" stopColor="#10b981" stopOpacity={0.25} />
                  <stop offset="95%" stopColor="#10b981" stopOpacity={0.0} />
                </linearGradient>
              </defs>
              <CartesianGrid strokeDasharray="3 3" vertical={false} stroke="#ede0d5" />
              <XAxis dataKey="date" tick={{ fontSize: 11, fill: '#716a65' }} axisLine={false} tickLine={false} />
              <YAxis tick={{ fontSize: 11, fill: '#716a65' }} axisLine={false} tickLine={false} />
              <Tooltip
                content={({ active, payload, label }) => {
                  if (active && payload && payload.length) {
                    return (
                      <div className="bg-[#111113] text-white px-3 py-2 rounded-xl text-xs shadow-lg">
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
                  <stop offset="5%" stopColor="#111113" stopOpacity={0.15} />
                  <stop offset="95%" stopColor="#111113" stopOpacity={0.0} />
                </linearGradient>
                <linearGradient id="colorHandled" x1="0" y1="0" x2="0" y2="1">
                  <stop offset="5%" stopColor="#10b981" stopOpacity={0.25} />
                  <stop offset="95%" stopColor="#10b981" stopOpacity={0.0} />
                </linearGradient>
              </defs>
              <CartesianGrid strokeDasharray="3 3" vertical={false} stroke="#ede0d5" />
              <XAxis dataKey="date" tick={{ fontSize: 11, fill: '#716a65' }} axisLine={false} tickLine={false} />
              <YAxis tick={{ fontSize: 11, fill: '#716a65' }} axisLine={false} tickLine={false} />
              <Tooltip
                content={({ active, payload, label }) => {
                  if (active && payload && payload.length) {
                    return (
                      <div className="bg-[#111113] text-white px-3 py-2 rounded-xl text-xs shadow-lg space-y-1">
                        <div className="font-semibold border-b border-neutral-700 pb-1">{label}</div>
                        {payload.map((entry, idx) => (
                          <div key={idx} className="flex items-center justify-between gap-4 font-mono">
                            <span className="text-[#e6d8ce]">{entry.name}:</span>
                            <span style={{ color: entry.color }} className="font-bold">{entry.value}</span>
                          </div>
                        ))}
                      </div>
                    );
                  }
                  return null;
                }}
              />
              <Area type="monotone" dataKey="Total Calls" stroke="#111113" strokeWidth={2} fillOpacity={1} fill="url(#colorTotal)" />
              <Area type="monotone" dataKey="AI Handled" stroke="#10b981" strokeWidth={2} fillOpacity={1} fill="url(#colorHandled)" />
              <Area type="monotone" dataKey="No Answer / Failed" stroke="#f7d070" strokeWidth={1.5} fillOpacity={0} />
            </AreaChart>
          )}
        </ResponsiveContainer>
      </div>

      {/* Legend */}
      <div className="flex items-center justify-center gap-6 mt-3 text-xs text-[#716a65]">
        <div className="flex items-center gap-2">
          <div className="w-2.5 h-2.5 rounded-full bg-[#111113]" />
          <span>Total Calls</span>
        </div>
        <div className="flex items-center gap-2">
          <div className="w-2.5 h-2.5 rounded-full bg-emerald-500" />
          <span>AI Handled</span>
        </div>
        <div className="flex items-center gap-2">
          <div className="w-2.5 h-2.5 rounded-full bg-[#f7d070]" />
          <span>No Answer / Failed</span>
        </div>
      </div>
    </div>
  );
};
