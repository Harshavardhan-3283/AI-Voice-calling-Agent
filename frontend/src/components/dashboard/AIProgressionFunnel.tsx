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
    { title: 'Appointments Booked', count: appointmentsBooked, pct: '13.5%', color: 'text-blue-700', bg: 'bg-blue-50 border-blue-200' },
    { title: 'Qualified Leads', count: qualifiedLeads, pct: '22.4%', color: 'text-emerald-700', bg: 'bg-emerald-50 border-emerald-200' },
    { title: 'Callbacks Scheduled', count: callbacksScheduled, pct: '7.3%', color: 'text-amber-700', bg: 'bg-amber-50 border-amber-200' },
    { title: 'Not Interested', count: notInterested, pct: '8.9%', color: 'text-zinc-600', bg: 'bg-zinc-100 border-zinc-200' },
  ];

  return (
    <div className="bg-white border border-zinc-200/80 rounded-xl p-5 shadow-card">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2 mb-6">
        <div>
          <h3 className="text-sm font-semibold text-zinc-900 tracking-tight flex items-center gap-2">
            <Bot className="w-4 h-4 text-emerald-600" />
            AI Voice Progression & Outcomes
          </h3>
          <p className="text-xs text-zinc-500">Autonomous conversational pipeline from lead dial to outcome</p>
        </div>

        <div className="flex items-center gap-2">
          <span className="text-xs font-mono px-2.5 py-1 rounded bg-emerald-50 text-emerald-800 border border-emerald-200 font-semibold">
            100% Autonomous AI Calling
          </span>
        </div>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
        {/* Left: Progression Funnel */}
        <div className="lg:col-span-6 flex flex-col justify-between space-y-1.5 border-r border-zinc-100 pr-0 lg:pr-6">
          <div className="text-xs font-semibold text-zinc-700 uppercase tracking-wider mb-1">
            Autonomous Pipeline Funnel
          </div>

          <div className="space-y-1.5">
            {funnelMetrics.map((step, idx) => {
              const isFinal = idx >= funnelMetrics.length - 2;

              return (
                <div key={idx} className="relative">
                  <div
                    className={`p-2.5 rounded-lg border transition ${
                      isFinal
                        ? 'bg-emerald-50/50 border-emerald-200/80'
                        : 'bg-zinc-50 border-zinc-200/60'
                    }`}
                  >
                    <div className="flex items-center justify-between">
                      <div className="flex items-center gap-2">
                        <span className="text-xs font-mono font-bold text-zinc-400">0{idx + 1}</span>
                        <span className="text-xs font-medium text-zinc-900">{step.stage}</span>
                      </div>
                      <div className="flex items-center gap-2 font-mono text-xs">
                        <span className="font-bold text-zinc-950">{step.count.toLocaleString()}</span>
                        <span className="text-[10px] text-zinc-500">({step.rate})</span>
                      </div>
                    </div>
                  </div>

                  {idx < funnelMetrics.length - 1 && (
                    <div className="flex justify-center py-0.5">
                      <ArrowDown className="w-3 h-3 text-zinc-300" />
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
            <span className="text-xs font-semibold text-zinc-700 uppercase tracking-wider">
              AI Handled Call Outcomes
            </span>
            <span className="text-[11px] text-zinc-400 font-mono">1,612 Resolved Conversations</span>
          </div>

          <div className="grid grid-cols-2 gap-3">
            {outcomes.map((item, idx) => (
              <div key={idx} className={`p-3.5 rounded-xl border ${item.bg} flex flex-col justify-between`}>
                <div className="text-[11px] font-medium text-zinc-600 mb-1">{item.title}</div>
                <div className="flex items-baseline justify-between">
                  <span className={`text-xl font-bold font-mono ${item.color}`}>
                    {item.count.toLocaleString()}
                  </span>
                  <span className="text-xs font-mono text-zinc-500">{item.pct}</span>
                </div>
              </div>
            ))}
          </div>

          <div className="p-3 bg-zinc-50 rounded-xl border border-zinc-200/70 text-xs text-zinc-600 space-y-1">
            <div className="font-semibold text-zinc-900 flex items-center gap-1.5">
              <Sparkles className="w-3.5 h-3.5 text-emerald-600" />
              <span>Autonomous Resolution Standard</span>
            </div>
            <p className="text-[11px] leading-relaxed text-zinc-500">
              The AI Voice Agent handles the complete conversation, answers questions from the RAG knowledge base in Telugu, and logs structured outcomes directly.
            </p>
          </div>
        </div>
      </div>
    </div>
  );
};
