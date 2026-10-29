import React, { useState, useEffect, useRef } from 'react';
import {
  X,
  Radio,
  Bot,
  User,
  PhoneOff,
  Sparkles,
  Volume2,
  PhoneCall,
  CheckCircle2
} from 'lucide-react';
import { LiveCallState } from '../../types';
import { wsClient } from '../../services/websocket';

interface LiveCallSimulatorModalProps {
  isOpen: boolean;
  onClose: () => void;
  onCallFinished?: () => void;
}

export const LiveCallSimulatorModal: React.FC<LiveCallSimulatorModalProps> = ({
  isOpen,
  onClose,
  onCallFinished,
}) => {
  const [selectedScenario, setSelectedScenario] = useState('website_inquiry');
  const [leadName, setLeadName] = useState('Ravi Kumar');
  const [phoneNumber, setPhoneNumber] = useState('+91 98480 11223');
  
  const [callState, setCallState] = useState<LiveCallState>({
    is_active: false,
    call_code: null,
    lead_name: null,
    phone: null,
    stage: 'IDLE',
    duration: 0,
    ai_time: 0,
    customer_time: 0,
    messages: [],
    outcome: null,
  });

  const scrollRef = useRef<HTMLDivElement>(null);

  // Subscribe to WebSocket events
  useEffect(() => {
    const unsubscribe = wsClient.subscribe((event) => {
      if (event.type === 'INITIAL_STATE' && event.data) {
        setCallState((prev) => ({ ...prev, ...event.data }));
      } else if (event.type === 'CALL_STARTED') {
        setCallState((prev) => ({
          ...prev,
          ...event.data,
          is_active: true,
          stage: 'RINGING',
          messages: [],
        }));
      } else if (event.type === 'SPEECH_SEGMENT') {
        setCallState((prev) => ({
          ...prev,
          stage: event.stage as any,
          messages: [...prev.messages, event.message],
        }));
      } else if (event.type === 'TICK') {
        setCallState((prev) => ({
          ...prev,
          duration: event.duration ?? prev.duration,
          ai_time: event.ai_time ?? prev.ai_time,
          customer_time: event.customer_time ?? prev.customer_time,
        }));
      } else if (event.type === 'CALL_ENDED' || event.type === 'CALL_COMPLETED_SUCCESS') {
        setCallState((prev) => ({
          ...prev,
          is_active: false,
          stage: 'COMPLETED',
          outcome: event.data?.outcome || 'APPOINTMENT_BOOKED',
        }));
        if (onCallFinished) onCallFinished();
      }
    });

    return () => {
      unsubscribe();
    };
  }, [onCallFinished]);

  // Auto-scroll messages
  useEffect(() => {
    if (scrollRef.current) {
      scrollRef.current.scrollTop = scrollRef.current.scrollHeight;
    }
  }, [callState.messages, callState.stage]);

  if (!isOpen) return null;

  const handleStartCall = () => {
    wsClient.startCallSimulation(leadName, phoneNumber, selectedScenario);
  };

  const handleEndCall = () => {
    wsClient.endCall();
  };

  const formatTimer = (secs: number) => {
    const m = Math.floor(secs / 60);
    const s = Math.floor(secs % 60);
    return `${m.toString().padStart(2, '0')}:${s.toString().padStart(2, '0')}`;
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 backdrop-blur-xs p-4 animate-in fade-in">
      <div className="w-full max-w-2xl bg-white rounded-2xl shadow-modal border border-zinc-200 overflow-hidden flex flex-col max-h-[90vh]">
        {/* Header with Live Indicator */}
        <div className="bg-zinc-950 text-white px-6 py-4 flex items-center justify-between">
          <div className="flex items-center gap-3">
            <div className="w-8 h-8 rounded-lg bg-zinc-800 flex items-center justify-center text-emerald-400">
              <Bot className="w-5 h-5" />
            </div>
            <div>
              <div className="text-sm font-bold tracking-tight flex items-center gap-2">
                <span>Live AI Voice Call Simulator</span>
                {callState.is_active && (
                  <span className="flex items-center gap-1.5 px-2 py-0.5 rounded-full bg-rose-500/20 text-rose-400 border border-rose-500/30 text-[10px] font-mono uppercase tracking-wider font-bold">
                    <span className="w-1.5 h-1.5 rounded-full bg-rose-400 animate-ping" />
                    LIVE
                  </span>
                )}
              </div>
              <div className="text-[11px] text-zinc-400">
                Autonomous Telugu voice AI calling telemetry & conversation execution
              </div>
            </div>
          </div>

          <button
            onClick={onClose}
            className="p-1.5 text-zinc-400 hover:text-white rounded-lg hover:bg-zinc-800 transition"
          >
            <X className="w-5 h-5" />
          </button>
        </div>

        {/* Configuration Bar (When Idle) */}
        {!callState.is_active && callState.stage !== 'COMPLETED' && (
          <div className="p-5 border-b border-zinc-200 bg-zinc-50 space-y-4">
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
              <div>
                <label className="text-[11px] font-semibold text-zinc-600 uppercase block mb-1">
                  Lead Name
                </label>
                <input
                  type="text"
                  value={leadName}
                  onChange={(e) => setLeadName(e.target.value)}
                  className="w-full text-xs px-3 py-2 bg-white border border-zinc-200 rounded-lg focus:outline-none focus:border-zinc-900"
                />
              </div>

              <div>
                <label className="text-[11px] font-semibold text-zinc-600 uppercase block mb-1">
                  Phone Number
                </label>
                <input
                  type="text"
                  value={phoneNumber}
                  onChange={(e) => setPhoneNumber(e.target.value)}
                  className="w-full text-xs px-3 py-2 bg-white border border-zinc-200 rounded-lg focus:outline-none focus:border-zinc-900 font-mono"
                />
              </div>

              <div>
                <label className="text-[11px] font-semibold text-zinc-600 uppercase block mb-1">
                  Scenario
                </label>
                <select
                  value={selectedScenario}
                  onChange={(e) => setSelectedScenario(e.target.value)}
                  className="w-full text-xs px-3 py-2 bg-white border border-zinc-200 rounded-lg focus:outline-none focus:border-zinc-900"
                >
                  <option value="website_inquiry">Website Development Inq.</option>
                  <option value="real_estate_plot">Shadnagar Open Plots</option>
                  <option value="solar_installation">5kW Rooftop Solar</option>
                  <option value="pricing_objection_transfer">Custom Enterprise Scope</option>
                </select>
              </div>
            </div>

            <button
              onClick={handleStartCall}
              className="w-full py-2.5 bg-zinc-900 hover:bg-zinc-800 text-white rounded-xl text-xs font-semibold flex items-center justify-center gap-2 transition shadow-sm"
            >
              <PhoneCall className="w-4 h-4 text-emerald-400" />
              <span>Initiate Live Telugu AI Outbound Call</span>
            </button>
          </div>
        )}

        {/* Actor Active Speaker Banner */}
        <div className="bg-zinc-900 text-white px-6 py-3 flex items-center justify-between border-t border-b border-zinc-800">
          <div className="flex items-center gap-3">
            {/* AI Node */}
            <div
              className={`flex items-center gap-1.5 px-3 py-1 rounded-lg transition ${
                callState.stage === 'AI_SPEAKING' || callState.stage === 'RINGING'
                  ? 'bg-emerald-500/20 text-emerald-300 border border-emerald-500/40 ring-1 ring-emerald-500/30 font-bold'
                  : 'text-zinc-500'
              }`}
            >
              <Bot className="w-4 h-4" />
              <span className="text-xs">🤖 Telugu AI Voice Agent</span>
            </div>

            <span className="text-zinc-600 text-xs">↔</span>

            {/* Customer Node */}
            <div
              className={`flex items-center gap-1.5 px-3 py-1 rounded-lg transition ${
                callState.stage === 'CUSTOMER_SPEAKING'
                  ? 'bg-blue-500/20 text-blue-300 border border-blue-500/40 ring-1 ring-blue-500/30 font-bold'
                  : 'text-zinc-500'
              }`}
            >
              <User className="w-4 h-4" />
              <span className="text-xs">👤 {callState.lead_name || leadName}</span>
            </div>
          </div>

          <div className="text-xs text-zinc-400 font-mono uppercase tracking-wider">
            {callState.stage || 'IDLE'}
          </div>
        </div>

        {/* Live Conversation Stream Box */}
        <div
          ref={scrollRef}
          className="flex-1 p-5 overflow-y-auto space-y-3.5 bg-zinc-50/50 min-h-[260px] max-h-[340px]"
        >
          {callState.stage === 'RINGING' && (
            <div className="p-4 text-center text-xs text-zinc-500 flex flex-col items-center justify-center gap-2">
              <div className="w-6 h-6 border-2 border-emerald-500 border-t-transparent rounded-full animate-spin" />
              <span className="font-mono">Dialing {phoneNumber}... Lead phone is ringing...</span>
            </div>
          )}

          {callState.messages.map((msg, idx) => {
            const isAI = msg.speaker === 'AI';

            return (
              <div
                key={idx}
                className={`p-3 rounded-xl border transition ${
                  isAI
                    ? 'bg-white border-zinc-200 text-zinc-900 shadow-xs'
                    : 'bg-zinc-100 border-zinc-200/80 text-zinc-800'
                }`}
              >
                <div className="flex items-center justify-between text-[11px] mb-1 font-semibold">
                  <span className={isAI ? 'text-emerald-700' : 'text-zinc-700'}>
                    {isAI ? '🤖 Telugu AI Voice Agent' : `👤 ${leadName}`}
                  </span>
                  <span className="font-mono text-zinc-400">{formatTimer(msg.timestamp || 0)}</span>
                </div>
                <div className="text-xs font-normal leading-relaxed">"{msg.text}"</div>
                {msg.translation_en && (
                  <div className="text-[11px] text-zinc-500 italic mt-1 pt-1 border-t border-zinc-100">
                    EN: {msg.translation_en}
                  </div>
                )}
              </div>
            );
          })}

          {callState.stage === 'COMPLETED' && (
            <div className="p-4 rounded-xl bg-emerald-50 border border-emerald-200 text-center space-y-1">
              <div className="flex items-center justify-center gap-1.5 text-xs font-bold text-emerald-800">
                <CheckCircle2 className="w-4 h-4 text-emerald-600" />
                <span>Call Successfully Handled by AI & Appointment Booked!</span>
              </div>
              <p className="text-[11px] text-emerald-700">
                Dashboard metrics, recordings, and lead timeline have updated in real time.
              </p>
            </div>
          )}
        </div>

        {/* Live Call Telemetry & Action Footer */}
        <div className="p-4 bg-white border-t border-zinc-200 flex flex-col sm:flex-row items-center justify-between gap-4">
          {/* Real-time counters */}
          <div className="flex items-center gap-6 text-xs font-mono">
            <div>
              <span className="text-zinc-400 block text-[10px] uppercase">Call Duration</span>
              <span className="font-bold text-zinc-900">{formatTimer(callState.duration)}</span>
            </div>
            <div>
              <span className="text-emerald-600 block text-[10px] uppercase">AI Time</span>
              <span className="font-bold text-emerald-700">{formatTimer(callState.ai_time)}</span>
            </div>
            <div>
              <span className="text-zinc-500 block text-[10px] uppercase">Customer Time</span>
              <span className="font-bold text-zinc-700">{formatTimer(callState.customer_time)}</span>
            </div>
          </div>

          {/* Live Action Buttons */}
          <div className="flex items-center gap-2">
            {callState.is_active && (
              <button
                onClick={handleEndCall}
                className="px-4 py-2 bg-rose-600 hover:bg-rose-700 text-white rounded-xl text-xs font-semibold flex items-center gap-1.5 transition shadow-sm"
              >
                <PhoneOff className="w-3.5 h-3.5" />
                <span>End Call</span>
              </button>
            )}

            {callState.stage === 'COMPLETED' && (
              <button
                onClick={() => {
                  setCallState({
                    is_active: false,
                    call_code: null,
                    lead_name: null,
                    phone: null,
                    stage: 'IDLE',
                    duration: 0,
                    ai_time: 0,
                    customer_time: 0,
                    messages: [],
                    outcome: null,
                  });
                }}
                className="px-4 py-2 bg-zinc-900 hover:bg-zinc-800 text-white rounded-xl text-xs font-semibold transition"
              >
                Start Another Simulation
              </button>
            )}
          </div>
        </div>
      </div>
    </div>
  );
};
