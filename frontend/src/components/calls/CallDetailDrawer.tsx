import React, { useState, useEffect, useRef } from 'react';
import {
  X,
  Clock,
  Calendar,
  Phone,
  ExternalLink,
  MessageSquare,
  PhoneCall,
} from 'lucide-react';
import { CallSession, CallRetryHistoryItem } from '../../types';
import { CallOutputBadge, CallStatusBadge, normalizeCallStatus } from './CallStatusBadge';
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
  onSelectCall?: (callId: string) => void;
}

function attemptDateParts(isoString?: string): { date: string; time: string } {
  if (!isoString) return { date: '—', time: '—' };
  try {
    const d = new Date(isoString);
    return {
      date: d.toLocaleDateString('en-IN', {
        day: '2-digit',
        month: 'short',
        year: 'numeric',
      }),
      time: d.toLocaleTimeString('en-IN', {
        hour: '2-digit',
        minute: '2-digit',
        hour12: true,
      }),
    };
  } catch {
    return { date: isoString, time: '—' };
  }
}

export const CallDetailDrawer: React.FC<CallDetailDrawerProps> = ({
  callId,
  callData,
  onClose,
  onOpenLead,
  onSelectCall,
}) => {
  const [activeCallId, setActiveCallId] = useState<string | null>(callId);
  const [call, setCall] = useState<CallSession | null>(null);
  const [recordingUrl, setRecordingUrl] = useState<string | undefined>();
  const [loading, setLoading] = useState(false);
  const [currentAudioTime, setCurrentAudioTime] = useState(0);
  const [reconnecting, setReconnecting] = useState(false);
  const objectUrlRef = useRef<string | null>(null);
  const loadedRecordingCallIdRef = useRef<string | null>(null);

  useEffect(() => {
    setActiveCallId(callId);
  }, [callId]);

  useEffect(() => {
    let cancelled = false;
    let timer: number | undefined;
    let failures = 0;
    let recordingTries = 0;

    const isFinal = (status?: string) =>
      ['completed', 'failed', 'busy', 'no-answer', 'no_answer', 'blocked', 'cancelled'].includes((status || '').toLowerCase());
    const hasRecording = (data: CallSession) => Boolean(
      data.recording_id
      || (data.voice_snapshot?.recording as { available?: boolean } | undefined)?.available
      || (data.voice_call_id && (data.duration_seconds || 0) > 0)
    );
    const loadRecording = async (data: CallSession) => {
      if (!hasRecording(data)) return;
      if (loadedRecordingCallIdRef.current === data.id && recordingUrl) return;
      try {
        const recording = await api.getRecordingPlaybackUrl(data.id);
        if (cancelled) {
          if (recording.revokeWhenDone) URL.revokeObjectURL(recording.url);
          return;
        }
        if (objectUrlRef.current) URL.revokeObjectURL(objectUrlRef.current);
        objectUrlRef.current = recording.revokeWhenDone ? recording.url : null;
        loadedRecordingCallIdRef.current = data.id;
        setRecordingUrl(recording.url);
      } catch {
        if (!cancelled) {
          loadedRecordingCallIdRef.current = null;
          setRecordingUrl(undefined);
        }
      }
    };
    // Poll until the call reaches a final status so live calls update in place
    const refresh = async (initial = false) => {
      if (!activeCallId) return;
      if (initial) setLoading(true);
      try {
        const data = await api.getCallDetails(activeCallId);
        if (cancelled) return;
        failures = 0;
        setReconnecting(false);
        setCall(data);
        await loadRecording(data);
        const waitingForFile = hasRecording(data) && loadedRecordingCallIdRef.current !== data.id;
        if (!isFinal(data.status) || (waitingForFile && recordingTries < 4)) {
          if (isFinal(data.status)) recordingTries += 1;
          timer = window.setTimeout(() => void refresh(), 2000);
        }
      } catch {
        if (!cancelled) {
          failures += 1;
          setReconnecting(failures >= 3);
          timer = window.setTimeout(() => void refresh(), failures >= 3 ? 5000 : 2000);
        }
      } finally {
        if (!cancelled && initial) setLoading(false);
      }
    };

    if (!activeCallId) {
      setCall(null);
      setRecordingUrl(undefined);
      loadedRecordingCallIdRef.current = null;
      if (objectUrlRef.current) {
        URL.revokeObjectURL(objectUrlRef.current);
        objectUrlRef.current = null;
      }
      return () => undefined;
    }

    // Reset recording and state whenever the selected call changes
    if (loadedRecordingCallIdRef.current !== activeCallId) {
      setRecordingUrl(undefined);
      loadedRecordingCallIdRef.current = null;
      if (objectUrlRef.current) {
        URL.revokeObjectURL(objectUrlRef.current);
        objectUrlRef.current = null;
      }
    }
    // If client already provided the full call object for the active call, use it immediately
    if (callData && (callData.id === activeCallId || callData.call_code === activeCallId)) {
      setCall(callData);
    } else {
      setCall(null);
    }
    void refresh(true);
    return () => {
      cancelled = true;
      if (timer) window.clearTimeout(timer);
    };
  }, [activeCallId, callData?.id]);

  useEffect(() => () => {
    if (objectUrlRef.current) URL.revokeObjectURL(objectUrlRef.current);
  }, []);

  if (!callId) return null;

  const formatDuration = (sec: number) => {
    const m = Math.floor(sec / 60);
    const s = sec % 60;
    return `${m}m ${s}s`;
  };

  const formatDate = (isoString?: string) => {
    if (!isoString) return '—';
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
      <div className="w-full max-w-3xl bg-[#fbf7f4] h-full flex flex-col shadow-2xl border-l border-[#e6d8ce] overflow-y-auto">
        {/* Drawer Header */}
        <div className="bg-[#fdfaf7] border-b border-[#e6d8ce] px-6 py-4 sticky top-0 z-10 flex items-center justify-between shadow-xs">
          <div>
            <div className="flex items-center gap-3">
              <h2 className="text-lg font-bold text-[#111113] tracking-tight">
                {call?.lead_name || 'Call Details'}
              </h2>
              {call?.status && (
                <div className="flex items-center gap-2">
                  <CallStatusBadge status={call.status} outcome={call.outcome} duration_seconds={call.duration_seconds} />
                  <CallOutputBadge
                    outcome={call.outcome}
                    status={call.status}
                    duration_seconds={call.duration_seconds}
                  />
                </div>
              )}
            </div>

            <div className="flex items-center gap-4 text-xs text-[#716a65] mt-1.5">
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
                className="px-3.5 py-1.5 rounded-full border border-[#e6d8ce] bg-[#f4ebe3] text-xs font-semibold text-[#111113] hover:bg-[#111113] hover:text-white transition flex items-center gap-1.5 shadow-2xs"
                title="View full lead timeline"
              >
                <span>Lead Profile</span>
                <ExternalLink className="w-3 h-3 text-zinc-400" />
              </button>
            )}
            <button
              onClick={onClose}
              className="p-1.5 rounded-full text-[#716a65] hover:text-[#111113] hover:bg-[#f4ebe3] transition cursor-pointer"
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
              <div className="text-xs font-semibold text-[#111113] uppercase tracking-wider">
                Audio Recording
              </div>
              {recordingUrl ? (
                <AudioPlayer
                  recordingUrl={recordingUrl}
                  durationSeconds={call.duration_seconds}
                  waveformPeaks={call.recording?.waveform_peaks}
                  callCode={call.call_code}
                  onTimeUpdate={(t) => setCurrentAudioTime(t)}
                />
              ) : (
                <p className="rounded-2xl border border-[#e6d8ce] bg-[#fdfaf7] p-4 text-xs text-[#716a65]">No recording for this call.</p>
              )}
            </div>

            {reconnecting && <p className="text-xs text-amber-700" role="status">Reconnecting to the live call…</p>}

            {/* 2. Conversation */}
            <ConversationTranscript
              messages={call.messages || []}
              currentAudioTime={currentAudioTime}
            />

            {/* 3. Submitted Form Details (or inbound details for number calls) */}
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

            {/* 4. Call Attempts — date, time, status only */}
            {(() => {
              const history = (call.retry_history || []) as CallRetryHistoryItem[];
              const attempts: CallRetryHistoryItem[] =
                history.length > 0
                  ? [...history].sort(
                      (a, b) => Number(a.retry_attempt || 0) - Number(b.retry_attempt || 0)
                    )
                  : [
                      {
                        call_id: call.id,
                        call_code: call.call_code,
                        started_at: call.started_at,
                        status: call.status,
                        outcome: call.outcome,
                        duration_seconds: call.duration_seconds || 0,
                        retry_attempt: call.retry_attempt || 0,
                      },
                    ];

              return (
                <div className="bg-[#fdfaf7] rounded-2xl md:rounded-3xl border border-[#e6d8ce] shadow-xs overflow-hidden">
                  <div className="px-4 py-3 border-b border-[#ede0d5] flex items-center justify-between">
                    <div className="flex items-center gap-2">
                      <div className="w-7 h-7 rounded-lg bg-zinc-100 text-[#111113] flex items-center justify-center">
                        <PhoneCall className="w-3.5 h-3.5" />
                      </div>
                      <div>
                        <h3 className="text-xs font-bold text-zinc-900 tracking-tight">
                          Call Attempts
                        </h3>
                        <p className="text-[11px] text-[#716a65]">
                          {attempts.length === 1 && (call.retry_attempt || 0) > 0
                            ? `Attempt ${(call.retry_attempt || 0) + 1} (earlier unanswered attempts replaced)`
                            : attempts.length === 1
                            ? '1 attempt'
                            : `${attempts.length} attempts`}
                        </p>
                      </div>
                    </div>
                  </div>

                  <div className="overflow-x-auto">
                    <table className="w-full text-xs text-left">
                      <thead className="bg-zinc-50 border-b border-[#ede0d5] text-[11px] font-semibold text-[#716a65] uppercase tracking-wider">
                        <tr>
                          <th className="px-4 py-2.5 font-semibold">Attempt</th>
                          <th className="px-4 py-2.5 font-semibold">Date</th>
                          <th className="px-4 py-2.5 font-semibold">Time</th>
                          <th className="px-4 py-2.5 font-semibold">Status</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-[#ede0d5]/60">
                        {attempts.map((attempt) => {
                          const attemptId = attempt.call_id || attempt.id || attempt.call_code;
                          const isCurrent =
                            attemptId === activeCallId ||
                            attempt.call_code === activeCallId ||
                            attemptId === call.id;
                          const { date, time } = attemptDateParts(attempt.started_at);
                          const n = Number(attempt.retry_attempt || 0);

                          return (
                            <tr
                              key={attemptId || `${attempt.call_code}-${n}`}
                              className={`transition ${
                                isCurrent ? 'bg-zinc-50' : 'hover:bg-zinc-50/80'
                              } ${onSelectCall && attemptId && !isCurrent ? 'cursor-pointer' : ''}`}
                              onClick={() => {
                                if (!onSelectCall || !attemptId || isCurrent) return;
                                setActiveCallId(attemptId);
                                onSelectCall(attemptId);
                              }}
                            >
                              <td className="px-4 py-2.5 font-medium text-zinc-800 whitespace-nowrap">
                                Attempt {n + 1}
                              </td>
                              <td className="px-4 py-2.5 text-[#111113] whitespace-nowrap">{date}</td>
                              <td className="px-4 py-2.5 text-[#111113] whitespace-nowrap font-mono text-[11px]">
                                {time}
                              </td>
                              <td className="px-4 py-2.5">
                                <CallStatusBadge
                                  status={attempt.status}
                                  outcome={attempt.outcome}
                                  duration_seconds={attempt.duration_seconds}
                                />
                              </td>
                            </tr>
                          );
                        })}
                      </tbody>
                    </table>
                  </div>
                </div>
              );
            })()}

            {/* WhatsApp follow-up message (real dispatch status only) */}
            {(() => {
              const wa = call.whatsapp_dispatch;
              if (!wa) return null;

              const leadPhone =
                wa.to_phone || call.lead_phone || call.lead?.phone || call.called_number || '—';
              const statusUpper = (wa.status || 'NOT_SENT').toUpperCase();
              const isSent = Boolean(wa.sent);
              const badgeCls = isSent
                ? 'bg-emerald-50 text-emerald-700 border-emerald-200'
                : statusUpper === 'FAILED'
                  ? 'bg-rose-50 text-rose-700 border-rose-200'
                  : statusUpper === 'QUEUED' || statusUpper === 'PENDING'
                    ? 'bg-blue-50 text-blue-700 border-blue-200'
                    : 'bg-zinc-100 text-zinc-600 border-zinc-200';
              const statusLabel =
                statusUpper === 'DELIVERED'
                  ? 'Delivered'
                  : statusUpper === 'READ'
                    ? 'Read'
                    : statusUpper === 'SENT'
                      ? 'Sent'
                      : statusUpper === 'FAILED'
                        ? 'Failed'
                        : statusUpper === 'QUEUED' || statusUpper === 'PENDING'
                          ? 'Queued'
                          : 'Not Sent';

              return (
                <div className="bg-white rounded-xl border border-zinc-200/80 shadow-xs p-5 space-y-3">
                  <div className="flex items-center justify-between gap-2 border-b border-[#ede0d5] pb-3">
                    <div className="flex items-center gap-2.5">
                      <div className="w-7 h-7 rounded-lg bg-emerald-50 text-emerald-600 flex items-center justify-center">
                        <MessageSquare className="w-4 h-4" />
                      </div>
                      <h3 className="text-xs font-bold text-zinc-900 tracking-tight">WhatsApp</h3>
                    </div>
                    <span className={`px-2 py-0.5 rounded-full text-[10px] font-semibold border ${badgeCls}`}>
                      {statusLabel}
                    </span>
                  </div>

                  {wa.message_text ? (
                    <div className="rounded-xl border border-zinc-100 bg-zinc-50/60 p-3.5 text-xs text-zinc-800 leading-relaxed whitespace-pre-line">
                      {wa.message_text}
                    </div>
                  ) : (
                    <p className="text-xs text-[#716a65]">
                      {wa.error_detail || 'No WhatsApp follow-up message was sent for this call.'}
                    </p>
                  )}

                  {wa.message_text && wa.error_detail && (
                    <p className="text-[11px] text-rose-600">{wa.error_detail}</p>
                  )}

                  {leadPhone && leadPhone !== '—' && (
                    <p className="text-[11px] text-[#716a65] font-mono">{leadPhone}</p>
                  )}
                </div>
              );
            })()}

          </div>
        )}
      </div>
    </div>
  );
};
