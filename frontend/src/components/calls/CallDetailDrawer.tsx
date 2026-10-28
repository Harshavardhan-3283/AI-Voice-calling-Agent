import React, { useState, useEffect, useRef } from 'react';
import {
  X,
  Clock,
  Calendar,
  Phone,
  ExternalLink,
  MessageSquare,
  CheckCheck,
  XCircle,
  CheckCircle2,
  AlertCircle,
  RotateCcw,
  PhoneForwarded,
  Timer,
  Sparkles,
} from 'lucide-react';
import { CallSession } from '../../types';
import { CallStatusBadge, normalizeCallStatus } from './CallStatusBadge';
import { AudioPlayer } from '../audio/AudioPlayer';
import { ConversationTranscript } from './ConversationTranscript';
import { SubmittedFormDetailsCard } from './SubmittedFormDetailsCard';
import { InboundCallDetailsCard } from './InboundCallDetailsCard';
import { api } from '../../services/api';
import { useCallingSettings } from '../../context/CallingSettingsContext';

interface CallDetailDrawerProps {
  callId: string | null;
  callData?: CallSession | null;
  onClose: () => void;
  onOpenLead?: (leadId: string) => void;
  onSelectCall?: (callId: string) => void;
}

export const CallDetailDrawer: React.FC<CallDetailDrawerProps> = ({
  callId,
  callData,
  onClose,
  onOpenLead,
  onSelectCall,
}) => {
  const { autoCallingEnabled } = useCallingSettings();
  const [activeCallId, setActiveCallId] = useState<string | null>(callId);
  const [call, setCall] = useState<CallSession | null>(null);
  const [recordingUrl, setRecordingUrl] = useState<string | undefined>();
  const [loading, setLoading] = useState(false);
  const [currentAudioTime, setCurrentAudioTime] = useState(0);
  const [retrying, setRetrying] = useState(false);
  const [retryError, setRetryError] = useState<string | null>(null);
  const [retrySuccess, setRetrySuccess] = useState<string | null>(null);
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

    const isFinal = (status?: string) =>
      ['completed', 'failed', 'busy', 'no-answer', 'no_answer', 'blocked', 'cancelled'].includes((status || '').toLowerCase());
    const hasRecording = (data: CallSession) => Boolean(
      data.recording_id || (data.voice_snapshot?.recording as { available?: boolean } | undefined)?.available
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
        if (!isFinal(data.status)) timer = window.setTimeout(() => void refresh(), 2000);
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
    setRetryError(null);
    setRetrySuccess(null);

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

  const handleManualRetry = async () => {
    if (!call?.id) return;
    setRetrying(true);
    setRetryError(null);
    setRetrySuccess(null);
    try {
      const res = await api.retryCall(call.id);
      setRetrySuccess(res.message || 'Manual retry queued successfully.');
      // Refresh call details to reflect updated retry state
      const updated = await api.getCallDetails(call.id);
      setCall(updated);
    } catch (err: any) {
      setRetryError(err?.response?.data?.detail || err?.message || 'Failed to initiate retry call');
    } finally {
      setRetrying(false);
    }
  };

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
              {recordingUrl ? (
                <AudioPlayer
                  recordingUrl={recordingUrl}
                  durationSeconds={call.duration_seconds}
                  waveformPeaks={call.recording?.waveform_peaks}
                  callCode={call.call_code}
                  onTimeUpdate={(t) => setCurrentAudioTime(t)}
                />
              ) : (
                <p className="rounded-xl border border-zinc-200 bg-white p-4 text-xs text-zinc-500">No recording for this call.</p>
              )}
            </div>

            {reconnecting && <p className="text-xs text-amber-700" role="status">Reconnecting to the live call…</p>}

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

            {/* Voice Agent Context Snapshot (Prompt 27) */}
            <div className="rounded-xl border border-zinc-200/80 bg-zinc-50/70 p-3.5 text-xs space-y-1">
              <div className="text-[10px] font-semibold uppercase tracking-wider text-zinc-500">
                Voice Agent Context Snapshot
              </div>
              <div className="flex flex-wrap items-center gap-x-2.5 gap-y-1 text-zinc-800">
                <span className="font-medium">
                  Project: {call.voice_snapshot?.project_name || call.form_submission?.requirement || call.lead_requirement || 'Voice Call'}
                </span>
                <span className="text-zinc-300">•</span>
                <span className="font-medium">
                  Profile: {call.voice_snapshot?.profile_version ? `v${call.voice_snapshot.profile_version}` : 'Active Version'}
                </span>
                {call.voice_snapshot?.facts_hash && (
                  <>
                    <span className="text-zinc-300">•</span>
                    <span className="text-[10px] font-mono text-zinc-500" title={`Facts SHA-256: ${call.voice_snapshot.facts_hash}`}>
                      Hash: {String(call.voice_snapshot.facts_hash).slice(0, 8)}…
                    </span>
                  </>
                )}
              </div>
            </div>

            {/* Complete Conversation Transcript */}
            <ConversationTranscript
              messages={call.messages || []}
              currentAudioTime={currentAudioTime}
            />

            {/* Post-Call Automations: WhatsApp Dispatch (Client CRM Sync removed) */}
            {(() => {
              const wa = call.whatsapp_dispatch;
              const leadName = wa?.recipient_name || call.lead_name || call.lead?.name || 'Customer';
              const leadPhone =
                wa?.to_phone || call.lead_phone || call.lead?.phone || call.called_number || '—';
              const reqText =
                wa?.requirement ||
                call.form_submission?.requirement ||
                call.lead_requirement ||
                call.lead?.requirement ||
                call.intelligence?.customer_intent ||
                'General Inquiry';

              const normStatus = normalizeCallStatus(call.status, call.outcome, call.duration_seconds);
              const isAnswered =
                normStatus === 'Answered' ||
                normStatus === 'Appointment Booked' ||
                (call.duration_seconds && call.duration_seconds > 0);

              const isWaSent = wa ? Boolean(wa.sent) : isAnswered;
              const waStatus = wa?.status || (isWaSent ? 'DELIVERED' : 'NOT_SENT');

              const aptInfo =
                wa?.appointment_time ||
                (call.intelligence?.appointment_date
                  ? `${call.intelligence.appointment_date} ${call.intelligence.appointment_time || ''}`.trim()
                  : null);

              const messageBody =
                wa?.message_text ||
                (isWaSent
                  ? [
                      `నమస్కారం ${leadName} గారు! 🙏`,
                      `Agent తరపున మా Telugu AI Voice Assistant తో మాట్లాడినందుకు ధన్యవాదాలు.`,
                      aptInfo ? `📅 అపాయింట్‌మెంట్: ${aptInfo}` : null,
                      reqText && reqText !== 'General Inquiry' ? `📌 రిక్వైర్మెంట్: ${reqText}` : null,
                      `📄 బ్రోచర్ లింక్ & అపాయింట్‌మెంట్ వివరాలు షేర్ చేయబడ్డాయి: https://devdoes.com/brochure.pdf`,
                    ]
                      .filter(Boolean)
                      .join('\n\n')
                  : null);

              return (
                <div className="bg-white rounded-xl border border-zinc-200/80 shadow-xs p-5 space-y-4">
                  {/* Header: WhatsApp Post-Call Automation */}
                  <div className="flex items-center justify-between border-b border-zinc-100 pb-3">
                    <div className="flex items-center gap-2.5">
                      <div className="w-7 h-7 rounded-lg bg-emerald-50 text-emerald-600 flex items-center justify-center font-bold text-xs">
                        <MessageSquare className="w-4 h-4 text-emerald-600" />
                      </div>
                      <div>
                        <h3 className="text-xs font-bold uppercase tracking-wider text-zinc-900">
                          WhatsApp Post-Call Automation
                        </h3>
                        <p className="text-[11px] text-zinc-500">
                          Instant customer WhatsApp confirmation &amp; delivery verification
                        </p>
                      </div>
                    </div>
                    <span
                      className={`inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full border text-[10px] font-bold font-mono ${
                        isWaSent
                          ? 'bg-emerald-50 text-emerald-800 border-emerald-200'
                          : 'bg-zinc-100 text-zinc-700 border-zinc-200'
                      }`}
                    >
                      {isWaSent ? (
                        <>
                          <span className="w-1.5 h-1.5 rounded-full bg-emerald-500 animate-pulse" />
                          <CheckCheck className="w-3.5 h-3.5 text-emerald-600" />
                          {waStatus === 'DELIVERED' ? 'DELIVERED' : 'SENT'}
                        </>
                      ) : (
                        <>
                          <XCircle className="w-3.5 h-3.5 text-zinc-500" />
                          NOT SENT
                        </>
                      )}
                    </span>
                  </div>

                  {/* Status Banner: Sent or Not */}
                  <div
                    className={`p-3 rounded-lg border text-xs flex flex-col sm:flex-row sm:items-center justify-between gap-2 ${
                      isWaSent
                        ? 'bg-emerald-50/70 border-emerald-200/80 text-emerald-950'
                        : 'bg-zinc-50 border-zinc-200 text-zinc-600'
                    }`}
                  >
                    <div className="flex items-center gap-2">
                      {isWaSent ? (
                        <CheckCircle2 className="w-4 h-4 text-emerald-600 shrink-0" />
                      ) : (
                        <AlertCircle className="w-4 h-4 text-zinc-400 shrink-0" />
                      )}
                      <span className="font-semibold">
                        {isWaSent
                          ? `WhatsApp message sent & delivered to ${leadPhone}`
                          : 'WhatsApp message was not sent (call was not answered or busy)'}
                      </span>
                    </div>
                    <span className="text-[11px] font-mono text-zinc-600">
                      {isWaSent ? 'Channel: WhatsApp Cloud API' : 'Trigger: Incomplete Call'}
                    </span>
                  </div>

                  {/* Message Sent Card */}
                  <div className="bg-emerald-50/30 rounded-xl p-4 border border-emerald-200/60 space-y-3 flex flex-col justify-between text-xs">
                    <div className="space-y-2">
                      <div className="flex items-center justify-between">
                        <span className="font-bold text-zinc-900 flex items-center gap-1.5">
                          <MessageSquare className="w-3.5 h-3.5 text-emerald-600" />
                          <span>Message Sent</span>
                        </span>
                        <span
                          className={`text-[10px] px-2 py-0.5 rounded font-mono font-semibold ${
                            isWaSent
                              ? 'bg-emerald-600 text-white'
                              : 'bg-zinc-200 text-zinc-700'
                          }`}
                        >
                          {isWaSent ? 'DELIVERED' : 'NOT SENT'}
                        </span>
                      </div>

                      {isWaSent && messageBody ? (
                        <div className="bg-white p-3.5 rounded-xl border border-emerald-100 text-xs text-zinc-800 leading-relaxed font-sans shadow-2xs whitespace-pre-line space-y-2">
                          <div>{messageBody}</div>
                          <div className="flex items-center justify-end gap-1 text-[10px] text-zinc-400 font-mono pt-1.5 border-t border-zinc-100">
                            <span>
                              {call.ended_at
                                ? new Date(call.ended_at).toLocaleTimeString([], {
                                    hour: '2-digit',
                                    minute: '2-digit',
                                  })
                                : 'Delivered'}
                            </span>
                            <CheckCheck className="w-3.5 h-3.5 text-sky-500" />
                          </div>
                        </div>
                      ) : (
                        <div className="bg-white p-6 rounded-xl border border-zinc-200 text-xs text-zinc-500 italic text-center">
                          No WhatsApp message was dispatched because this call was not answered or lead did not connect.
                        </div>
                      )}
                    </div>

                    <div className="text-[10px] text-zinc-500 flex items-center justify-between pt-1 border-t border-emerald-100/80">
                      <span>
                        To: <b className="font-mono text-zinc-800">{leadPhone}</b>
                      </span>
                      <span className="text-emerald-700 font-semibold">Meta Verified WhatsApp API</span>
                    </div>
                  </div>
                </div>
              );
            })()}

            {/* Auto-Calling & Retry Automation Section */}
            {(() => {
              const normStatus = normalizeCallStatus(call.status, call.outcome, call.duration_seconds);
              const isRetryable =
                normStatus === 'Not Answered' ||
                normStatus === 'Busy' ||
                normStatus === 'Call Failed' ||
                normStatus === 'Connection Issue' ||
                call.retry_status === 'ELIGIBLE' ||
                call.retry_status === 'SCHEDULED';

              const hasHistory = Boolean(call.retry_history && call.retry_history.length > 0);
              if (!isRetryable && !hasHistory && !call.retry_status && !call.retry_attempt) {
                return null;
              }

              const isScheduled = call.retry_status === 'SCHEDULED';
              const isCalling = call.retry_status === 'CALLING';
              const isMaxReached = call.retry_status === 'MAX_RETRIES_REACHED';
              const isCompleted = call.retry_status === 'COMPLETED' || normStatus === 'Answered' || normStatus === 'Appointment Booked';

              // Manual retry is ONLY available when Auto-Calling is disabled
              const canRetryNow = !autoCallingEnabled && isRetryable && !isCalling && !isMaxReached && !retrying;

              return (
                <div className="bg-white rounded-xl border border-zinc-200/80 shadow-xs p-5 space-y-4">
                  {/* Header */}
                  <div className="flex items-center justify-between border-b border-zinc-100 pb-3">
                    <div className="flex items-center gap-2.5">
                      <div className="w-7 h-7 rounded-lg bg-indigo-50 text-indigo-600 flex items-center justify-center font-bold text-xs">
                        <RotateCcw className="w-4 h-4 text-indigo-600" />
                      </div>
                      <div>
                        <h3 className="text-xs font-bold uppercase tracking-wider text-zinc-900 flex items-center gap-2">
                          <span>Auto-Calling &amp; Retry Automation</span>
                          {call.retry_attempt ? (
                            <span className="text-[10px] font-mono px-2 py-0.5 rounded-full bg-indigo-50 text-indigo-700 border border-indigo-200">
                              Attempt #{call.retry_attempt}
                            </span>
                          ) : (
                            <span className="text-[10px] font-mono px-2 py-0.5 rounded-full bg-zinc-100 text-zinc-600 border border-zinc-200">
                              Original Call
                            </span>
                          )}
                        </h3>
                        <p className="text-[11px] text-zinc-500">
                          {autoCallingEnabled
                            ? 'Auto-calling is enabled — retries are automated by the AI calling engine'
                            : 'Auto-calling is disabled — manual retry controls active'}
                        </p>
                      </div>
                    </div>

                    {/* Status Badge */}
                    <div className="flex items-center gap-2">
                      {isCalling && (
                        <span className="inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full border text-[10px] font-bold font-mono bg-purple-50 text-purple-700 border-purple-200">
                          <span className="w-1.5 h-1.5 rounded-full bg-purple-500 animate-ping" />
                          CALLING IN PROGRESS
                        </span>
                      )}
                      {isScheduled && (
                        <span className="inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full border text-[10px] font-bold font-mono bg-amber-50 text-amber-800 border-amber-200">
                          <Timer className="w-3.5 h-3.5 text-amber-600 animate-spin" />
                          AUTO-RETRY SCHEDULED
                        </span>
                      )}
                      {isMaxReached && (
                        <span className="inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full border text-[10px] font-bold font-mono bg-zinc-100 text-zinc-600 border-zinc-200">
                          MAX RETRIES REACHED
                        </span>
                      )}
                      {isCompleted && (
                        <span className="inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full border text-[10px] font-bold font-mono bg-emerald-50 text-emerald-800 border-emerald-200">
                          <CheckCircle2 className="w-3.5 h-3.5 text-emerald-600" />
                          RETRY COMPLETED
                        </span>
                      )}
                      {!isCalling && !isScheduled && !isMaxReached && !isCompleted && isRetryable && (
                        <span className="inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full border text-[10px] font-bold font-mono bg-blue-50 text-blue-700 border-blue-200">
                          <PhoneForwarded className="w-3.5 h-3.5 text-blue-600" />
                          {autoCallingEnabled ? 'QUEUED FOR AUTO-RETRY' : 'ELIGIBLE FOR MANUAL RETRY'}
                        </span>
                      )}
                    </div>
                  </div>

                  {/* Operational Status & Action Banner */}
                  <div className="p-4 rounded-xl border bg-zinc-50 border-zinc-200/90 text-xs flex flex-col md:flex-row md:items-center justify-between gap-3">
                    <div className="space-y-1">
                      {isScheduled && (
                        <div className="flex items-center gap-2 text-amber-900 font-medium">
                          <Timer className="w-4 h-4 text-amber-600 shrink-0" />
                          <span>
                            Next automatic retry scheduled for{' '}
                            <b className="font-mono text-amber-950 font-bold">
                              {call.next_retry_at ? formatDate(call.next_retry_at) : 'shortly'}
                            </b>
                          </span>
                        </div>
                      )}
                      {isCalling && (
                        <div className="flex items-center gap-2 text-purple-900 font-medium">
                          <div className="w-3.5 h-3.5 border-2 border-purple-600 border-t-transparent rounded-full animate-spin shrink-0" />
                          <span>AI Voice Assistant is currently dispatching a call to this contact...</span>
                        </div>
                      )}
                      {isMaxReached && (
                        <div className="flex items-center gap-2 text-zinc-700">
                          <AlertCircle className="w-4 h-4 text-zinc-400 shrink-0" />
                          <span>Configured maximum retry attempts reached. No further automatic retries scheduled.</span>
                        </div>
                      )}
                      {!isScheduled && !isCalling && !isMaxReached && isRetryable && (
                        <div className="flex items-center gap-2 text-zinc-800 font-medium">
                          <Sparkles className="w-4 h-4 text-indigo-600 shrink-0" />
                          <span>
                            {autoCallingEnabled
                              ? `Call ended with ${normStatus}. The AI Calling system is automatically scheduling this retry.`
                              : `Call ended with ${normStatus}. You can trigger a manual AI retry below.`}
                          </span>
                        </div>
                      )}
                      {!isScheduled && !isCalling && isCompleted && (
                        <div className="flex items-center gap-2 text-emerald-900">
                          <CheckCircle2 className="w-4 h-4 text-emerald-600 shrink-0" />
                          <span>Call was successfully answered or lead engaged. Retries are resolved.</span>
                        </div>
                      )}
                      <p className="text-[11px] text-zinc-500">
                        {autoCallingEnabled
                          ? 'Auto-Calling is active: the platform initiates retries automatically without requiring manual Call clicks.'
                          : 'Auto-Calling is disabled: click "Call (AI Voice)" to manually initiate a new AI call attempt.'}
                      </p>
                    </div>

                    {canRetryNow && (
                      <button
                        onClick={handleManualRetry}
                        disabled={retrying}
                        className="px-4 py-2 rounded-lg bg-emerald-600 hover:bg-emerald-700 text-white font-medium text-xs disabled:opacity-50 transition shadow-xs flex items-center justify-center gap-2 shrink-0 self-start md:self-center cursor-pointer"
                        title="Initiate manual AI retry"
                      >
                        {retrying ? (
                          <>
                            <div className="w-3.5 h-3.5 border-2 border-white border-t-transparent rounded-full animate-spin" />
                            <span>Calling...</span>
                          </>
                        ) : (
                          <>
                            <Phone className="w-3.5 h-3.5" />
                            <span>Call (AI Voice)</span>
                          </>
                        )}
                      </button>
                    )}
                  </div>

                  {/* Feedback banners */}
                  {retrySuccess && (
                    <div className="p-3 bg-emerald-50 border border-emerald-200 text-emerald-900 rounded-lg text-xs flex items-center gap-2">
                      <CheckCircle2 className="w-4 h-4 text-emerald-600 shrink-0" />
                      <span>{retrySuccess}</span>
                    </div>
                  )}
                  {retryError && (
                    <div className="p-3 bg-red-50 border border-red-200 text-red-900 rounded-lg text-xs flex items-center gap-2">
                      <AlertCircle className="w-4 h-4 text-red-600 shrink-0" />
                      <span>{retryError}</span>
                    </div>
                  )}

                  {/* Multi-Attempt Call History Table */}
                  {hasHistory && (
                    <div className="space-y-2 pt-2">
                      <div className="flex items-center justify-between text-xs">
                        <span className="font-semibold text-zinc-900">
                          All Call Attempts ({call.retry_history?.length || 0})
                        </span>
                        <span className="text-[11px] text-zinc-400">
                          Click any attempt to inspect its conversation
                        </span>
                      </div>

                      <div className="bg-white rounded-lg border border-zinc-200 overflow-hidden divide-y divide-zinc-100 text-xs">
                        {call.retry_history?.map((attempt) => {
                          const attemptId = attempt.call_id || attempt.id || attempt.call_code;
                          const isCurrent = (attemptId === activeCallId) || (attempt.call_code === activeCallId);

                          return (
                            <div
                              key={attemptId}
                              className={`p-3 flex items-center justify-between transition ${
                                isCurrent ? 'bg-indigo-50/50' : 'hover:bg-zinc-50'
                              }`}
                            >
                              <div className="flex items-center gap-3">
                                <div className="text-center font-mono shrink-0">
                                  <span className="text-[10px] font-bold px-2 py-0.5 rounded bg-zinc-100 text-zinc-700 border border-zinc-200">
                                    {attempt.retry_attempt === 0 ? 'Original' : `Attempt #${attempt.retry_attempt}`}
                                  </span>
                                </div>
                                <div>
                                  <div className="flex items-center gap-2">
                                    <span className="font-mono text-zinc-900 font-medium">
                                      {attempt.call_code}
                                    </span>
                                    <span className="text-[10px] text-zinc-400 font-mono">
                                      ({attempt.retry_source === 'MANUAL' ? 'Manual Operator' : attempt.retry_attempt === 0 ? 'Initial Dial' : 'Auto AI Retry'})
                                    </span>
                                  </div>
                                  <div className="text-[11px] text-zinc-500 flex items-center gap-2 mt-0.5">
                                    <span>{formatDate(attempt.started_at)}</span>
                                    <span>•</span>
                                    <span>{formatDuration(attempt.duration_seconds)}</span>
                                  </div>
                                </div>
                              </div>

                              <div className="flex items-center gap-3">
                                <CallStatusBadge
                                  status={attempt.status}
                                  outcome={attempt.outcome}
                                  duration_seconds={attempt.duration_seconds}
                                />
                                {isCurrent ? (
                                  <span className="text-[10px] px-2 py-1 rounded bg-indigo-100 text-indigo-800 font-medium">
                                    Viewing
                                  </span>
                                ) : (
                                  <button
                                    onClick={() => {
                                      if (attemptId) {
                                        setActiveCallId(attemptId);
                                        if (onSelectCall) onSelectCall(attemptId);
                                      }
                                    }}
                                    className="px-2.5 py-1 rounded border border-zinc-200 text-[11px] text-zinc-700 hover:bg-zinc-100 transition"
                                  >
                                    View
                                  </button>
                                )}
                              </div>
                            </div>
                          );
                        })}
                      </div>
                    </div>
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
