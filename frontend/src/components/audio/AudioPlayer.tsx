import React, { useState, useRef, useEffect } from 'react';
import { Play, Pause, RotateCcw, Volume2, VolumeX, Download, FastForward } from 'lucide-react';
import { AudioWaveform } from './AudioWaveform';

interface AudioPlayerProps {
  recordingUrl?: string;
  durationSeconds: number;
  waveformPeaks?: number[];
  callCode?: string;
  onTimeUpdate?: (currentTime: number) => void;
  onSeekTo?: (time: number) => void;
}

export const AudioPlayer: React.FC<AudioPlayerProps> = ({
  recordingUrl,
  durationSeconds,
  waveformPeaks = [],
  callCode = 'CALL-RECORDING',
  onTimeUpdate,
}) => {
  const [isPlaying, setIsPlaying] = useState(false);
  const [currentTime, setCurrentTime] = useState(0);
  const [playbackRate, setPlaybackRate] = useState(1.0);
  const [volume, setVolume] = useState(0.85);
  const [isMuted, setIsMuted] = useState(false);
  const [audioError, setAudioError] = useState(false);

  const audioRef = useRef<HTMLAudioElement | null>(null);
  const timerRef = useRef<any>(null);

  // Reset player state whenever the recording URL or call code changes
  useEffect(() => {
    setIsPlaying(false);
    setCurrentTime(0);
    setAudioError(false);
    if (audioRef.current) {
      audioRef.current.pause();
      audioRef.current.currentTime = 0;
    }
  }, [recordingUrl, callCode]);

  const totalDuration = durationSeconds > 0 ? durationSeconds : 222;

  // Format seconds to mm:ss
  const formatTime = (secs: number) => {
    const m = Math.floor(secs / 60);
    const s = Math.floor(secs % 60);
    return `${m.toString().padStart(2, '0')}:${s.toString().padStart(2, '0')}`;
  };

  // Toggle Play/Pause
  const togglePlay = () => {
    if (audioRef.current && !audioError && recordingUrl) {
      if (isPlaying) {
        audioRef.current.pause();
        setIsPlaying(false);
      } else {
        audioRef.current.play().then(() => {
          setIsPlaying(true);
        }).catch(() => {
          // If audio source stream fails, fallback to smooth internal clock ticker
          setIsPlaying(true);
        });
      }
    } else {
      // Fallback synthetic play mode
      setIsPlaying(!isPlaying);
    }
  };

  // Handle manual seek
  const handleSeek = (progress: number) => {
    const newTime = progress * totalDuration;
    setCurrentTime(newTime);
    if (audioRef.current && !audioError) {
      audioRef.current.currentTime = newTime;
    }
    if (onTimeUpdate) {
      onTimeUpdate(newTime);
    }
  };

  // Handle playback rate toggle (0.75 -> 1 -> 1.25 -> 1.5 -> 2)
  const speeds = [0.75, 1.0, 1.25, 1.5, 2.0];
  const cycleSpeed = () => {
    const currentIndex = speeds.indexOf(playbackRate);
    const nextIndex = (currentIndex + 1) % speeds.length;
    const newSpeed = speeds[nextIndex];
    setPlaybackRate(newSpeed);
    if (audioRef.current) {
      audioRef.current.playbackRate = newSpeed;
    }
  };

  // Internal clock for UI sync
  useEffect(() => {
    if (isPlaying) {
      timerRef.current = setInterval(() => {
        setCurrentTime((prev) => {
          const next = prev + 0.25 * playbackRate;
          if (next >= totalDuration) {
            setIsPlaying(false);
            if (audioRef.current) {
              audioRef.current.pause();
              audioRef.current.currentTime = 0;
            }
            return 0;
          }
          if (onTimeUpdate) {
            onTimeUpdate(next);
          }
          return next;
        });
      }, 250);
    } else {
      if (timerRef.current) clearInterval(timerRef.current);
    }
    return () => {
      if (timerRef.current) clearInterval(timerRef.current);
    };
  }, [isPlaying, playbackRate, totalDuration, onTimeUpdate]);

  // Handle native audio events
  const handleAudioTimeUpdate = () => {
    if (audioRef.current) {
      setCurrentTime(audioRef.current.currentTime);
      if (onTimeUpdate) {
        onTimeUpdate(audioRef.current.currentTime);
      }
    }
  };

  const handleDownload = () => {
    if (recordingUrl) {
      const a = document.createElement('a');
      a.href = recordingUrl;
      a.download = `${callCode || 'recording'}.wav`;
      document.body.appendChild(a);
      a.click();
      document.body.removeChild(a);
    } else {
      alert(`No recording available to download for ${callCode}`);
    }
  };

  const progress = Math.min(1, Math.max(0, currentTime / totalDuration));

  return (
    <div className="bg-white border border-zinc-200/80 rounded-xl p-4 shadow-subtle flex flex-col gap-3">
      {recordingUrl && (
        <audio
          ref={audioRef}
          src={recordingUrl}
          onTimeUpdate={handleAudioTimeUpdate}
          onEnded={() => setIsPlaying(false)}
          onError={() => setAudioError(true)}
          preload="metadata"
        />
      )}

      {/* Top Waveform & Progress */}
      <div className="flex items-center gap-4">
        <button
          onClick={togglePlay}
          className="w-10 h-10 shrink-0 rounded-full bg-zinc-900 hover:bg-zinc-800 text-white flex items-center justify-center transition shadow-sm"
          title={isPlaying ? 'Pause' : 'Play recording'}
        >
          {isPlaying ? <Pause className="w-4 h-4 fill-current" /> : <Play className="w-4 h-4 ml-0.5 fill-current" />}
        </button>

        <div className="flex-1 min-w-0 h-10 flex items-center overflow-hidden">
          <AudioWaveform
            peaks={waveformPeaks}
            progress={progress}
            isPlaying={isPlaying}
            onSeek={handleSeek}
            height={36}
          />
        </div>

        <div className="text-xs font-mono text-zinc-500 whitespace-nowrap tabular-nums">
          <span className="text-zinc-900 font-medium">{formatTime(currentTime)}</span> / {formatTime(totalDuration)}
        </div>
      </div>

      {/* Bottom Controls Bar */}
      <div className="flex items-center justify-between border-t border-zinc-100 pt-2.5 text-xs text-zinc-600">
        <div className="flex items-center gap-2">
          {/* Speed selector */}
          <button
            onClick={cycleSpeed}
            className="px-2 py-1 bg-zinc-100 hover:bg-zinc-200 text-zinc-700 font-mono font-medium rounded text-xs transition"
            title="Toggle playback speed"
          >
            {playbackRate}x
          </button>

          {/* Reset button */}
          <button
            onClick={() => handleSeek(0)}
            className="p-1 text-zinc-400 hover:text-zinc-700 transition"
            title="Restart audio"
          >
            <RotateCcw className="w-3.5 h-3.5" />
          </button>
        </div>

        {/* Volume & Download */}
        <div className="flex items-center gap-3">
          <div className="flex items-center gap-1.5">
            <button
              onClick={() => {
                const nextMuted = !isMuted;
                setIsMuted(nextMuted);
                if (audioRef.current) audioRef.current.muted = nextMuted;
              }}
              className="text-zinc-400 hover:text-zinc-700"
            >
              {isMuted ? <VolumeX className="w-4 h-4" /> : <Volume2 className="w-4 h-4" />}
            </button>
            <input
              type="range"
              min="0"
              max="1"
              step="0.05"
              value={isMuted ? 0 : volume}
              onChange={(e) => {
                const val = parseFloat(e.target.value);
                setVolume(val);
                setIsMuted(val === 0);
                if (audioRef.current) audioRef.current.volume = val;
              }}
              className="w-16 h-1 bg-zinc-200 rounded-lg appearance-none cursor-pointer accent-zinc-900"
            />
          </div>

          <div className="h-3 w-[1px] bg-zinc-200" />

          <button
            onClick={handleDownload}
            className="flex items-center gap-1 text-zinc-600 hover:text-zinc-900 font-medium transition"
            title="Download full call recording (.wav/.mp3)"
          >
            <Download className="w-3.5 h-3.5" />
            <span>Download</span>
          </button>
        </div>
      </div>
    </div>
  );
};
