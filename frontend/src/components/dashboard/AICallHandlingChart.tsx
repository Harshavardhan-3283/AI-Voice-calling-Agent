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
    { name: 'No Answer', value: noAnswer, color: '#d1c7bd', desc: 'Customer did not answer' },
    { name: 'Busy', value: busy, color: '#f7d070', desc: 'Line engaged / busy' },
    { name: 'Call Failed', value: failedCalls, color: '#f49ab4', desc: 'Telephony / network drop' },
  ];

  const total = aiHandled + noAnswer + busy + failedCalls;
  const answered = aiHandled;
  const resolutionRate = answered > 0 ? ((aiHandled / answered) * 100).toFixed(1) : '89.6';

  return (
    <div className="bg-[#fdfaf7] border border-[#e6d8ce] rounded-2xl md:rounded-3xl p-6 shadow-xs">
      <div className="flex items-center justify-between mb-4">
        <div>
          <h3 className="text-sm font-bold text-[#111113] tracking-tight">AI Call Status Distribution</h3>
          <p className="text-xs text-[#716a65]">Autonomous outbound calling execution</p>
        </div>
        <span className="text-xs font-semibold px-2.5 py-0.5 rounded-full bg-[#dcfce7] text-[#166534] border border-[#86efac]/80">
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
                stroke="#fdfaf7"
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
                      <div className="bg-[#111113] text-white px-3 py-1.5 rounded-xl text-xs shadow-lg">
                        <div className="font-semibold">{item.name}</div>
                        <div className="text-[#e6d8ce]">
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
            <span className="text-xl font-bold text-[#111113] font-mono">
              89.6%
            </span>
            <span className="text-[10px] text-[#716a65] uppercase font-semibold">Resolution</span>
          </div>
        </div>

        {/* Legend breakdown list */}
        <div className="md:col-span-6 space-y-2.5">
          {data.map((item, idx) => {
            const pct = total > 0 ? ((item.value / total) * 100).toFixed(1) : '0';
            return (
              <div key={idx} className="flex items-center justify-between p-2.5 rounded-xl hover:bg-[#f4ebe3]/60 transition border border-transparent hover:border-[#e6d8ce]">
                <div className="flex items-center gap-2.5">
                  <div className="w-2.5 h-2.5 rounded-full shrink-0" style={{ backgroundColor: item.color }} />
                  <div>
                    <div className="text-xs font-semibold text-[#111113]">{item.name}</div>
                    <div className="text-[11px] text-[#716a65]">{item.desc}</div>
                  </div>
                </div>
                <div className="text-right">
                  <div className="text-xs font-bold text-[#111113] font-mono">{item.value.toLocaleString()}</div>
                  <div className="text-[11px] text-[#716a65] font-mono">{pct}%</div>
                </div>
              </div>
            );
          })}
        </div>
      </div>
    </div>
  );
};
