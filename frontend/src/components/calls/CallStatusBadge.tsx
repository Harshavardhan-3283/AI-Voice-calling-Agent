import React from 'react';
import { CalendarCheck, PhoneCall, PhoneMissed, PhoneOff, XCircle, WifiOff } from 'lucide-react';

export type PlatformCallStatus =
  | 'Answered'
  | 'Not Answered'
  | 'Busy'
  | 'Call Failed'
  | 'Connection Issue'
  | 'Appointment Booked';

export function normalizeCallStatus(
  status?: string,
  outcome?: string,
  durationSeconds?: number
): PlatformCallStatus {
  const s = (status || '').toLowerCase();
  const o = (outcome || '').toLowerCase();

  // 1. Appointment Booked
  if (
    s.includes('appointment') ||
    s.includes('booked') ||
    o.includes('appointment') ||
    o.includes('booked')
  ) {
    return 'Appointment Booked';
  }

  // 2. Busy
  if (s.includes('busy') || o.includes('busy')) {
    return 'Busy';
  }

  // 3. Connection Issue
  if (
    s.includes('connection') ||
    o.includes('connection') ||
    s.includes('network') ||
    o.includes('network') ||
    s.includes('carrier') ||
    o.includes('carrier')
  ) {
    return 'Connection Issue';
  }

  // 4. Call Failed
  if (
    s.includes('failed') ||
    s.includes('call failed') ||
    o.includes('failed') ||
    o.includes('call_failed')
  ) {
    return 'Call Failed';
  }

  // 5. Not Answered
  if (
    s.includes('no answer') ||
    s.includes('not answered') ||
    s.includes('unreached') ||
    s.includes('missed') ||
    o.includes('no_answer') ||
    o.includes('unreached')
  ) {
    return 'Not Answered';
  }

  // 6. Answered (AI Handled, completed, qualified, callback, or duration > 0)
  if (
    s.includes('answered') ||
    s.includes('handled') ||
    s.includes('completed') ||
    s.includes('connected') ||
    o.includes('interested') ||
    o.includes('qualified') ||
    o.includes('callback') ||
    (durationSeconds !== undefined && durationSeconds > 0)
  ) {
    return 'Answered';
  }

  return 'Not Answered';
}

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
    bg: 'bg-zinc-100 text-zinc-700 border-zinc-200',
    icon: <PhoneOff className="w-3 h-3 text-zinc-500" />,
    label: 'Not Answered',
  };

  switch (normalized) {
    case 'Appointment Booked':
      config = {
        bg: 'bg-emerald-50 text-emerald-800 border-emerald-200/90',
        icon: <CalendarCheck className="w-3.5 h-3.5 text-emerald-600" />,
        label: 'Appointment Booked',
      };
      break;
    case 'Answered':
      config = {
        bg: 'bg-blue-50 text-blue-800 border-blue-200/90',
        icon: <PhoneCall className="w-3.5 h-3.5 text-blue-600" />,
        label: 'Answered',
      };
      break;
    case 'Busy':
      config = {
        bg: 'bg-amber-50 text-amber-800 border-amber-200/90',
        icon: <PhoneMissed className="w-3.5 h-3.5 text-amber-600" />,
        label: 'Busy',
      };
      break;
    case 'Call Failed':
      config = {
        bg: 'bg-rose-50 text-rose-800 border-rose-200/90',
        icon: <XCircle className="w-3.5 h-3.5 text-rose-600" />,
        label: 'Call Failed',
      };
      break;
    case 'Connection Issue':
      config = {
        bg: 'bg-orange-50 text-orange-800 border-orange-200/90',
        icon: <WifiOff className="w-3.5 h-3.5 text-orange-600" />,
        label: 'Connection Issue',
      };
      break;
    case 'Not Answered':
      config = {
        bg: 'bg-zinc-100 text-zinc-700 border-zinc-200',
        icon: <PhoneOff className="w-3.5 h-3.5 text-zinc-500" />,
        label: 'Not Answered',
      };
      break;
  }

  const padding = size === 'sm' ? 'px-2 py-0.5 text-[11px]' : 'px-2.5 py-1 text-xs';

  return (
    <span
      className={`inline-flex items-center gap-1.5 font-semibold rounded-md border ${config.bg} ${padding} transition-all whitespace-nowrap`}
    >
      <span className="leading-none shrink-0">{config.icon}</span>
      <span>{config.label}</span>
    </span>
  );
};

export default CallStatusBadge;
