import React from 'react';
import { Sparkles, Target, Zap, Clock, IndianRupee, ArrowRightCircle } from 'lucide-react';
import { CallOutcomeIntelligence } from '../../types';

interface AICallSummaryCardProps {
  intelligence?: CallOutcomeIntelligence;
}

export const AICallSummaryCard: React.FC<AICallSummaryCardProps> = ({ intelligence }) => {
  if (!intelligence) {
    return (
      <div className="bg-white border border-zinc-200/80 rounded-xl p-5 shadow-card text-xs text-zinc-600">
        AI intelligence processing for this conversation is in progress...
      </div>
    );
  }

  const getQualityBadge = (quality: string) => {
    switch (quality.toLowerCase()) {
      case 'high':
        return 'bg-emerald-50 text-emerald-700 border-emerald-200';
      case 'medium':
        return 'bg-amber-50 text-amber-700 border-amber-200';
      default:
        return 'bg-zinc-100 text-zinc-700 border-zinc-200';
    }
  };

  return (
    <div className="bg-white border border-zinc-200/80 rounded-xl p-5 shadow-card space-y-4">
      {/* Header */}
      <div className="flex items-center justify-between border-b border-zinc-100 pb-3">
        <div className="flex items-center gap-2">
          <div className="w-6 h-6 rounded-md bg-emerald-50 text-emerald-700 flex items-center justify-center">
            <Sparkles className="w-3.5 h-3.5" />
          </div>
          <div>
            <h3 className="text-sm font-semibold text-zinc-900 tracking-tight">AI Summary</h3>
            <p className="text-[11px] text-zinc-600">Extracted insights from Telugu conversation</p>
          </div>
        </div>

        <span
          className={`text-xs px-2.5 py-0.5 rounded-full font-medium border ${getQualityBadge(
            intelligence.lead_quality
          )}`}
        >
          {intelligence.lead_quality} Quality Lead
        </span>
      </div>

      {/* Summary Narrative */}
      <div className="p-3 bg-zinc-50 rounded-lg border border-zinc-200/60 text-xs text-zinc-800 leading-relaxed">
        "{intelligence.summary}"
      </div>

      {/* Structured Key Signals Grid */}
      <div className="grid grid-cols-2 sm:grid-cols-3 gap-3 text-xs">
        {/* Intent */}
        <div className="p-2.5 rounded-lg border border-zinc-100 bg-white">
          <div className="text-[11px] text-zinc-600 flex items-center gap-1 mb-1">
            <Target className="w-3 h-3 text-zinc-600" />
            <span>Customer Intent</span>
          </div>
          <div className="font-semibold text-zinc-900">{intelligence.customer_intent}</div>
        </div>

        {/* Requirement */}
        <div className="p-2.5 rounded-lg border border-zinc-100 bg-white">
          <div className="text-[11px] text-zinc-600 flex items-center gap-1 mb-1">
            <Zap className="w-3 h-3 text-zinc-600" />
            <span>Requirement</span>
          </div>
          <div className="font-semibold text-zinc-900 truncate" title={intelligence.requirement || 'N/A'}>
            {intelligence.requirement || 'Not specified'}
          </div>
        </div>

        {/* Budget */}
        <div className="p-2.5 rounded-lg border border-zinc-100 bg-white">
          <div className="text-[11px] text-zinc-600 flex items-center gap-1 mb-1">
            <IndianRupee className="w-3 h-3 text-zinc-600" />
            <span>Budget</span>
          </div>
          <div className="font-semibold text-zinc-900">{intelligence.budget || 'Not specified'}</div>
        </div>

        {/* Timeline */}
        <div className="p-2.5 rounded-lg border border-zinc-100 bg-white">
          <div className="text-[11px] text-zinc-600 flex items-center gap-1 mb-1">
            <Clock className="w-3 h-3 text-zinc-600" />
            <span>Timeline</span>
          </div>
          <div className="font-semibold text-zinc-900">{intelligence.timeline || 'Immediate'}</div>
        </div>

        {/* Next Action */}
        <div className="p-2.5 rounded-lg border border-zinc-100 bg-white sm:col-span-2">
          <div className="text-[11px] text-zinc-600 flex items-center gap-1 mb-1">
            <ArrowRightCircle className="w-3 h-3 text-zinc-600" />
            <span>Recommended Next Action</span>
          </div>
          <div className="font-semibold text-emerald-800">{intelligence.next_action || 'Follow-up'}</div>
        </div>
      </div>
    </div>
  );
};
