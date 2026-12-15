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
  Building2,
  ArrowRight,
  TrendingUp,
} from 'lucide-react';
import { api } from '../../services/api';
import {
  AdminOverallDashboardResponse,
  AdminOverallCompanyItem,
  OverallDashboardStats,
} from '../../types';
import { SearchableSelect } from '../../components/ui/SearchableSelect';

export const AdminOverallDashboardPage: React.FC = () => {
  const [data, setData] = useState<AdminOverallDashboardResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // Filters
  const [selectedCompanyId, setSelectedCompanyId] = useState<string>('ALL');
  const [selectedStatus, setSelectedStatus] = useState<string>('ALL');
  const [viewMode, setViewMode] = useState<'monthly' | 'yearly'>('monthly');

  const loadData = useCallback(async (isSilent = false) => {
    if (!isSilent) setLoading(true);
    else setRefreshing(true);
    setError(null);

    try {
      const res = await api.getAdminOverallDashboard(
        selectedCompanyId,
        selectedStatus,
        viewMode
      );
      setData(res);
    } catch (err: any) {
      console.error('Failed to load admin overall dashboard:', err);
      setError(err?.message || 'Failed to load platform-wide overall dashboard statistics and billing data');
    } finally {
      setLoading(false);
      setRefreshing(false);
    }
  }, [selectedCompanyId, selectedStatus, viewMode]);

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

  const companies: AdminOverallCompanyItem[] = data?.companies || [
    { id: 'ALL', name: 'All Companies', code: 'ALL' },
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
    if (s === 'ONGOING') {
      return (
        <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-xs font-semibold bg-sky-50 text-sky-700 border border-sky-200">
          <Clock3 className="w-3.5 h-3.5 text-sky-600" />
          Ongoing
        </span>
      );
    }
    if (s === 'PAID') {
      return (
        <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-xs font-semibold bg-emerald-50 text-emerald-700 border border-emerald-200">
          <CheckCircle2 className="w-3.5 h-3.5 text-emerald-600" />
          Paid
        </span>
      );
    }
    if (s === 'PENDING') {
      return (
        <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-xs font-semibold bg-amber-50 text-amber-700 border border-amber-200">
          <Clock3 className="w-3.5 h-3.5 text-amber-600" />
          Pending
        </span>
      );
    }
    return (
      <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-xs font-semibold bg-rose-50 text-rose-700 border border-rose-200">
        <AlertCircle className="w-3.5 h-3.5 text-rose-600" />
        {s === 'OVERDUE' || s === 'DUE' ? 'Overdue' : status || 'Overdue'}
      </span>
    );
  };

  return (
    <div className="space-y-6">
      {/* Header Bar */}
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4 pb-2 border-b border-zinc-200">
        <div>
          <div className="flex items-center gap-2.5">
            <h1 className="text-2xl font-bold tracking-tight text-zinc-950">Overall Dashboard</h1>
            <span className="inline-flex items-center px-2 py-0.5 rounded-md text-xs font-semibold bg-emerald-600 text-white tracking-wide uppercase">
              Platform Admin
            </span>
          </div>
          <p className="text-sm text-zinc-500 mt-1">
            Consolidated project records, call volume breakdown, and billing details across client organizations.
          </p>
        </div>

        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={() => loadData(true)}
            disabled={loading || refreshing}
            className="inline-flex items-center gap-2 px-3.5 py-2 rounded-lg text-xs font-medium text-zinc-700 bg-white border border-zinc-200 hover:bg-zinc-50 transition shadow-2xs disabled:opacity-50 cursor-pointer"
            title="Refresh statistics and records"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${refreshing ? 'animate-spin text-emerald-600' : 'text-zinc-500'}`} />
            <span>{refreshing ? 'Refreshing...' : 'Refresh'}</span>
          </button>
        </div>
      </div>

      {/* Filter Row: Company Wise Filter + Status Filter + View Mode Switcher */}
      <div className="flex flex-col md:flex-row md:items-center justify-between gap-4">
        <div className="flex flex-wrap items-center gap-3">
          {/* Company Wise Filter — type to search in the same field */}
          <div className="flex items-center gap-2">
            <span className="text-xs font-semibold uppercase tracking-wider text-zinc-500 flex items-center gap-1.5">
              <Building2 className="w-3.5 h-3.5 text-emerald-600" />
              Company:
            </span>
            <SearchableSelect
              value={selectedCompanyId}
              onChange={setSelectedCompanyId}
              placeholder="All Companies"
              options={companies.map((c) => ({
                value: c.id,
                label: c.name || 'Company',
              }))}
              className="min-w-[200px]"
            />
          </div>

          {/* Status Filter (Dropdown) */}
          <div className="flex items-center gap-2">
            <span className="text-xs font-semibold uppercase tracking-wider text-zinc-500 flex items-center gap-1.5">
              <Filter className="w-3.5 h-3.5 text-emerald-600" />
              Status:
            </span>
            <select
              value={selectedStatus}
              onChange={(e) => setSelectedStatus(e.target.value)}
              className="text-xs font-semibold bg-zinc-50 text-zinc-900 border border-zinc-200 rounded-lg px-3 py-2 focus:outline-hidden focus:ring-2 focus:ring-emerald-600 cursor-pointer"
            >
              <option value="ALL">All</option>
              <option value="ONGOING">Ongoing</option>
              <option value="PENDING">Pending</option>
              <option value="OVERDUE">Overdue</option>
              <option value="PAID">Paid</option>
            </select>
          </div>
        </div>

        {/* View Mode Switcher Toggle */}
        <div className="flex items-center self-start md:self-auto bg-zinc-100 p-1 rounded-lg border border-zinc-200">
          <button
            type="button"
            onClick={() => setViewMode('monthly')}
            className={`px-3 py-1.5 rounded-md text-xs font-medium transition cursor-pointer ${
              viewMode === 'monthly'
                ? 'bg-zinc-900 text-white font-semibold shadow-2xs'
                : 'text-zinc-600 hover:text-zinc-900'
            }`}
          >
            Monthly Breakdown
          </button>
          <button
            type="button"
            onClick={() => setViewMode('yearly')}
            className={`px-3 py-1.5 rounded-md text-xs font-medium transition cursor-pointer ${
              viewMode === 'yearly'
                ? 'bg-zinc-900 text-white font-semibold shadow-2xs'
                : 'text-zinc-600 hover:text-zinc-900'
            }`}
          >
            Yearly Breakdown
          </button>
        </div>
      </div>

      {/* Error Notice */}
      {error && (
        <div className="p-4 bg-rose-50 border border-rose-200 rounded-xl flex items-start gap-3 text-rose-800 text-xs">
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
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        {/* Card 1: All Calls */}
        <div className="bg-white rounded-xl border border-zinc-200 p-5 shadow-2xs hover:border-zinc-300 transition">
          <div className="flex items-center justify-between">
            <span className="text-xs font-semibold text-zinc-500 uppercase tracking-wider">All Calls</span>
            <div className="w-8 h-8 rounded-lg bg-zinc-100 flex items-center justify-center text-zinc-700">
              <PhoneCall className="w-4 h-4" />
            </div>
          </div>
          <div className="mt-2 flex items-baseline gap-2">
            <span className="text-2xl font-bold text-zinc-950">
              {stats.all_calls.toLocaleString()}
            </span>
            <span className="text-xs text-zinc-500 font-medium">calls recorded</span>
          </div>
          <div className="mt-3 pt-3 border-t border-zinc-100 flex items-center gap-3 text-xs">
            <span className="inline-flex items-center gap-1 font-medium text-sky-700 bg-sky-50 px-2 py-0.5 rounded">
              <PhoneIncoming className="w-3 h-3 text-sky-600" />
              Number: {stats.number_calls}
            </span>
            <span className="inline-flex items-center gap-1 font-medium text-amber-700 bg-amber-50 px-2 py-0.5 rounded">
              <Zap className="w-3 h-3 text-amber-600" />
              Instant: {stats.instant_calls}
            </span>
          </div>
        </div>

        {/* Card 2: Duration */}
        <div className="bg-white rounded-xl border border-zinc-200 p-5 shadow-2xs hover:border-zinc-300 transition">
          <div className="flex items-center justify-between">
            <span className="text-xs font-semibold text-zinc-500 uppercase tracking-wider">Total Duration</span>
            <div className="w-8 h-8 rounded-lg bg-emerald-50 flex items-center justify-center text-emerald-700">
              <Clock className="w-4 h-4" />
            </div>
          </div>
          <div className="mt-2 flex items-baseline gap-2">
            <span className="text-2xl font-bold text-zinc-950 font-mono">{stats.total_duration}</span>
            <span className="text-xs text-zinc-500 font-medium">calling time</span>
          </div>
          <div className="mt-3 pt-3 border-t border-zinc-100 flex items-center justify-between text-xs text-zinc-500">
            <span>Voice calling usage</span>
            <span className="font-semibold text-zinc-800">100% completed</span>
          </div>
        </div>

        {/* Card 3: Total Bill */}
        <div className="bg-white rounded-xl border border-zinc-200 p-5 shadow-2xs hover:border-zinc-300 transition">
          <div className="flex items-center justify-between">
            <span className="text-xs font-semibold text-zinc-500 uppercase tracking-wider">Total Billed</span>
            <div className="w-8 h-8 rounded-lg bg-indigo-50 flex items-center justify-center text-indigo-700">
              <CreditCard className="w-4 h-4" />
            </div>
          </div>
          <div className="mt-2 flex items-baseline gap-2">
            <span className="text-2xl font-bold text-zinc-950">{formatCurrency(stats.total_bill)}</span>
            <span className="text-xs text-zinc-500 font-medium">incl. 18% GST</span>
          </div>
          <div className="mt-3 pt-3 border-t border-zinc-100 flex items-center justify-between text-xs text-zinc-500">
            <span>Scope</span>
            <span className="font-semibold text-zinc-800 truncate max-w-[120px]">
              {data?.selected_company_name || 'All Companies'}
            </span>
          </div>
        </div>

        {/* Card 4: Paid vs Pending */}
        <div className="bg-white rounded-xl border border-zinc-200 p-5 shadow-2xs hover:border-zinc-300 transition">
          <div className="flex items-center justify-between">
            <span className="text-xs font-semibold text-zinc-500 uppercase tracking-wider">Settlement Overview</span>
            <div className="w-8 h-8 rounded-lg bg-emerald-50 flex items-center justify-center text-emerald-700">
              <CheckCircle2 className="w-4 h-4" />
            </div>
          </div>
          <div className="mt-2 flex items-baseline gap-2">
            <span className="text-2xl font-bold text-emerald-600">
              {formatCurrency(stats.total_paid)}
            </span>
            <span className="text-xs text-zinc-500 font-medium">Paid</span>
          </div>
          <div className="mt-3 pt-3 border-t border-zinc-100 flex items-center justify-between text-xs">
            <span className="text-zinc-500">Pending settlement:</span>
            <span
              className={`font-semibold ${
                stats.total_pending > 0 ? 'text-amber-600' : 'text-zinc-700'
              }`}
            >
              {formatCurrency(stats.total_pending)}
            </span>
          </div>
        </div>
      </div>

      {/* Main Records Table Section */}
      <div className="bg-white rounded-xl border border-zinc-200 overflow-hidden shadow-2xs">
        {/* Table Section Header */}
        <div className="p-4 sm:p-5 border-b border-zinc-200 flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3 bg-zinc-50/60">
          <div>
            <h2 className="text-base font-bold text-zinc-950 flex items-center gap-2">
              <Calendar className="w-4 h-4 text-zinc-600" />
              {viewMode === 'monthly' ? 'Monthly Billing & Usage Records' : 'Yearly Billing & Usage Records'}
            </h2>
            <p className="text-xs text-zinc-500 mt-0.5">
              Scope: <span className="font-semibold text-zinc-700">{data?.selected_company_name || 'All Companies'}</span>
              <span className="text-zinc-400 ml-1.5 font-normal">
                ({selectedCompanyId === 'ALL' ? 'All Companies & All Projects Consolidated' : 'All Projects Consolidated'})
              </span>
            </p>
          </div>
          <div className="flex items-center gap-2">
            <span className="text-xs font-medium text-zinc-500 bg-white border border-zinc-200 px-2.5 py-1 rounded-md">
              {viewMode === 'monthly'
                ? `${data?.monthly_records?.length || 0} Months`
                : `${data?.yearly_records?.length || 0} Years`}
            </span>
          </div>
        </div>

        {/* Loading Skeleton */}
        {loading && (
          <div className="p-12 text-center">
            <RefreshCw className="w-6 h-6 animate-spin text-zinc-400 mx-auto mb-2" />
            <p className="text-xs text-zinc-500">Loading overall billing records...</p>
          </div>
        )}

        {/* Monthly View Table */}
        {!loading && viewMode === 'monthly' && (
          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse">
              <thead>
                <tr className="border-b border-zinc-200 bg-zinc-50 text-[11px] font-semibold text-zinc-600 uppercase tracking-wider">
                  <th className="py-3 px-4">Month</th>
                  <th className="py-3 px-4 text-center">All calls</th>
                  <th className="py-3 px-4 text-center">Number</th>
                  <th className="py-3 px-4 text-center">Instant</th>
                  <th className="py-3 px-4 text-right">Duration</th>
                  <th className="py-3 px-4 text-right">Bill</th>
                  <th className="py-3 px-4 text-center">Status</th>
                  <th className="py-3 px-4">Payment</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-zinc-200 text-xs">
                {(data?.monthly_records || []).length === 0 ? (
                  <tr>
                    <td colSpan={8} className="py-12 text-center text-zinc-500 text-xs">
                      No monthly billing records found for the selected company and filters.
                    </td>
                  </tr>
                ) : (
                  (data?.monthly_records || []).map((row, idx) => (
                    <tr
                      key={row.period_key || idx}
                      className="hover:bg-zinc-50/80 transition-colors"
                    >
                      <td className="py-3 px-4 font-semibold text-zinc-950 flex items-center gap-2">
                        <Calendar className="w-3.5 h-3.5 text-zinc-400" />
                        <span>{row.period}</span>
                      </td>
                      <td className="py-3 px-4 text-center font-bold text-zinc-900">
                        {row.all_calls}
                      </td>
                      <td className="py-3 px-4 text-center text-zinc-600">
                        <span className="inline-flex items-center px-2 py-0.5 rounded bg-zinc-100 text-zinc-700 font-mono text-[11px]">
                          {row.number_calls}
                        </span>
                      </td>
                      <td className="py-3 px-4 text-center text-zinc-600">
                        <span className="inline-flex items-center px-2 py-0.5 rounded bg-amber-50 text-amber-800 font-mono text-[11px]">
                          {row.instant_calls}
                        </span>
                      </td>
                      <td className="py-3 px-4 text-right font-medium text-zinc-700">
                        {row.duration}
                      </td>
                      <td className="py-3 px-4 text-right font-bold text-zinc-950">
                        {formatCurrency(row.bill)}
                      </td>
                      <td className="py-3 px-4 text-center">
                        {renderStatusBadge(row.status)}
                      </td>
                      <td className="py-3 px-4 font-medium text-zinc-600">
                        {row.payment || '—'}
                      </td>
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
                <tr className="border-b border-zinc-200 bg-zinc-50 text-[11px] font-semibold text-zinc-600 uppercase tracking-wider">
                  <th className="py-3 px-4">Year</th>
                  <th className="py-3 px-4 text-center">All calls</th>
                  <th className="py-3 px-4 text-center">Number</th>
                  <th className="py-3 px-4 text-center">Instant</th>
                  <th className="py-3 px-4 text-right">Duration</th>
                  <th className="py-3 px-4 text-right">Bill</th>
                  <th className="py-3 px-4 text-center">Status</th>
                  <th className="py-3 px-4">Payment</th>
                  <th className="py-3 px-4 text-right">Action</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-zinc-200 text-xs">
                {(data?.yearly_records || []).length === 0 ? (
                  <tr>
                    <td colSpan={9} className="py-12 text-center text-zinc-500 text-xs">
                      No yearly billing records found for the selected company and filters.
                    </td>
                  </tr>
                ) : (
                  (data?.yearly_records || []).map((row, idx) => (
                    <tr
                      key={row.period_key || idx}
                      className="hover:bg-zinc-50/80 transition-colors"
                    >
                      <td className="py-3 px-4 font-bold text-zinc-950 flex items-center gap-2">
                        <TrendingUp className="w-3.5 h-3.5 text-zinc-400" />
                        <span>{row.year}</span>
                      </td>
                      <td className="py-3 px-4 text-center font-bold text-zinc-900">
                        {row.all_calls}
                      </td>
                      <td className="py-3 px-4 text-center text-zinc-600">
                        <span className="inline-flex items-center px-2 py-0.5 rounded bg-zinc-100 text-zinc-700 font-mono text-[11px]">
                          {row.number_calls}
                        </span>
                      </td>
                      <td className="py-3 px-4 text-center text-zinc-600">
                        <span className="inline-flex items-center px-2 py-0.5 rounded bg-amber-50 text-amber-800 font-mono text-[11px]">
                          {row.instant_calls}
                        </span>
                      </td>
                      <td className="py-3 px-4 text-right font-medium text-zinc-700">
                        {row.duration}
                      </td>
                      <td className="py-3 px-4 text-right font-bold text-zinc-950">
                        {formatCurrency(row.bill)}
                      </td>
                      <td className="py-3 px-4 text-center">
                        {renderStatusBadge(row.status)}
                      </td>
                      <td className="py-3 px-4 font-medium text-zinc-600">
                        {row.payment || '—'}
                      </td>
                      <td className="py-3 px-4 text-right">
                        <button
                          type="button"
                          onClick={() => setViewMode('monthly')}
                          className="inline-flex items-center gap-1.5 px-3 py-1 rounded-md text-xs font-semibold text-zinc-900 bg-zinc-100 hover:bg-zinc-200 transition cursor-pointer"
                        >
                          <span>View Monthly</span>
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
export default AdminOverallDashboardPage;
