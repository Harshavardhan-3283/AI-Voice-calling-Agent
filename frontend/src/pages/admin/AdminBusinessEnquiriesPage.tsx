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
    active: 0,
    rejected: 0,
    expired: 0,
  });
  const [selected, setSelected] = useState<BusinessEnquiryRow | null>(null);
  const [adminNotes, setAdminNotes] = useState('');
  const [saving, setSaving] = useState(false);
  const [actionMsg, setActionMsg] = useState<string | null>(null);

  const fetchEnquiries = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await api.getAdminBusinessEnquiries({
        status: statusFilter,
        search: search.trim() || undefined,
        page: 1,
        page_size: 100,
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
    setActionMsg(null);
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

  const handleReject = async (row: BusinessEnquiryRow, notesToSave?: string) => {
    if (
      !confirm(
        `Are you sure you want to reject the business enquiry for "${row.company_name}"?`
      )
    ) {
      return;
    }
    setSaving(true);
    setActionMsg(null);
    try {
      const notes =
        notesToSave !== undefined
          ? notesToSave
          : row.id === selected?.id
          ? adminNotes
          : row.admin_notes;
      const res = await api.updateAdminBusinessEnquiryStatus(row.id, 'REJECTED', notes);
      setActionMsg(res.message || 'Enquiry rejected.');
      if (selected && selected.id === row.id) {
        setSelected(res.enquiry);
      }
      await fetchEnquiries();
    } catch (err: any) {
      setActionMsg(err?.message || 'Failed to reject enquiry.');
    } finally {
      setSaving(false);
    }
  };

  const handleSaveNotes = async () => {
    if (!selected) return;
    setSaving(true);
    setActionMsg(null);
    try {
      const res = await api.updateAdminBusinessEnquiryStatus(
        selected.id,
        undefined,
        adminNotes
      );
      setActionMsg(res.message || 'Notes updated.');
      setSelected(res.enquiry);
      await fetchEnquiries();
    } catch (err: any) {
      setActionMsg(err?.message || 'Failed to update notes.');
    } finally {
      setSaving(false);
    }
  };

  const isOnboarded = (row: BusinessEnquiryRow) => {
    const s = (row.status || '').toUpperCase();
    return s === 'ACTIVE' || s === 'EXPIRED' || !!row.converted_organization_id;
  };

  const isRejected = (row: BusinessEnquiryRow) => {
    return (row.status || '').toUpperCase() === 'REJECTED';
  };

  const statusBadge = (status: string) => {
    const s = (status || 'PENDING').toUpperCase();
    if (s === 'ACTIVE') {
      return (
        <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[11px] font-bold bg-emerald-50 text-emerald-700 border border-emerald-200">
          <CheckCircle2 className="w-3 h-3" /> Active
        </span>
      );
    }
    if (s === 'EXPIRED') {
      return (
        <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[11px] font-bold bg-zinc-100 text-zinc-700 border border-zinc-300">
          <AlertCircle className="w-3 h-3" /> Expired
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
          { label: 'Active', value: stats.active },
          { label: 'Rejected', value: stats.rejected },
          { label: 'Expired', value: stats.expired },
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
          <option value="ACTIVE">Active</option>
          <option value="REJECTED">Rejected</option>
          <option value="EXPIRED">Expired</option>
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
                <th className="px-3 py-2.5 font-semibold">Company</th>
                <th className="px-3 py-2.5 font-semibold">Contact</th>
                <th className="px-3 py-2.5 font-semibold">Mobile</th>
                <th className="px-3 py-2.5 font-semibold">Email</th>
                <th className="px-3 py-2.5 font-semibold" title="Approx. monthly minutes requested (pay as you go, not an account limit)">
                  Approx. mins req.
                </th>
                <th className="px-3 py-2.5 font-semibold">Submitted</th>
                <th className="px-3 py-2.5 font-semibold">Status</th>
                <th className="px-3 py-2.5 font-semibold">Actions</th>
              </tr>
            </thead>
            <tbody>
              {loading && enquiries.length === 0 ? (
                <tr>
                  <td colSpan={8} className="px-3 py-10 text-center text-zinc-400">
                    Loading enquiries…
                  </td>
                </tr>
              ) : enquiries.length === 0 ? (
                <tr>
                  <td colSpan={8} className="px-3 py-10 text-center text-zinc-400">
                    No business enquiries found.
                  </td>
                </tr>
              ) : (
                enquiries.map((row) => (
                  <tr key={row.id} className="border-t border-zinc-100 hover:bg-zinc-50/80">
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
                          title="View enquiry details"
                        >
                          <Eye className="w-3 h-3" /> View
                        </button>
                        <button
                          type="button"
                          onClick={() => handleRollback(row)}
                          disabled={isOnboarded(row)}
                          className="inline-flex items-center gap-1 px-2 py-1 rounded-lg bg-zinc-900 text-white hover:bg-zinc-800 font-semibold disabled:opacity-40 disabled:cursor-not-allowed"
                          title={
                            isOnboarded(row)
                              ? 'Already onboarded as client'
                              : 'Open Master Creations with enquiry prefilled'
                          }
                        >
                          <UserPlus className="w-3 h-3" /> Rollback
                        </button>
                        <button
                          type="button"
                          onClick={() => handleReject(row)}
                          disabled={isRejected(row) || isOnboarded(row) || saving}
                          className="inline-flex items-center gap-1 px-2 py-1 rounded-lg border border-red-200 text-red-600 hover:bg-red-50 font-semibold disabled:opacity-40 disabled:cursor-not-allowed"
                          title={
                            isRejected(row)
                              ? 'Already rejected'
                              : isOnboarded(row)
                              ? 'Cannot reject onboarded client'
                              : 'Reject enquiry'
                          }
                        >
                          <XCircle className="w-3 h-3" /> Reject
                        </button>
                      </div>
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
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
                <div className="flex items-center gap-2 mt-0.5">
                  <h2 className="text-base font-bold text-zinc-900">{selected.company_name}</h2>
                  {statusBadge(selected.status)}
                </div>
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
                    <Hash className="w-3 h-3" /> Approx requested minutes
                  </div>
                  <div className="font-bold text-zinc-900 text-lg">{selected.monthly_lead_volume}</div>
                  <p className="text-[10px] text-zinc-400 mt-0.5">
                    Requested volume from demo form · Pay as you go (not an account limit)
                  </p>
                  <div className="text-zinc-500 mt-1 flex items-center gap-1">
                    <span>Status:</span> {statusBadge(selected.status)}
                  </div>
                </div>
              </div>

              {selected.converted_organization_id && (
                <div className="p-3 rounded-xl bg-emerald-50/60 border border-emerald-200 text-emerald-900 flex items-center justify-between">
                  <span className="font-semibold text-[11px]">Onboarded Client ID</span>
                  <span className="font-mono text-xs">{selected.converted_organization_id}</span>
                </div>
              )}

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
                <div className="flex items-center justify-between mb-1">
                  <label className="text-[11px] font-semibold text-zinc-600">Admin notes</label>
                  {adminNotes !== (selected.admin_notes || '') && (
                    <button
                      type="button"
                      onClick={handleSaveNotes}
                      disabled={saving}
                      className="text-[11px] font-semibold text-zinc-900 hover:underline"
                    >
                      {saving ? 'Saving…' : 'Save notes'}
                    </button>
                  )}
                </div>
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

              <div className="flex items-center gap-2 pt-2 border-t border-zinc-100">
                <button
                  type="button"
                  onClick={() => handleReject(selected, adminNotes)}
                  disabled={isRejected(selected) || isOnboarded(selected) || saving}
                  className="flex-1 py-2 rounded-xl border border-red-200 text-red-600 hover:bg-red-50 text-xs font-semibold disabled:opacity-40 disabled:cursor-not-allowed inline-flex items-center justify-center gap-1"
                  title={
                    isRejected(selected)
                      ? 'Already rejected'
                      : isOnboarded(selected)
                      ? 'Cannot reject onboarded client'
                      : 'Reject enquiry'
                  }
                >
                  <XCircle className="w-3.5 h-3.5" /> Reject
                </button>
                <button
                  type="button"
                  onClick={() => handleRollback(selected)}
                  disabled={isOnboarded(selected)}
                  className="flex-1 py-2 rounded-xl bg-zinc-900 text-white text-xs font-semibold hover:bg-zinc-800 disabled:opacity-40 disabled:cursor-not-allowed inline-flex items-center justify-center gap-1"
                  title={
                    isOnboarded(selected)
                      ? 'Already onboarded as client'
                      : 'Open Master Creations with enquiry prefilled'
                  }
                >
                  <UserPlus className="w-3.5 h-3.5" /> Rollback
                </button>
                <button
                  type="button"
                  onClick={() => setSelected(null)}
                  className="px-4 py-2 rounded-xl border border-zinc-300 text-zinc-700 text-xs font-semibold hover:bg-zinc-100"
                >
                  Close
                </button>
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
