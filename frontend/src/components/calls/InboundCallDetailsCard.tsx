import React from 'react';
import { PhoneIncoming, Phone, Calendar, Clock, Radio } from 'lucide-react';
import { CallSession } from '../../types';
import { formatCallDuration, formatDateTime } from '../../services/clientContext';

interface InboundCallDetailsCardProps {
  call: CallSession;
}

/**
 * Number Call (inbound) details — replaces AI Summary / Conversation Intelligence.
 */
export const InboundCallDetailsCard: React.FC<InboundCallDetailsCardProps> = ({ call }) => {
  return (
    <div className="bg-white border border-zinc-200/80 rounded-xl p-5 shadow-card space-y-4">
      <div className="flex items-center justify-between border-b border-zinc-100 pb-3">
        <div className="flex items-center gap-2">
          <div className="w-6 h-6 rounded-md bg-emerald-50 text-emerald-700 flex items-center justify-center">
            <PhoneIncoming className="w-3.5 h-3.5" />
          </div>
          <div>
            <h3 className="text-sm font-semibold text-zinc-900 tracking-tight">Number Call Details</h3>
            <p className="text-[11px] text-zinc-600">Inbound call answered by AI on company receiving line</p>
          </div>
        </div>
        <span className="inline-flex items-center gap-1 text-[10px] px-2.5 py-0.5 rounded-full font-semibold border bg-emerald-50 text-emerald-800 border-emerald-200">
          <Radio className="w-3 h-3" />
          Number Call
        </span>
      </div>

      <div className="grid grid-cols-2 sm:grid-cols-3 gap-3 text-xs">
        <div className="p-2.5 rounded-lg border border-zinc-100 bg-white">
          <div className="text-[11px] text-zinc-600 flex items-center gap-1 mb-1">
            <Phone className="w-3 h-3" />
            Caller Num
          </div>
          <div className="font-semibold text-zinc-900 font-mono">
            {call.lead_phone || call.lead?.phone || '—'}
          </div>
        </div>
        <div className="p-2.5 rounded-lg border border-zinc-100 bg-white">
          <div className="text-[11px] text-zinc-600 flex items-center gap-1 mb-1">
            <PhoneIncoming className="w-3 h-3" />
            Called DID
          </div>
          <div className="font-semibold text-zinc-900 font-mono">
            {call.called_number || '—'}
          </div>
        </div>
        <div className="p-2.5 rounded-lg border border-zinc-100 bg-white">
          <div className="text-[11px] text-zinc-600 flex items-center gap-1 mb-1">
            <Calendar className="w-3 h-3" />
            Call date &amp; time
          </div>
          <div className="font-semibold text-zinc-900">{formatDateTime(call.started_at)}</div>
        </div>
        <div className="p-2.5 rounded-lg border border-zinc-100 bg-white">
          <div className="text-[11px] text-zinc-600 flex items-center gap-1 mb-1">
            <Clock className="w-3 h-3" />
            Duration
          </div>
          <div className="font-semibold text-zinc-900 font-mono">
            {formatCallDuration(call.duration_seconds)}
          </div>
        </div>
        <div className="p-2.5 rounded-lg border border-zinc-100 bg-white col-span-2">
          <div className="text-[11px] text-zinc-600 mb-1">Outcome / status</div>
          <div className="font-semibold text-zinc-900">
            {call.status || call.outcome || '—'}
          </div>
        </div>
      </div>
    </div>
  );
};

export default InboundCallDetailsCard;
