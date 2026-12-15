import React, { useState, useEffect, useRef } from 'react';
import {
  X,
  Clock,
  Calendar,
  Phone,
  ExternalLink,
  PhoneCall,
  Eye,
} from 'lucide-react';
import { CallSession, CallRetryHistoryItem } from '../../types';
import { CallOutputBadge, CallStatusBadge } from './CallStatusBadge';
import { AudioPlayer } from '../audio/AudioPlayer';
import { ConversationTranscript } from './ConversationTranscript';
import { SubmittedFormDetailsCard } from './SubmittedFormDetailsCard';
import { InboundCallDetailsCard } from './InboundCallDetailsCard';
import { api } from '../../services/api';
import { callAttemptSequence } from '../../services/clientContext';

export const ATTEMPT_DEFAULT_EVENT = 'instant-attempt-default';
export const CALL_RECORD_UPDATED_EVENT = 'call-record-updated';

export interface CallRecordUpdate {
  id: string;
  status?: string;
  outcome?: string | null;
  duration_seconds?: number;
  retry_status?: string | null;
}

export interface AttemptDefaultDetail {
  callId: string;
  status?: string;
  outcome?: string;
  duration_seconds?: number;
  started_at?: string;
  chainIds?: string[];
}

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
  const [pinnedAttemptId, setPinnedAttemptId] = useState<string | null>(callId);
  const [call, setCall] = useState<CallSession | null>(null);
  const [recordingUrl, setRecordingUrl] = useState<string | undefined>();
  const [loading, setLoading] = useState(false);
  const [currentAudioTime, setCurrentAudioTime] = useState(0);
  const [reconnecting, setReconnecting] = useState(false);
  const objectUrlRef = useRef<string | null>(null);
  const loadedRecordingCallIdRef = useRef<string | null>(null);
  const callRef = useRef<CallSession | null>(null);
  const scrollerRef = useRef<HTMLDivElement>(null);
  callRef.current = call;

  useEffect(() => {
    setActiveCallId(callId);
    setPinnedAttemptId(callId);
  }, [callId]);

  useEffect(() => {
    scrollerRef.current?.scrollTo({ top: 0 });
  }, [activeCallId]);

  useEffect(() => {
    let cancelled = false;
    let timer: number | undefined;
    let failures = 0;
    let recordingTries = 0;

    const isFinal = (status?: string) =>
      ['completed', 'failed', 'busy', 'no-answer', 'no_answer', 'blocked', 'cancelled'].includes((status || '').toLowerCase());
    const hasRecording = (data: CallSession) => {
      const snap = data.voice_snapshot
      const rec = snap?.recording as { available?: boolean } | null | undefined
      if (data.recording_id || rec?.available === true) return true
      // A saved snapshot that does not mark a file means there is no audio to fetch.
      if (snap && rec?.available !== true) return false
      return false
    }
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
        window.dispatchEvent(new CustomEvent<CallRecordUpdate>(CALL_RECORD_UPDATED_EVENT, {
          detail: {
            id: data.id,
            status: data.status,
            outcome: data.outcome,
            duration_seconds: data.duration_seconds,
            retry_status: data.retry_status,
          },
        }));
        await loadRecording(data);
        const waitingForFile = hasRecording(data) && loadedRecordingCallIdRef.current !== data.id;
        if (!isFinal(data.status) || (waitingForFile && recordingTries < 1)) {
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
    // Keep the open attempt list in place while another attempt's audio and transcript load.
    const matchesActive = (item?: { id?: string; call_code?: string; status?: string } | null) =>
      Boolean(item && item.status && (item.id === activeCallId || item.call_code === activeCallId));
    if (matchesActive(callData)) {
      setCall(callData || null);
    } else if (!callRef.current) {
      setCall(null);
    }
    void refresh(!callRef.current);
    return () => {
      cancelled = true;
      if (timer) window.clearTimeout(timer);
    };
  }, [activeCallId, callData?.id]);

  useEffect(() => () => {
    if (objectUrlRef.current) URL.revokeObjectURL(objectUrlRef.current);
  }, []);

  if (!callId) return null;

  const panelReady = Boolean(call && (call.id === activeCallId || call.call_code === activeCallId));

  const pinAttempt = (attempt: CallRetryHistoryItem, attemptId: string, chainIds: string[]) => {
    setPinnedAttemptId(attemptId);
    setActiveCallId(attemptId);
    const detail: AttemptDefaultDetail = {
      callId: attemptId,
      status: attempt.status,
      outcome: attempt.outcome,
      duration_seconds: attempt.duration_seconds,
      started_at: attempt.started_at,
      chainIds,
    };
    window.dispatchEvent(new CustomEvent(ATTEMPT_DEFAULT_EVENT, { detail }));
  };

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
      <div ref={scrollerRef} className="w-full max-w-3xl bg-[#fbf7f4] h-full flex flex-col shadow-2xl border-l border-[#e6d8ce] overflow-y-auto">
        {/* Drawer Header */}
        <div className="bg-[#fdfaf7] border-b border-[#e6d8ce] px-6 py-4 sticky top-0 z-10 flex items-center justify-between shadow-xs">
          <div>
            <div className="flex items-center gap-3">
              <h2 className="text-lg font-bold text-[#111113] tracking-tight">
                {call?.lead_name || 'Call Details'}
              </h2>
              {panelReady && call?.status && (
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
                {panelReady && call ? formatDuration(call.duration_seconds) : '—'}
              </span>
              <span className="flex items-center gap-1">
                <Calendar className="w-3.5 h-3.5 text-zinc-400" />
                {panelReady ? formatDate(call?.started_at) : '—'}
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
              {panelReady && recordingUrl ? (
                <AudioPlayer
                  recordingUrl={recordingUrl}
                  durationSeconds={call?.duration_seconds || 0}
                  waveformPeaks={call?.recording?.waveform_peaks}
                  callCode={call?.call_code}
                  onTimeUpdate={(t) => setCurrentAudioTime(t)}
                />
              ) : panelReady ? (
                <p className="rounded-2xl border border-[#e6d8ce] bg-[#fdfaf7] p-4 text-xs text-[#716a65]">
                  {(call?.voice_snapshot?.recording as { available?: boolean } | undefined)?.available
                    ? 'The recording is saved. Refresh this call to play it.'
                    : 'No recording for this call.'}
                </p>
              ) : (
                <p className="rounded-2xl border border-[#e6d8ce] bg-[#fdfaf7] p-4 text-xs text-[#716a65]">Loading this attempt…</p>
              )}
            </div>

            {reconnecting && <p className="text-xs text-amber-700" role="status">Reconnecting to the live call…</p>}

            {/* 2. Conversation */}
            {panelReady ? (
              <ConversationTranscript
                messages={call?.messages || []}
                currentAudioTime={currentAudioTime}
              />
            ) : (
              <p className="text-xs text-[#716a65]">Loading this attempt…</p>
            )}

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
              const attempts: CallRetryHistoryItem[] = (
                history.length > 0
                  ? [...history]
                  : [
                      {
                        call_id: call.id,
                        call_code: call.call_code,
                        started_at: call.started_at,
                        status: call.status,
                        outcome: call.outcome,
                        duration_seconds: call.duration_seconds || 0,
                        retry_attempt: 0,
                      },
                    ]
              ).sort(
                (a, b) =>
                  callAttemptSequence(a.call_id || a.id, a.started_at) -
                  callAttemptSequence(b.call_id || b.id, b.started_at)
              );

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
                          {attempts.length === 1 ? '1 attempt' : `${attempts.length} attempts`}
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
                          <th className="px-4 py-2.5 font-semibold">Output</th>
                          <th className="px-4 py-2.5 font-semibold">Default</th>
                          <th className="px-4 py-2.5 font-semibold"></th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-[#ede0d5]/60">
                        {attempts.map((attempt, index) => {
                          const chainIds = attempts
                            .map((item) => item.call_id || item.id)
                            .filter((id): id is string => Boolean(id));
                          const attemptId = attempt.call_id || attempt.id || attempt.call_code;
                          const isOnScreen =
                            attemptId === activeCallId || attempt.call_code === activeCallId;
                          const isDefault =
                            attemptId === pinnedAttemptId || attempt.call_code === pinnedAttemptId;
                          const { date, time } = attemptDateParts(attempt.started_at);
                          const n = index;

                          return (
                            <tr
                              key={attemptId || `${attempt.call_code}-${n}`}
                              className={`transition ${isOnScreen ? 'bg-zinc-50' : ''}`}
                            >
                              <td className="px-4 py-2.5 font-medium text-zinc-800 whitespace-nowrap">
                                Attempt {index + 1}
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
                              <td className="px-4 py-2.5">
                                <CallOutputBadge
                                  outcome={attempt.outcome}
                                  status={attempt.status}
                                  duration_seconds={attempt.duration_seconds}
                                  size="sm"
                                />
                              </td>
                              <td className="px-4 py-2.5">
                                {attemptId ? (
                                  <label className="inline-flex items-center gap-1.5 text-[11px] font-medium text-[#111113] cursor-pointer">
                                    <input
                                      type="radio"
                                      name="call-attempt-default"
                                      checked={isDefault}
                                      onChange={() => pinAttempt(attempt, String(attemptId), chainIds)}
                                      className="accent-emerald-600"
                                    />
                                    Default
                                  </label>
                                ) : null}
                              </td>
                              <td className="px-4 py-2.5 text-right">
                                {attemptId ? (
                                  <button
                                    type="button"
                                    onClick={() => setActiveCallId(String(attemptId))}
                                    className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full border border-[#e6d8ce] bg-[#f4ebe3] text-[#111113] hover:bg-[#111113] hover:text-white text-[11px] font-medium transition shadow-2xs cursor-pointer"
                                    title="Show this attempt in the main view"
                                  >
                                    <Eye className="w-3.5 h-3.5" />
                                    View
                                  </button>
                                ) : null}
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

          </div>
        )}
      </div>
    </div>
  );
};
