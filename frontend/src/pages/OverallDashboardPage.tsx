import React, { useEffect, useState, useCallback } from 'react';
import {
  Calendar,
  PhoneCall,
  Zap,
  PhoneIncoming,
  Clock,
  CreditCard,
  CheckCircle2,
  AlertCircle,
  Clock3,
  Filter,
  RefreshCw,
  FolderKanban,
  ArrowRight,
  TrendingUp,
} from 'lucide-react';
import { api } from '../services/api';
import { clientHasBilling, getAuthUser } from '../services/authContext';
import {
  OverallDashboardResponse,
  OverallDashboardProject,
  OverallDashboardStats,
} from '../types';

interface OverallDashboardPageProps {
  onNavigateToProjects?: () => void;
}

export const OverallDashboardPage: React.FC<OverallDashboardPageProps> = ({
  onNavigateToProjects: _onNavigateToProjects,
}) => {
  const authUser = getAuthUser();
  const hasBilling = clientHasBilling(authUser);
  const [data, setData] = useState<OverallDashboardResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // Filters
  const [selectedProjectId, setSelectedProjectId] = useState<string>('ALL');
  const [selectedStatus, setSelectedStatus] = useState<string>('ALL');
  const [viewMode, setViewMode] = useState<'monthly' | 'yearly'>('monthly');

  const loadData = useCallback(async (isSilent = false) => {
    if (!isSilent) setLoading(true);
    else setRefreshing(true);
    setError(null);

    try {
      const res = await api.getOverallDashboard(selectedProjectId, selectedStatus, viewMode);
      setData(res);
    } catch (err: any) {
      console.error('Failed to load overall dashboard:', err);
      setError(err?.message || 'Failed to load overall dashboard statistics and billing data');
    } finally {
      setLoading(false);
      setRefreshing(false);
    }
  }, [selectedProjectId, selectedStatus, viewMode]);

  useEffect(() => {
    loadData();
  }, [loadData]);

  const stats: OverallDashboardStats = data?.statistics || {
    all_calls: 0,
    number_calls: 0,
    instant_calls: 0,
    total_duration_seconds: 0,
    total_duration: '0m 00s',
    total_bill: 0,
    total_paid: 0,
    total_pending: 0,
  };

  const projects: OverallDashboardProject[] = data?.projects || [
    { id: 'ALL', name: 'All Projects', is_default: false, color: '#059669' },
  ];

  const formatCurrency = (amount: number) => {
    return new Intl.NumberFormat('en-IN', {
      style: 'currency',
      currency: 'INR',
      minimumFractionDigits: 2,
      maximumFractionDigits: 2,
    }).format(amount);
  };

  const renderStatusBadge = (status: string) => {
    const s = (status || '').toUpperCase();
    if (s === 'PAID') {
      return (
        <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] font-semibold bg-emerald-50 text-emerald-700 border border-emerald-200">
          <CheckCircle2 className="w-3 h-3 text-emerald-600" />
          Paid
        </span>
      );
    }
    if (s === 'PENDING') {
      return (
        <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] font-semibold bg-amber-50 text-amber-700 border border-amber-200">
          <Clock3 className="w-3 h-3 text-amber-600" />
          Pending
        </span>
      );
    }
    return (
      <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] font-semibold bg-rose-50 text-rose-700 border border-rose-200">
        <AlertCircle className="w-3 h-3 text-rose-600" />
        {status || 'Due'}
      </span>
    );
  };

  return (
    <div className="space-y-4 sm:space-y-5">
      {/* Header Bar */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <div className="flex items-center gap-2">
            <h2 className="text-xl font-bold tracking-tight text-[#111113]">Overall Dashboard</h2>
            <span className="inline-flex items-center px-2 py-0.5 rounded text-[10px] font-semibold bg-zinc-900 text-white tracking-wider uppercase">
              {getAuthUser()?.client_role_name || (getAuthUser()?.is_super_admin ? 'Super Admin' : 'Team Member')}
            </span>
          </div>
          <p className="text-xs text-[#716a65] mt-0.5">
            {hasBilling
              ? 'Consolidated project records, call volume breakdown, and monthly & yearly billing details.'
              : 'Consolidated project records and call volume. Plan minutes only — no per-minute billing.'}
          </p>
        </div>

        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={() => loadData(true)}
            disabled={loading || refreshing}
            className="flex items-center gap-1.5 text-xs text-[#111113] hover:bg-[#f4ebe3] px-3.5 py-1.5 rounded-full border border-[#e6d8ce] bg-[#fdfaf7] transition shadow-2xs disabled:opacity-50 cursor-pointer"
            title="Refresh statistics and records"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${refreshing ? 'animate-spin text-emerald-600' : 'text-[#716a65]'}`} />
            <span>{refreshing ? 'Refreshing...' : 'Refresh'}</span>
          </button>
        </div>
      </div>

      {/* Filter Row & View Mode Switcher */}
      <div className="flex flex-col md:flex-row md:items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-3">
          {/* Project Filter */}
          <div className="flex items-center gap-1.5">
            <span className="text-[10px] font-semibold uppercase tracking-wider text-[#716a65] flex items-center gap-1">
              <FolderKanban className="w-3 h-3 text-zinc-400" />
              Project:
            </span>
            <select
              value={selectedProjectId}
              onChange={(e) => setSelectedProjectId(e.target.value)}
              className="text-xs font-semibold bg-[#fdfaf7] text-[#111113] border border-[#e6d8ce] rounded-full px-3.5 py-1.5 focus:outline-none focus:border-[#111113] cursor-pointer shadow-2xs"
            >
              {projects.map((proj) => (
                <option key={proj.id} value={proj.id}>
                  {proj.name} {proj.is_default ? '(Default)' : ''}
                </option>
              ))}
            </select>
          </div>

          {/* Status Filter — PAYG payment status only */}
          {hasBilling && (
          <div className="flex items-center gap-1.5">
            <span className="text-[10px] font-semibold uppercase tracking-wider text-[#716a65] flex items-center gap-1">
              <Filter className="w-3 h-3 text-zinc-400" />
              Status:
            </span>
            <select
              value={selectedStatus}
              onChange={(e) => setSelectedStatus(e.target.value)}
              className="text-xs font-semibold bg-[#fdfaf7] text-[#111113] border border-[#e6d8ce] rounded-full px-3.5 py-1.5 focus:outline-none focus:border-[#111113] cursor-pointer shadow-2xs"
            >
              <option value="ALL">All</option>
              <option value="PAID">Paid</option>
              <option value="DUE">Due</option>
            </select>
          </div>
          )}
        </div>

        {/* View Mode Switcher Toggle */}
        <div className="flex items-center self-start md:self-auto bg-[#f4ebe3] p-1 rounded-full border border-[#e6d8ce]">
          <button
            type="button"
            onClick={() => setViewMode('monthly')}
            className={`px-3.5 py-1 rounded-full text-xs font-medium transition cursor-pointer ${
              viewMode === 'monthly'
                ? 'bg-[#111113] text-white font-semibold shadow-2xs'
                : 'text-[#716a65] hover:text-[#111113]'
            }`}
          >
            Monthly Breakdown
          </button>
          <button
            type="button"
            onClick={() => setViewMode('yearly')}
            className={`px-3.5 py-1 rounded-full text-xs font-medium transition cursor-pointer ${
              viewMode === 'yearly'
                ? 'bg-[#111113] text-white font-semibold shadow-2xs'
                : 'text-[#716a65] hover:text-[#111113]'
            }`}
          >
            Yearly Breakdown
          </button>
        </div>
      </div>

      {/* Error Notice */}
      {error && (
        <div className="p-3.5 bg-rose-50 border border-rose-200 rounded-xl flex items-start gap-2.5 text-rose-800 text-xs">
          <AlertCircle className="w-4 h-4 shrink-0 mt-0.5 text-rose-600" />
          <div className="flex-1">
            <span className="font-semibold">Error loading records:</span> {error}
          </div>
          <button
            type="button"
            onClick={() => loadData()}
            className="underline font-semibold hover:text-rose-950 cursor-pointer"
          >
            Retry
          </button>
        </div>
      )}

      {/* Over All Projects Stats (KPI Cards) */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3 sm:gap-4">
        {/* Card 1: All Calls */}
        <div className="bg-white rounded-xl border border-zinc-200/80 p-3.5 shadow-sm hover:border-zinc-300 transition">
          <div className="flex items-center justify-between">
            <span className="text-[10px] font-semibold text-[#716a65] uppercase tracking-wider">All Calls</span>
            <div className="w-7 h-7 rounded-lg bg-zinc-100 flex items-center justify-center text-[#111113]">
              <PhoneCall className="w-3.5 h-3.5" />
            </div>
          </div>
          <div className="mt-1 flex items-baseline gap-1.5">
            <span className="text-lg font-bold text-[#111113] font-mono">
              {stats.all_calls.toLocaleString()}
            </span>
            <span className="text-[11px] text-[#716a65] font-medium">calls recorded</span>
          </div>
          <div className="mt-2.5 pt-2.5 border-t border-zinc-100 flex items-center gap-2 text-[11px]">
            <span className="inline-flex items-center gap-1 font-medium text-sky-700 bg-sky-50 px-1.5 py-0.5 rounded text-[10px]">
              <PhoneIncoming className="w-3 h-3 text-sky-600" />
              Number: {stats.number_calls}
            </span>
            <span className="inline-flex items-center gap-1 font-medium text-amber-700 bg-amber-50 px-1.5 py-0.5 rounded text-[10px]">
              <Zap className="w-3 h-3 text-amber-600" />
              Instant: {stats.instant_calls}
            </span>
          </div>
        </div>

        {/* Card 2: Duration */}
        <div className="bg-white rounded-xl border border-zinc-200/80 p-3.5 shadow-sm hover:border-zinc-300 transition">
          <div className="flex items-center justify-between">
            <span className="text-[10px] font-semibold text-[#716a65] uppercase tracking-wider">Total Duration</span>
            <div className="w-7 h-7 rounded-lg bg-emerald-50 flex items-center justify-center text-emerald-700">
              <Clock className="w-3.5 h-3.5" />
            </div>
          </div>
          <div className="mt-1 flex items-baseline gap-1.5">
            <span className="text-lg font-bold text-[#111113] font-mono">{stats.total_duration}</span>
            <span className="text-[11px] text-[#716a65] font-medium">calling time</span>
          </div>
          <div className="mt-2.5 pt-2.5 border-t border-zinc-100 flex items-center justify-between text-[11px] text-[#716a65]">
            <span>Voice calling usage</span>
            <span className="font-semibold text-[#111113]">{stats.all_calls > 0 ? `${stats.all_calls} calls tracked` : 'No calls yet'}</span>
          </div>
        </div>

        {/* Card 3: Bill (PAYG) or Plan minutes (subscription) */}
        {hasBilling ? (
        <div className="bg-white rounded-xl border border-zinc-200/80 p-3.5 shadow-sm hover:border-zinc-300 transition">
          <div className="flex items-center justify-between">
            <span className="text-[10px] font-semibold text-[#716a65] uppercase tracking-wider">Total Billed</span>
            <div className="w-7 h-7 rounded-lg bg-indigo-50 flex items-center justify-center text-indigo-700">
              <CreditCard className="w-3.5 h-3.5" />
            </div>
          </div>
          <div className="mt-1 flex items-baseline gap-1.5">
            <span className="text-lg font-bold text-[#111113] font-mono">{formatCurrency(stats.total_bill)}</span>
            <span className="text-[11px] text-[#716a65] font-medium">incl. 18% GST</span>
          </div>
          <div className="mt-2.5 pt-2.5 border-t border-zinc-100 flex items-center justify-between text-[11px] text-[#716a65]">
            <span>Org base rate</span>
            <span className="font-semibold text-[#111113]">
              ₹{(data?.applied_rate_per_minute || 4.5).toFixed(2)}/min
            </span>
          </div>
        </div>
        ) : (
        <div className="bg-white rounded-xl border border-zinc-200/80 p-3.5 shadow-sm hover:border-zinc-300 transition">
          <div className="flex items-center justify-between">
            <span className="text-[10px] font-semibold text-[#716a65] uppercase tracking-wider">Plan Minutes</span>
            <div className="w-7 h-7 rounded-lg bg-emerald-50 flex items-center justify-center text-emerald-700">
              <Clock className="w-3.5 h-3.5" />
            </div>
          </div>
          <div className="mt-1 flex items-baseline gap-1.5">
            <span className="text-lg font-bold text-[#111113] font-mono">
              {(authUser?.minutes_used ?? 0).toFixed(0)} / {authUser?.included_minutes ?? '—'}
            </span>
            <span className="text-[11px] text-[#716a65] font-medium">this month</span>
          </div>
          <div className="mt-2.5 pt-2.5 border-t border-zinc-100 flex items-center justify-between text-[11px] text-[#716a65]">
            <span>{authUser?.plan_tier || 'Subscription'}</span>
            <span className="font-semibold text-[#111113]">No per-minute billing</span>
          </div>
        </div>
        )}

        {/* Card 4: Settlement (PAYG only) */}
        {hasBilling ? (
        <div className="bg-white rounded-xl border border-zinc-200/80 p-3.5 shadow-sm hover:border-zinc-300 transition">
          <div className="flex items-center justify-between">
            <span className="text-[10px] font-semibold text-[#716a65] uppercase tracking-wider">Settlement Overview</span>
            <div className="w-7 h-7 rounded-lg bg-emerald-50 flex items-center justify-center text-emerald-700">
              <CheckCircle2 className="w-3.5 h-3.5" />
            </div>
          </div>
          <div className="mt-1 flex items-baseline gap-1.5">
            <span className="text-lg font-bold text-emerald-600 font-mono">
              {formatCurrency(stats.total_paid)}
            </span>
            <span className="text-[11px] text-[#716a65] font-medium">Paid</span>
          </div>
          <div className="mt-2.5 pt-2.5 border-t border-zinc-100 flex items-center justify-between text-[11px]">
            <span className="text-[#716a65]">Pending settlement:</span>
            <span
              className={`font-semibold font-mono ${
                stats.total_pending > 0 ? 'text-amber-600' : 'text-[#111113]'
              }`}
            >
              {formatCurrency(stats.total_pending)}
            </span>
          </div>
        </div>
        ) : (
        <div className="bg-white rounded-xl border border-zinc-200/80 p-3.5 shadow-sm hover:border-zinc-300 transition">
          <div className="flex items-center justify-between">
            <span className="text-[10px] font-semibold text-[#716a65] uppercase tracking-wider">Minutes Left</span>
            <div className="w-7 h-7 rounded-lg bg-zinc-100 flex items-center justify-center text-[#111113]">
              <Zap className="w-3.5 h-3.5" />
            </div>
          </div>
          <div className="mt-1 flex items-baseline gap-1.5">
            <span className={`text-lg font-bold font-mono ${authUser?.quota_exhausted ? 'text-rose-600' : 'text-[#111113]'}`}>
              {authUser?.minutes_remaining != null
                ? Number(authUser.minutes_remaining).toFixed(0)
                : Math.max(0, Number(authUser?.included_minutes || 0) - Number(authUser?.minutes_used || 0)).toFixed(0)}
            </span>
            <span className="text-[11px] text-[#716a65] font-medium">remaining</span>
          </div>
          <div className="mt-2.5 pt-2.5 border-t border-zinc-100 flex items-center justify-between text-[11px] text-[#716a65]">
            <span>Calling</span>
            <span
              className={`font-semibold ${
                authUser?.subscription_expired || authUser?.quota_exhausted
                  ? 'text-rose-600'
                  : 'text-emerald-700'
              }`}
            >
              {authUser?.subscription_expired
                ? 'Paused — subscription expired'
                : authUser?.quota_exhausted
                  ? 'Paused — quota exhausted'
                  : 'Active'}
            </span>
          </div>
        </div>
        )}
      </div>

      {/* Main Records Table Section */}
      <div className="bg-white rounded-xl border border-zinc-200/80 overflow-hidden shadow-sm">
        {/* Table Section Header */}
        <div className="px-4 py-3 border-b border-zinc-200 flex flex-col sm:flex-row sm:items-center sm:justify-between gap-2.5 bg-zinc-50/70">
          <div>
            <h2 className="text-xs font-bold text-[#111113] flex items-center gap-1.5">
              <Calendar className="w-3.5 h-3.5 text-[#716a65]" />
              {viewMode === 'monthly'
                ? hasBilling
                  ? 'Monthly Billing & Usage Records'
                  : 'Monthly Usage Records'
                : hasBilling
                  ? 'Yearly Billing & Usage Records'
                  : 'Yearly Usage Records'}
            </h2>
            <p className="text-[11px] text-[#716a65] mt-0.5">
              {selectedProjectId === 'ALL'
                ? 'Showing consolidated records across all configured projects'
                : `Filtered for project: ${data?.selected_project_name || 'Selected project'}`}
              {data?.records_from_period
                ? ` · Since ${data.records_from_period} (subscription start)`
                : ''}
            </p>
          </div>
          <div className="flex items-center gap-2">
            <span className="text-[11px] font-medium text-[#716a65] bg-white border border-zinc-200 px-2 py-0.5 rounded-md">
              {viewMode === 'monthly'
                ? `${data?.monthly_records?.length || 0} Month${(data?.monthly_records?.length || 0) === 1 ? '' : 's'}`
                : `${data?.yearly_records?.length || 0} Year${(data?.yearly_records?.length || 0) === 1 ? '' : 's'}`}
            </span>
          </div>
        </div>

        {/* Loading Skeleton */}
        {loading && (
          <div className="p-10 text-center">
            <RefreshCw className="w-5 h-5 animate-spin text-zinc-400 mx-auto mb-2" />
            <p className="text-xs text-[#716a65]">Loading overall billing records...</p>
          </div>
        )}

        {/* Monthly View Table */}
        {!loading && viewMode === 'monthly' && (
          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse">
              <thead>
                <tr className="border-b border-zinc-200 bg-zinc-50/80 text-[10px] font-semibold text-[#716a65] uppercase tracking-wider">
                  <th className="py-2.5 px-3">Month</th>
                  <th className="py-2.5 px-3 text-center">All calls</th>
                  <th className="py-2.5 px-3 text-center">Number</th>
                  <th className="py-2.5 px-3 text-center">Instant</th>
                  <th className="py-2.5 px-3 text-right">Duration</th>
                  {hasBilling && <th className="py-2.5 px-3 text-right">Bill</th>}
                  {hasBilling && <th className="py-2.5 px-3 text-center">Status</th>}
                  {hasBilling && <th className="py-2.5 px-3">Payment</th>}
                </tr>
              </thead>
              <tbody className="divide-y divide-zinc-200 text-xs">
                {(data?.monthly_records || []).length === 0 ? (
                  <tr>
                    <td colSpan={hasBilling ? 8 : 5} className="py-10 text-center text-[#716a65] text-xs">
                      No monthly usage records found for the selected filters.
                    </td>
                  </tr>
                ) : (
                  (data?.monthly_records || []).map((row, idx) => (
                    <tr
                      key={row.period_key || idx}
                      className="hover:bg-[#f9f3ee]/80 transition-colors"
                    >
                      <td className="py-2.5 px-3 font-semibold text-[#111113] flex items-center gap-1.5">
                        <Calendar className="w-3.5 h-3.5 text-zinc-400" />
                        <span>{row.period}</span>
                      </td>
                      <td className="py-2.5 px-3 text-center font-bold text-[#111113] font-mono">
                        {row.all_calls}
                      </td>
                      <td className="py-2.5 px-3 text-center text-[#716a65]">
                        <span className="inline-flex items-center px-1.5 py-0.5 rounded bg-zinc-100 text-[#111113] font-mono text-[10px]">
                          {row.number_calls}
                        </span>
                      </td>
                      <td className="py-2.5 px-3 text-center text-[#716a65]">
                        <span className="inline-flex items-center px-1.5 py-0.5 rounded bg-amber-50 text-amber-800 font-mono text-[10px]">
                          {row.instant_calls}
                        </span>
                      </td>
                      <td className="py-2.5 px-3 text-right font-medium text-[#111113] font-mono">
                        {row.duration}
                      </td>
                      {hasBilling && (
                      <td className="py-2.5 px-3 text-right font-bold text-[#111113] font-mono">
                        {formatCurrency(row.bill)}
                      </td>
                      )}
                      {hasBilling && (
                      <td className="py-2.5 px-3 text-center">
                        {renderStatusBadge(row.status)}
                      </td>
                      )}
                      {hasBilling && (
                      <td className="py-2.5 px-3 font-medium text-[#716a65]">
                        {row.payment || '—'}
                      </td>
                      )}
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>
        )}

        {/* Yearly View Table */}
        {!loading && viewMode === 'yearly' && (
          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse">
              <thead>
                <tr className="border-b border-zinc-200 bg-zinc-50/80 text-[10px] font-semibold text-[#716a65] uppercase tracking-wider">
                  <th className="py-2.5 px-3">Year</th>
                  <th className="py-2.5 px-3 text-center">All calls</th>
                  <th className="py-2.5 px-3 text-center">Number</th>
                  <th className="py-2.5 px-3 text-center">Instant</th>
                  <th className="py-2.5 px-3 text-right">Duration</th>
                  {hasBilling && <th className="py-2.5 px-3 text-right">Bill</th>}
                  {hasBilling && <th className="py-2.5 px-3 text-center">Status</th>}
                  {hasBilling && <th className="py-2.5 px-3">Payment</th>}
                  <th className="py-2.5 px-3 text-right">Action</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-zinc-200 text-xs">
                {(data?.yearly_records || []).length === 0 ? (
                  <tr>
                    <td colSpan={hasBilling ? 9 : 6} className="py-10 text-center text-[#716a65] text-xs">
                      No yearly usage records found for the selected filters.
                    </td>
                  </tr>
                ) : (
                  (data?.yearly_records || []).map((row, idx) => (
                    <tr
                      key={row.period_key || idx}
                      className="hover:bg-[#f9f3ee]/80 transition-colors"
                    >
                      <td className="py-2.5 px-3 font-bold text-[#111113] flex items-center gap-1.5">
                        <TrendingUp className="w-3.5 h-3.5 text-zinc-400" />
                        <span>{row.year}</span>
                      </td>
                      <td className="py-2.5 px-3 text-center font-bold text-[#111113] font-mono">
                        {row.all_calls}
                      </td>
                      <td className="py-2.5 px-3 text-center text-[#716a65]">
                        <span className="inline-flex items-center px-1.5 py-0.5 rounded bg-zinc-100 text-[#111113] font-mono text-[10px]">
                          {row.number_calls}
                        </span>
                      </td>
                      <td className="py-2.5 px-3 text-center text-[#716a65]">
                        <span className="inline-flex items-center px-1.5 py-0.5 rounded bg-amber-50 text-amber-800 font-mono text-[10px]">
                          {row.instant_calls}
                        </span>
                      </td>
                      <td className="py-2.5 px-3 text-right font-medium text-[#111113] font-mono">
                        {row.duration}
                      </td>
                      {hasBilling && (
                      <td className="py-2.5 px-3 text-right font-bold text-[#111113] font-mono">
                        {formatCurrency(row.bill)}
                      </td>
                      )}
                      {hasBilling && (
                      <td className="py-2.5 px-3 text-center">
                        {renderStatusBadge(row.status)}
                      </td>
                      )}
                      {hasBilling && (
                      <td className="py-2.5 px-3 font-medium text-[#716a65]">
                        {row.payment || '—'}
                      </td>
                      )}
                      <td className="py-2.5 px-3 text-right">
                        <button
                          type="button"
                          onClick={() => setViewMode('monthly')}
                          className="inline-flex items-center gap-1 px-2.5 py-1 rounded-md text-[11px] font-semibold text-[#111113] bg-zinc-100 hover:bg-zinc-200 transition cursor-pointer"
                        >
                          <span>View Monthly ({row.year})</span>
                          <ArrowRight className="w-3 h-3" />
                        </button>
                      </td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
};
export default OverallDashboardPage;
