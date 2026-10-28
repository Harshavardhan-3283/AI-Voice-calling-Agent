import React, { useCallback, useEffect, useState } from 'react';
import {
  Inbox,
  RefreshCw,
  Search,
  Eye,
  UserPlus,
  X,
  Clock,
  CheckCircle2,
  XCircle,
  AlertCircle,
  Building2,
  Phone,
  Mail,
  MapPin,
  Hash,
} from 'lucide-react';
import { api } from '../../services/api';

export type BusinessEnquiryRow = {
  id: string;
  company_name: string;
  business_address: string;
  contact_name: string;
  mobile_number: string;
  email_address: string;
  monthly_lead_volume: number;
  status: string;
  admin_notes?: string;
  reviewed_by?: string;
  reviewed_at?: string;
  converted_organization_id?: string;
  created_at?: string;
  updated_at?: string;
};

interface AdminBusinessEnquiriesPageProps {
  onRollbackToOnboarding: (enquiry: BusinessEnquiryRow) => void;
}

export const AdminBusinessEnquiriesPage: React.FC<AdminBusinessEnquiriesPageProps> = ({
  onRollbackToOnboarding,
}) => {
  const [enquiries, setEnquiries] = useState<BusinessEnquiryRow[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [search, setSearch] = useState('');
  const [statusFilter, setStatusFilter] = useState('ALL');
  const [page, setPage] = useState(1);
  const [totalPages, setTotalPages] = useState(1);
  const [totalCount, setTotalCount] = useState(0);
  const [stats, setStats] = useState({
    total: 0,
    pending: 0,
    reviewed: 0,
    converted: 0,
    rejected: 0,
  });
  const [selected, setSelected] = useState<BusinessEnquiryRow | null>(null);
  const [adminNotes, setAdminNotes] = useState('');
  const [reviewStatus, setReviewStatus] = useState('REVIEWED');
  const [saving, setSaving] = useState(false);
  const [actionMsg, setActionMsg] = useState<string | null>(null);

  const fetchEnquiries = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await api.getAdminBusinessEnquiries({
        status: statusFilter,
        search: search.trim() || undefined,
        page,
        page_size: 25,
      });
      setEnquiries(res.enquiries || []);
      setStats(res.statistics || stats);
      setTotalPages(res.pagination?.total_pages || 1);
      setTotalCount(res.pagination?.total || 0);
    } catch (err: any) {
      setError(err?.message || 'Failed to load business enquiries.');
    } finally {
      setLoading(false);
    }
  }, [statusFilter, search, page]);

  useEffect(() => {
    fetchEnquiries();
  }, [fetchEnquiries]);

  const openView = (row: BusinessEnquiryRow) => {
    setSelected(row);
    setAdminNotes(row.admin_notes || '');
    setReviewStatus(row.status === 'PENDING' ? 'REVIEWED' : row.status);
    setActionMsg(null);
  };

  const saveStatus = async () => {
    if (!selected) return;
    setSaving(true);
    setActionMsg(null);
    try {
      const res = await api.updateAdminBusinessEnquiryStatus(
        selected.id,
        reviewStatus,
        adminNotes
      );
      setActionMsg(res.message || 'Updated.');
      setSelected(res.enquiry);
      await fetchEnquiries();
    } catch (err: any) {
      setActionMsg(err?.message || 'Update failed.');
    } finally {
      setSaving(false);
    }
  };

  const handleRollback = (row: BusinessEnquiryRow) => {
    if (
      !confirm(
        'Open Client Onboarding (Master Creations) with this enquiry prefilled? The client is not created until you submit the onboarding form.'
      )
    ) {
      return;
    }
    onRollbackToOnboarding(row);
  };

  const statusBadge = (status: string) => {
    const s = (status || 'PENDING').toUpperCase();
    if (s === 'CONVERTED') {
      return (
        <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[11px] font-bold bg-emerald-50 text-emerald-700 border border-emerald-200">
          <CheckCircle2 className="w-3 h-3" /> Converted
        </span>
      );
    }
    if (s === 'REJECTED') {
      return (
        <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[11px] font-bold bg-red-50 text-red-700 border border-red-200">
          <XCircle className="w-3 h-3" /> Rejected
        </span>
      );
    }
    if (s === 'REVIEWED') {
      return (
        <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[11px] font-bold bg-sky-50 text-sky-700 border border-sky-200">
          <Eye className="w-3 h-3" /> Reviewed
        </span>
      );
    }
    return (
      <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[11px] font-bold bg-amber-50 text-amber-700 border border-amber-200">
        <Clock className="w-3 h-3" /> Pending
      </span>
    );
  };

  return (
    <div className="space-y-5">
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3">
        <div>
          <h1 className="text-xl font-bold text-zinc-900 flex items-center gap-2">
            <Inbox className="w-5 h-5" />
            Business Enquiries
          </h1>
          <p className="text-xs text-zinc-500 mt-0.5">
            Demo requests from the public Book Free Setup Demo form
          </p>
        </div>
        <button
          type="button"
          onClick={() => fetchEnquiries()}
          className="inline-flex items-center gap-1.5 px-3 py-2 rounded-xl bg-zinc-900 text-white text-xs font-semibold hover:bg-zinc-800"
        >
          <RefreshCw className={`w-3.5 h-3.5 ${loading ? 'animate-spin' : ''}`} />
          Refresh
        </button>
      </div>

      <div className="grid grid-cols-2 sm:grid-cols-5 gap-3">
        {[
          { label: 'Total', value: stats.total },
          { label: 'Pending', value: stats.pending },
          { label: 'Reviewed', value: stats.reviewed },
          { label: 'Converted', value: stats.converted },
          { label: 'Rejected', value: stats.rejected },
        ].map((k) => (
          <div key={k.label} className="bg-white rounded-xl border border-zinc-200 px-3.5 py-3">
            <div className="text-[10px] font-semibold uppercase tracking-wide text-zinc-400">{k.label}</div>
            <div className="text-lg font-bold text-zinc-900 mt-0.5">{k.value}</div>
          </div>
        ))}
      </div>

      <div className="bg-white rounded-xl border border-zinc-200 p-3 flex flex-col sm:flex-row gap-2">
        <div className="relative flex-1">
          <Search className="w-3.5 h-3.5 text-zinc-400 absolute left-3 top-1/2 -translate-y-1/2" />
          <input
            value={search}
            onChange={(e) => {
              setPage(1);
              setSearch(e.target.value);
            }}
            placeholder="Search company, contact, email, mobile…"
            className="w-full pl-9 pr-3 py-2 rounded-lg border border-zinc-200 text-xs focus:outline-none focus:border-zinc-900"
          />
        </div>
        <select
          value={statusFilter}
          onChange={(e) => {
            setPage(1);
            setStatusFilter(e.target.value);
          }}
          className="px-3 py-2 rounded-lg border border-zinc-200 text-xs bg-white focus:outline-none"
        >
          <option value="ALL">All statuses</option>
          <option value="PENDING">Pending</option>
          <option value="REVIEWED">Reviewed</option>
          <option value="CONVERTED">Converted</option>
          <option value="REJECTED">Rejected</option>
        </select>
      </div>

      {error && (
        <div className="px-3 py-2 rounded-xl bg-red-50 border border-red-200 text-red-800 text-xs flex items-center gap-2">
          <AlertCircle className="w-4 h-4" />
          {error}
        </div>
      )}

      <div className="bg-white rounded-xl border border-zinc-200 overflow-hidden">
        <div className="overflow-x-auto">
          <table className="w-full text-xs">
            <thead className="bg-zinc-50 border-b border-zinc-200 text-left text-zinc-500">
              <tr>
                <th className="px-3 py-2.5 font-semibold">Enquiry ID</th>
                <th className="px-3 py-2.5 font-semibold">Company</th>
                <th className="px-3 py-2.5 font-semibold">Contact</th>
                <th className="px-3 py-2.5 font-semibold">Mobile</th>
                <th className="px-3 py-2.5 font-semibold">Email</th>
                <th className="px-3 py-2.5 font-semibold">Calling mins</th>
                <th className="px-3 py-2.5 font-semibold">Submitted</th>
                <th className="px-3 py-2.5 font-semibold">Status</th>
                <th className="px-3 py-2.5 font-semibold">Actions</th>
              </tr>
            </thead>
            <tbody>
              {loading && enquiries.length === 0 ? (
                <tr>
                  <td colSpan={9} className="px-3 py-10 text-center text-zinc-400">
                    Loading enquiries…
                  </td>
                </tr>
              ) : enquiries.length === 0 ? (
                <tr>
                  <td colSpan={9} className="px-3 py-10 text-center text-zinc-400">
                    No business enquiries found.
                  </td>
                </tr>
              ) : (
                enquiries.map((row) => (
                  <tr key={row.id} className="border-t border-zinc-100 hover:bg-zinc-50/80">
                    <td className="px-3 py-2.5 font-mono text-[11px] text-zinc-700">{row.id}</td>
                    <td className="px-3 py-2.5 font-semibold text-zinc-900">{row.company_name}</td>
                    <td className="px-3 py-2.5 text-zinc-800">{row.contact_name}</td>
                    <td className="px-3 py-2.5 font-mono text-zinc-700">{row.mobile_number}</td>
                    <td className="px-3 py-2.5 text-zinc-700">{row.email_address}</td>
                    <td className="px-3 py-2.5 font-mono text-zinc-800">{row.monthly_lead_volume}</td>
                    <td className="px-3 py-2.5 text-zinc-500">
                      {row.created_at ? new Date(row.created_at).toLocaleString() : '—'}
                    </td>
                    <td className="px-3 py-2.5">{statusBadge(row.status)}</td>
                    <td className="px-3 py-2.5">
                      <div className="flex items-center gap-1.5">
                        <button
                          type="button"
                          onClick={() => openView(row)}
                          className="inline-flex items-center gap-1 px-2 py-1 rounded-lg border border-zinc-200 text-zinc-700 hover:bg-zinc-100 font-semibold"
                        >
                          <Eye className="w-3 h-3" /> View
                        </button>
                        <button
                          type="button"
                          onClick={() => handleRollback(row)}
                          disabled={(row.status || '').toUpperCase() === 'CONVERTED'}
                          className="inline-flex items-center gap-1 px-2 py-1 rounded-lg bg-zinc-900 text-white hover:bg-zinc-800 font-semibold disabled:opacity-40"
                          title="Open Master Creations with enquiry prefilled"
                        >
                          <UserPlus className="w-3 h-3" /> Rollback
                        </button>
                      </div>
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
        <div className="px-3 py-2 border-t border-zinc-100 flex items-center justify-between text-[11px] text-zinc-500">
          <span>
            Showing {enquiries.length} of {totalCount}
          </span>
          <div className="flex items-center gap-2">
            <button
              type="button"
              disabled={page <= 1}
              onClick={() => setPage((p) => Math.max(1, p - 1))}
              className="px-2 py-1 rounded border border-zinc-200 disabled:opacity-40"
            >
              Prev
            </button>
            <span>
              {page} / {totalPages}
            </span>
            <button
              type="button"
              disabled={page >= totalPages}
              onClick={() => setPage((p) => p + 1)}
              className="px-2 py-1 rounded border border-zinc-200 disabled:opacity-40"
            >
              Next
            </button>
          </div>
        </div>
      </div>

      {selected && (
        <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-zinc-950/40">
          <div className="bg-white rounded-2xl border border-zinc-200 shadow-xl w-full max-w-lg max-h-[90vh] overflow-y-auto">
            <div className="px-5 py-4 border-b border-zinc-100 flex items-start justify-between gap-3">
              <div>
                <div className="text-[10px] font-semibold uppercase tracking-wide text-zinc-400">
                  Enquiry detail
                </div>
                <h2 className="text-base font-bold text-zinc-900">{selected.company_name}</h2>
                <p className="text-[11px] font-mono text-zinc-500 mt-0.5">{selected.id}</p>
              </div>
              <button
                type="button"
                onClick={() => setSelected(null)}
                className="p-1.5 rounded-lg hover:bg-zinc-100 text-zinc-500"
              >
                <X className="w-4 h-4" />
              </button>
            </div>

            <div className="px-5 py-4 space-y-3 text-xs">
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <div className="p-3 rounded-xl bg-zinc-50 border border-zinc-200">
                  <div className="text-[10px] text-zinc-400 font-semibold uppercase mb-1 flex items-center gap-1">
                    <Building2 className="w-3 h-3" /> Contact
                  </div>
                  <div className="font-semibold text-zinc-900">{selected.contact_name}</div>
                  <div className="text-zinc-600 flex items-center gap-1 mt-1">
                    <Phone className="w-3 h-3" /> {selected.mobile_number}
                  </div>
                  <div className="text-zinc-600 flex items-center gap-1 mt-0.5">
                    <Mail className="w-3 h-3" /> {selected.email_address}
                  </div>
                </div>
                <div className="p-3 rounded-xl bg-zinc-50 border border-zinc-200">
                  <div className="text-[10px] text-zinc-400 font-semibold uppercase mb-1 flex items-center gap-1">
                    <Hash className="w-3 h-3" /> Monthly calling minutes
                  </div>
                  <div className="font-bold text-zinc-900 text-lg">{selected.monthly_lead_volume}</div>
                  <div className="text-zinc-500 mt-1">Status: {statusBadge(selected.status)}</div>
                </div>
              </div>

              <div className="p-3 rounded-xl bg-zinc-50 border border-zinc-200">
                <div className="text-[10px] text-zinc-400 font-semibold uppercase mb-1 flex items-center gap-1">
                  <MapPin className="w-3 h-3" /> Business address
                </div>
                <p className="text-zinc-800 leading-relaxed">{selected.business_address}</p>
              </div>

              <div className="grid grid-cols-2 gap-3 text-[11px]">
                <div>
                  <span className="text-zinc-400">Submitted</span>
                  <div className="font-medium text-zinc-800">
                    {selected.created_at ? new Date(selected.created_at).toLocaleString() : '—'}
                  </div>
                </div>
                <div>
                  <span className="text-zinc-400">Last updated</span>
                  <div className="font-medium text-zinc-800">
                    {selected.updated_at ? new Date(selected.updated_at).toLocaleString() : '—'}
                  </div>
                </div>
              </div>

              <div>
                <label className="block text-[11px] font-semibold text-zinc-600 mb-1">Status</label>
                <select
                  value={reviewStatus}
                  onChange={(e) => setReviewStatus(e.target.value)}
                  className="w-full px-3 py-2 rounded-lg border border-zinc-200 text-xs bg-white"
                >
                  <option value="PENDING">Pending</option>
                  <option value="REVIEWED">Reviewed</option>
                  <option value="CONVERTED">Converted</option>
                  <option value="REJECTED">Rejected</option>
                </select>
              </div>

              <div>
                <label className="block text-[11px] font-semibold text-zinc-600 mb-1">Admin notes</label>
                <textarea
                  value={adminNotes}
                  onChange={(e) => setAdminNotes(e.target.value)}
                  rows={3}
                  className="w-full px-3 py-2 rounded-lg border border-zinc-200 text-xs resize-none"
                  placeholder="Internal notes…"
                />
              </div>

              {actionMsg && (
                <div className="text-[11px] text-zinc-700 bg-zinc-50 border border-zinc-200 rounded-lg px-3 py-2">
                  {actionMsg}
                </div>
              )}

              <div className="flex items-center gap-2 pt-1">
                <button
                  type="button"
                  onClick={saveStatus}
                  disabled={saving}
                  className="flex-1 py-2 rounded-xl bg-zinc-900 text-white text-xs font-semibold hover:bg-zinc-800 disabled:opacity-50"
                >
                  {saving ? 'Saving…' : 'Save status'}
                </button>
                <button
                  type="button"
                  onClick={() => handleRollback(selected)}
                  disabled={(selected.status || '').toUpperCase() === 'CONVERTED'}
                  className="flex-1 py-2 rounded-xl border border-zinc-300 text-zinc-800 text-xs font-semibold hover:bg-zinc-50 disabled:opacity-40 inline-flex items-center justify-center gap-1"
                >
                  <UserPlus className="w-3.5 h-3.5" /> Rollback
                </button>
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
