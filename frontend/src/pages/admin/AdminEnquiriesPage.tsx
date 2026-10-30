import React, { useState, useEffect, useCallback } from 'react';
import {
  Inbox,
  Search,
  Filter,
  CheckCircle2,
  XCircle,
  Clock,
  Building,
  User,
  Eye,
  Check,
  AlertCircle,
  RefreshCw,
  ChevronLeft,
  ChevronRight,
  ShieldCheck,
  X,
  FileText,
} from 'lucide-react';
import { api } from '../../services/api';

interface PlanHistoryEntry {
  plan?: string;
  amount?: string;
  event?: string;
  at?: string;
  by?: string;
}

interface EnquiryRow {
  id: string;
  account_type: string;
  company_name: string;
  contact_name: string;
  display_name: string;
  mobile_number: string;
  email_address: string;
  company_address: string;
  selected_plan: string;
  subscription_amount: string;
  billing_period: string;
  status: 'PENDING' | 'ACTIVATE' | 'REJECTED' | 'PLAN_EXPIRED';
  organization_id?: string;
  user_id?: string;
  admin_notes?: string;
  reviewed_by?: string;
  reviewed_at?: string;
  created_at?: string;
  plan_history?: PlanHistoryEntry[];
}

/** Admin history shows only previous plans that were activated or expired. */
function lifecyclePlanHistory(raw?: PlanHistoryEntry[] | null): PlanHistoryEntry[] {
  return (raw || [])
    .filter((h) => {
      const ev = String(h?.event || '').toLowerCase();
      return ev === 'activated' || ev === 'expired' || ev === 'plan_expired';
    })
    .map((h) => ({
      ...h,
      event:
        String(h.event || '').toLowerCase() === 'activated' ? 'activated' : 'expired',
    }));
}

