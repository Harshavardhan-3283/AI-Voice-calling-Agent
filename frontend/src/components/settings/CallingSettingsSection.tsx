import React, { useEffect, useState } from 'react';
import {
  PhoneForwarded,
  RotateCcw,
  Clock,
  CheckCircle2,
  AlertCircle,
  RefreshCw,
} from 'lucide-react';
import { useCallingSettings } from '../../context/CallingSettingsContext';

export const CallingSettingsSection: React.FC = () => {
  const { settings, autoCallingEnabled, updateSettings, refreshSettings } = useCallingSettings();
  const [loading, setLoading] = useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [okMsg, setOkMsg] = useState<string | null>(null);

  // Local state
  const [autoCall, setAutoCall] = useState(autoCallingEnabled);
  const [delayMinutes, setDelayMinutes] = useState(10);
  const [maxAttempts, setMaxAttempts] = useState(3);

  useEffect(() => {
    if (settings) {
      setAutoCall(Boolean(settings.auto_call_failed_attempts));
      setDelayMinutes(Number(settings.retry_delay_minutes) || 10);
      setMaxAttempts(Number(settings.max_retry_attempts) || 3);
    }
  }, [settings]);

  const loadSettings = async () => {
    setLoading(true);
    setError(null);
    try {
      await refreshSettings();
    } catch (err: any) {
      setError(err?.message || 'Failed to refresh calling settings');
    } finally {
      setLoading(false);
    }
  };

  const handleToggleAutoCall = async (newVal: boolean) => {
    setAutoCall(newVal);
    setError(null);
    setOkMsg(null);
    try {
      await updateSettings({
        auto_call_failed_attempts: newVal,
        retry_delay_minutes: delayMinutes,
        max_retry_attempts: maxAttempts,
      });
      setOkMsg(
        newVal
          ? 'Auto-calling enabled. AI will automatically retry eligible calls.'
          : 'Auto-calling disabled. Manual retry mode is now active.'
      );
      setTimeout(() => setOkMsg(null), 3000);
    } catch (err: any) {
      setError(err?.message || 'Failed to update auto-call setting');
      setAutoCall(!newVal);
    }
  };

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    setSaving(true);
    setError(null);
    setOkMsg(null);
    try {
      await updateSettings({
        auto_call_failed_attempts: autoCall,
        retry_delay_minutes: delayMinutes,
        max_retry_attempts: maxAttempts,
      });
      setOkMsg('Calling configuration saved successfully.');
      setTimeout(() => setOkMsg(null), 3000);
    } catch (err: any) {
      setError(err?.message || 'Failed to save calling settings');
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="bg-white rounded-xl border border-zinc-200/80 shadow-subtle overflow-hidden">
      {/* Header */}
      <div className="px-4 py-3 border-b border-zinc-100 flex items-center justify-between">
        <div className="flex items-center gap-2.5">
          <div className="w-7 h-7 rounded-lg bg-emerald-50 text-emerald-700 flex items-center justify-center font-bold shadow-2xs">
            <PhoneForwarded className="w-3.5 h-3.5 text-emerald-600" />
          </div>
          <div>
            <div className="flex items-center gap-2">
              <h3 className="text-xs font-bold text-zinc-900 tracking-tight">Calling Settings</h3>
              <span
                className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] font-semibold border transition ${
                  autoCall
                    ? 'bg-emerald-50 text-emerald-800 border-emerald-200'
                    : 'bg-zinc-100 text-zinc-700 border-zinc-200'
                }`}
              >
                <span
                  className={`w-1.5 h-1.5 rounded-full ${
                    autoCall ? 'bg-emerald-500 animate-pulse' : 'bg-zinc-400'
                  }`}
                />
                {autoCall ? 'Automatic Retry' : 'Manual Retry'}
              </span>
            </div>
            <p className="text-[11px] text-zinc-500">
              Configure automated retry schedules and limits for failed call attempts
            </p>
          </div>
        </div>

        <button
          type="button"
          onClick={loadSettings}
          disabled={loading}
          className="p-1.5 text-zinc-400 hover:text-zinc-700 hover:bg-zinc-100 rounded-lg transition disabled:opacity-50 cursor-pointer"
          title="Refresh calling settings"
        >
          <RefreshCw className={`w-3.5 h-3.5 ${loading ? 'animate-spin' : ''}`} />
        </button>
      </div>

      {/* Main Body */}
      <form onSubmit={handleSave} className="p-4 space-y-3.5">
        {error && (
          <div className="p-2.5 rounded-lg border border-rose-200 bg-rose-50 text-rose-900 flex items-center gap-2 text-xs">
            <AlertCircle className="w-3.5 h-3.5 shrink-0 text-rose-600" />
            <span className="font-medium">{error}</span>
          </div>
        )}

        {okMsg && (
          <div className="p-2.5 rounded-lg border border-emerald-200 bg-emerald-50 text-emerald-900 flex items-center gap-2 text-xs animate-in fade-in">
            <CheckCircle2 className="w-3.5 h-3.5 shrink-0 text-emerald-600" />
            <span className="font-medium">{okMsg}</span>
          </div>
        )}

        {/* 1. Primary Toggle Row */}
        <div className="p-3 rounded-lg border border-zinc-200/80 bg-zinc-50/50 flex flex-col sm:flex-row sm:items-center justify-between gap-3">
          <div className="space-y-0.5">
            <div className="flex items-center gap-2">
              <span className="font-bold text-zinc-900 text-xs">Auto-Call Failed Attempts</span>
              <span className="px-1.5 py-0.5 rounded text-[9px] font-semibold bg-emerald-100 text-emerald-800">
                AI Automated
              </span>
            </div>
            <p className="text-zinc-600 text-[11px] leading-relaxed">
              Automatically re-dial calls that end with <b>Busy</b>, <b>Not Answered</b>,{' '}
              <b>Call Failed</b>, or <b>Connection Issue</b>.
            </p>
          </div>

          <label className="relative inline-flex items-center cursor-pointer shrink-0">
            <input
              type="checkbox"
              checked={autoCall}
              onChange={(e) => handleToggleAutoCall(e.target.checked)}
              className="sr-only peer"
            />
            <div className="w-9 h-5 bg-zinc-300 peer-focus:outline-none rounded-full peer peer-checked:after:translate-x-full peer-checked:after:border-white after:content-[''] after:absolute after:top-[2px] after:left-[2px] after:bg-white after:border-zinc-300 after:border after:rounded-full after:h-4 after:w-4 after:transition-all peer-checked:bg-emerald-600" />
          </label>
        </div>

        {/* 2. Configuration Parameters (Delay & Max Attempts) */}
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
          {/* Retry Delay */}
          <div className="p-3 rounded-lg border border-zinc-200/80 bg-white space-y-1.5">
            <div className="flex items-center justify-between">
              <label className="text-xs font-semibold text-zinc-800 flex items-center gap-1.5">
                <Clock className="w-3.5 h-3.5 text-emerald-600" />
                <span>Retry Delay</span>
              </label>
              <span className="text-[10px] font-mono text-zinc-400">Waiting period</span>
            </div>
            <select
              value={delayMinutes}
              onChange={(e) => setDelayMinutes(Number(e.target.value))}
              disabled={!autoCall}
              className="w-full px-2.5 py-1.5 text-xs border border-zinc-200 rounded-lg bg-zinc-50/60 focus:bg-white focus:outline-none focus:ring-1 focus:ring-zinc-900 disabled:opacity-50 disabled:bg-zinc-100 transition cursor-pointer font-medium text-zinc-800"
            >
              <option value={5}>5 minutes</option>
              <option value={10}>10 minutes (Recommended)</option>
              <option value={15}>15 minutes</option>
              <option value={30}>30 minutes</option>
              <option value={60}>60 minutes (1 hour)</option>
            </select>
            <p className="text-[10px] text-zinc-500">
              Cooldown period before the AI places the next automated attempt.
            </p>
          </div>

          {/* Maximum Retry Attempts */}
          <div className="p-3 rounded-lg border border-zinc-200/80 bg-white space-y-1.5">
            <div className="flex items-center justify-between">
              <label className="text-xs font-semibold text-zinc-800 flex items-center gap-1.5">
                <RotateCcw className="w-3.5 h-3.5 text-emerald-600" />
                <span>Maximum Attempts</span>
              </label>
              <span className="text-[10px] font-mono text-zinc-400">Per record limit</span>
            </div>
            <select
              value={maxAttempts}
              onChange={(e) => setMaxAttempts(Number(e.target.value))}
              className="w-full px-2.5 py-1.5 text-xs border border-zinc-200 rounded-lg bg-zinc-50/60 focus:bg-white focus:outline-none focus:ring-1 focus:ring-zinc-900 cursor-pointer font-medium text-zinc-800 transition"
            >
              <option value={1}>1 attempt max</option>
              <option value={2}>2 attempts max</option>
              <option value={3}>3 attempts max (Standard)</option>
              <option value={4}>4 attempts max</option>
              <option value={5}>5 attempts max</option>
            </select>
            <p className="text-[10px] text-zinc-500">
              Caps attempts per customer to prevent endless calling loops.
            </p>
          </div>
        </div>

        {/* Footer Actions */}
        <div className="flex items-center justify-end pt-2 border-t border-zinc-100">
          <button
            type="submit"
            disabled={saving}
            className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-lg bg-zinc-900 hover:bg-zinc-800 text-white text-xs font-medium transition disabled:opacity-50 cursor-pointer shadow-xs"
          >
            {saving ? (
              <>
                <RefreshCw className="w-3 h-3 animate-spin" />
                <span>Saving...</span>
              </>
            ) : (
              <>
                <CheckCircle2 className="w-3 h-3" />
                <span>Save Calling Settings</span>
              </>
            )}
          </button>
        </div>
      </form>
    </div>
  );
};

export default CallingSettingsSection;
