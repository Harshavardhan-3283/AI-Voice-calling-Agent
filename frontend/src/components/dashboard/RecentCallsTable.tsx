import React from 'react';
import { Play, Eye, PhoneOutgoing, PhoneIncoming, ArrowRight } from 'lucide-react';
import { CallSession } from '../../types';
import { CallStatusBadge } from '../calls/CallStatusBadge';

interface RecentCallsTableProps {
  calls: CallSession[];
  onSelectCall: (call: CallSession) => void;
  onViewAllCalls: () => void;
}

export const RecentCallsTable: React.FC<RecentCallsTableProps> = ({
  calls,
  onSelectCall,
  onViewAllCalls,
}) => {
  const formatDuration = (sec: number) => {
    const m = Math.floor(sec / 60);
    const s = sec % 60;
    return `${m}:${s.toString().padStart(2, '0')}`;
  };

  const formatDate = (isoString: string) => {
    try {
      const date = new Date(isoString);
      return date.toLocaleDateString('en-IN', {
        day: '2-digit',
        month: 'short',
        hour: '2-digit',
        minute: '2-digit',
      });
    } catch {
      return isoString;
    }
  };

  const getOutcomeBadge = (outcome: string) => {
    switch (outcome) {
      case 'APPOINTMENT_BOOKED':
        return <span className="text-xs text-blue-700 font-medium">Appointment Booked</span>;
      case 'INTERESTED':
        return <span className="text-xs text-emerald-700 font-medium">Interested</span>;
      case 'QUALIFIED':
        return <span className="text-xs text-teal-700 font-medium">Qualified</span>;
      case 'CALLBACK_REQUESTED':
        return <span className="text-xs text-amber-700 font-medium">Callback Scheduled</span>;
      case 'NOT_INTERESTED':
        return <span className="text-xs text-zinc-500 font-medium">Not Interested</span>;
      default:
        return <span className="text-xs text-zinc-600 font-medium">{outcome}</span>;
    }
  };

  return (
    <div className="bg-white border border-zinc-200/80 rounded-xl shadow-card overflow-hidden">
      {/* Header */}
      <div className="p-5 border-b border-zinc-200/80 flex items-center justify-between">
        <div>
          <h3 className="text-sm font-semibold text-zinc-900 tracking-tight">Recent AI Handled Calls</h3>
          <p className="text-xs text-zinc-500">Autonomous voice agent calling sessions & conversation recordings</p>
        </div>
        <button
          onClick={onViewAllCalls}
          className="text-xs font-medium text-zinc-700 hover:text-zinc-950 flex items-center gap-1.5 transition"
        >
          <span>View all calls</span>
          <ArrowRight className="w-3.5 h-3.5" />
        </button>
      </div>

      {/* Table */}
      <div className="overflow-x-auto">
        <table className="w-full text-left text-xs">
          <thead className="bg-zinc-50/75 border-b border-zinc-200/80 text-zinc-500 uppercase font-semibold text-[11px] tracking-wider">
            <tr>
              <th className="py-3 px-4">Lead Name</th>
              <th className="py-3 px-4">Phone Number</th>
              <th className="py-3 px-4">Call Date & Time</th>
              <th className="py-3 px-4 text-right">Duration</th>
              <th className="py-3 px-4">Status</th>
              <th className="py-3 px-4 text-right">Action</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-zinc-100">
            {calls.slice(0, 6).map((call) => (
              <tr
                key={call.id}
                onClick={() => onSelectCall(call)}
                className="hover:bg-zinc-50/80 cursor-pointer transition group"
              >
                {/* Lead Name */}
                <td className="py-3 px-4">
                  <div className="font-semibold text-zinc-900 group-hover:text-black">
                    {call.lead_name || 'Anonymous Lead'}
                  </div>
                  <div className="text-[11px] text-zinc-400 font-mono">{call.call_code}</div>
                </td>

                {/* Phone Number */}
                <td className="py-3 px-4 font-mono text-zinc-600 whitespace-nowrap">
                  {call.lead_phone || '+91 XXXXX XXXXX'}
                </td>

                {/* Call Date & Time */}
                <td className="py-3 px-4 text-zinc-500 whitespace-nowrap">
                  {formatDate(call.started_at)}
                </td>

                {/* Duration */}
                <td className="py-3 px-4 font-mono text-zinc-700 text-right whitespace-nowrap">
                  {formatDuration(call.duration_seconds)}
                </td>

                {/* Status */}
                <td className="py-3 px-4 whitespace-nowrap">
                  <CallStatusBadge status={call.status} outcome={call.outcome} duration_seconds={call.duration_seconds} size="sm" />
                </td>

                {/* Action */}
                <td className="py-3 px-4 text-right whitespace-nowrap">
                  <div className="flex items-center justify-end gap-1.5">
                    <button
                      onClick={(e) => {
                        e.stopPropagation();
                        onSelectCall(call);
                      }}
                      className="inline-flex items-center gap-1 px-2.5 py-1 rounded-md bg-zinc-100 hover:bg-zinc-900 hover:text-white text-zinc-700 text-[11px] font-medium transition"
                      title="View call details"
                    >
                      <Eye className="w-3.5 h-3.5" />
                      <span>View Details</span>
                    </button>
                  </div>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
};
