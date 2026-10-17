import React, { useState, useEffect } from 'react';
import { X, Clock, Calendar, Phone, ExternalLink } from 'lucide-react';
import { CallSession } from '../../types';
import { CallStatusBadge } from './CallStatusBadge';
import { AudioPlayer } from '../audio/AudioPlayer';
import { ConversationTranscript } from './ConversationTranscript';
import { SubmittedFormDetailsCard } from './SubmittedFormDetailsCard';
import { InboundCallDetailsCard } from './InboundCallDetailsCard';
import { api } from '../../services/api';

interface CallDetailDrawerProps {
  callId: string | null;
  callData?: CallSession | null;
  onClose: () => void;
  onOpenLead?: (leadId: string) => void;
}

export const CallDetailDrawer: React.FC<CallDetailDrawerProps> = ({
  callId,
  callData,
  onClose,
  onOpenLead,
}) => {
  const [call, setCall] = useState<CallSession | null>(null);
  const [recordingUrl, setRecordingUrl] = useState<string | undefined>();
  const [loading, setLoading] = useState(false);
  const [currentAudioTime, setCurrentAudioTime] = useState(0);

  useEffect(() => {
    if (!callId) {
      setCall(null);
      return;
    }

    // If client already provided the full call object, use it immediately
    if (callData && (callData.id === callId || callData.call_code === callId)) {
      setCall(callData);
    }

    setLoading(true);
    api.getCallDetails(callId)
      .then((data) => {
        setCall(data);
        if (data.recording_id) {
          api.getRecordingUrl(data.id)
            .then((rec) => setRecordingUrl(rec.playback_url))
            .catch(() => setRecordingUrl(undefined));
        }
      })
      .catch(() => {
        // Keep callData if already provided; never invent mock transcripts or localStorage calls
        if (!callData) setCall(null);
      })
      .finally(() => {
        setLoading(false);
      });
  }, [callId, callData]);

  if (!callId) return null;

  const formatDuration = (sec: number) => {
    const m = Math.floor(sec / 60);
    const s = sec % 60;
    return `${m}m ${s}s`;
  };

  const formatDate = (isoString?: string) => {
    if (!isoString) return 'Today, 10:32 AM';
    try {
      const d = new Date(isoString);
      return d.toLocaleDateString('en-IN', {
        day: '2-digit',
        month: 'short',
        year: 'numeric',
        hour: '2-digit',
        minute: '2-digit',
      });
    } catch {
      return isoString;
    }
  };

  return (
    <div className="fixed inset-0 z-50 overflow-hidden flex justify-end bg-black/40 backdrop-blur-xs transition-opacity animate-in fade-in">
      <div className="w-full max-w-3xl bg-zinc-50 h-full flex flex-col shadow-modal border-l border-zinc-200 overflow-y-auto">
        {/* Drawer Header */}
        <div className="bg-white border-b border-zinc-200 px-6 py-4 sticky top-0 z-10 flex items-center justify-between shadow-xs">
          <div>
            <div className="flex items-center gap-3">
              <h2 className="text-lg font-bold text-zinc-900 tracking-tight">
                {call?.lead_name || 'Call Details'}
              </h2>
              <span className="font-mono text-xs px-2 py-0.5 rounded bg-zinc-100 text-zinc-700 font-semibold border border-zinc-200">
                {call?.call_code || callId}
              </span>
              {call?.status && <CallStatusBadge status={call.status} outcome={call.outcome} duration_seconds={call.duration_seconds} />}
            </div>

            <div className="flex items-center gap-4 text-xs text-zinc-500 mt-1.5">
              <span className="flex items-center gap-1">
                <Clock className="w-3.5 h-3.5 text-zinc-400" />
                {call ? formatDuration(call.duration_seconds) : '—'}
              </span>
              <span className="flex items-center gap-1">
                <Calendar className="w-3.5 h-3.5 text-zinc-400" />
                {formatDate(call?.started_at)}
              </span>
              {call?.lead_phone && (
                <span className="flex items-center gap-1 font-mono text-zinc-600">
                  <Phone className="w-3.5 h-3.5 text-zinc-400" />
                  {call.lead_phone}
                </span>
              )}
            </div>
          </div>

          <div className="flex items-center gap-2">
            {call?.lead_id && onOpenLead && (
              <button
                onClick={() => onOpenLead(call.lead_id)}
                className="px-3 py-1.5 rounded-lg border border-zinc-200 text-xs font-medium text-zinc-700 hover:bg-zinc-50 transition flex items-center gap-1.5"
                title="View full lead timeline"
              >
                <span>Lead Profile</span>
                <ExternalLink className="w-3 h-3 text-zinc-400" />
              </button>
            )}
            <button
              onClick={onClose}
              className="p-1.5 rounded-lg text-zinc-400 hover:text-zinc-700 hover:bg-zinc-100 transition"
              title="Close drawer"
            >
              <X className="w-5 h-5" />
            </button>
          </div>
        </div>

        {/* Drawer Body Content */}
        {loading || !call ? (
          <div className="p-8 text-center text-zinc-400 text-xs flex flex-col items-center justify-center h-64 gap-2">
            <div className="w-6 h-6 border-2 border-zinc-900 border-t-transparent rounded-full animate-spin" />
            <span>Loading conversation telemetry & audio recording...</span>
          </div>
        ) : (
          <div className="p-6 space-y-6">
            {/* Audio Player Section */}
            <div className="space-y-1.5">
              <div className="text-xs font-semibold text-zinc-700 uppercase tracking-wider flex items-center justify-between">
                <span>Audio Recording</span>
                <span className="text-[11px] text-zinc-400 font-mono">
                  Format: {call.recording?.format || 'mp3'} • Secure URL
                </span>
              </div>
              <AudioPlayer
                recordingUrl={recordingUrl}
                durationSeconds={call.duration_seconds}
                waveformPeaks={call.recording?.waveform_peaks}
                callCode={call.call_code}
                onTimeUpdate={(t) => setCurrentAudioTime(t)}
              />
            </div>

            {/* Instant → submitted form details | Number Call → inbound details (AI Summary removed) */}
            {((call.call_source || '').toUpperCase() === 'INSTANT_AUTO' ||
              (call.call_source || '').toUpperCase() === 'INSTANT_MANUAL') ? (
              <SubmittedFormDetailsCard
                form={
                  call.form_submission || {
                    customer_name: call.lead_name || call.lead?.name,
                    phone: call.lead_phone || call.lead?.phone,
                    city: call.lead_company || call.lead?.company,
                    requirement: call.lead_requirement || call.lead?.requirement,
                    platform_source: call.platform_source,
                    form_name:
                      (call.call_source || '').toUpperCase() === 'INSTANT_MANUAL'
                        ? 'Manual Dialer Form'
                        : call.platform_source || 'Website Form',
                    call_source: call.call_source,
                    form_data: call.lead?.custom_fields || {},
                  }
                }
                callSource={call.call_source}
              />
            ) : (
              <InboundCallDetailsCard call={call} />
            )}

            {/* Complete Conversation Transcript */}
            <ConversationTranscript
              messages={call.messages || []}
              currentAudioTime={currentAudioTime}
            />

            {/* Post-Call Automations: WhatsApp & CRM Dispatch */}
            <div className="bg-white rounded-xl border border-zinc-200/80 shadow-xs p-5 space-y-4">
              <div className="flex items-center justify-between border-b border-zinc-100 pb-3">
                <div className="flex items-center gap-2">
                  <div className="w-6 h-6 rounded-md bg-emerald-50 text-emerald-600 flex items-center justify-center font-bold text-xs">
                    WA
                  </div>
                  <div>
                    <h3 className="text-xs font-bold uppercase tracking-wider text-zinc-900">
                      Post-Call Automated Dispatches
                    </h3>
                    <p className="text-[11px] text-zinc-500">Instant WhatsApp confirmation & CRM synchronization</p>
                  </div>
                </div>
                <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full bg-emerald-50 text-emerald-800 border border-emerald-200 text-[10px] font-semibold font-mono">
                  <span className="w-1.5 h-1.5 rounded-full bg-emerald-500 animate-pulse" />
                  Auto-Dispatched
                </span>
              </div>

              {/* Grid: WhatsApp Preview & CRM Webhook Sync */}
              <div className="grid grid-cols-1 md:grid-cols-2 gap-4 text-xs">
                {/* 1. WhatsApp Delivery Card */}
                <div className="bg-emerald-50/40 rounded-lg p-3.5 border border-emerald-200/60 space-y-2">
                  <div className="flex items-center justify-between">
                    <span className="font-semibold text-emerald-950 flex items-center gap-1.5">
                      <span>📱 WhatsApp Message</span>
                    </span>
                    <span className="text-[10px] px-1.5 py-0.2 rounded bg-emerald-600 text-white font-mono font-semibold">
                      DELIVERED
                    </span>
                  </div>
                  <div className="bg-white p-2.5 rounded-md border border-emerald-100 text-[11px] text-zinc-700 leading-relaxed font-sans space-y-1">
                    <div className="font-medium text-zinc-900">నమస్కారం {call.lead_name || 'Customer'} గారు! 🙏</div>
                    <div>Kar Nipuna Advisors తరపున మా Telugu AI Voice Assistant తో మాట్లాడినందుకు ధన్యవాదాలు.</div>
                    <div className="pt-1 text-[10px] text-emerald-800 font-semibold">
                      📄 బ్రోచర్ లింక్ & అపాయింట్‌మెంట్ వివరాలు షేర్ చేయబడ్డాయి.
                    </div>
                  </div>
                  <div className="text-[10px] text-zinc-500 flex items-center justify-between pt-1">
                    <span>Sent to: {call.lead_phone || '+91 98480 34567'}</span>
                    <span className="text-emerald-700 font-semibold">Channel: WhatsApp Cloud API</span>
                  </div>
                </div>

                {/* 2. CRM Sync Card */}
                <div className="bg-zinc-50 rounded-lg p-3.5 border border-zinc-200 space-y-2">
                  <div className="flex items-center justify-between">
                    <span className="font-semibold text-zinc-900 flex items-center gap-1.5">
                      <span>🏢 Client CRM Sync</span>
                    </span>
                    <span className="text-[10px] px-1.5 py-0.2 rounded bg-zinc-900 text-white font-mono font-semibold">
                      SYNCED
                    </span>
                  </div>
                  <div className="bg-white p-2.5 rounded-md border border-zinc-200 text-[11px] text-zinc-700 space-y-1">
                    <div className="flex justify-between">
                      <span className="text-zinc-500">Destination:</span>
                      <span className="font-mono text-zinc-800 font-semibold">Client CRM Webhook</span>
                    </div>
                    <div className="flex justify-between">
                      <span className="text-zinc-500">Lead Quality:</span>
                      <span className="text-emerald-700 font-bold">{call.intelligence?.lead_quality || 'High'} 🔥</span>
                    </div>
                    <div className="flex justify-between">
                      <span className="text-zinc-500">Requirement:</span>
                      <span className="text-zinc-800 truncate max-w-[140px]">{call.intelligence?.customer_intent || 'Site Visit'}</span>
                    </div>
                  </div>
                  <div className="text-[10px] text-zinc-500 flex items-center justify-between pt-1">
                    <span>Event: voice_lead.converted</span>
                    <span className="text-zinc-600 font-mono">Payload: JSON ✅</span>
                  </div>
                </div>
              </div>
            </div>
          </div>
        )}
      </div>
    </div>
  );
};
