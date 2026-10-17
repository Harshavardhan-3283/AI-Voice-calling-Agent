import React, { useState, useEffect } from 'react';
import { X, Phone, Mail, Building, Globe, Calendar, PhoneCall, Play } from 'lucide-react';
import { LeadTimelineData } from '../../types';
import { LeadTimelineViewer } from './LeadTimelineViewer';
import { CallStatusBadge } from '../calls/CallStatusBadge';
import { api } from '../../services/api';

interface LeadDetailDrawerProps {
  leadId: string | null;
  onClose: () => void;
  onSelectCall?: (callId: string) => void;
}

export const LeadDetailDrawer: React.FC<LeadDetailDrawerProps> = ({
  leadId,
  onClose,
  onSelectCall,
}) => {
  const [data, setData] = useState<LeadTimelineData | null>(null);
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    if (!leadId) {
      setData(null);
      return;
    }

    setLoading(true);
    api.getLeadTimeline(leadId)
      .then((res) => setData(res))
      .catch((err) => console.error('Error fetching lead timeline:', err))
      .finally(() => setLoading(false));
  }, [leadId]);

  if (!leadId) return null;

  const lead = data?.lead;

  return (
    <div className="fixed inset-0 z-50 overflow-hidden flex justify-end bg-black/40 backdrop-blur-xs transition-opacity animate-in fade-in">
      <div className="w-full max-w-2xl bg-zinc-50 h-full flex flex-col shadow-modal border-l border-zinc-200 overflow-y-auto">
        {/* Header */}
        <div className="bg-white border-b border-zinc-200 px-6 py-4 sticky top-0 z-10 flex items-center justify-between shadow-xs">
          <div>
            <div className="flex items-center gap-3">
              <h2 className="text-lg font-bold text-zinc-900 tracking-tight">
                {lead?.name || 'Lead Details'}
              </h2>
              <span className="text-xs font-mono px-2 py-0.5 rounded bg-zinc-100 text-zinc-700 font-semibold border border-zinc-200">
                {lead?.status || 'LEAD'}
              </span>
            </div>
            <div className="text-xs text-zinc-500 mt-1 flex items-center gap-3">
              <span className="font-mono">{lead?.phone}</span>
              <span>•</span>
              <span>Source: {lead?.source}</span>
            </div>
          </div>

          <button
            onClick={onClose}
            className="p-1.5 rounded-lg text-zinc-400 hover:text-zinc-700 hover:bg-zinc-100 transition"
            title="Close drawer"
          >
            <X className="w-5 h-5" />
          </button>
        </div>

        {/* Content */}
        {loading || !lead ? (
          <div className="p-8 text-center text-zinc-400 text-xs flex flex-col items-center justify-center h-64 gap-2">
            <div className="w-6 h-6 border-2 border-zinc-900 border-t-transparent rounded-full animate-spin" />
            <span>Loading lead intelligence & timeline...</span>
          </div>
        ) : (
          <div className="p-6 space-y-6">
            {/* Lead Information Card */}
            <div className="bg-white border border-zinc-200/80 rounded-xl p-5 shadow-card space-y-3">
              <h3 className="text-xs font-semibold text-zinc-700 uppercase tracking-wider">
                Lead Information
              </h3>

              <div className="grid grid-cols-2 gap-3 text-xs">
                <div className="p-2.5 bg-zinc-50 rounded-lg border border-zinc-100">
                  <span className="text-[11px] text-zinc-400 block mb-0.5">Company</span>
                  <span className="font-semibold text-zinc-900">{lead.company || 'Individual Lead'}</span>
                </div>

                <div className="p-2.5 bg-zinc-50 rounded-lg border border-zinc-100">
                  <span className="text-[11px] text-zinc-400 block mb-0.5">Email</span>
                  <span className="font-mono text-zinc-800 truncate block">{lead.email || '—'}</span>
                </div>

                <div className="p-2.5 bg-zinc-50 rounded-lg border border-zinc-100 col-span-2">
                  <span className="text-[11px] text-zinc-400 block mb-0.5">Inquired Requirement</span>
                  <span className="font-medium text-zinc-900">{lead.requirement || 'General Enquiry'}</span>
                </div>

                {lead.custom_fields && Object.keys(lead.custom_fields).length > 0 && (
                  <div className="p-2.5 bg-zinc-50 rounded-lg border border-zinc-100 col-span-2 space-y-1">
                    <span className="text-[11px] text-zinc-400 block">Custom Properties</span>
                    <div className="flex flex-wrap gap-2 pt-1 font-mono text-[11px]">
                      {Object.entries(lead.custom_fields).map(([k, v]) => (
                        <span key={k} className="bg-white px-2 py-0.5 rounded border border-zinc-200 text-zinc-700">
                          {k}: <strong>{String(v)}</strong>
                        </span>
                      ))}
                    </div>
                  </div>
                )}
              </div>
            </div>

            {/* Timeline */}
            <LeadTimelineViewer timeline={data.timeline} />
          </div>
        )}
      </div>
    </div>
  );
};
