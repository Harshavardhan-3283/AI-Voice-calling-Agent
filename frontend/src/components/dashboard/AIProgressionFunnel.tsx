import React from 'react';
import { ArrowDown, Bot, CheckCircle2, Target, CalendarCheck, PhoneCall, Sparkles } from 'lucide-react';

interface FunnelStep {
  stage: string;
  count: number;
  rate: string;
}

interface AIProgressionFunnelProps {
  funnelMetrics: FunnelStep[];
  appointmentsBooked: number;
  qualifiedLeads: number;
  callbacksScheduled: number;
  notInterested: number;
}

export const AIProgressionFunnel: React.FC<AIProgressionFunnelProps> = ({
  funnelMetrics,
  appointmentsBooked,
  qualifiedLeads,
  callbacksScheduled,
  notInterested,
}) => {
  const outcomes = [
    { title: 'Appointments Booked', count: appointmentsBooked, pct: '13.5%', color: 'text-[#1e5a87]', bg: 'bg-[#cbe6f7]/50 border-[#89c6ef]' },
    { title: 'Qualified Leads', count: qualifiedLeads, pct: '22.4%', color: 'text-[#166534]', bg: 'bg-[#dcfce7]/70 border-[#86efac]' },
    { title: 'Callbacks Scheduled', count: callbacksScheduled, pct: '7.3%', color: 'text-[#855800]', bg: 'bg-[#fde9a8]/60 border-[#f7d070]' },
    { title: 'Not Interested', count: notInterested, pct: '8.9%', color: 'text-[#716a65]', bg: 'bg-[#f4ebe3] border-[#e6d8ce]' },
  ];

  return (
    <div className="bg-[#fdfaf7] border border-[#e6d8ce] rounded-2xl md:rounded-3xl p-6 shadow-xs">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2 mb-6">
        <div>
          <h3 className="text-sm font-bold text-[#111113] tracking-tight flex items-center gap-2">
            <Bot className="w-4 h-4 text-emerald-600" />
            AI Voice Progression & Outcomes
          </h3>
          <p className="text-xs text-[#716a65]">Autonomous conversational pipeline from lead dial to outcome</p>
        </div>

        <div className="flex items-center gap-2">
          <span className="text-xs font-semibold px-3 py-1 rounded-full bg-[#dcfce7] text-[#166534] border border-[#86efac]/80">
            100% Autonomous AI Calling
          </span>
        </div>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
        {/* Left: Progression Funnel */}
        <div className="lg:col-span-6 flex flex-col justify-between space-y-1.5 border-r border-[#ede0d5] pr-0 lg:pr-6">
          <div className="text-xs font-semibold text-[#716a65] uppercase tracking-wider mb-1">
            Autonomous Pipeline Funnel
          </div>

          <div className="space-y-1.5">
            {funnelMetrics.map((step, idx) => {
              const isFinal = idx >= funnelMetrics.length - 2;

              return (
                <div key={idx} className="relative">
                  <div
                    className={`p-2.5 rounded-xl border transition ${
                      isFinal
                        ? 'bg-[#e6f7ec]/70 border-[#86efac]/70'
                        : 'bg-[#f4ebe3]/60 border-[#e6d8ce]'
                    }`}
                  >
                    <div className="flex items-center justify-between">
                      <div className="flex items-center gap-2">
                        <span className="text-xs font-mono font-bold text-[#716a65]">0{idx + 1}</span>
                        <span className="text-xs font-semibold text-[#111113]">{step.stage}</span>
                      </div>
                      <div className="flex items-center gap-2 font-mono text-xs">
                        <span className="font-bold text-[#111113]">{step.count.toLocaleString()}</span>
                        <span className="text-[10px] text-[#716a65]">({step.rate})</span>
                      </div>
                    </div>
                  </div>

                  {idx < funnelMetrics.length - 1 && (
                    <div className="flex justify-center py-0.5">
                      <ArrowDown className="w-3 h-3 text-[#d1c7bd]" />
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        </div>

        {/* Right: AI Call Outcomes */}
        <div className="lg:col-span-6 space-y-4">
          <div className="flex items-center justify-between">
            <span className="text-xs font-semibold text-[#716a65] uppercase tracking-wider">
              AI Handled Call Outcomes
            </span>
            <span className="text-[11px] text-[#716a65] font-mono">1,612 Resolved Conversations</span>
          </div>

          <div className="grid grid-cols-2 gap-3">
            {outcomes.map((item, idx) => (
              <div key={idx} className={`p-3.5 rounded-2xl border ${item.bg} flex flex-col justify-between shadow-2xs`}>
                <div className="text-[11px] font-semibold text-[#716a65] mb-1">{item.title}</div>
                <div className="flex items-baseline justify-between">
                  <span className={`text-xl font-bold font-mono ${item.color}`}>
                    {item.count.toLocaleString()}
                  </span>
                  <span className="text-xs font-mono text-[#716a65]">{item.pct}</span>
                </div>
              </div>
            ))}
          </div>

          <div className="p-3.5 bg-[#f4ebe3]/50 rounded-2xl border border-[#e6d8ce] text-xs text-[#716a65] space-y-1">
            <div className="font-bold text-[#111113] flex items-center gap-1.5">
              <Sparkles className="w-3.5 h-3.5 text-emerald-600" />
              <span>Autonomous Resolution Standard</span>
            </div>
            <p className="text-[11px] leading-relaxed text-[#716a65]">
              The AI Voice Agent handles the complete conversation, answers questions from the RAG knowledge base in Telugu, and logs structured outcomes directly.
            </p>
          </div>
        </div>
      </div>
    </div>
  );
};
