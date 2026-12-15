import React from 'react';
import {
  CalendarCheck,
  PhoneCall,
  PhoneMissed,
  PhoneOff,
  XCircle,
  RefreshCw,
} from 'lucide-react';

/** Call connection / ring result — not the conversation result. */
export type PlatformCallStatus = 'Answered' | 'Failed' | 'Not answered' | 'Busy' | 'Calling';

/** Post-call conversation result. Every answered call has one of these. */
export type PlatformCallOutput = 'Followup' | 'Appointment' | 'Not interested';

/**
 * Normalize raw session status/outcome into a call Status.
 * Appointment / follow-up belong in Call Output, not Status.
 */
export function normalizeCallStatus(
  status?: string,
  outcome?: string,
  durationSeconds?: number
): PlatformCallStatus {
  const s = (status || '').toLowerCase();
  const o = (outcome || '').toLowerCase();

  if (s.includes('busy') || o.includes('busy')) {
    return 'Busy';
  }

  if (
    s.includes('failed') ||
    s.includes('fail') ||
    s.includes('blocked') ||
    o.includes('blocked') ||
    o.includes('not_allowlisted') ||
    o.includes('failed') ||
    o.includes('call_failed') ||
    o.includes('voice_call_not_found') ||
    s.includes('connection') ||
    o.includes('connection') ||
    s.includes('network') ||
    o.includes('network') ||
    s.includes('carrier') ||
    o.includes('carrier') ||
    o.includes('unreachable') ||
    s.includes('unreachable')
  ) {
    return 'Failed';
  }

  if (
    s.includes('no answer') ||
    s.includes('no-answer') ||
    s.includes('noanswer') ||
    s.includes('not answered') ||
    s.includes('not_answered') ||
    s.includes('no_answer') ||
    s.includes('missed') ||
    o.includes('no_answer') ||
    o.includes('no-answer') ||
    o.includes('noanswer') ||
    o.includes('no answer') ||
    o.includes('not_answered') ||
    o.includes('missed')
  ) {
    return 'Not answered';
  }

  if (
    s.includes('queued') ||
    s.includes('ringing') ||
    s.includes('in_progress') ||
    s.includes('calling') ||
    s.includes('initiated') ||
    s.includes('scheduled') ||
    s.includes('retrying')
  ) {
    return 'Calling';
  }

  // Answered: completed / connected / any conversation outcome / positive duration
  if (
    s.includes('answered') ||
    s.includes('handled') ||
    s.includes('completed') ||
    s.includes('connected') ||
    s.includes('appointment') ||
    s.includes('booked') ||
    o.includes('appointment') ||
    o.includes('booked') ||
    o.includes('interested') ||
    o.includes('qualified') ||
    o.includes('callback') ||
    o.includes('follow') ||
    (durationSeconds !== undefined && durationSeconds > 0)
  ) {
    return 'Answered';
  }

  return 'Not answered';
}

/**
 * Normalize raw outcome into Call Output.
 * Not interested when the caller refused or asked not to be called.
 * Appointment when they agreed to a visit or a time, including a callback booked for a date and time.
 * Followup when they are busy, want a later call, the price does not fit, or the talk never chose a next step.
 * A missed or failed call stays blank.
 */
export function normalizeCallOutput(
  outcome?: string,
  status?: string,
  durationSeconds?: number,
): PlatformCallOutput | null {
  const o = (outcome || '').toLowerCase();
  const s = (status || '').toLowerCase();
  const blob = `${o} ${s}`;

  if (
    blob.includes('not_interested') ||
    blob.includes('not interested') ||
    blob.includes('dnc') ||
    blob.includes('do_not_call')
  ) {
    return 'Not interested';
  }

  if (
    blob.includes('appointment') ||
    blob.includes('booked') ||
    blob.includes('site_visit') ||
    blob.includes('site visit') ||
    blob.includes('appointment_booked')
  ) {
    return 'Appointment';
  }

  if (
    blob.includes('follow') ||
    blob.includes('callback') ||
    blob.includes('call_back') ||
    blob.includes('qualified') ||
    blob.includes('followup') ||
    blob.includes('follow_up') ||
    (blob.includes('interested') && !blob.includes('not interested') && !blob.includes('not_interested'))
  ) {
    return 'Followup';
  }

  const missed =
    s.includes('no-answer') ||
    s.includes('no_answer') ||
    s.includes('not_answer') ||
    s.includes('not answered') ||
    s.includes('failed') ||
    s.includes('busy') ||
    s.includes('cancel') ||
    s.includes('blocked') ||
    o.includes('no_answer') ||
    o.includes('no-answer') ||
    o.includes('failed') ||
    o.includes('busy') ||
    o.includes('blocked');
  const answered =
    !missed &&
    ((durationSeconds ?? 0) > 0 ||
      s.includes('completed') ||
      s.includes('answered') ||
      s.includes('ai_handled'));
  if (answered) return 'Followup';

  return null;
}

