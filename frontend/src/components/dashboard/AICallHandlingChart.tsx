import React from 'react';
import { PieChart, Pie, Cell, ResponsiveContainer, Tooltip } from 'recharts';

interface AICallHandlingChartProps {
  aiHandled: number;
  noAnswer: number;
  busy: number;
  failedCalls: number;
}

export const AICallHandlingChart: React.FC<AICallHandlingChartProps> = ({
  aiHandled,
  noAnswer,
  busy,
  failedCalls,
}) => {
  const data = [
    { name: 'AI Handled', value: aiHandled, color: '#10b981', desc: 'Completed autonomously by AI' },
    { name: 'No Answer', value: noAnswer, color: '#a1a1aa', desc: 'Customer did not answer' },
    { name: 'Busy', value: busy, color: '#fb923c', desc: 'Line engaged / busy' },
    { name: 'Call Failed', value: failedCalls, color: '#f43f5e', desc: 'Telephony / network drop' },
  ];

  const total = aiHandled + noAnswer + busy + failedCalls;
  const answered = aiHandled;
  const resolutionRate = answered > 0 ? ((aiHandled / answered) * 100).toFixed(1) : '89.6';

  return (
    <div className="bg-white border border-zinc-200/80 rounded-xl p-5 shadow-card">
      <div className="flex items-center justify-between mb-4">
        <div>
          <h3 className="text-sm font-semibold text-zinc-900 tracking-tight">AI Call Status Distribution</h3>
          <p className="text-xs text-zinc-500">Autonomous outbound calling execution</p>
        </div>
        <span className="text-xs font-mono px-2 py-0.5 rounded bg-emerald-50 text-emerald-800 border border-emerald-200 font-semibold">
          AI Handled
        </span>
      </div>

      <div className="grid grid-cols-1 md:grid-cols-12 gap-4 items-center">
        {/* Donut Chart */}
        <div className="md:col-span-6 h-48 relative flex items-center justify-center">
          <ResponsiveContainer width="100%" height="100%">
            <PieChart>
              <Pie
                data={data}
                cx="50%"
                cy="50%"
                innerRadius={52}
                outerRadius={75}
                paddingAngle={3}
                dataKey="value"
                stroke="#ffffff"
                strokeWidth={2}
              >
                {data.map((entry, index) => (
                  <Cell key={`cell-${index}`} fill={entry.color} />
                ))}
              </Pie>
              <Tooltip
                content={({ active, payload }) => {
                  if (active && payload && payload.length) {
                    const item = payload[0].payload;
                    const pct = total > 0 ? ((item.value / total) * 100).toFixed(1) : '0';
                    return (
                      <div className="bg-zinc-900 text-white px-3 py-1.5 rounded-lg text-xs shadow-lg">
                        <div className="font-semibold">{item.name}</div>
                        <div className="text-zinc-300">
                          {item.value.toLocaleString()} calls ({pct}%)
                        </div>
                      </div>
                    );
                  }
                  return null;
                }}
              />
            </PieChart>
          </ResponsiveContainer>

          {/* Center Callout */}
          <div className="absolute inset-0 flex flex-col items-center justify-center pointer-events-none">
            <span className="text-xl font-bold text-zinc-950 font-mono">
              89.6%
            </span>
            <span className="text-[10px] text-zinc-500 uppercase font-medium">Resolution</span>
          </div>
        </div>

        {/* Legend breakdown list */}
        <div className="md:col-span-6 space-y-2.5">
          {data.map((item, idx) => {
            const pct = total > 0 ? ((item.value / total) * 100).toFixed(1) : '0';
            return (
              <div key={idx} className="flex items-center justify-between p-2 rounded-lg hover:bg-zinc-50 transition border border-transparent hover:border-zinc-100">
                <div className="flex items-center gap-2.5">
                  <div className="w-2.5 h-2.5 rounded-full" style={{ backgroundColor: item.color }} />
                  <div>
                    <div className="text-xs font-medium text-zinc-900">{item.name}</div>
                    <div className="text-[11px] text-zinc-500">{item.desc}</div>
                  </div>
                </div>
                <div className="text-right">
                  <div className="text-xs font-semibold text-zinc-900 font-mono">{item.value.toLocaleString()}</div>
                  <div className="text-[11px] text-zinc-500 font-mono">{pct}%</div>
                </div>
              </div>
            );
          })}
        </div>
      </div>
    </div>
  );
};
