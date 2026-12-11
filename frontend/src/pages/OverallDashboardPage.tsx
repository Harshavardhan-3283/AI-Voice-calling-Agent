import React, { useEffect, useState, useCallback, useMemo } from 'react';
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
  MonthlyBillingRecord,
} from '../types';

interface ProjectGroup {
  id: string;
  name: string;
  color: string;
  statistics: OverallDashboardStats;
  monthly_records: MonthlyBillingRecord[];
}

const MONTH_NAMES = [
  'January', 'February', 'March', 'April', 'May', 'June',
  'July', 'August', 'September', 'October', 'November', 'December',
];

interface OverallDashboardPageProps {
  onNavigateToProjects?: () => void;
}

export const OverallDashboardPage: React.FC<OverallDashboardPageProps> = ({
  onNavigateToProjects: _onNavigateToProjects,
}) => {
  const authUser = getAuthUser();
  const hasBilling = clientHasBilling(authUser);
  const [data, setData] = useState<OverallDashboardResponse | null>(null);
  const [summary, setSummary] = useState<OverallDashboardResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const [projectGroups, setProjectGroups] = useState<ProjectGroup[]>([]);
  const [selectedProjectId, setSelectedProjectId] = useState<string | null>(null);
  const [selectedYear, setSelectedYear] = useState(() => new Date().getFullYear());
  const [selectedMonth, setSelectedMonth] = useState<number | null>(null);

  const loadData = useCallback(async (isSilent = false) => {
    if (!isSilent) setLoading(true);
    else setRefreshing(true);
    setError(null);

    try {
      const res = await api.getOverallDashboard('ALL', 'ALL', 'monthly');
      setData(res);
      setSummary(res);
      const projects = (res.projects || []).filter((project) => project.id !== 'ALL');
      const groups = await Promise.all(
        projects.map(async (project) => {
          const detail = await api.getOverallDashboard(project.id, 'ALL', 'monthly');
          return {
            id: project.id,
            name: project.name,
            color: project.color || '#059669',
            statistics: detail.statistics,
            monthly_records: detail.monthly_records || [],
          };
        })
      );
      setProjectGroups(groups);
    } catch (err: any) {
      console.error('Failed to load overall dashboard:', err);
      setError(err?.message || 'Failed to load overall dashboard statistics and billing data');
    } finally {
      setLoading(false);
      setRefreshing(false);
    }
  }, []);

  useEffect(() => {
    loadData();
  }, [loadData]);

  const stats: OverallDashboardStats = summary?.statistics || {
    all_calls: 0,
    number_calls: 0,
    instant_calls: 0,
    total_duration_seconds: 0,
    total_duration: '0m 00s',
    total_bill: 0,
    total_paid: 0,
    total_pending: 0,
  };

  const selectedProject = projectGroups.find((project) => project.id === selectedProjectId) || null;
  const projectMonthRows = useMemo(() => {
    if (!selectedProject) return [];
    return selectedProject.monthly_records.filter((row) => {
      const key = row.period_key || '';
      if (!key.startsWith(String(selectedYear))) return false;
      if (selectedMonth == null) return true;
      return key === `${selectedYear}-${String(selectedMonth).padStart(2, '0')}`;
    });
  }, [selectedProject, selectedYear, selectedMonth]);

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
              ₹{(summary?.applied_rate_per_minute || 4.5).toFixed(2)}/min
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

      <div className="space-y-3">
        <h2 className="text-xs font-bold text-[#111113]">Projects</h2>
        {loading ? (
          <div className="p-8 text-center text-xs text-[#716a65]">Loading projects…</div>
        ) : projectGroups.length === 0 ? (
          <div className="p-8 text-center text-xs text-[#716a65] bg-white rounded-xl border border-zinc-200/80">
            No projects found.
          </div>
        ) : (
          <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-3">
            {projectGroups.map((project) => (
              <button
                key={project.id}
                type="button"
                onClick={() => {
                  setSelectedProjectId(project.id);
                  setSelectedMonth(null);
                }}
                className={`text-left bg-white rounded-xl border p-3.5 shadow-sm transition cursor-pointer ${
                  selectedProjectId === project.id
                    ? 'border-[#111113]'
                    : 'border-zinc-200/80 hover:border-zinc-300'
                }`}
              >
                <div className="flex items-center gap-2 mb-3">
                  <span className="w-2.5 h-2.5 rounded-full" style={{ backgroundColor: project.color }} />
                  <span className="text-sm font-bold text-[#111113]">{project.name}</span>
                </div>
                <div className="grid grid-cols-2 gap-2 text-xs">
                  <div>
                    <div className="text-[10px] uppercase tracking-wider text-[#716a65] font-semibold">All Calls</div>
                    <div className="mt-0.5 font-bold font-mono text-[#111113]">{project.statistics.all_calls}</div>
                  </div>
                  <div>
                    <div className="text-[10px] uppercase tracking-wider text-[#716a65] font-semibold">Total Duration</div>
                    <div className="mt-0.5 font-bold font-mono text-[#111113]">{project.statistics.total_duration}</div>
                  </div>
                  <div>
                    <div className="text-[10px] uppercase tracking-wider text-[#716a65] font-semibold">Total Billed</div>
                    <div className="mt-0.5 font-bold font-mono text-[#111113]">{formatCurrency(project.statistics.total_bill)}</div>
                  </div>
                  <div>
                    <div className="text-[10px] uppercase tracking-wider text-[#716a65] font-semibold">Settlement Overview</div>
                    <div className="mt-0.5 font-bold font-mono text-emerald-600">{formatCurrency(project.statistics.total_paid)} Paid</div>
                    <div className="text-[11px] text-[#716a65]">
                      Pending {formatCurrency(project.statistics.total_pending)}
                    </div>
                  </div>
                </div>
              </button>
            ))}
          </div>
        )}
      </div>

      {selectedProject && (
      <div className="space-y-3">
        <div className="flex flex-wrap items-center gap-2">
          <span className="text-xs font-bold text-[#111113]">{selectedProject.name}</span>
          <select
            value={selectedYear}
            onChange={(e) => {
              setSelectedYear(Number(e.target.value));
              setSelectedMonth(null);
            }}
            className="px-3 py-1.5 rounded-full border border-[#e6d8ce] bg-[#fdfaf7] text-[#111113] text-xs shadow-2xs font-medium"
            title="Select year"
          >
            {Array.from({ length: 6 }, (_, i) => new Date().getFullYear() - i).map((year) => (
              <option key={year} value={year}>
                {year}
              </option>
            ))}
          </select>
          <select
            value={selectedMonth == null ? '' : String(selectedMonth)}
            onChange={(e) => {
              const value = e.target.value;
              setSelectedMonth(value === '' ? null : Number(value));
            }}
            className="px-3 py-1.5 rounded-full border border-[#e6d8ce] bg-[#fdfaf7] text-[#111113] text-xs shadow-2xs font-medium min-w-[130px]"
            title="Select month"
          >
            <option value="">None</option>
            {MONTH_NAMES.map((name, idx) => (
              <option key={name} value={idx + 1}>
                {name}
              </option>
            ))}
          </select>
        </div>

      {/* Main Records Table Section */}
      <div className="bg-white rounded-xl border border-zinc-200/80 overflow-hidden shadow-sm">
        {/* Table Section Header */}
        <div className="px-4 py-3 border-b border-zinc-200 flex flex-col sm:flex-row sm:items-center sm:justify-between gap-2.5 bg-zinc-50/70">
          <div>
            <h2 className="text-xs font-bold text-[#111113] flex items-center gap-1.5">
              <Calendar className="w-3.5 h-3.5 text-[#716a65]" />
              {hasBilling ? 'Monthly Billing & Usage Records' : 'Monthly Usage Records'}
            </h2>
            <p className="text-[11px] text-[#716a65] mt-0.5">
              {selectedProject.name}
              {data?.records_from_period
                ? ` · Since ${data.records_from_period} (subscription start)`
                : ''}
            </p>
          </div>
          <div className="flex items-center gap-2">
            <span className="text-[11px] font-medium text-[#716a65] bg-white border border-zinc-200 px-2 py-0.5 rounded-md">
              {`${projectMonthRows.length} Month${projectMonthRows.length === 1 ? '' : 's'}`}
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
        {!loading && (
          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse">
              <thead>
                <tr className="border-b border-zinc-200 bg-zinc-50/80 text-[10px] font-semibold text-[#716a65] uppercase tracking-wider">
                  <th className="py-2.5 px-3">Month</th>
                  <th className="py-2.5 px-3 text-center">All calls</th>
                  <th className="py-2.5 px-3 text-right">Duration</th>
                  <th className="py-2.5 px-3 text-right">Bill</th>
                  <th className="py-2.5 px-3 text-center">Payment Status</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-zinc-200 text-xs">
                {projectMonthRows.length === 0 ? (
                  <tr>
                    <td colSpan={5} className="py-10 text-center text-[#716a65] text-xs">
                      No monthly usage records found for the selected filters.
                    </td>
                  </tr>
                ) : (
                  projectMonthRows.map((row, idx) => (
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
                      <td className="py-2.5 px-3 text-right font-medium text-[#111113] font-mono">
                        {row.duration}
                      </td>
                      <td className="py-2.5 px-3 text-right font-bold text-[#111113] font-mono">
                        {formatCurrency(row.bill)}
                      </td>
                      <td className="py-2.5 px-3 text-center">
                        {renderStatusBadge(row.status)}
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
      )}
    </div>
  );
};
export default OverallDashboardPage;
