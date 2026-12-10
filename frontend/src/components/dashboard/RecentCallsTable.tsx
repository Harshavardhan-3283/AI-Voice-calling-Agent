import React from 'react';
import { Play, Eye, PhoneOutgoing, PhoneIncoming, ArrowRight } from 'lucide-react';
import { CallSession } from '../../types';
import { CallOutputBadge, CallStatusBadge } from '../calls/CallStatusBadge';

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

  return (
    <div className="bg-[#fdfaf7] border border-[#e6d8ce] rounded-2xl md:rounded-3xl shadow-xs overflow-hidden">
      {/* Header */}
      <div className="p-5 border-b border-[#e6d8ce] flex items-center justify-between">
        <div>
          <h3 className="text-sm font-bold text-[#111113] tracking-tight">Recent AI Handled Calls</h3>
          <p className="text-xs text-[#716a65]">Autonomous voice agent calling sessions & conversation recordings</p>
        </div>
        <button
          onClick={onViewAllCalls}
          className="text-xs font-semibold text-[#111113] hover:text-[#be185d] flex items-center gap-1.5 transition"
        >
          <span>View all calls</span>
          <ArrowRight className="w-3.5 h-3.5" />
        </button>
      </div>

      {/* Table */}
      <div className="overflow-x-auto">
        <table className="w-full text-left text-xs">
          <thead className="bg-[#f7efe8]/70 border-b border-[#e6d8ce] text-[#716a65] uppercase font-semibold text-[11px] tracking-wider">
            <tr>
              <th className="py-3 px-4">Lead Name</th>
              <th className="py-3 px-4">Phone Number</th>
              <th className="py-3 px-4">Call Date & Time</th>
              <th className="py-3 px-4 text-right">Duration</th>
              <th className="py-3 px-4">Status</th>
              <th className="py-3 px-4">Output</th>
              <th className="py-3 px-4 text-right">Action</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-[#ede0d5]/60">
            {calls.slice(0, 6).map((call) => (
              <tr
                key={call.id}
                onClick={() => onSelectCall(call)}
                className="hover:bg-[#f9f3ee]/80 cursor-pointer transition group"
              >
                {/* Lead Name */}
                <td className="py-3 px-4">
                  <div className="font-semibold text-[#111113] group-hover:text-black">
                    {call.lead_name || 'Anonymous Lead'}
                  </div>
                </td>

                {/* Phone Number */}
                <td className="py-3 px-4 font-mono text-[#716a65] whitespace-nowrap">
                  {call.lead_phone || '+91 XXXXX XXXXX'}
                </td>

                {/* Call Date & Time */}
                <td className="py-3 px-4 text-[#716a65] whitespace-nowrap">
                  {formatDate(call.started_at)}
                </td>

                {/* Duration */}
                <td className="py-3 px-4 font-mono text-[#111113] text-right whitespace-nowrap font-medium">
                  {formatDuration(call.duration_seconds)}
                </td>

                {/* Status */}
                <td className="py-3 px-4 whitespace-nowrap">
                  <CallStatusBadge status={call.status} outcome={call.outcome} duration_seconds={call.duration_seconds} size="sm" />
                </td>

                {/* Output */}
                <td className="py-3 px-4 whitespace-nowrap">
                  <CallOutputBadge
                    outcome={call.outcome}
                    status={call.status}
                    duration_seconds={call.duration_seconds}
                    size="sm"
                  />
                </td>

                {/* Action */}
                <td className="py-3 px-4 text-right whitespace-nowrap">
                  <div className="flex items-center justify-end gap-1.5">
                    <button
                      onClick={(e) => {
                        e.stopPropagation();
                        onSelectCall(call);
                      }}
                      className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full bg-[#f4ebe3] hover:bg-[#111113] hover:text-white text-[#111113] text-[11px] font-medium transition shadow-2xs"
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
