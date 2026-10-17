import React from 'react';
import {
  UserPlus,
  PhoneCall,
  Sparkles,
  CalendarCheck,
  CheckCircle2,
  Clock
} from 'lucide-react';
import { LeadTimelineEvent } from '../../types';

interface LeadTimelineViewerProps {
  timeline: LeadTimelineEvent[];
}

export const LeadTimelineViewer: React.FC<LeadTimelineViewerProps> = ({ timeline }) => {
  const getEventIcon = (type: string, actor: string) => {
    switch (type) {
      case 'LEAD_CREATED':
        return <UserPlus className="w-3.5 h-3.5 text-zinc-700" />;
      case 'CALL_ATTEMPT':
        return <PhoneCall className="w-3.5 h-3.5 text-emerald-600" />;
      case 'QUALIFICATION':
        return <Sparkles className="w-3.5 h-3.5 text-blue-600" />;
      case 'APPOINTMENT':
        return <CalendarCheck className="w-3.5 h-3.5 text-emerald-600" />;
      default:
        return <Clock className="w-3.5 h-3.5 text-zinc-500" />;
    }
  };

  const formatDate = (iso: string) => {
    try {
      const d = new Date(iso);
      return d.toLocaleDateString('en-IN', {
        day: '2-digit',
        month: 'short',
        hour: '2-digit',
        minute: '2-digit',
      });
    } catch {
      return iso;
    }
  };

  return (
    <div className="bg-white border border-zinc-200/80 rounded-xl p-5 shadow-card space-y-4">
      <div>
        <h3 className="text-sm font-semibold text-zinc-900 tracking-tight">Lead Journey Timeline</h3>
        <p className="text-xs text-zinc-600">Chronological lifecycle across all call attempts & milestones</p>
      </div>

      <div className="relative pl-6 space-y-5 before:absolute before:left-2.5 before:top-2 before:bottom-2 before:w-[2px] before:bg-zinc-200">
        {timeline.map((event, idx) => {
          return (
            <div key={event.id || idx} className="relative group">
              {/* Dot Icon */}
              <div className="absolute -left-6 top-0.5 w-5 h-5 rounded-full bg-white border-2 border-zinc-300 group-hover:border-zinc-900 flex items-center justify-center transition shadow-xs">
                {getEventIcon(event.event_type, event.actor)}
              </div>

              {/* Event Content Box */}
              <div className="bg-zinc-50/80 hover:bg-zinc-100/70 border border-zinc-200/70 rounded-lg p-3 transition">
                <div className="flex items-center justify-between gap-2 mb-1">
                  <span className="text-xs font-semibold text-zinc-900">{event.title}</span>
                  <span className="text-[11px] font-mono text-zinc-600">{formatDate(event.timestamp)}</span>
                </div>

                <p className="text-xs text-zinc-600 leading-relaxed">{event.description}</p>

                {event.metadata && Object.keys(event.metadata).length > 0 && (
                  <div className="mt-2 pt-1.5 border-t border-zinc-200/50 flex flex-wrap gap-2 text-[11px] font-mono text-zinc-600">
                    {Object.entries(event.metadata).map(([k, v]) => (
                      <span key={k} className="bg-white px-1.5 py-0.5 rounded border border-zinc-200">
                        {k}: <strong className="text-zinc-800">{String(v)}</strong>
                      </span>
                    ))}
                  </div>
                )}
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
};
