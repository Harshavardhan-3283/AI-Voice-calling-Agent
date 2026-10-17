import React from 'react';
import { Smile, Tag, HelpCircle, AlertCircle, MessageSquare } from 'lucide-react';
import { CallOutcomeIntelligence } from '../../types';

interface ConversationIntelligenceCardProps {
  intelligence?: CallOutcomeIntelligence;
}

export const ConversationIntelligenceCard: React.FC<ConversationIntelligenceCardProps> = ({
  intelligence,
}) => {
  if (!intelligence) return null;

  const getSentimentBadge = (sentiment: string) => {
    switch (sentiment.toLowerCase()) {
      case 'positive':
        return 'bg-emerald-50 text-emerald-700 border-emerald-200';
      case 'neutral':
        return 'bg-zinc-100 text-zinc-700 border-zinc-200';
      case 'negative':
        return 'bg-rose-50 text-rose-700 border-rose-200';
      default:
        return 'bg-zinc-100 text-zinc-700 border-zinc-200';
    }
  };

  return (
    <div className="bg-white border border-zinc-200/80 rounded-xl p-5 shadow-card space-y-4">
      <div className="flex items-center justify-between border-b border-zinc-100 pb-3">
        <div>
          <h3 className="text-sm font-semibold text-zinc-900 tracking-tight">
            Conversation Intelligence
          </h3>
          <p className="text-xs text-zinc-600">Acoustic & factual sentiment signals</p>
        </div>

        <div className="flex items-center gap-2">
          <span className="text-xs text-zinc-600">Sentiment:</span>
          <span
            className={`text-xs px-2.5 py-0.5 rounded-full font-medium border ${getSentimentBadge(
              intelligence.sentiment
            )}`}
          >
            {intelligence.sentiment}
          </span>
        </div>
      </div>

      {/* Key Topics */}
      <div>
        <div className="text-xs font-semibold text-zinc-700 uppercase tracking-wider mb-2 flex items-center gap-1.5">
          <Tag className="w-3.5 h-3.5 text-zinc-600" />
          <span>Key Topics Discussed</span>
        </div>
        <div className="flex flex-wrap gap-1.5">
          {intelligence.key_topics && intelligence.key_topics.length > 0 ? (
            intelligence.key_topics.map((topic, idx) => (
              <span
                key={idx}
                className="px-2.5 py-1 rounded-md bg-zinc-100 border border-zinc-200 text-zinc-800 text-xs font-medium"
              >
                {topic}
              </span>
            ))
          ) : (
            <span className="text-xs text-zinc-600">General product inquiries</span>
          )}
        </div>
      </div>

      {/* Questions Asked by Lead */}
      {intelligence.questions_asked && intelligence.questions_asked.length > 0 && (
        <div className="pt-2 border-t border-zinc-100">
          <div className="text-xs font-semibold text-zinc-700 uppercase tracking-wider mb-2 flex items-center gap-1.5">
            <HelpCircle className="w-3.5 h-3.5 text-zinc-600" />
            <span>Questions Asked by Customer</span>
          </div>
          <ul className="space-y-1.5 text-xs text-zinc-800">
            {intelligence.questions_asked.map((q, idx) => (
              <li key={idx} className="flex items-start gap-2 p-1.5 bg-zinc-50 rounded border border-zinc-100">
                <span className="text-zinc-600 font-bold">•</span>
                <span>{q}</span>
              </li>
            ))}
          </ul>
        </div>
      )}

      {/* Objections Identified */}
      {intelligence.objections && intelligence.objections.length > 0 && (
        <div className="pt-2 border-t border-zinc-100">
          <div className="text-xs font-semibold text-zinc-700 uppercase tracking-wider mb-2 flex items-center gap-1.5">
            <AlertCircle className="w-3.5 h-3.5 text-amber-500" />
            <span>Objections Identified</span>
          </div>
          <div className="space-y-1 text-xs text-zinc-800">
            {intelligence.objections.map((obj, idx) => (
              <div key={idx} className="p-2 rounded bg-amber-50/60 border border-amber-200/60 text-amber-900">
                {obj}
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
};
