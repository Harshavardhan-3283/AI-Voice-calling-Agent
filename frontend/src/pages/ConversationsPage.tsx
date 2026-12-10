import React, { useState, useEffect } from 'react';
import {
  Search,
  MessageSquare,
  Play,
  Bot,
  User,
  Sparkles,
  Tag,
  Clock,
  Filter,
  RefreshCw,
  Languages
} from 'lucide-react';
import { CallSession } from '../types';
import { api } from '../services/api';
import {
  CallOutputBadge,
  CallStatusBadge,
  normalizeCallOutput,
  normalizeCallStatus,
} from '../components/calls/CallStatusBadge';

interface ConversationsPageProps {
  onSelectCall: (call: CallSession) => void;
}

export const ConversationsPage: React.FC<ConversationsPageProps> = ({ onSelectCall }) => {
  const [calls, setCalls] = useState<CallSession[]>([]);
  const [detailedCalls, setDetailedCalls] = useState<CallSession[]>([]);
  const [filterType, setFilterType] = useState('ALL');
  const [searchQuery, setSearchQuery] = useState('');
  const [loading, setLoading] = useState(true);

  const filters = [
    { id: 'ALL', label: 'All Conversations' },
    { id: 'Answered', label: 'Answered' },
    { id: 'Failed', label: 'Failed' },
    { id: 'Not answered', label: 'Not answered' },
    { id: 'Busy', label: 'Busy' },
    { id: 'Followup', label: 'Followup' },
    { id: 'Appointment', label: 'Appointment' },
    { id: 'Not interested', label: 'Not interested' },
  ];

  const loadConversations = () => {
    setLoading(true);
    api.getCalls({
      search: searchQuery || undefined,
      limit: 50,
    })
      .then(async (callList) => {
        const filtered =
          filterType === 'ALL'
            ? callList
            : callList.filter((c) => {
                const st = normalizeCallStatus(c.status, c.outcome, c.duration_seconds);
                const out = normalizeCallOutput(c.outcome, c.status, c.duration_seconds);
                if (filterType === 'Followup' || filterType === 'Appointment' || filterType === 'Not interested') {
                  return out === filterType;
                }
                return st === filterType;
              });
        setCalls(filtered);
        const details = await Promise.all(
          filtered.slice(0, 8).map((c) => api.getCallDetails(c.id).catch(() => c))
        );
        setDetailedCalls(details);
      })
      .catch((err) => console.error('Error fetching conversations:', err))
      .finally(() => setLoading(false));
  };

  useEffect(() => {
    loadConversations();
  }, [filterType, searchQuery]);

  const formatDuration = (sec: number) => {
    const m = Math.floor(sec / 60);
    const s = sec % 60;
    return `${m}m ${s}s`;
  };

  return (
    <div className="space-y-6 pb-12">
      {/* Header Bar */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <h2 className="text-xl font-bold text-zinc-950 tracking-tight">
            Conversation Intelligence
          </h2>
          <p className="text-xs text-zinc-600 mt-0.5">
            Search, listen, and analyze multi-turn Telugu dialogue transcripts and customer sentiments
          </p>
        </div>

        <div className="flex items-center gap-2 text-xs text-zinc-600 bg-zinc-50 border border-zinc-200 px-3 py-1.5 rounded-xl font-mono">
          <Languages className="w-3.5 h-3.5 text-zinc-500" />
          <span>Telugu (te-IN) Speech Engine</span>
        </div>
      </div>

      {/* Filter Tabs & Search Bar */}
      <div className="bg-white border border-zinc-200/80 rounded-xl p-4 shadow-card space-y-3">
        <div className="flex flex-col sm:flex-row gap-3 items-center justify-between">
          <div className="relative w-full sm:w-96">
            <Search className="w-4 h-4 text-zinc-400 absolute left-3 top-1/2 -translate-y-1/2" />
            <input
              type="text"
              placeholder="Search by Telugu text, keyword, lead name, phone, or Call ID..."
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              className="w-full pl-9 pr-4 py-2 text-xs bg-zinc-50 border border-zinc-200 rounded-lg focus:outline-none focus:border-zinc-900 focus:bg-white transition"
            />
          </div>

          <button
            onClick={loadConversations}
            className="flex items-center gap-1.5 text-xs text-zinc-600 hover:text-zinc-900 px-3 py-1.5 rounded-lg border border-zinc-200 hover:bg-zinc-50 transition ml-auto"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${loading ? 'animate-spin' : ''}`} />
            <span>Refresh</span>
          </button>
        </div>

        {/* Filters */}
        <div className="flex items-center gap-1.5 overflow-x-auto pb-1 border-t border-zinc-100 pt-3">
          {filters.map((tab) => (
            <button
              key={tab.id}
              onClick={() => setFilterType(tab.id)}
              className={`px-3 py-1.5 rounded-lg text-xs font-medium whitespace-nowrap transition ${
                filterType === tab.id
                  ? 'bg-zinc-900 text-white shadow-xs'
                  : 'bg-zinc-100 text-zinc-600 hover:text-zinc-900 hover:bg-zinc-200/80'
              }`}
            >
              {tab.label}
            </button>
          ))}
        </div>
      </div>

      {/* Conversation Cards Grid */}
      <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
        {loading ? (
          <div className="col-span-2 p-12 text-center text-zinc-400 text-xs">
            Loading conversation intelligence data...
          </div>
        ) : detailedCalls.length === 0 ? (
          <div className="col-span-2 p-12 text-center text-zinc-400 text-xs bg-white rounded-xl border border-zinc-200">
            No conversations matching this query.
          </div>
        ) : (
          detailedCalls.map((call) => {
            const snippet = (call.messages && call.messages.length > 0)
              ? call.messages.slice(0, 3)
              : [];

            return (
              <div
                key={call.id}
                onClick={() => onSelectCall(call)}
                className="bg-white border border-zinc-200/80 rounded-xl p-5 shadow-card hover:border-zinc-300 transition cursor-pointer flex flex-col justify-between group"
              >
                <div>
                  {/* Top Bar */}
                  <div className="flex items-center justify-between mb-3">
                    <div className="flex items-center gap-2.5">
                      <div className="w-8 h-8 rounded-lg bg-zinc-100 group-hover:bg-zinc-900 group-hover:text-white text-zinc-700 flex items-center justify-center transition shadow-xs">
                        <MessageSquare className="w-4 h-4" />
                      </div>
                      <div>
                        <div className="font-bold text-xs text-zinc-900 group-hover:text-black">
                          {call.lead_name || 'Lead Conversation'}
                        </div>
                        <div className="text-[11px] text-zinc-600 font-mono">
                          {call.lead_phone}
                        </div>
                      </div>
                    </div>

                    <div className="flex items-center gap-1.5">
                      <CallStatusBadge
                        status={call.status}
                        outcome={call.outcome}
                        duration_seconds={call.duration_seconds}
                        size="sm"
                      />
                      <CallOutputBadge
                        outcome={call.outcome}
                        status={call.status}
                        duration_seconds={call.duration_seconds}
                        size="sm"
                      />
                    </div>
                  </div>

                  {/* Summary Snippet */}
                  {call.intelligence && (
                    <div className="p-2.5 bg-zinc-50 rounded-lg border border-zinc-100 text-xs text-zinc-700 mb-3 leading-relaxed">
                      "{call.intelligence.summary}"
                    </div>
                  )}

                  {/* Telugu Dialogue Snippets */}
                  <div className="space-y-1.5 mb-3 bg-zinc-50/50 p-2.5 rounded-lg border border-zinc-100">
                    {snippet.map((m, idx) => (
                      <div key={idx} className="text-xs text-zinc-800 leading-snug">
                        <strong className={m.speaker === 'AI' ? 'text-emerald-800' : 'text-zinc-900'}>
                          {m.speaker === 'AI' ? '🤖 AI: ' : '👤 Lead: '}
                        </strong>
                        <span>"{m.text}"</span>
                      </div>
                    ))}
                  </div>

                  {/* Key Topics Tags */}
                  {call.intelligence?.key_topics && call.intelligence.key_topics.length > 0 && (
                    <div className="flex flex-wrap gap-1 mb-2">
                      {call.intelligence.key_topics.slice(0, 3).map((t, i) => (
                        <span key={i} className="text-[10px] px-2 py-0.5 rounded bg-zinc-100 text-zinc-600 font-medium">
                          {t}
                        </span>
                      ))}
                    </div>
                  )}
                </div>

                {/* Footer Bar */}
                <div className="pt-3 border-t border-zinc-100 flex items-center justify-between text-xs text-zinc-600 mt-2">
                  <span className="font-mono flex items-center gap-1">
                    <Clock className="w-3.5 h-3.5 text-zinc-600" />
                    {formatDuration(call.duration_seconds)}
                  </span>

                  <button
                    onClick={(e) => {
                      e.stopPropagation();
                      onSelectCall(call);
                    }}
                    className="flex items-center gap-1.5 text-xs font-semibold text-zinc-800 hover:text-black group-hover:translate-x-0.5 transition"
                  >
                    <span>Full Transcript & Audio</span>
                    <Play className="w-3 h-3 fill-current" />
                  </button>
                </div>
              </div>
            );
          })
        )}
      </div>
    </div>
  );
};
