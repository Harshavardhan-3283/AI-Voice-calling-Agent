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
    <div className="bg-white border border-zinc-200/80 rounded-xl p-5 shadow-card space-y-4">
      <div className="flex items-center justify-between border-b border-zinc-100 pb-3">
        <div>
          <h3 className="text-sm font-semibold text-zinc-900 tracking-tight">
            Conversation Transcript
          </h3>
          <p className="text-xs text-zinc-500">
            Acoustic Telugu transcription with timestamp synchronization
          </p>
        </div>

        <button
          onClick={() => setShowEnglishTranslation(!showEnglishTranslation)}
          className={`flex items-center gap-1.5 px-2.5 py-1 rounded-md text-xs font-medium border transition ${
            showEnglishTranslation
              ? 'bg-zinc-900 text-white border-zinc-900'
              : 'bg-zinc-100 text-zinc-700 border-zinc-200 hover:bg-zinc-200'
          }`}
          title="Toggle English translation subtitles"
        >
          <Languages className="w-3.5 h-3.5" />
          <span>{showEnglishTranslation ? 'EN Translation: On' : 'EN Translation: Off'}</span>
        </button>
      </div>

      {/* Messages List */}
      <div className="space-y-3.5 max-h-[420px] overflow-y-auto pr-1">
        {messages.map((msg, index) => {
          const isAI = msg.speaker === 'AI';

          const isActive =
            currentAudioTime >= msg.start_time &&
            currentAudioTime <= (msg.end_time || msg.start_time + 4);

          return (
            <div
              key={msg.id || index}
              onClick={() => onSeekToMessage && onSeekToMessage(msg.start_time)}
              className={`flex items-start gap-3 p-3 rounded-xl border transition cursor-pointer ${
                isActive
                  ? 'bg-emerald-50/70 border-emerald-300 ring-1 ring-emerald-200 shadow-sm'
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
                    <span className="text-xs font-semibold text-zinc-900">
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
                <p className="text-xs text-zinc-900 leading-relaxed font-normal">
                  "{msg.text}"
                </p>

                {/* English Translation */}
                {showEnglishTranslation && msg.translation_en && (
                  <p className="text-[11px] text-zinc-500 italic mt-1 bg-white/70 p-1.5 rounded border border-zinc-100">
                    <span className="font-semibold not-italic text-zinc-600 mr-1">EN:</span>
                    {msg.translation_en}
                  </p>
                )}
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
};