export const AdminEnquiriesPage: React.FC = () => {
  const [enquiries, setEnquiries] = useState<EnquiryRow[]>([]);
  const [statistics, setStatistics] = useState({
    total: 0,
    pending: 0,
    activate: 0,
    rejected: 0,
    plan_expired: 0,
  });

  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  // Filters & Search
  const [search, setSearch] = useState('');
  const [statusFilter, setStatusFilter] = useState('ALL');
  const [accountTypeFilter, setAccountTypeFilter] = useState('ALL');
  const [planFilter, setPlanFilter] = useState('ALL');
  const [page, setPage] = useState(1);
  const [pageSize] = useState(15);
  const [totalPages, setTotalPages] = useState(1);
  const [totalCount, setTotalCount] = useState(0);

  // Modal Review
  const [selectedEnquiry, setSelectedEnquiry] = useState<EnquiryRow | null>(null);
  const [adminNotes, setAdminNotes] = useState('');
  const [savingAction, setSavingAction] = useState(false);
  const [actionSuccess, setActionSuccess] = useState<string | null>(null);

  const fetchEnquiries = useCallback(async () => {
    try {
      setLoading(true);
      setError(null);
      const res = await api.getAdminEnquiries({
        status: statusFilter !== 'ALL' ? statusFilter : undefined,
        account_type: accountTypeFilter !== 'ALL' ? accountTypeFilter : undefined,
        plan: planFilter !== 'ALL' ? planFilter : undefined,
        search: search.trim() || undefined,
        page,
        page_size: pageSize,
      });

      if (res?.success) {
        setEnquiries(res.enquiries || []);
        if (res.statistics) {
          setStatistics({
            total: res.statistics.total ?? 0,
            pending: res.statistics.pending ?? 0,
            activate: res.statistics.activate ?? res.statistics.approved ?? 0,
            rejected: res.statistics.rejected ?? 0,
            plan_expired: res.statistics.plan_expired ?? 0,
          });
        }
        if (res.pagination) {
          setTotalPages(res.pagination.total_pages || 1);
          setTotalCount(res.pagination.total || 0);
        }
      }
    } catch (err: any) {
      setError(err?.message || 'Failed to load subscription enquiries.');
    } finally {
      setLoading(false);
    }
  }, [statusFilter, accountTypeFilter, planFilter, search, page, pageSize]);

  useEffect(() => {
    fetchEnquiries();
  }, [fetchEnquiries]);

  const handleOpenReview = (enq: EnquiryRow) => {
    setSelectedEnquiry(enq);
    setAdminNotes(enq.admin_notes || '');
    setActionSuccess(null);
    setError(null);
  };

  const handleActivate = async (enquiryId?: string) => {
    const id = enquiryId || selectedEnquiry?.id;
    if (!id) return;
    if (!confirm('Activate this subscription and start a fresh 30-day AI calling window?')) {
      return;
    }
    setSavingAction(true);
    setError(null);
    setActionSuccess(null);
    try {
      await api.approveAdminEnquiry(id);
      await fetchEnquiries();
      setActionSuccess(
        'Subscription activated. Portal access unlocked and 30-day calling window started.'
      );
      setTimeout(() => setSelectedEnquiry(null), 900);
    } catch (err: any) {
      setError(err?.message || 'Activation failed.');
    } finally {
      setSavingAction(false);
    }
  };

  const handleReject = async () => {
    if (!selectedEnquiry) return;
    if (!(adminNotes || '').trim()) {
      setError('Admin decision notes are required when rejecting a request.');
      return;
    }
    setSavingAction(true);
    setActionSuccess(null);
    setError(null);
    try {
      await api.updateAdminEnquiryStatus(
        selectedEnquiry.id,
        'REJECTED',
        adminNotes.trim()
      );
      setActionSuccess('Enquiry rejected. The client was notified via status update.');
      await fetchEnquiries();
      setTimeout(() => setSelectedEnquiry(null), 900);
    } catch (err: any) {
      setError(err?.message || 'Reject failed.');
    } finally {
      setSavingAction(false);
    }
  };

  const getStatusBadge = (status: string) => {
    switch ((status || '').toUpperCase()) {
      case 'ACTIVATE':
        return (
          <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-[11px] font-bold bg-emerald-50 text-emerald-700 border border-emerald-200">
            <CheckCircle2 className="w-3 h-3 text-emerald-600" />
            Active
          </span>
        );
      case 'PLAN_EXPIRED':
        return (
          <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-[11px] font-bold bg-rose-50 text-rose-700 border border-rose-200">
            <AlertCircle className="w-3 h-3 text-rose-600" />
            Plan Expired
          </span>
        );
      case 'REJECTED':
        return (
          <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-[11px] font-bold bg-red-50 text-red-700 border border-red-200">
            <XCircle className="w-3 h-3 text-red-600" />
            Rejected
          </span>
        );
      default:
        return (
          <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-[11px] font-bold bg-amber-50 text-amber-700 border border-amber-200">
            <Clock className="w-3 h-3 text-amber-600" />
            Pending
          </span>
        );
    }
  };

  return (
    <div className="space-y-6">
      {/* Top Header */}
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
        <div>
          <h1 className="text-xl sm:text-2xl font-black text-zinc-900 tracking-tight flex items-center gap-2.5">
            <Inbox className="w-6 h-6 text-zinc-900" />
            <span>Subscription Access Enquiries</span>
          </h1>
          <p className="text-xs text-zinc-500 mt-1">
            Real-time queue of client subscription access requests. Review credentials, verify details, and activate tenant portal access.
          </p>
        </div>
        <button
          type="button"
          onClick={() => fetchEnquiries()}
          className="inline-flex items-center gap-1.5 px-3.5 py-2 bg-white border border-zinc-200 text-zinc-700 hover:text-black rounded-xl text-xs font-semibold shadow-xs hover:bg-zinc-50 transition cursor-pointer self-start sm:self-auto"
        >
          <RefreshCw className={`w-3.5 h-3.5 ${loading ? 'animate-spin' : ''}`} />
          <span>Refresh</span>
        </button>
      </div>

      {/* KPI Cards */}
      <div className="grid grid-cols-2 sm:grid-cols-5 gap-3 sm:gap-4">
        <div className="bg-white p-4 rounded-2xl border border-zinc-200 shadow-xs">
          <div className="text-[11px] font-bold uppercase tracking-wider text-zinc-500">Total Enquiries</div>
          <div className="text-2xl font-black text-zinc-900 mt-1">{statistics.total}</div>
        </div>
        <div className="bg-white p-4 rounded-2xl border border-amber-200/80 bg-amber-50/20 shadow-xs">
          <div className="text-[11px] font-bold uppercase tracking-wider text-amber-700">Pending</div>
          <div className="text-2xl font-black text-amber-900 mt-1">{statistics.pending}</div>
        </div>
        <div className="bg-white p-4 rounded-2xl border border-emerald-200/80 bg-emerald-50/20 shadow-xs">
          <div className="text-[11px] font-bold uppercase tracking-wider text-emerald-700">Active</div>
          <div className="text-2xl font-black text-emerald-900 mt-1">{statistics.activate}</div>
        </div>
        <div className="bg-white p-4 rounded-2xl border border-red-200/80 bg-red-50/20 shadow-xs">
          <div className="text-[11px] font-bold uppercase tracking-wider text-red-700">Rejected</div>
          <div className="text-2xl font-black text-red-900 mt-1">{statistics.rejected}</div>
        </div>
        <div className="bg-white p-4 rounded-2xl border border-rose-200/80 bg-rose-50/20 shadow-xs col-span-2 sm:col-span-1">
          <div className="text-[11px] font-bold uppercase tracking-wider text-rose-700">Plan Expired</div>
          <div className="text-2xl font-black text-rose-900 mt-1">{statistics.plan_expired}</div>
        </div>
      </div>

      {/* Toolbar: Search & Filters */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex-1 min-w-[240px] relative">
          <Search className="w-4 h-4 text-zinc-400 absolute left-3 top-1/2 -translate-y-1/2" />
          <input
            type="text"
            value={search}
            onChange={(e) => {
              setSearch(e.target.value);
              setPage(1);
            }}
            placeholder="Search by company, name, email, phone, or ID..."
            className="w-full pl-9 pr-3 py-2 bg-zinc-50 border border-zinc-200 rounded-xl text-xs text-zinc-900 focus:outline-none focus:ring-1 focus:ring-zinc-900"
          />
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {/* Status Filter */}
          <div className="flex items-center gap-1.5 bg-zinc-50 border border-zinc-200 rounded-xl px-2.5 py-1.5 text-xs">
            <Filter className="w-3.5 h-3.5 text-zinc-500" />
            <select
              value={statusFilter}
              onChange={(e) => {
                setStatusFilter(e.target.value);
                setPage(1);
              }}
              className="bg-transparent text-xs font-semibold text-zinc-700 focus:outline-none cursor-pointer"
            >
              <option value="ALL">All Statuses</option>
              <option value="PENDING">Pending</option>
              <option value="ACTIVATE">Active</option>
              <option value="REJECTED">Rejected</option>
              <option value="PLAN_EXPIRED">Plan Expired</option>
            </select>
          </div>

          {/* Account Type Filter */}
          <div className="flex items-center gap-1.5 bg-zinc-50 border border-zinc-200 rounded-xl px-2.5 py-1.5 text-xs">
            <select
              value={accountTypeFilter}
              onChange={(e) => {
                setAccountTypeFilter(e.target.value);
                setPage(1);
              }}
              className="bg-transparent text-xs font-semibold text-zinc-700 focus:outline-none cursor-pointer"
            >
              <option value="ALL">All Account Types</option>
              <option value="COMPANY">Company</option>
              <option value="INDIVIDUAL">Individual</option>
            </select>
          </div>

          {/* Plan Filter */}
          <div className="flex items-center gap-1.5 bg-zinc-50 border border-zinc-200 rounded-xl px-2.5 py-1.5 text-xs">
            <select
              value={planFilter}
              onChange={(e) => {
                setPlanFilter(e.target.value);
                setPage(1);
              }}
              className="bg-transparent text-xs font-semibold text-zinc-700 focus:outline-none cursor-pointer"
            >
              <option value="ALL">All Plans</option>
              <option value="Starter">Starter</option>
              <option value="Growth">Growth</option>
              <option value="Business">Business</option>
            </select>
          </div>
        </div>
      </div>

      {error && (
        <div className="p-3 bg-red-50 border border-red-200 text-red-700 text-xs rounded-xl flex items-center gap-2">
          <AlertCircle className="w-4 h-4 shrink-0" />
          <span>{error}</span>
        </div>
      )}

      {/* Main Table */}
      <div className="bg-white rounded-2xl border border-zinc-200 shadow-xs overflow-hidden">
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs border-collapse">
            <thead>
              <tr className="bg-zinc-50/80 border-b border-zinc-200 text-zinc-600 font-bold uppercase tracking-wider text-[10px]">
                <th className="py-3 px-3">Type</th>
                <th className="py-3 px-3.5">Name / Company</th>
                <th className="py-3 px-3">Mobile Number</th>
                <th className="py-3 px-3">Email Address</th>
                <th className="py-3 px-3">Address</th>
                <th className="py-3 px-3">Selected Plan</th>
                <th className="py-3 px-3">Amount</th>
                <th className="py-3 px-3">Date</th>
                <th className="py-3 px-3">Status</th>
                <th className="py-3 px-3 text-right">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-zinc-100">
              {loading && enquiries.length === 0 ? (
                <tr>
                  <td colSpan={10} className="py-12 text-center text-zinc-400">
                    <RefreshCw className="w-5 h-5 animate-spin mx-auto mb-2 text-zinc-500" />
                    <span>Loading enquiries...</span>
                  </td>
                </tr>
              ) : enquiries.length === 0 ? (
                <tr>
                  <td colSpan={10} className="py-12 text-center text-zinc-400">
                    <Inbox className="w-8 h-8 mx-auto mb-2 text-zinc-300" />
                    <span>No subscription enquiries found matching criteria.</span>
                  </td>
                </tr>
              ) : (
                enquiries.map((enq) => (
                  <tr key={enq.id} className="hover:bg-zinc-50/70 transition-colors">
                    {/* Account Type */}
                    <td className="py-3 px-3">
                      <span className="inline-flex items-center gap-1 text-[11px] font-semibold text-zinc-700 bg-zinc-100 px-2 py-0.5 rounded-md">
                        {enq.account_type === 'COMPANY' ? (
                          <Building className="w-3 h-3 text-zinc-500" />
                        ) : (
                          <User className="w-3 h-3 text-zinc-500" />
                        )}
                        <span>{enq.account_type}</span>
                      </span>
                    </td>

                    {/* Company / Individual Name */}
                    <td className="py-3 px-3.5">
                      <div className="font-bold text-zinc-900">{enq.display_name}</div>
                      {enq.account_type === 'COMPANY' && enq.contact_name && enq.contact_name !== enq.company_name && (
                        <div className="text-[10px] text-zinc-400">Contact: {enq.contact_name}</div>
                      )}
                    </td>

                    {/* Mobile Number */}
                    <td className="py-3 px-3 text-zinc-700 font-mono text-[11px]">
                      {enq.mobile_number}
                    </td>

                    {/* Email Address */}
                    <td className="py-3 px-3 text-zinc-700 truncate max-w-[160px]" title={enq.email_address}>
                      {enq.email_address}
                    </td>

                    {/* Company Address */}
                    <td className="py-3 px-3 text-zinc-500 truncate max-w-[150px]" title={enq.company_address}>
                      {enq.company_address !== '-' ? enq.company_address : <span className="text-zinc-300">N/A</span>}
                    </td>

                    {/* Selected Plan */}
                    <td className="py-3 px-3">
                      <span className="font-bold text-zinc-900">{enq.selected_plan}</span>
                    </td>

                    {/* Subscription Amount */}
                    <td className="py-3 px-3 font-semibold text-emerald-700">
                      {enq.subscription_amount}
                    </td>

                    {/* Submission Date */}
                    <td className="py-3 px-3 text-zinc-500 text-[11px] whitespace-nowrap">
                      {enq.created_at ? new Date(enq.created_at).toLocaleDateString() : '-'}
                    </td>

                    {/* Status */}
                    <td className="py-3 px-3 whitespace-nowrap">
                      {getStatusBadge(enq.status)}
                    </td>

                    {/* Actions */}
                    <td className="py-3 px-3 text-right whitespace-nowrap">
                      <div className="flex items-center justify-end gap-1.5">
                        <button
                          type="button"
                          onClick={() => handleOpenReview(enq)}
                          className="p-1.5 text-zinc-600 hover:text-zinc-900 hover:bg-zinc-200/70 rounded-lg transition cursor-pointer"
                          title="Review Details"
                        >
                          <Eye className="w-4 h-4" />
                        </button>
                        {enq.status !== 'ACTIVATE' && (
                          <button
                            type="button"
                            onClick={() => handleActivate(enq.id)}
                            className="inline-flex items-center gap-1 px-2.5 py-1 bg-emerald-600 hover:bg-emerald-700 text-white rounded-lg text-[11px] font-bold transition cursor-pointer shadow-2xs"
                            title={enq.status === 'PLAN_EXPIRED' ? 'Renew & Activate' : 'Activate'}
                          >
                            <Check className="w-3 h-3" />
                            <span>{enq.status === 'PLAN_EXPIRED' ? 'Renew' : 'Activate'}</span>
                          </button>
                        )}
                      </div>
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>

        {/* Pagination Bar */}
        <div className="p-3 bg-zinc-50/80 border-t border-zinc-200 flex items-center justify-between text-xs text-zinc-500">
          <div>
            Showing <strong>{enquiries.length}</strong> of <strong>{totalCount}</strong> enquiries
          </div>
          <div className="flex items-center gap-2">
            <button
              type="button"
              disabled={page <= 1}
              onClick={() => setPage((p) => Math.max(1, p - 1))}
              className="p-1.5 bg-white border border-zinc-200 rounded-lg text-zinc-700 hover:bg-zinc-100 disabled:opacity-40 cursor-pointer"
            >
              <ChevronLeft className="w-4 h-4" />
            </button>
            <span className="font-semibold text-zinc-700">
              Page {page} of {totalPages}
            </span>
            <button
              type="button"
              disabled={page >= totalPages}
              onClick={() => setPage((p) => Math.min(totalPages, p + 1))}
              className="p-1.5 bg-white border border-zinc-200 rounded-lg text-zinc-700 hover:bg-zinc-100 disabled:opacity-40 cursor-pointer"
            >
              <ChevronRight className="w-4 h-4" />
            </button>
          </div>
        </div>
      </div>

      {/* Detail Review Modal */}
      {selectedEnquiry && (
        <div className="fixed inset-0 z-50 bg-black/60 backdrop-blur-xs flex items-center justify-center p-4 overflow-y-auto animate-in fade-in duration-150">
          <div className="w-full max-w-xl bg-white rounded-2xl border border-zinc-200 shadow-2xl p-6 sm:p-7 relative my-8 text-black">
            <button
              type="button"
              onClick={() => setSelectedEnquiry(null)}
              className="absolute top-5 right-5 p-1 text-zinc-400 hover:text-zinc-600 rounded-lg hover:bg-zinc-100 transition cursor-pointer"
            >
              <X className="w-5 h-5" />
            </button>

            <div className="space-y-5">
              <div className="flex items-start justify-between gap-3 pr-8">
                <div>
                  <h2 className="text-lg font-black text-zinc-900 tracking-tight flex items-center gap-2">
                    <FileText className="w-5 h-5 text-zinc-700" />
                    <span>Review Access Enquiry</span>
                  </h2>
                </div>
                <div>{getStatusBadge(selectedEnquiry.status)}</div>
              </div>

              {actionSuccess && (
                <div className="p-3 bg-emerald-50 border border-emerald-200 text-emerald-800 text-xs rounded-xl flex items-center gap-2">
                  <CheckCircle2 className="w-4 h-4 shrink-0 text-emerald-600" />
                  <span>{actionSuccess}</span>
                </div>
              )}

              {/* Submitted Contact Data Box */}
              <div className="p-4 bg-zinc-50 border border-zinc-200/90 rounded-xl space-y-3 text-xs">
                <div className="text-[11px] font-bold uppercase tracking-wider text-zinc-500">
                  Submitted Customer Details
                </div>
                <div className="grid grid-cols-2 gap-3">
                  <div>
                    <span className="text-zinc-400 block text-[10.5px]">Account Type</span>
                    <span className="font-bold text-zinc-900">{selectedEnquiry.account_type}</span>
                  </div>
                  <div>
                    <span className="text-zinc-400 block text-[10.5px]">
                      {selectedEnquiry.account_type === 'COMPANY' ? 'Company Name' : 'Full Name'}
                    </span>
                    <span className="font-bold text-zinc-900">{selectedEnquiry.display_name}</span>
                  </div>
                  <div>
                    <span className="text-zinc-400 block text-[10.5px]">Mobile Number</span>
                    <span className="font-mono text-zinc-900 font-medium">{selectedEnquiry.mobile_number}</span>
                  </div>
                  <div>
                    <span className="text-zinc-400 block text-[10.5px]">Email Address</span>
                    <span className="font-medium text-zinc-900">{selectedEnquiry.email_address}</span>
                  </div>
                  {selectedEnquiry.account_type === 'COMPANY' && (
                    <div className="col-span-2">
                      <span className="text-zinc-400 block text-[10.5px]">Company Address</span>
                      <span className="text-zinc-800">{selectedEnquiry.company_address}</span>
                    </div>
                  )}
                  {selectedEnquiry.created_at && (
                    <div>
                      <span className="text-zinc-400 block text-[10.5px]">Submitted At</span>
                      <span className="text-zinc-700">{new Date(selectedEnquiry.created_at).toLocaleString()}</span>
                    </div>
                  )}
                </div>
              </div>

              {/* Locked Subscription Plan Box */}
              <div className="p-3.5 bg-emerald-50/50 border border-emerald-200/80 rounded-xl flex items-center justify-between text-xs">
                <div>
                  <span className="text-[10.5px] uppercase tracking-wider text-emerald-800 font-bold block">
                    Selected Subscription
                  </span>
                  <div className="font-black text-sm text-zinc-900 mt-0.5">
                    {selectedEnquiry.selected_plan} Plan
                  </div>
                  <div className="text-[11px] text-zinc-500">Billing: {selectedEnquiry.billing_period}</div>
                </div>
                <div className="text-right">
                  <span className="text-lg font-black text-emerald-700">{selectedEnquiry.subscription_amount}</span>
                  <span className="text-[10px] text-zinc-400 block">Locked Rate</span>
                </div>
              </div>

              {(() => {
                const history = lifecyclePlanHistory(selectedEnquiry.plan_history);
                if (history.length === 0) return null;
                return (
                  <div className="rounded-xl border border-zinc-200 bg-zinc-50 px-3.5 py-3 space-y-2">
                    <div className="text-[10px] font-bold uppercase tracking-wider text-zinc-500">
                      Previous plan history
                    </div>
                    <ul className="space-y-1.5 max-h-28 overflow-y-auto">
                      {[...history].reverse().map((h, i) => {
                        const expired = h.event === 'expired';
                        return (
                          <li
                            key={`${h.at || i}-${h.plan || ''}-${h.event}`}
                            className="text-[11px] text-zinc-700 flex items-center justify-between gap-2"
                          >
                            <span className="flex items-center gap-2 min-w-0">
                              <span className="font-semibold text-zinc-900 truncate">
                                {h.plan || '—'}
                              </span>
                              <span
                                className={`shrink-0 text-[10px] font-semibold uppercase px-1.5 py-0.5 rounded ${
                                  expired
                                    ? 'bg-rose-100 text-rose-700'
                                    : 'bg-emerald-100 text-emerald-700'
                                }`}
                              >
                                {expired ? 'Expired' : 'Active'}
                              </span>
                            </span>
                            <span className="text-zinc-400 shrink-0">
                              {h.at ? new Date(h.at).toLocaleString() : ''}
                            </span>
                          </li>
                        );
                      })}
                    </ul>
                  </div>
                );
              })()}

              {/* Actions only while awaiting decision (PENDING). Activated: no Reject. */}
              {selectedEnquiry.status === 'PENDING' ? (
                <>
                  <div className="space-y-2 pt-1">
                    <label className="block text-xs font-semibold text-zinc-700 mb-1">
                      Internal Admin Decision Notes
                      <span className="text-red-500"> *</span>
                      <span className="font-normal text-zinc-500 normal-case"> (required to reject)</span>
                    </label>
                    <textarea
                      rows={2}
                      value={adminNotes}
                      onChange={(e) => setAdminNotes(e.target.value)}
                      placeholder="Required when rejecting: explain why this request is rejected..."
                      className={`w-full p-2.5 bg-zinc-50 border rounded-xl text-xs text-zinc-900 focus:outline-none focus:ring-1 focus:ring-zinc-900 ${
                        !(adminNotes || '').trim() ? 'border-red-200' : 'border-zinc-200'
                      }`}
                    />
                  </div>
                  <div className="flex items-center justify-between gap-3 pt-3 border-t border-zinc-200">
                    <button
                      type="button"
                      onClick={() => setSelectedEnquiry(null)}
                      className="px-4 py-2 border border-zinc-200 text-zinc-700 hover:bg-zinc-100 rounded-xl text-xs font-semibold transition cursor-pointer"
                    >
                      Cancel
                    </button>
                    <div className="flex items-center gap-2">
                      <button
                        type="button"
                        disabled={savingAction || !(adminNotes || '').trim()}
                        onClick={() => void handleReject()}
                        className="px-4 py-2 bg-red-600 hover:bg-red-700 disabled:opacity-60 text-white rounded-xl text-xs font-bold transition flex items-center gap-1.5 cursor-pointer shadow-xs"
                      >
                        <XCircle className="w-4 h-4" />
                        <span>{savingAction ? 'Processing…' : 'Reject'}</span>
                      </button>
                      <button
                        type="button"
                        disabled={savingAction}
                        onClick={() => void handleActivate(selectedEnquiry.id)}
                        className="px-4 py-2 bg-emerald-600 hover:bg-emerald-700 disabled:opacity-60 text-white rounded-xl text-xs font-bold transition flex items-center gap-1.5 cursor-pointer shadow-xs"
                      >
                        <ShieldCheck className="w-4 h-4" />
                        <span>{savingAction ? 'Processing…' : 'Activate'}</span>
                      </button>
                    </div>
                  </div>
                </>
              ) : selectedEnquiry.status === 'PLAN_EXPIRED' ? (
                <div className="flex items-center justify-between gap-3 pt-3 border-t border-zinc-200">
                  <button
                    type="button"
                    onClick={() => setSelectedEnquiry(null)}
                    className="px-4 py-2 border border-zinc-200 text-zinc-700 hover:bg-zinc-100 rounded-xl text-xs font-semibold transition cursor-pointer"
                  >
                    Close
                  </button>
                  <button
                    type="button"
                    disabled={savingAction}
                    onClick={() => void handleActivate(selectedEnquiry.id)}
                    className="px-4 py-2 bg-emerald-600 hover:bg-emerald-700 disabled:opacity-60 text-white rounded-xl text-xs font-bold transition flex items-center gap-1.5 cursor-pointer shadow-xs"
                  >
                    <ShieldCheck className="w-4 h-4" />
                    <span>{savingAction ? 'Processing…' : 'Renew & Activate'}</span>
                  </button>
                </div>
              ) : (
                <div className="flex items-center justify-end gap-3 pt-3 border-t border-zinc-200">
                  <p className="text-[10px] text-zinc-500 mr-auto">
                    {selectedEnquiry.status === 'ACTIVATE'
                      ? 'Already activated. Activate / Reject return when the client re-submits an upgrade or renewal request.'
                      : selectedEnquiry.status === 'REJECTED'
                        ? 'Rejected. Client can resubmit a new access request.'
                        : null}
                  </p>
                  <button
                    type="button"
                    onClick={() => setSelectedEnquiry(null)}
                    className="px-4 py-2 border border-zinc-200 text-zinc-700 hover:bg-zinc-100 rounded-xl text-xs font-semibold transition cursor-pointer"
                  >
                    Close
                  </button>
                </div>
              )}
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
