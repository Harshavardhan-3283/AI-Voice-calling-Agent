import React, { useState, useEffect } from 'react';
import {
  Building2,
  PhoneCall,
  IndianRupee,
  CheckCircle2,
  Clock,
  RefreshCw,
  ArrowRight,
} from 'lucide-react';
import { api } from '../../services/api';
import { AdminDashboardOverviewData } from '../../types';

interface AdminDashboardOverviewPageProps {
  onInspectClient?: (clientId: string) => void;
  onNavigateToSection: (section: string) => void;
}

export const AdminDashboardOverviewPage: React.FC<AdminDashboardOverviewPageProps> = ({
  onNavigateToSection,
}) => {
  const [data, setData] = useState<AdminDashboardOverviewData | null>(null);
  const [loading, setLoading] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);

  const fetchOverview = async () => {
    try {
      setLoading(true);
      setError(null);
      const res = await api.getCompanyOverview();
      if (res && res.top_kpis) {
        setData(res);
      }
    } catch (err: any) {
      setError(err?.message || 'Failed to load overview');
      setData(null);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    fetchOverview();
  }, []);

  const kpis = data?.top_kpis;
  const callingMinutes =
    kpis?.total_calling_minutes ?? data?.usage_overview?.total_calling_minutes ?? 0;

  return (
    <div className="space-y-6 max-w-6xl mx-auto">
      {/* Header Banner */}
      <div className="flex flex-col md:flex-row md:items-start md:justify-between gap-3">
        <div>
          <div className="flex items-center gap-2 mb-1">
            <span className="px-2.5 py-0.5 rounded-full text-[10px] font-semibold uppercase tracking-wider bg-emerald-50 text-emerald-800 border border-emerald-200">
              Operations Control
            </span>
          </div>
          <h1 className="text-xl font-bold tracking-tight text-zinc-950">
            AI Voice Calling Platform Dashboard
          </h1>
          <p className="text-xs text-zinc-600 mt-0.5 max-w-2xl">
            Internal executive dashboard for client account management, autonomous calling telemetry, and billing overview.
          </p>
        </div>

        <div className="flex items-center gap-2.5 self-start">
          <button
            onClick={fetchOverview}
            disabled={loading}
            className="flex items-center gap-1.5 px-3.5 py-2 bg-white hover:bg-zinc-50 text-zinc-700 rounded-lg text-xs font-medium border border-zinc-200 transition"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${loading ? 'animate-spin text-emerald-600' : ''}`} />
            <span>Refresh</span>
          </button>
        </div>
      </div>

      {/* Error state */}
      {error && (
        <div className="p-4 bg-red-50 border border-red-200 rounded-xl flex items-center justify-between text-red-800 text-xs">
          <span>{error}</span>
          <button onClick={fetchOverview} className="font-semibold underline">Retry</button>
        </div>
      )}

      {/* ONLY 5 DASHBOARD KPI CARDS */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-4">
        {/* 1. Total Clients */}
        <div
          onClick={() => onNavigateToSection('master-clients')}
          className="hover:border-zinc-400 transition cursor-pointer flex flex-col justify-between"
        >
          <div className="flex items-center justify-between text-zinc-500 mb-3">
            <span className="text-xs font-semibold uppercase tracking-wider text-zinc-500">
              Total Clients
            </span>
            <div className="w-8 h-8 rounded-xl bg-zinc-100 flex items-center justify-center text-zinc-700">
              <Building2 className="w-4 h-4" />
            </div>
          </div>
          <div className="text-3xl font-bold text-zinc-900 tracking-tight">
            {loading ? '—' : kpis?.total_clients ?? 0}
          </div>
          <div className="text-xs text-zinc-500 mt-2 flex items-center justify-between">
            <span>Platform tenants</span>
            <ArrowRight className="w-3.5 h-3.5 text-zinc-400" />
          </div>
        </div>

        {/* 2. Active Clients */}
        <div
          onClick={() => onNavigateToSection('master-clients')}
          className="hover:border-emerald-300 transition cursor-pointer flex flex-col justify-between"
        >
          <div className="flex items-center justify-between text-emerald-600 mb-3">
            <span className="text-xs font-semibold uppercase tracking-wider text-emerald-700">
              Active Clients
            </span>
            <div className="w-8 h-8 rounded-xl bg-emerald-50 flex items-center justify-center text-emerald-700 border border-emerald-100">
              <CheckCircle2 className="w-4 h-4" />
            </div>
          </div>
          <div className="text-3xl font-bold text-emerald-700 tracking-tight">
            {loading ? '—' : kpis?.active_clients ?? 0}
          </div>
          <div className="text-xs text-emerald-600 mt-2 font-medium flex items-center justify-between">
            <span>Running campaigns</span>
            <ArrowRight className="w-3.5 h-3.5 text-emerald-500" />
          </div>
        </div>

        {/* 3. Total AI Calls */}
        <div
          onClick={() => onNavigateToSection('revision-billing')}
          className="hover:border-emerald-300 transition cursor-pointer flex flex-col justify-between"
        >
          <div className="flex items-center justify-between text-emerald-600 mb-3">
            <span className="text-xs font-semibold uppercase tracking-wider text-emerald-700">
              Total AI Calls
            </span>
            <div className="w-8 h-8 rounded-xl bg-emerald-50 flex items-center justify-center text-emerald-700 border border-emerald-100">
              <PhoneCall className="w-4 h-4" />
            </div>
          </div>
          <div className="text-3xl font-bold text-zinc-900 tracking-tight">
            {loading ? '—' : kpis?.total_ai_calls?.toLocaleString('en-IN') ?? 0}
          </div>
          <div className="text-xs text-emerald-600 mt-2 font-medium flex items-center justify-between">
            <span>Autonomous calls</span>
            <ArrowRight className="w-3.5 h-3.5 text-emerald-500" />
          </div>
        </div>

        {/* 4. Total Calling Minutes */}
        <div
          onClick={() => onNavigateToSection('revision-billing')}
          className="hover:border-zinc-400 transition cursor-pointer flex flex-col justify-between"
        >
          <div className="flex items-center justify-between text-zinc-500 mb-3">
            <span className="text-xs font-semibold uppercase tracking-wider text-zinc-500">
              Total Calling Minutes
            </span>
            <div className="w-8 h-8 rounded-xl bg-zinc-100 flex items-center justify-center text-zinc-700">
              <Clock className="w-4 h-4" />
            </div>
          </div>
          <div className="text-3xl font-bold text-zinc-900 tracking-tight">
            {loading ? '—' : `${Number(callingMinutes).toLocaleString('en-IN')}m`}
          </div>
          <div className="text-xs text-zinc-500 mt-2 flex items-center justify-between">
            <span>Conversation time</span>
            <ArrowRight className="w-3.5 h-3.5 text-zinc-400" />
          </div>
        </div>

        {/* 5. Overall Billing */}
        <div
          onClick={() => onNavigateToSection('revision-billing')}
          className="bg-white p-5 rounded-2xl border border-emerald-200 shadow-xs hover:border-emerald-400 bg-emerald-50/20 transition cursor-pointer flex flex-col justify-between"
        >
          <div className="flex items-center justify-between text-emerald-800 mb-3">
            <span className="text-xs font-semibold uppercase tracking-wider">
              Overall Billing
            </span>
            <div className="w-8 h-8 rounded-xl bg-emerald-100 flex items-center justify-center text-emerald-800">
              <IndianRupee className="w-4 h-4" />
            </div>
          </div>
          <div className="text-3xl font-bold text-emerald-900 tracking-tight font-mono">
            {loading ? '—' : `₹${kpis?.current_billing_inr?.toLocaleString('en-IN') ?? 0}`}
          </div>
          <div className="text-xs text-emerald-700 mt-2 font-medium flex items-center justify-between">
            <span>Minute charges billed</span>
            <ArrowRight className="w-3.5 h-3.5 text-emerald-600" />
          </div>
        </div>
      </div>

    </div>
  );
};
