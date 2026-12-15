import React, { useEffect, useRef, useState } from 'react';
import { Clock, X } from 'lucide-react';

interface ClockTimePickerProps {
  value: string;
  onChange: (value: string) => void;
  onBlur?: () => void;
  placeholder?: string;
  hasError?: boolean;
  ariaLabel?: string;
}

interface ParsedTime {
  hour12: number; // 1..12
  minute: number; // 0..59
  period: 'AM' | 'PM';
}

function parseTimeString(raw: string): ParsedTime {
  const clean = (raw || '').trim().toUpperCase();
  const match12 = clean.match(/^(\d{1,2})\s*:\s*(\d{1,2})\s*(AM|PM)$/);
  if (match12) {
    let h = parseInt(match12[1], 10);
    const m = Math.min(59, Math.max(0, parseInt(match12[2], 10)));
    const p = match12[3] as 'AM' | 'PM';
    if (h < 1 || h > 12) h = ((h % 12) || 12);
    return { hour12: h, minute: m, period: p };
  }

  const match24 = clean.match(/^(\d{1,2})\s*:\s*(\d{1,2})$/);
  if (match24) {
    const h24 = Math.min(23, Math.max(0, parseInt(match24[1], 10)));
    const m = Math.min(59, Math.max(0, parseInt(match24[2], 10)));
    const p: 'AM' | 'PM' = h24 >= 12 ? 'PM' : 'AM';
    const h12 = h24 % 12 === 0 ? 12 : h24 % 12;
    return { hour12: h12, minute: m, period: p };
  }

  return { hour12: 9, minute: 30, period: 'AM' };
}

function formatTimeString(t: ParsedTime): string {
  const hh = String(t.hour12).padStart(2, '0');
  const mm = String(t.minute).padStart(2, '0');
  return `${hh}:${mm} ${t.period}`;
}

const DIAL_SIZE = 208;
const CENTER = DIAL_SIZE / 2;
const LABEL_RADIUS = 78;
const HOURS = [12, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11];
const MINUTES = [0, 5, 10, 15, 20, 25, 30, 35, 40, 45, 50, 55];

