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
import { getFirebaseClient } from '../../services/firebase';
import { collection, onSnapshot, query, orderBy } from 'firebase/firestore';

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
  status: 'PENDING' | 'UNDER_REVIEW' | 'APPROVED' | 'REJECTED';
  organization_id?: string;
  user_id?: string;
  admin_notes?: string;
  reviewed_by?: string;
  reviewed_at?: string;
  created_at?: string;
}

export const AdminEnquiriesPage: React.FC = () => {
  const [enquiries, setEnquiries] = useState<EnquiryRow[]>([]);
  const [statistics, setStatistics] = useState({
    total: 0,
    pending: 0,
    under_review: 0,
    approved: 0,
    rejected: 0,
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
  const [reviewStatus, setReviewStatus] = useState<string>('PENDING');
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
          setStatistics(res.statistics);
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

  // Real-time Firestore sync listener if available
  useEffect(() => {
    const fb = getFirebaseClient();
    if (!fb || !fb.db) return;

    try {
      const q = query(collection(fb.db, 'subscription_enquiries'), orderBy('created_at', 'desc'));
      const unsubscribe = onSnapshot(q, () => {
        // When any enquiry is updated in Firestore, silently refresh the table
        fetchEnquiries();
      }, (err) => {
        console.warn('[Firestore] Enquiries snapshot error:', err);
      });
      return () => unsubscribe();
    } catch (e) {
      console.warn('[Firestore] Error attaching snapshot listener:', e);
    }
  }, [fetchEnquiries]);

  const handleOpenReview = (enq: EnquiryRow) => {
    setSelectedEnquiry(enq);
    setReviewStatus(enq.status);
    setAdminNotes(enq.admin_notes || '');
    setActionSuccess(null);
  };

  const handleQuickApprove = async (enquiryId: string) => {
    if (!confirm('Approve this subscription access request and unlock CRM client portal access?')) {
      return;
    }
    setSavingAction(true);
    try {
      await api.approveAdminEnquiry(enquiryId);
      await fetchEnquiries();
      if (selectedEnquiry && selectedEnquiry.id === enquiryId) {
        setSelectedEnquiry((prev) => prev ? { ...prev, status: 'APPROVED' } : null);
        setActionSuccess('Subscription approved and access unlocked.');
      }
    } catch (err: any) {
      alert(err?.message || 'Approval failed.');
    } finally {
      setSavingAction(false);
    }
  };

  const handleSaveReview = async () => {
    if (!selectedEnquiry) return;
    setSavingAction(true);
    setActionSuccess(null);
    try {
      if (reviewStatus === 'APPROVED') {
        await api.approveAdminEnquiry(selectedEnquiry.id);
      } else {
        await api.updateAdminEnquiryStatus(selectedEnquiry.id, reviewStatus, adminNotes);
      }
      setActionSuccess(`Enquiry updated to ${reviewStatus}.`);
      await fetchEnquiries();
      setTimeout(() => {
        setSelectedEnquiry(null);
      }, 1000);
    } catch (err: any) {
      setError(err?.message || 'Update failed.');
    } finally {
      setSavingAction(false);
    }
  };

  const getStatusBadge = (status: string) => {
    switch (status) {
      case 'APPROVED':
        return (
          <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-[11px] font-bold bg-emerald-50 text-emerald-700 border border-emerald-200">
            <CheckCircle2 className="w-3 h-3 text-emerald-600" />
            Approved
          </span>
        );
      case 'UNDER_REVIEW':
        return (
          <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-[11px] font-bold bg-blue-50 text-blue-700 border border-blue-200">
            <Clock className="w-3 h-3 text-blue-600" />
            Under Review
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
          <div className="text-[11px] font-bold uppercase tracking-wider text-amber-700">Pending Review</div>
          <div className="text-2xl font-black text-amber-900 mt-1">{statistics.pending}</div>
        </div>
        <div className="bg-white p-4 rounded-2xl border border-blue-200/80 bg-blue-50/20 shadow-xs">
          <div className="text-[11px] font-bold uppercase tracking-wider text-blue-700">Under Review</div>
          <div className="text-2xl font-black text-blue-900 mt-1">{statistics.under_review}</div>
        </div>
        <div className="bg-white p-4 rounded-2xl border border-emerald-200/80 bg-emerald-50/20 shadow-xs">
          <div className="text-[11px] font-bold uppercase tracking-wider text-emerald-700">Approved & Active</div>
          <div className="text-2xl font-black text-emerald-900 mt-1">{statistics.approved}</div>
        </div>
        <div className="bg-white p-4 rounded-2xl border border-red-200/80 bg-red-50/20 shadow-xs col-span-2 sm:col-span-1">
          <div className="text-[11px] font-bold uppercase tracking-wider text-red-700">Rejected</div>
          <div className="text-2xl font-black text-red-900 mt-1">{statistics.rejected}</div>
        </div>
      </div>

      {/* Toolbar: Search & Filters */}
      <div className="bg-white p-4 rounded-2xl border border-zinc-200 shadow-xs flex flex-wrap items-center justify-between gap-3">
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
              <option value="UNDER_REVIEW">Under Review</option>
              <option value="APPROVED">Approved</option>
              <option value="REJECTED">Rejected</option>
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
                <th className="py-3 px-3.5">Enquiry ID</th>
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
                  <td colSpan={11} className="py-12 text-center text-zinc-400">
                    <RefreshCw className="w-5 h-5 animate-spin mx-auto mb-2 text-zinc-500" />
                    <span>Loading enquiries...</span>
                  </td>
                </tr>
              ) : enquiries.length === 0 ? (
                <tr>
                  <td colSpan={11} className="py-12 text-center text-zinc-400">
                    <Inbox className="w-8 h-8 mx-auto mb-2 text-zinc-300" />
                    <span>No subscription enquiries found matching criteria.</span>
                  </td>
                </tr>
              ) : (
                enquiries.map((enq) => (
                  <tr key={enq.id} className="hover:bg-zinc-50/70 transition-colors">
                    {/* Enquiry ID */}
                    <td className="py-3 px-3.5 font-mono text-[11px] text-zinc-600 font-semibold">
                      {enq.id.slice(0, 10)}…
                    </td>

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
                        {enq.status !== 'APPROVED' && (
                          <button
                            type="button"
                            onClick={() => handleQuickApprove(enq.id)}
                            className="inline-flex items-center gap-1 px-2.5 py-1 bg-emerald-600 hover:bg-emerald-700 text-white rounded-lg text-[11px] font-bold transition cursor-pointer shadow-2xs"
                            title="Approve & Activate"
                          >
                            <Check className="w-3 h-3" />
                            <span>Approve</span>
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
                  <div className="text-xs text-zinc-500 font-mono mt-0.5">ID: {selectedEnquiry.id}</div>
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
                  {selectedEnquiry.organization_id && (
                    <div>
                      <span className="text-zinc-400 block text-[10.5px]">Organization ID</span>
                      <span className="font-mono text-zinc-600">{selectedEnquiry.organization_id}</span>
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

              {/* Status Update Options */}
              <div className="space-y-3 pt-1">
                <label className="block text-xs font-bold text-zinc-700 uppercase tracking-wider">
                  Update Request Status
                </label>
                <div className="grid grid-cols-4 gap-2">
                  {(['PENDING', 'UNDER_REVIEW', 'APPROVED', 'REJECTED'] as const).map((st) => (
                    <button
                      key={st}
                      type="button"
                      onClick={() => setReviewStatus(st)}
                      className={`py-2 px-2 text-xs font-bold rounded-xl border text-center transition cursor-pointer ${
                        reviewStatus === st
                          ? st === 'APPROVED'
                            ? 'bg-emerald-600 text-white border-emerald-600 shadow-sm'
                            : st === 'REJECTED'
                            ? 'bg-red-600 text-white border-red-600 shadow-sm'
                            : st === 'UNDER_REVIEW'
                            ? 'bg-blue-600 text-white border-blue-600 shadow-sm'
                            : 'bg-zinc-900 text-white border-zinc-900 shadow-sm'
                          : 'bg-white text-zinc-700 border-zinc-200 hover:bg-zinc-50'
                      }`}
                    >
                      {st.replace('_', ' ')}
                    </button>
                  ))}
                </div>

                <div>
                  <label className="block text-xs font-semibold text-zinc-700 mb-1">
                    Internal Admin Decision Notes
                  </label>
                  <textarea
                    rows={2}
                    value={adminNotes}
                    onChange={(e) => setAdminNotes(e.target.value)}
                    placeholder="Enter notes on verification, customer interaction, or approval rationale..."
                    className="w-full p-2.5 bg-zinc-50 border border-zinc-200 rounded-xl text-xs text-zinc-900 focus:outline-none focus:ring-1 focus:ring-zinc-900"
                  />
                </div>
              </div>

              {/* Action Buttons */}
              <div className="flex items-center justify-between gap-3 pt-3 border-t border-zinc-200">
                <button
                  type="button"
                  onClick={() => setSelectedEnquiry(null)}
                  className="px-4 py-2 border border-zinc-200 text-zinc-700 hover:bg-zinc-100 rounded-xl text-xs font-semibold transition cursor-pointer"
                >
                  Cancel
                </button>
                <div className="flex items-center gap-2">
                  {selectedEnquiry.status !== 'APPROVED' && (
                    <button
                      type="button"
                      disabled={savingAction}
                      onClick={() => handleQuickApprove(selectedEnquiry.id)}
                      className="px-4 py-2 bg-emerald-600 hover:bg-emerald-700 disabled:opacity-60 text-white rounded-xl text-xs font-bold transition flex items-center gap-1.5 cursor-pointer shadow-xs"
                    >
                      <ShieldCheck className="w-4 h-4" />
                      <span>{savingAction ? 'Processing...' : 'Approve & Activate Access'}</span>
                    </button>
                  )}
                  <button
                    type="button"
                    disabled={savingAction}
                    onClick={handleSaveReview}
                    className="px-4 py-2 bg-zinc-900 hover:bg-zinc-800 disabled:opacity-60 text-white rounded-xl text-xs font-bold transition cursor-pointer shadow-xs"
                  >
                    Save Changes
                  </button>
                </div>
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