/** @deprecated use PlatformCallStatus — kept for older imports */
export type LegacyPlatformCallStatus = PlatformCallStatus | 'Call Failed' | 'Connection Issue' | 'Appointment Booked' | 'Not Answered';

interface CallStatusBadgeProps {
  status: string;
  outcome?: string;
  duration_seconds?: number;
  size?: 'sm' | 'md';
}

export const CallStatusBadge: React.FC<CallStatusBadgeProps> = ({
  status,
  outcome,
  duration_seconds,
  size = 'md',
}) => {
  const normalized = normalizeCallStatus(status, outcome, duration_seconds);

  let config = {
    bg: 'bg-[#f4ebe3] text-[#716a65] border-[#e6d8ce]',
    icon: <PhoneOff className="w-3.5 h-3.5 text-[#716a65]" />,
    label: 'Not answered' as string,
  };

  switch (normalized) {
    case 'Answered':
      config = {
        bg: 'bg-[#dcfce7] text-[#166534] border-[#86efac]/80',
        icon: <PhoneCall className="w-3.5 h-3.5 text-[#166534]" />,
        label: 'Answered',
      };
      break;
    case 'Busy':
      config = {
        bg: 'bg-[#fde9a8] text-[#855800] border-[#f7d070]',
        icon: <PhoneMissed className="w-3.5 h-3.5 text-[#855800]" />,
        label: 'Busy',
      };
      break;
    case 'Calling':
      config = {
        bg: 'bg-sky-50 text-sky-800 border-sky-200',
        icon: <RefreshCw className="w-3.5 h-3.5 text-sky-700 animate-spin" />,
        label: 'Calling',
      };
      break;
    case 'Failed':
      config = {
        bg: 'bg-[#fce7eb] text-[#be185d] border-[#f7c2d2]',
        icon: <XCircle className="w-3.5 h-3.5 text-[#be185d]" />,
        label: 'Failed',
      };
      break;
    case 'Not answered':
    default:
      config = {
        bg: 'bg-[#f4ebe3] text-[#716a65] border-[#e6d8ce]',
        icon: <PhoneOff className="w-3.5 h-3.5 text-[#716a65]" />,
        label: 'Not answered',
      };
      break;
  }

  const padding = size === 'sm' ? 'px-2.5 py-0.5 text-[11px]' : 'px-3 py-1 text-xs';

  return (
    <span
      className={`inline-flex items-center gap-1.5 font-semibold rounded-full border ${config.bg} ${padding} transition-all whitespace-nowrap shadow-2xs`}
    >
      <span className="leading-none shrink-0">{config.icon}</span>
      <span>{config.label}</span>
    </span>
  );
};

interface CallOutputBadgeProps {
  outcome?: string;
  status?: string;
  duration_seconds?: number;
  size?: 'sm' | 'md';
}

export const CallOutputBadge: React.FC<CallOutputBadgeProps> = ({
  outcome,
  status,
  duration_seconds,
  size = 'md',
}) => {
  const output = normalizeCallOutput(outcome, status, duration_seconds);
  if (!output) {
    return <span className="text-[11px] text-[#716a65]">—</span>;
  }

  const padding = size === 'sm' ? 'px-2.5 py-0.5 text-[11px]' : 'px-3 py-1 text-xs';

  if (output === 'Not interested') {
    return (
      <span
        className={`inline-flex items-center gap-1.5 font-semibold rounded-full border bg-[#f4ebe3] text-[#716a65] border-[#e6d8ce] ${padding} whitespace-nowrap shadow-2xs`}
      >
        <PhoneOff className="w-3.5 h-3.5 text-[#716a65] shrink-0" />
        <span>Not interested</span>
      </span>
    );
  }

  if (output === 'Appointment') {
    return (
      <span
        className={`inline-flex items-center gap-1.5 font-semibold rounded-full border bg-[#cbe6f7] text-[#1e5a87] border-[#89c6ef] ${padding} whitespace-nowrap shadow-2xs`}
      >
        <CalendarCheck className="w-3.5 h-3.5 text-[#1e5a87] shrink-0" />
        <span>Appointment</span>
      </span>
    );
  }

  return (
    <span
      className={`inline-flex items-center gap-1.5 font-semibold rounded-full border bg-[#f7c2d2]/50 text-[#9d174d] border-[#f7c2d2] ${padding} whitespace-nowrap shadow-2xs`}
    >
      <RefreshCw className="w-3.5 h-3.5 text-[#9d174d] shrink-0" />
      <span>Followup</span>
    </span>
  );
};

/** Shared filter option lists for call record UIs */
export const CALL_STATUS_FILTER_OPTIONS: PlatformCallStatus[] = [
  'Answered',
  'Failed',
  'Not answered',
  'Busy',
];

export const CALL_OUTPUT_FILTER_OPTIONS: PlatformCallOutput[] = [
  'Followup',
  'Appointment',
  'Not interested',
];

export function isRetryableCallStatus(status: PlatformCallStatus): boolean {
  return status === 'Not answered' || status === 'Busy' || status === 'Failed';
}

export default CallStatusBadge;