export const ClockTimePicker: React.FC<ClockTimePickerProps> = ({
  value,
  onChange,
  onBlur,
  placeholder = 'Select time',
  hasError = false,
  ariaLabel,
}) => {
  const [open, setOpen] = useState(false);
  const [mode, setMode] = useState<'hour' | 'minute'>('hour');
  const [draft, setDraft] = useState<ParsedTime>(() => parseTimeString(value));
  const containerRef = useRef<HTMLDivElement>(null);
  const dialRef = useRef<HTMLDivElement>(null);

  const openPicker = () => {
    setDraft(parseTimeString(value));
    setMode('hour');
    setOpen(true);
  };

  useEffect(() => {
    if (!open) return;
    const handleOutside = (e: MouseEvent) => {
      if (containerRef.current && !containerRef.current.contains(e.target as Node)) {
        setOpen(false);
        onBlur?.();
      }
    };
    const handleEsc = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        setOpen(false);
        onBlur?.();
      }
    };
    document.addEventListener('mousedown', handleOutside);
    document.addEventListener('keydown', handleEsc);
    return () => {
      document.removeEventListener('mousedown', handleOutside);
      document.removeEventListener('keydown', handleEsc);
    };
  }, [open, onBlur]);

  const commit = (next: ParsedTime) => {
    setDraft(next);
    onChange(formatTimeString(next));
  };

  const handleDialClick = (e: React.MouseEvent<HTMLDivElement>) => {
    if (!dialRef.current) return;
    const rect = dialRef.current.getBoundingClientRect();
    const dx = e.clientX - (rect.left + rect.width / 2);
    const dy = e.clientY - (rect.top + rect.height / 2);
    // 0 deg at 12 o'clock, increasing clockwise
    let deg = (Math.atan2(dx, -dy) * 180) / Math.PI;
    if (deg < 0) deg += 360;

    if (mode === 'hour') {
      const idx = Math.round(deg / 30) % 12;
      const pickedHour = idx === 0 ? 12 : idx;
      const next = { ...draft, hour12: pickedHour };
      commit(next);
      setMode('minute');
    } else {
      const pickedMinute = Math.round(deg / 6) % 60;
      const next = { ...draft, minute: pickedMinute };
      commit(next);
    }
  };

  const activeAngleDeg =
    mode === 'hour' ? (draft.hour12 % 12) * 30 : draft.minute * 6;
  const handRad = ((activeAngleDeg - 90) * Math.PI) / 180;
  const handEndX = CENTER + LABEL_RADIUS * Math.cos(handRad);
  const handEndY = CENTER + LABEL_RADIUS * Math.sin(handRad);

  return (
    <div ref={containerRef} className="relative">
      <div className="relative">
        <button
          type="button"
          onClick={() => (open ? (setOpen(false), onBlur?.()) : openPicker())}
          aria-label={ariaLabel}
          aria-expanded={open}
          className={`w-full flex items-center justify-between gap-2 pl-3.5 pr-3 py-2.5 rounded-2xl border text-xs text-left focus:bg-white focus:outline-none font-medium transition cursor-pointer ${
            hasError
              ? 'bg-rose-50/40 border-rose-500 focus:border-rose-600'
              : open
              ? 'bg-white border-[#111113]'
              : 'bg-[#f4ebe3] border-transparent hover:border-[#d5c5b8]'
          }`}
        >
          <span className={value.trim() ? 'text-[#111113]' : 'text-[#9c9189]'}>
            {value.trim() || placeholder}
          </span>
          <Clock className="w-3.5 h-3.5 text-[#716a65] shrink-0" />
        </button>
      </div>

      {open && (
        <div
          className="absolute left-0 top-full mt-2 z-50 w-[260px] rounded-3xl bg-[#fdfaf7] border border-[#e6d8ce] shadow-2xl p-4 space-y-3"
          role="dialog"
          aria-label="Clock time selector"
        >
          {/* Digital Readout + AM/PM */}
          <div className="flex items-center justify-between gap-2 bg-[#f4ebe3] rounded-2xl p-2.5">
            <div className="flex items-center gap-1 font-mono font-bold text-lg text-[#111113]">
              <button
                type="button"
                onClick={() => setMode('hour')}
                className={`px-2 py-1 rounded-xl transition cursor-pointer ${
                  mode === 'hour'
                    ? 'bg-[#111113] text-[#f7d070]'
                    : 'hover:bg-white/60 text-[#38332f]'
                }`}
              >
                {String(draft.hour12).padStart(2, '0')}
              </button>
              <span className="text-[#716a65]">:</span>
              <button
                type="button"
                onClick={() => setMode('minute')}
                className={`px-2 py-1 rounded-xl transition cursor-pointer ${
                  mode === 'minute'
                    ? 'bg-[#111113] text-[#f7d070]'
                    : 'hover:bg-white/60 text-[#38332f]'
                }`}
              >
                {String(draft.minute).padStart(2, '0')}
              </button>
            </div>

            <div className="flex flex-col gap-1">
              {(['AM', 'PM'] as const).map((p) => (
                <button
                  key={p}
                  type="button"
                  onClick={() => commit({ ...draft, period: p })}
                  className={`px-2.5 py-0.5 rounded-lg text-[10px] font-bold transition cursor-pointer ${
                    draft.period === p
                      ? 'bg-[#111113] text-white'
                      : 'bg-white/70 text-[#716a65] hover:text-[#111113]'
                  }`}
                >
                  {p}
                </button>
              ))}
            </div>
          </div>

          <div className="text-center text-[10px] font-semibold uppercase tracking-wider text-[#716a65]">
            {mode === 'hour' ? 'Select Hour' : 'Select Minute'}
          </div>

          {/* Analog Clock Dial */}
          <div className="flex justify-center">
            <div
              ref={dialRef}
              onClick={handleDialClick}
              style={{ width: DIAL_SIZE, height: DIAL_SIZE }}
              className="relative rounded-full bg-[#f4ebe3] border border-[#e6d8ce] select-none cursor-pointer"
            >
              {/* Clock Hand SVG */}
              <svg
                width={DIAL_SIZE}
                height={DIAL_SIZE}
                className="absolute inset-0 pointer-events-none"
              >
                <line
                  x1={CENTER}
                  y1={CENTER}
                  x2={handEndX}
                  y2={handEndY}
                  stroke="#111113"
                  strokeWidth={2}
                />
                <circle cx={CENTER} cy={CENTER} r={4} fill="#111113" />
                <circle cx={handEndX} cy={handEndY} r={16} fill="#111113" />
              </svg>

              {/* Radial Hour / Minute Labels */}
              {(mode === 'hour' ? HOURS : MINUTES).map((num, i) => {
                const rad = ((i * 30 - 90) * Math.PI) / 180;
                const x = CENTER + LABEL_RADIUS * Math.cos(rad);
                const y = CENTER + LABEL_RADIUS * Math.sin(rad);
                const isSelected =
                  mode === 'hour' ? draft.hour12 === num : draft.minute === num;
                return (
                  <button
                    key={num}
                    type="button"
                    onClick={(e) => {
                      e.stopPropagation();
                      if (mode === 'hour') {
                        commit({ ...draft, hour12: num });
                        setMode('minute');
                      } else {
                        commit({ ...draft, minute: num });
                      }
                    }}
                    style={{ left: x, top: y }}
                    className={`absolute -translate-x-1/2 -translate-y-1/2 w-8 h-8 rounded-full flex items-center justify-center text-xs font-bold transition cursor-pointer ${
                      isSelected
                        ? 'text-[#f7d070]'
                        : 'text-[#111113] hover:bg-black/5'
                    }`}
                  >
                    {mode === 'hour' ? num : String(num).padStart(2, '0')}
                  </button>
                );
              })}
            </div>
          </div>

          {/* Actions */}
          <div className="flex items-center justify-between pt-1 border-t border-[#eadfd8]">
            <button
              type="button"
              onClick={() => {
                onChange('');
                setOpen(false);
                onBlur?.();
              }}
              className="inline-flex items-center gap-1 text-[11px] font-semibold text-[#716a65] hover:text-rose-600 px-2 py-1 rounded-lg transition cursor-pointer"
            >
              <X className="w-3 h-3" /> Clear
            </button>
            <button
              type="button"
              onClick={() => {
                if (!value.trim()) {
                  onChange(formatTimeString(draft));
                }
                setOpen(false);
                onBlur?.();
              }}
              className="px-3.5 py-1.5 rounded-full bg-[#111113] hover:bg-neutral-800 text-white text-[11px] font-bold transition cursor-pointer"
            >
              Done
            </button>
          </div>
        </div>
      )}
    </div>
  );
};
