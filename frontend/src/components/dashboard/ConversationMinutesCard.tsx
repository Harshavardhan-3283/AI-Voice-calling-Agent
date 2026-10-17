import React from 'react';
import { Clock, Bot, User } from 'lucide-react';

interface ConversationMinutesCardProps {
  totalMinutes: number;
  aiSpeakingMinutes: number;
  customerSpeakingMinutes: number;
  avgDurationSec: number;
}

export const ConversationMinutesCard: React.FC<ConversationMinutesCardProps> = ({
  totalMinutes,
  aiSpeakingMinutes,
  customerSpeakingMinutes,
  avgDurationSec,
}) => {
  const formatSeconds = (sec: number) => {
    const m = Math.floor(sec / 60);
    const s = sec % 60;
    return `${m}m ${s}s`;
  };

  const aiRatio = totalMinutes > 0 ? (aiSpeakingMinutes / totalMinutes) * 100 : 60;
  const customerRatio = totalMinutes > 0 ? (customerSpeakingMinutes / totalMinutes) * 100 : 40;

  return (
    <div className="bg-white border border-zinc-200/80 rounded-xl p-5 shadow-card flex flex-col justify-between">
      <div>
        <div className="flex items-center justify-between mb-4">
          <div>
            <h3 className="text-sm font-semibold text-zinc-900 tracking-tight">Conversation Minutes</h3>
            <p className="text-xs text-zinc-500">AI vs Customer acoustic speaking telemetry</p>
          </div>
          <div className="w-8 h-8 rounded-lg bg-zinc-100 flex items-center justify-center text-zinc-700">
            <Clock className="w-4 h-4" />
          </div>
        </div>

        {/* Total Stat */}
        <div className="flex items-baseline gap-2 mb-4">
          <span className="text-2xl font-bold text-zinc-950 font-mono tracking-tight">
            {totalMinutes.toLocaleString()}
          </span>
          <span className="text-xs text-zinc-500 font-medium">total minutes</span>
        </div>

        {/* Ratio Bar */}
        <div className="space-y-1.5 mb-5">
          <div className="h-3 rounded-full overflow-hidden bg-zinc-100 flex gap-0.5 p-0.5 border border-zinc-200/60">
            <div
              style={{ width: `${aiRatio}%` }}
              className="h-full bg-emerald-500 rounded-l-full transition-all"
              title={`AI Speaking Time: ${aiRatio.toFixed(1)}%`}
            />
            <div
              style={{ width: `${customerRatio}%` }}
              className="h-full bg-zinc-800 rounded-r-full transition-all"
              title={`Customer Speaking Time: ${customerRatio.toFixed(1)}%`}
            />
          </div>
          <div className="flex justify-between text-[11px] text-zinc-500 font-mono">
            <span>AI: {aiRatio.toFixed(1)}%</span>
            <span>Customer: {customerRatio.toFixed(1)}%</span>
          </div>
        </div>
      </div>

      {/* Speaking times grid */}
      <div className="grid grid-cols-2 gap-3 pt-3 border-t border-zinc-100">
        <div className="p-2.5 rounded-lg bg-emerald-50/50 border border-emerald-100/60">
          <div className="flex items-center gap-1.5 text-xs text-emerald-800 font-medium mb-1">
            <Bot className="w-3.5 h-3.5 text-emerald-600" />
            <span>AI Speaking</span>
          </div>
          <div className="text-base font-bold text-zinc-900 font-mono">
            {aiSpeakingMinutes.toLocaleString()} <span className="text-xs font-normal text-zinc-500">min</span>
          </div>
          <div className="text-[11px] text-zinc-500 mt-0.5">Avg ~2m 44s / call</div>
        </div>

        <div className="p-2.5 rounded-lg bg-zinc-50 border border-zinc-200/60">
          <div className="flex items-center gap-1.5 text-xs text-zinc-700 font-medium mb-1">
            <User className="w-3.5 h-3.5 text-zinc-500" />
            <span>Customer Speaking</span>
          </div>
          <div className="text-base font-bold text-zinc-900 font-mono">
            {customerSpeakingMinutes.toLocaleString()} <span className="text-xs font-normal text-zinc-500">min</span>
          </div>
          <div className="text-[11px] text-zinc-500 mt-0.5">Avg ~1m 48s / call</div>
        </div>
      </div>
    </div>
  );
};
