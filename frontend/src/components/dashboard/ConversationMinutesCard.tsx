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
    <div className="bg-[#fdfaf7] border border-[#e6d8ce] rounded-2xl md:rounded-3xl p-6 shadow-xs flex flex-col justify-between">
      <div>
        <div className="flex items-center justify-between mb-4">
          <div>
            <h3 className="text-sm font-bold text-[#111113] tracking-tight">Conversation Minutes</h3>
            <p className="text-xs text-[#716a65]">AI vs Customer acoustic speaking telemetry</p>
          </div>
          <div className="w-8 h-8 rounded-full bg-[#f4ebe3] flex items-center justify-center text-[#716a65]">
            <Clock className="w-4 h-4" />
          </div>
        </div>

        {/* Total Stat */}
        <div className="flex items-baseline gap-2 mb-4">
          <span className="text-2xl font-bold text-[#111113] font-mono tracking-tight">
            {totalMinutes.toLocaleString()}
          </span>
          <span className="text-xs text-[#716a65] font-medium">total minutes</span>
        </div>

        {/* Ratio Bar */}
        <div className="space-y-1.5 mb-5">
          <div className="h-3 rounded-full overflow-hidden bg-[#f4ebe3] flex gap-0.5 p-0.5 border border-[#e6d8ce]">
            <div
              style={{ width: `${aiRatio}%` }}
              className="h-full bg-emerald-500 rounded-l-full transition-all"
              title={`AI Speaking Time: ${aiRatio.toFixed(1)}%`}
            />
            <div
              style={{ width: `${customerRatio}%` }}
              className="h-full bg-[#111113] rounded-r-full transition-all"
              title={`Customer Speaking Time: ${customerRatio.toFixed(1)}%`}
            />
          </div>
          <div className="flex justify-between text-[11px] text-[#716a65] font-mono">
            <span>AI: {aiRatio.toFixed(1)}%</span>
            <span>Customer: {customerRatio.toFixed(1)}%</span>
          </div>
        </div>
      </div>

      {/* Speaking times grid */}
      <div className="grid grid-cols-2 gap-3 pt-3 border-t border-[#ede0d5]">
        <div className="p-3 rounded-2xl bg-[#e6f7ec]/60 border border-[#86efac]/60">
          <div className="flex items-center gap-1.5 text-xs text-[#166534] font-medium mb-1">
            <Bot className="w-3.5 h-3.5 text-[#166534]" />
            <span>AI Speaking</span>
          </div>
          <div className="text-base font-bold text-[#111113] font-mono">
            {aiSpeakingMinutes.toLocaleString()} <span className="text-xs font-normal text-[#716a65]">min</span>
          </div>
          <div className="text-[11px] text-[#716a65] mt-0.5">Avg ~2m 44s / call</div>
        </div>

        <div className="p-3 rounded-2xl bg-[#f4ebe3]/70 border border-[#e6d8ce]">
          <div className="flex items-center gap-1.5 text-xs text-[#111113] font-medium mb-1">
            <User className="w-3.5 h-3.5 text-[#716a65]" />
            <span>Customer Speaking</span>
          </div>
          <div className="text-base font-bold text-[#111113] font-mono">
            {customerSpeakingMinutes.toLocaleString()} <span className="text-xs font-normal text-[#716a65]">min</span>
          </div>
          <div className="text-[11px] text-[#716a65] mt-0.5">Avg ~1m 48s / call</div>
        </div>
      </div>
    </div>
  );
};
