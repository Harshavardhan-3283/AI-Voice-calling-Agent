import React, { useRef, useEffect } from 'react';

interface AudioWaveformProps {
  peaks: number[];
  progress: number; // 0 to 1
  isPlaying: boolean;
  onSeek: (progress: number) => void;
  height?: number;
}

export const AudioWaveform: React.FC<AudioWaveformProps> = ({
  peaks,
  progress,
  isPlaying,
  onSeek,
  height = 40,
}) => {
  const containerRef = useRef<HTMLDivElement>(null);

  const handleClick = (e: React.MouseEvent<HTMLDivElement>) => {
    if (!containerRef.current) return;
    const rect = containerRef.current.getBoundingClientRect();
    const clickX = e.clientX - rect.left;
    const newProgress = Math.max(0, Math.min(1, clickX / rect.width));
    onSeek(newProgress);
  };

  const samplePeaks = peaks && peaks.length > 0
    ? peaks
    : Array.from({ length: 50 }, (_, i) => 0.2 + 0.6 * Math.abs(Math.sin(i * 0.3)));

  return (
    <div
      ref={containerRef}
      onClick={handleClick}
      style={{ height }}
      className="flex items-center gap-[3px] w-full cursor-pointer py-1 select-none group overflow-hidden"
      title="Click or drag to seek"
    >
      {samplePeaks.map((peak, index) => {
        const barProgress = index / samplePeaks.length;
        const isPlayed = barProgress <= progress;
        // Normalize peak: if peak > 1 (e.g. 80, 90), it's already a percentage; otherwise scale 0..1 to 0..100
        const percentage = peak > 1
          ? Math.min(100, Math.max(15, peak))
          : Math.min(100, Math.max(15, peak * 100));

        return (
          <div
            key={index}
            style={{ height: `${percentage}%`, maxHeight: '100%' }}
            className={`flex-1 min-w-[2px] max-w-[4px] rounded-full transition-all duration-75 ${
              isPlayed
                ? 'bg-zinc-900 group-hover:bg-zinc-800'
                : 'bg-zinc-200 group-hover:bg-zinc-300'
            } ${isPlaying && isPlayed ? 'opacity-100' : 'opacity-85'}`}
          />
        );
      })}
    </div>
  );
};
