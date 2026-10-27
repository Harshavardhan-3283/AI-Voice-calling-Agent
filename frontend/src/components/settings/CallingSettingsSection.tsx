import React, { useCallback, useEffect, useState } from 'react';
import {
  PhoneForwarded,
  RotateCcw,
  Clock,
  ShieldAlert,
  CheckCircle2,
  AlertCircle,
  RefreshCw,
  Sparkles,
  Zap,
} from 'lucide-react';
import { api } from '../../services/api';
import type { CallingSettings } from '../../types';

export const CallingSettingsSection: React.FC = () => {
  const [settings, setSettings] = useState<CallingSettings | null>(null);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [okMsg, setOkMsg] = useState<string | null>(null);

  // Local state
  const [autoCall, setAutoCall] = useState(false);
  const [delayMinutes, setDelayMinutes] = useState(10);
  const [maxAttempts, setMaxAttempts] = useState(3);

  const loadSettings = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await api.getCallingSettings();
      setSettings(data);
      setAutoCall(Boolean(data.auto_call_failed_attempts));
      setDelayMinutes(Number(data.retry_delay_minutes) || 10);
      setMaxAttempts(Number(data.max_retry_attempts) || 3);
    } catch (err: any) {
      setError(err?.message || 'Failed to load calling settings');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadSettings();
  }, [loadSettings]);

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    setSaving(true);
    setError(null);
    setOkMsg(null);
    try {
      const updated = await api.updateCallingSettings({
        auto_call_failed_attempts: autoCall,
        retry_delay_minutes: delayMinutes,
        max_retry_attempts: maxAttempts,
      });
      setSettings(updated);
      setOkMsg('Calling settings saved successfully.');
      setTimeout(() => setOkMsg(null), 4000);
    } catch (err: any) {
      setError(err?.message || 'Failed to save calling settings');
    } finally {
      setSaving(false);
    }
  };

  const callingMode = autoCall ? 'Automatic Retry' : 'Manual Retry';

  return (
    <div className="bg-white rounded-2xl border border-zinc-200/80 shadow-subtle overflow-hidden">
      {/* Header */}
      <div className="px-5 py-4 border-b border-zinc-100 flex items-center justify-between">
        <div className="flex items-center gap-3">
          <div className="w-9 h-9 rounded-xl bg-emerald-50 text-emerald-700 flex items-center justify-center font-bold">
            <PhoneForwarded className="w-4 h-4 text-emerald-600" />
          </div>
          <div>
            <h3 className="text-sm font-bold text-zinc-900 flex items-center gap-2">
              Calling Settings
            </h3>
            <p className="text-[11px] text-zinc-500 mt-0.5">
              Configure automatic and manual retry behavior for failed call attempts
            </p>
          </div>
        </div>

        {/* Calling Mode Status Pill */}
        <div className="flex items-center gap-2">
          <span
            className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-[11px] font-bold border transition ${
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
            <span>Mode: {callingMode}</span>
          </span>

          <button
            type="button"
            onClick={loadSettings}
            disabled={loading}
            className="p-1.5 text-zinc-400 hover:text-zinc-700 hover:bg-zinc-100 rounded-lg transition disabled:opacity-50"
            title="Refresh calling settings"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${loading ? 'animate-spin' : ''}`} />
          </button>
        </div>
      </div>

      {/* Form & Controls */}
      <form onSubmit={handleSave} className="p-5 space-y-5 text-xs">
        {error && (
          <div className="p-3 rounded-xl border border-red-200 bg-red-50 text-red-900 flex items-center gap-2 text-xs">
            <AlertCircle className="w-4 h-4 shrink-0 text-red-600" />
            <span>{error}</span>
          </div>
        )}

        {okMsg && (
          <div className="p-3 rounded-xl border border-emerald-200 bg-emerald-50 text-emerald-900 flex items-center gap-2 text-xs">
            <CheckCircle2 className="w-4 h-4 shrink-0 text-emerald-600" />
            <span>{okMsg}</span>
          </div>
        )}

        {/* 1. Toggle Card: Auto-Call Failed Attempts */}
        <div className="p-4 rounded-xl border border-zinc-200/80 bg-zinc-50/50 flex flex-col sm:flex-row sm:items-center justify-between gap-4">
          <div className="space-y-1 max-w-xl">
            <div className="flex items-center gap-2">
              <span className="font-bold text-zinc-900 text-sm">Auto-Call Failed Attempts</span>
              <span className="px-2 py-0.5 rounded text-[10px] font-mono font-semibold bg-emerald-100 text-emerald-800">
                AI Automated
              </span>
            </div>
            <p className="text-zinc-600 text-xs leading-relaxed">
              Automatically retry calls that end with a <b>Busy</b>, <b>Not Answered</b>,{' '}
              <b>Call Failed</b>, or <b>Connection Issue</b> status.
            </p>
            <p className="text-[11px] text-zinc-500 italic">
              Completed calls, answered calls, and booked appointments are never retried.
            </p>
          </div>

          <label className="relative inline-flex items-center cursor-pointer shrink-0">
            <input
              type="checkbox"
              checked={autoCall}
              onChange={(e) => setAutoCall(e.target.checked)}
              className="sr-only peer"
            />
            <div className="w-11 h-6 bg-zinc-300 peer-focus:outline-none rounded-full peer peer-checked:after:translate-x-full peer-checked:after:border-white after:content-[''] after:absolute after:top-[2px] after:left-[2px] after:bg-white after:border-zinc-300 after:border after:rounded-full after:h-5 after:w-5 after:transition-all peer-checked:bg-emerald-600" />
          </label>
        </div>

        {/* 2. Configuration Settings (Delay & Max Attempts) */}
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
          {/* Retry Delay */}
          <div className="p-4 rounded-xl border border-zinc-200/80 bg-white space-y-2">
            <label className="block text-zinc-700 font-semibold flex items-center justify-between">
              <span className="flex items-center gap-1.5">
                <Clock className="w-3.5 h-3.5 text-zinc-500" />
                <span>Retry After</span>
              </span>
              <span className="text-[11px] font-mono text-zinc-500 font-normal">Waiting period</span>
            </label>
            <select
              value={delayMinutes}
              onChange={(e) => setDelayMinutes(Number(e.target.value))}
              disabled={!autoCall}
              className="w-full px-3 py-2 text-xs border border-zinc-200 rounded-lg bg-zinc-50 focus:outline-none focus:border-zinc-900 disabled:opacity-50 disabled:bg-zinc-100 cursor-pointer font-medium text-zinc-800"
            >
              <option value={5}>5 minutes</option>
              <option value={10}>10 minutes (Recommended)</option>
              <option value={15}>15 minutes</option>
              <option value={30}>30 minutes</option>
              <option value={60}>60 minutes (1 hour)</option>
            </select>
            <p className="text-[11px] text-zinc-500">
              Time the system waits after a call ends before placing the next automated attempt.
            </p>
          </div>

          {/* Maximum Retry Attempts */}
          <div className="p-4 rounded-xl border border-zinc-200/80 bg-white space-y-2">
            <label className="block text-zinc-700 font-semibold flex items-center justify-between">
              <span className="flex items-center gap-1.5">
                <RotateCcw className="w-3.5 h-3.5 text-zinc-500" />
                <span>Maximum Retry Attempts</span>
              </span>
              <span className="text-[11px] font-mono text-zinc-500 font-normal">Per record limit</span>
            </label>
            <select
              value={maxAttempts}
              onChange={(e) => setMaxAttempts(Number(e.target.value))}
              className="w-full px-3 py-2 text-xs border border-zinc-200 rounded-lg bg-zinc-50 focus:outline-none focus:border-zinc-900 cursor-pointer font-medium text-zinc-800"
            >
              <option value={1}>1 attempt max</option>
              <option value={2}>2 attempts max</option>
              <option value={3}>3 attempts max (Standard)</option>
              <option value={4}>4 attempts max</option>
              <option value={5}>5 attempts max</option>
            </select>
            <p className="text-[11px] text-zinc-500">
              Caps attempts per customer to prevent endless calling loops.
            </p>
          </div>
        </div>

        {/* 3. Calling Mode Explanation Box */}
        <div
          className={`p-4 rounded-xl border text-xs leading-relaxed space-y-1.5 ${
            autoCall
              ? 'bg-emerald-50/60 border-emerald-200/80 text-emerald-950'
              : 'bg-zinc-50 border-zinc-200 text-zinc-700'
          }`}
        >
          <div className="flex items-center gap-2 font-bold text-xs">
            {autoCall ? (
              <>
                <Sparkles className="w-4 h-4 text-emerald-600 shrink-0" />
                <span>Automatic Mode Active</span>
              </>
            ) : (
              <>
                <ShieldAlert className="w-4 h-4 text-zinc-500 shrink-0" />
                <span>Manual Retry Mode Active</span>
              </>
            )}
          </div>
          <p className="text-[11px] text-zinc-600">
            {autoCall
              ? `Eligible failed attempts (Busy, Not Answered, Call Failed, Connection Issue) are automatically queued and retried by the AI agent after ${delayMinutes} minutes (up to ${maxAttempts} attempts max), respecting concurrency limits.`
              : 'Automatic retries are paused. Existing queued auto-calls will not initiate. You can manually retry any failed call attempt anytime directly from the Instant Calls table using the Call button.'}
          </p>
          <p className="text-[10px] text-zinc-500 font-mono">
            Manual retries remain available in the Instant Calls section regardless of this toggle.
          </p>
        </div>

        {/* Save Button */}
        <div className="flex items-center justify-end pt-2">
          <button
            type="submit"
            disabled={saving}
            className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl bg-zinc-900 hover:bg-zinc-800 text-white text-xs font-semibold transition disabled:opacity-50 cursor-pointer shadow-xs"
          >
            {saving ? (
              <>
                <RefreshCw className="w-3.5 h-3.5 animate-spin" />
                Saving...
              </>
            ) : (
              <>
                <Zap className="w-3.5 h-3.5" />
                Save Calling Settings
              </>
            )}
          </button>
        </div>
      </form>
    </div>
  );
};

export default CallingSettingsSection;
