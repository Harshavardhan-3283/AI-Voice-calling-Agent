import React, { useState, useEffect } from 'react';
import {
  Building2,
  PhoneCall,
  IndianRupee,
  CheckCircle2,
  PhoneOff,
  RefreshCw,
  ArrowRight,
  ShieldCheck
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

  return (
    <div className="space-y-6 max-w-6xl mx-auto">
      {/* Header Banner */}
      <div className="flex flex-col md:flex-row md:items-center justify-between gap-4 bg-zinc-900 border border-zinc-800 rounded-2xl p-6 text-white shadow-sm">
        <div>
          <div className="flex items-center gap-2 mb-1.5">
            <span className="px-2.5 py-0.5 rounded-full text-[10px] font-semibold uppercase tracking-wider bg-emerald-500/20 text-emerald-300 border border-emerald-500/30">
              Operations Control
            </span>
            <span className="text-xs text-zinc-400 font-mono">Company Admin</span>
          </div>
          <h1 className="text-2xl font-bold tracking-tight text-white">
            AI Voice Calling Platform Dashboard
          </h1>
          <p className="text-xs text-zinc-300 mt-1 max-w-2xl">
            Internal executive dashboard for client account management, autonomous calling telemetry, and billing overview.
          </p>
        </div>

        <div className="flex items-center gap-2.5">
          <button
            onClick={fetchOverview}
            disabled={loading}
            className="flex items-center gap-1.5 px-3.5 py-2 bg-zinc-800 hover:bg-zinc-700 text-zinc-200 rounded-xl text-xs font-medium border border-zinc-700 transition"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${loading ? 'animate-spin text-emerald-400' : ''}`} />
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
          className="bg-white p-5 rounded-2xl border border-zinc-200/90 shadow-xs hover:border-zinc-400 transition cursor-pointer flex flex-col justify-between"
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
          className="bg-white p-5 rounded-2xl border border-zinc-200/90 shadow-xs hover:border-emerald-300 transition cursor-pointer flex flex-col justify-between"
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

        {/* 3. Deactivated Clients */}
        <div
          onClick={() => onNavigateToSection('master-clients')}
          className="bg-white p-5 rounded-2xl border border-zinc-200/90 shadow-xs hover:border-zinc-400 transition cursor-pointer flex flex-col justify-between"
        >
          <div className="flex items-center justify-between text-zinc-500 mb-3">
            <span className="text-xs font-semibold uppercase tracking-wider text-zinc-500">
              Deactivated Clients
            </span>
            <div className="w-8 h-8 rounded-xl bg-zinc-100 flex items-center justify-center text-zinc-500">
              <PhoneOff className="w-4 h-4" />
            </div>
          </div>
          <div className="text-3xl font-bold text-zinc-600 tracking-tight">
            {loading ? '—' : kpis?.deactivated_clients ?? 0}
          </div>
          <div className="text-xs text-zinc-400 mt-2 flex items-center justify-between">
            <span>Preserved data</span>
            <ArrowRight className="w-3.5 h-3.5 text-zinc-300" />
          </div>
        </div>

        {/* 4. Total AI Calls */}
        <div
          onClick={() => onNavigateToSection('revision-billing')}
          className="bg-white p-5 rounded-2xl border border-zinc-200/90 shadow-xs hover:border-emerald-300 transition cursor-pointer flex flex-col justify-between"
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

        {/* 5. Current Billing */}
        <div
          onClick={() => onNavigateToSection('revision-billing')}
          className="bg-white p-5 rounded-2xl border border-emerald-200 shadow-xs hover:border-emerald-400 bg-emerald-50/20 transition cursor-pointer flex flex-col justify-between"
        >
          <div className="flex items-center justify-between text-emerald-800 mb-3">
            <span className="text-xs font-semibold uppercase tracking-wider">
              Current Billing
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

      {/* Quick Navigation Cards */}
      <div className="grid grid-cols-1 md:grid-cols-3 gap-4 pt-2">
        <div
          onClick={() => onNavigateToSection('master-clients')}
          className="p-5 bg-white rounded-2xl border border-zinc-200 hover:border-zinc-400 transition cursor-pointer shadow-xs space-y-2"
        >
          <div className="text-xs font-bold text-zinc-900 flex items-center justify-between">
            <span>Master → Clients</span>
            <ArrowRight className="w-4 h-4 text-zinc-400" />
          </div>
          <p className="text-xs text-zinc-500">
            View 12-column client table, toggle active/deactivated status, and inspect individual client usage metrics.
          </p>
        </div>

        <div
          onClick={() => onNavigateToSection('master-creations')}
          className="p-5 bg-white rounded-2xl border border-zinc-200 hover:border-zinc-400 transition cursor-pointer shadow-xs space-y-2"
        >
          <div className="text-xs font-bold text-zinc-900 flex items-center justify-between">
            <span>Master → Master Creations</span>
            <ArrowRight className="w-4 h-4 text-zinc-400" />
          </div>
          <p className="text-xs text-zinc-500">
            Onboard clients with business details, rate, and platform permissions (languages, projects, users, calling minutes). Email is the portal login; share the one-time password after create.
          </p>
        </div>

        <div
          onClick={() => onNavigateToSection('revision-billing')}
          className="p-5 bg-white rounded-2xl border border-zinc-200 hover:border-zinc-400 transition cursor-pointer shadow-xs space-y-2"
        >
          <div className="text-xs font-bold text-zinc-900 flex items-center justify-between">
            <span>Revision & Billing</span>
            <ArrowRight className="w-4 h-4 text-zinc-400" />
          </div>
          <p className="text-xs text-zinc-500">
            Switch clients from the dropdown to view call usage like the client Calls page, with read-only payment status.
          </p>
        </div>
      </div>
    </div>
  );
};
