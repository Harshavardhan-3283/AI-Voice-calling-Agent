import React, { useState } from 'react';
import { Bot, User, Languages } from 'lucide-react';
import { ConversationMessage } from '../../types';

interface ConversationTranscriptProps {
  messages: ConversationMessage[];
  currentAudioTime?: number;
  onSeekToMessage?: (time: number) => void;
}

export const ConversationTranscript: React.FC<ConversationTranscriptProps> = ({
  messages,
  currentAudioTime = 0,
  onSeekToMessage,
}) => {
  const [showEnglishTranslation, setShowEnglishTranslation] = useState(true);

  const formatTimestamp = (secs: number) => {
    const m = Math.floor(secs / 60);
    const s = Math.floor(secs % 60);
    return `${m.toString().padStart(2, '0')}:${s.toString().padStart(2, '0')}`;
  };

  return (
    <div className="bg-[#fdfaf7] border border-[#e6d8ce] rounded-2xl md:rounded-3xl p-5 shadow-xs space-y-4">
      <div className="flex items-center justify-between border-b border-[#ede0d5] pb-3">
        <h3 className="text-sm font-bold text-[#111113] tracking-tight">
          Conversation Transcript
        </h3>

        <button
          onClick={() => setShowEnglishTranslation(!showEnglishTranslation)}
          className={`flex items-center gap-1.5 px-3 py-1 rounded-full text-xs font-semibold border transition shadow-2xs ${
            showEnglishTranslation
              ? 'bg-[#111113] text-white border-[#111113]'
              : 'bg-[#f4ebe3] text-[#716a65] border-[#e6d8ce] hover:bg-[#ede0d5]'
          }`}
          title="Toggle English translation"
        >
          <Languages className="w-3.5 h-3.5" />
          <span>EN</span>
        </button>
      </div>

      {/* Messages List */}
      <div className="space-y-3.5 max-h-[420px] overflow-y-auto pr-1">
        {(() => {
          const activeIndex = messages.reduce((best, candidate, candidateIndex) => {
            const start = candidate.start_time || 0;
            const end = candidate.end_time && candidate.end_time > start ? candidate.end_time : start + 4;
            if (currentAudioTime < start || currentAudioTime > end) return best;
            if (best < 0 || start >= (messages[best].start_time || 0)) return candidateIndex;
            return best;
          }, -1);
          return messages.map((msg, index) => {
          const isAI = msg.speaker === 'AI';
          const isActive = index === activeIndex;

          return (
            <div
              key={msg.id || index}
              onClick={() => onSeekToMessage && onSeekToMessage(msg.start_time)}
              className={`flex items-start gap-3 p-3.5 rounded-2xl border transition cursor-pointer ${
                isActive
                  ? 'bg-[#e6f7ec] border-[#86efac] ring-1 ring-[#86efac]/50 shadow-xs'
                  : isAI
                  ? 'bg-zinc-50/70 border-zinc-200/70 hover:bg-zinc-100/70'
                  : 'bg-white border-zinc-200/70 hover:bg-zinc-50'
              }`}
            >
              {/* Speaker Avatar Icon */}
              <div
                className={`w-7 h-7 rounded-lg flex items-center justify-center shrink-0 text-xs shadow-xs ${
                  isAI ? 'bg-emerald-600 text-white' : 'bg-zinc-800 text-white'
                }`}
              >
                {isAI ? <Bot className="w-4 h-4" /> : <User className="w-4 h-4" />}
              </div>

              {/* Content */}
              <div className="flex-1 min-w-0">
                <div className="flex items-center justify-between gap-2 mb-1">
                  <div className="flex items-center gap-2">
                    <span className="text-xs font-semibold text-[#111113]">
                      {isAI ? '🤖 Telugu AI Voice Agent' : '👤 Customer / Lead'}
                    </span>
                    {isActive && (
                      <span className="text-[10px] font-mono px-1.5 py-0.2 rounded bg-emerald-200 text-emerald-800 font-bold uppercase animate-pulse">
                        Speaking
                      </span>
                    )}
                  </div>

                  <span className="text-[11px] font-mono text-zinc-400 tabular-nums">
                    {formatTimestamp(msg.start_time)}
                  </span>
                </div>

                {/* Telugu Spoken Text */}
                <p className="text-xs text-[#111113] leading-relaxed font-normal">
                  "{msg.text}"
                </p>

                {/* English Translation */}
                {showEnglishTranslation && msg.translation_en && (
                  <p className="text-[11px] text-[#716a65] italic mt-1 bg-white/70 p-1.5 rounded border border-zinc-100">
                    <span className="font-semibold not-italic text-[#716a65] mr-1">EN:</span>
                    {msg.translation_en}
                  </p>
                )}
              </div>
            </div>
          );
        });
        })()}
      </div>
    </div>
  );
};
