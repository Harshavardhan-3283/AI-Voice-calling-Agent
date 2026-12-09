import React, { useState, useEffect } from 'react';
import {
  Search,
  UserPlus,
  PhoneCall,
  CalendarCheck,
  CheckCircle2,
  Clock,
  Filter,
  RefreshCw,
  Plus,
  ShieldCheck,
  AlertCircle,
  X,
  FileText,
  Hash,
  Info,
  Slash,
  Upload,
} from 'lucide-react';
import { Lead } from '../types';
import { api } from '../services/api';
import { CallStatusBadge } from '../components/calls/CallStatusBadge';
import { requireTrimmed, validatePhoneField, validateEmailField } from '../utils/validation';
import { SUPPORTED_LANGUAGES, findLanguage } from '../utils/languages';

interface LeadsPageProps {
  onSelectLead?: (leadId: string) => void;
}

export const LeadsPage: React.FC<LeadsPageProps> = ({ onSelectLead }) => {
  const [leads, setLeads] = useState<Lead[]>([]);
  const [statusFilter, setStatusFilter] = useState('ALL');
  const [searchQuery, setSearchQuery] = useState('');
  const [loading, setLoading] = useState(true);
  const [showAddModal, setShowAddModal] = useState(false);
  const [selectedLead, setSelectedLead] = useState<Lead | null>(null);

  const [newLead, setNewLead] = useState({
    name: '',
    phone: '',
    email: '',
    company: '',
    requirement: '',
    source: 'Website Form',
    preferred_language: '',
  });

  // Bulk import state
  const [showBulkModal, setShowBulkModal] = useState(false);
  const [bulkLanguage, setBulkLanguage] = useState('');
  const [bulkQueueCalls, setBulkQueueCalls] = useState(true);
  const [bulkCsvText, setBulkCsvText] = useState('');
  const [bulkImporting, setBulkImporting] = useState(false);
  const [bulkResult, setBulkResult] = useState<string | null>(null);

  const leadStatuses = [
    { id: 'ALL', label: 'All Leads' },
    { id: 'NEW', label: 'New' },
    { id: 'CONTACTED', label: 'Contacted' },
    { id: 'INTERESTED', label: 'Interested' },
    { id: 'QUALIFIED', label: 'Qualified' },
    { id: 'APPOINTMENT_BOOKED', label: 'Appointment Booked' },
    { id: 'NOT_INTERESTED', label: 'Not Interested' },
    { id: 'CONVERTED', label: 'Converted' },
    { id: 'UNREACHABLE', label: 'Unreachable' },
  ];

  const loadLeads = () => {
    setLoading(true);
    api.getLeads({
      status: statusFilter === 'ALL' ? undefined : statusFilter,
      search: searchQuery || undefined,
    })
      .then((data) => setLeads(data))
      .catch((err) => console.error('Error fetching leads:', err))
      .finally(() => setLoading(false));
  };

  useEffect(() => {
    loadLeads();
  }, [statusFilter, searchQuery]);

  const handleCreateLead = (e: React.FormEvent) => {
    e.preventDefault();
    const err =
      requireTrimmed(newLead.name, 'Lead name') ||
      validatePhoneField(newLead.phone, true) ||
      (newLead.email ? validateEmailField(newLead.email, false) : null);
    if (err) {
      window.alert(err);
      return;
    }

    api.createLead(newLead).then(() => {
      setShowAddModal(false);
      setNewLead({
        name: '',
        phone: '',
        email: '',
        company: '',
        requirement: '',
        source: 'Website Form',
        preferred_language: '',
      });
      loadLeads();
    });
  };

  const handleBulkImport = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!bulkCsvText.trim()) return;

    setBulkImporting(true);
    setBulkResult(null);
    try {
      const lines = bulkCsvText.trim().split('\n');
      const parsedLeads = lines.map((line, idx) => {
        const parts = line.split(',').map((p) => p.trim());
        const name = parts[0] || `Lead ${idx + 1}`;
        const phone = parts[1] || '';
        const requirement = parts[2] || 'Inquiry';
        const leadLang = parts[3] || bulkLanguage || undefined;
        return {
          name,
          phone,
          requirement,
          language: leadLang,
          preferred_language: leadLang,
        };
      }).filter((l) => l.phone.length >= 10);

      if (parsedLeads.length === 0) {
        setBulkResult('No valid leads found. Please check phone numbers (min 10 digits).');
        setBulkImporting(false);
        return;
      }

      const res = await api.bulkImportLeads({
        leads: parsedLeads,
        queue_calls: bulkQueueCalls,
        language: bulkLanguage || undefined,
      });

      setBulkResult(`Success! Imported ${res.imported_count} leads. ${res.queued_for_call} queued for calls in ${bulkLanguage ? findLanguage(bulkLanguage).name : 'default language'}.`);
      setBulkCsvText('');
      loadLeads();
      setTimeout(() => {
        setShowBulkModal(false);
        setBulkResult(null);
      }, 3000);
    } catch (err: any) {
      setBulkResult(`Error: ${err.message || 'Bulk import failed'}`);
    } finally {
      setBulkImporting(false);
    }
  };

  const getStatusBadge = (status: string) => {
    switch (status) {
      case 'APPOINTMENT_BOOKED':
        return 'bg-blue-50 text-blue-700 border-blue-200';
      case 'QUALIFIED':
        return 'bg-emerald-50 text-emerald-700 border-emerald-200';
      case 'INTERESTED':
        return 'bg-teal-50 text-teal-700 border-teal-200';
      case 'CONTACTED':
        return 'bg-amber-50 text-amber-700 border-amber-200';
      case 'NOT_INTERESTED':
        return 'bg-zinc-100 text-zinc-600 border-zinc-200';
      case 'UNREACHABLE':
        return 'bg-rose-50 text-rose-700 border-rose-200';
      default:
        return 'bg-zinc-100 text-zinc-700 border-zinc-200';
    }
  };

  const renderCallStatusBadge = (lead: Lead) => {
    const rawStatus = (lead.call_status || '').toUpperCase();
    if (!rawStatus || rawStatus === 'IDLE') {
      if (lead.last_call_status) {
        return <CallStatusBadge status={lead.last_call_status} size="sm" />;
      }
      return <span className="text-zinc-400 font-mono text-[11px]">Idle</span>;
    }

    switch (rawStatus) {
      case 'QUEUED':
        return (
          <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] font-semibold bg-amber-50 text-amber-800 border border-amber-200">
            <Clock className="w-3 h-3 text-amber-600 animate-pulse" /> Queued
          </span>
        );
      case 'DISPATCHED':
        return (
          <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] font-semibold bg-blue-50 text-blue-800 border border-blue-200">
            <PhoneCall className="w-3 h-3 text-blue-600 animate-bounce" /> Calling...
          </span>
        );
      case 'COMPLETED':
        return (
          <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] font-semibold bg-emerald-50 text-emerald-800 border border-emerald-200">
            <CheckCircle2 className="w-3 h-3 text-emerald-600" /> Completed
          </span>
        );
      case 'FAILED':
        return (
          <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] font-semibold bg-rose-50 text-rose-800 border border-rose-200">
            <AlertCircle className="w-3 h-3 text-rose-600" /> Failed
          </span>
        );
      case 'SKIPPED':
        return (
          <div className="flex flex-col">
            <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] font-semibold bg-zinc-100 text-zinc-700 border border-zinc-200 w-fit">
              <Slash className="w-2.5 h-2.5 text-zinc-500" /> Skipped
            </span>
            {lead.call_skip_reason && (
              <span className="text-[10px] text-zinc-500 font-mono mt-0.5" title={lead.call_skip_reason}>
                {lead.call_skip_reason.replace(/_/g, ' ')}
              </span>
            )}
          </div>
        );
      default:
        return <span className="text-zinc-600 text-[11px] font-medium">{rawStatus}</span>;
    }
  };

  return (
    <div className="space-y-6 pb-12">
      {/* Header Bar */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <h2 className="text-xl font-bold text-zinc-950 tracking-tight">
            Leads & Voice Calling Attempts
          </h2>
          <p className="text-xs text-[#716a65] mt-0.5">
            Every website form submission and manual lead is tracked with proof of consent and automated AI calling status.
          </p>
        </div>

        <div className="flex items-center gap-2">
          <button
            onClick={() => setShowBulkModal(true)}
            className="px-4 py-2 bg-[#fdfaf7] hover:bg-[#f4ebe3] text-[#111113] rounded-full text-xs font-semibold flex items-center gap-2 transition border border-[#e6d8ce] shadow-2xs cursor-pointer"
          >
            <Upload className="w-4 h-4 text-zinc-600" />
            <span>Bulk Import (Multilingual)</span>
          </button>
          <button
            onClick={() => setShowAddModal(true)}
            className="px-4 py-2 bg-[#111113] hover:bg-black text-white rounded-full text-xs font-semibold flex items-center gap-2 transition shadow-xs cursor-pointer"
          >
            <Plus className="w-4 h-4" />
            <span>Add New Lead</span>
          </button>
        </div>
      </div>

      {/* Filter Tabs & Search */}
      <div className="bg-[#fdfaf7] border border-[#e6d8ce] rounded-2xl md:rounded-3xl p-5 shadow-xs space-y-3">
        <div className="flex flex-col sm:flex-row gap-3 items-center justify-between">
          <div className="relative w-full sm:w-80">
            <Search className="w-4 h-4 text-zinc-400 absolute left-3 top-1/2 -translate-y-1/2" />
            <input
              type="text"
              placeholder="Search by name, phone, or company..."
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              className="w-full pl-9 pr-4 py-2 text-xs bg-[#fdfaf7] border border-[#e6d8ce] rounded-full text-[#111113] placeholder-[#9c938c] focus:outline-none focus:border-[#111113] transition"
            />
          </div>

          <button
            onClick={loadLeads}
            className="flex items-center gap-1.5 text-xs text-[#111113] hover:bg-[#f4ebe3] px-3.5 py-1.5 rounded-full border border-[#e6d8ce] bg-[#fdfaf7] transition ml-auto shadow-2xs cursor-pointer"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${loading ? 'animate-spin' : ''}`} />
            <span>Refresh</span>
          </button>
        </div>

        {/* Filter Badges */}
        <div className="flex items-center gap-1.5 overflow-x-auto pb-1 border-t border-[#ede0d5] pt-3">
          {leadStatuses.map((tab) => (
            <button
              key={tab.id}
              onClick={() => setStatusFilter(tab.id)}
              className={`px-3.5 py-1.5 rounded-full text-xs font-semibold whitespace-nowrap transition cursor-pointer ${
                statusFilter === tab.id
                  ? 'bg-[#111113] text-white shadow-2xs'
                  : 'bg-[#f4ebe3] text-[#716a65] hover:text-[#111113] hover:bg-[#ede0d5]'
              }`}
            >
              {tab.label}
            </button>
          ))}
        </div>
      </div>

      {/* Leads Table */}
      <div className="bg-[#fdfaf7] border border-[#e6d8ce] rounded-2xl md:rounded-3xl shadow-xs overflow-hidden">
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="bg-[#f7efe8]/70 border-b border-[#e6d8ce] text-[#716a65] uppercase font-semibold text-[11px] tracking-wider">
              <tr>
                <th className="py-3 px-4">Lead</th>
                <th className="py-3 px-4">Phone</th>
                <th className="py-3 px-4">Source</th>
                <th className="py-3 px-4">Call Dispatch</th>
                <th className="py-3 px-4">Consent</th>
                <th className="py-3 px-4">Status</th>
                <th className="py-3 px-4 text-center">Appointment</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[#ede0d5]/60">
              {loading ? (
                <tr>
                  <td colSpan={7} className="py-8 text-center text-zinc-400">
                    Loading leads...
                  </td>
                </tr>
              ) : leads.length === 0 ? (
                <tr>
                  <td colSpan={7} className="py-8 text-center text-zinc-400">
                    No leads found.
                  </td>
                </tr>
              ) : (
                leads.map((lead) => (
                  <tr
                    key={lead.id}
                    onClick={() => {
                      setSelectedLead(lead);
                      if (onSelectLead) onSelectLead(lead.id);
                    }}
                    className="hover:bg-[#f9f3ee]/80 cursor-pointer transition group"
                  >
                    <td className="py-3.5 px-4">
                      <div className="font-semibold text-[#111113] group-hover:text-black">
                        {lead.name}
                      </div>
                      <div className="text-[11px] text-[#716a65]">{lead.company || lead.requirement || 'Direct Lead'}</div>
                    </td>

                    <td className="py-3.5 px-4 font-mono text-[#716a65]">
                      {lead.phone}
                    </td>

                    <td className="py-3.5 px-4">
                      <span className="px-2.5 py-0.5 rounded-full bg-[#f4ebe3] text-[#716a65] font-semibold">
                        {lead.source}
                      </span>
                    </td>

                    <td className="py-3.5 px-4">
                      {renderCallStatusBadge(lead)}
                    </td>

                    <td className="py-3.5 px-4">
                      {lead.consent_given ? (
                        <span
                          className="inline-flex items-center gap-1 text-[11px] text-emerald-800 font-semibold"
                          title={lead.consent_text || 'Consent captured'}
                        >
                          <ShieldCheck className="w-3.5 h-3.5 text-emerald-600" />
                          <span>Verified</span>
                        </span>
                      ) : (
                        <span className="text-zinc-400 text-[11px]">—</span>
                      )}
                    </td>

                    <td className="py-3.5 px-4">
                      <span className={`px-2.5 py-0.5 rounded-full text-xs font-medium border ${getStatusBadge(lead.status)}`}>
                        {lead.status.replace(/_/g, ' ')}
                      </span>
                    </td>

                    <td className="py-3.5 px-4 text-center">
                      {lead.has_appointment ? (
                        <span className="inline-flex items-center gap-1 text-xs font-semibold text-emerald-800 bg-emerald-50 border border-emerald-200 px-2 py-0.5 rounded-full">
                          <CheckCircle2 className="w-3 h-3 text-emerald-600" /> Booked
                        </span>
                      ) : (
                        <span className="text-zinc-400 font-mono">—</span>
                      )}
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </div>

      {/* Lead Details & Proof of Consent Drawer */}
      {selectedLead && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 backdrop-blur-xs p-4 animate-in fade-in">
          <div className="bg-white rounded-2xl p-6 w-full max-w-lg shadow-modal border border-zinc-200 space-y-4">
            <div className="flex items-center justify-between border-b border-zinc-100 pb-3">
              <div>
                <h3 className="text-base font-bold text-zinc-900">{selectedLead.name}</h3>
                <p className="text-xs text-zinc-500 font-mono">{selectedLead.phone}</p>
              </div>
              <button
                type="button"
                onClick={() => setSelectedLead(null)}
                className="p-1.5 rounded-lg text-zinc-400 hover:text-zinc-700 hover:bg-zinc-100"
              >
                <X className="w-4 h-4" />
              </button>
            </div>

            {/* Quick Stats Grid */}
            <div className="grid grid-cols-2 gap-3 text-xs">
              <div className="p-3 rounded-xl bg-zinc-50 border border-zinc-200">
                <span className="text-[10px] uppercase font-semibold text-zinc-400 tracking-wider block mb-1">
                  Call Status
                </span>
                <div>{renderCallStatusBadge(selectedLead)}</div>
              </div>
              <div className="p-3 rounded-xl bg-zinc-50 border border-zinc-200">
                <span className="text-[10px] uppercase font-semibold text-zinc-400 tracking-wider block mb-1">
                  Lead Status
                </span>
                <span className={`px-2 py-0.5 rounded-full text-xs font-medium border ${getStatusBadge(selectedLead.status)}`}>
                  {selectedLead.status.replace(/_/g, ' ')}
                </span>
              </div>
            </div>

            {/* Proof of Consent Card */}
            <div className="p-4 rounded-xl border border-emerald-200 bg-emerald-50/50 space-y-2.5">
              <div className="flex items-center gap-2 text-emerald-900 font-bold text-xs">
                <ShieldCheck className="w-4 h-4 text-emerald-700" />
                Proof of Consent (TRAI & Digital Personal Data Protection)
              </div>

              <div className="text-xs text-zinc-800 space-y-1">
                <div>
                  <span className="font-semibold text-zinc-600">Consent Given: </span>
                  <span className={selectedLead.consent_given ? 'text-emerald-700 font-bold' : 'text-zinc-500'}>
                    {selectedLead.consent_given ? 'YES (Confirmed by submitter)' : 'Not captured'}
                  </span>
                </div>
                {selectedLead.consent_timestamp && (
                  <div>
                    <span className="font-semibold text-zinc-600">Captured At: </span>
                    <span className="font-mono text-[11px] text-zinc-700">
                      {new Date(selectedLead.consent_timestamp).toLocaleString()}
                    </span>
                  </div>
                )}
                {selectedLead.consent_source && (
                  <div>
                    <span className="font-semibold text-zinc-600">Source: </span>
                    <span className="font-mono text-[11px] text-zinc-700">{selectedLead.consent_source}</span>
                  </div>
                )}
                {selectedLead.consent_proof_hash && (
                  <div>
                    <span className="font-semibold text-zinc-600">Proof Hash (SHA-256): </span>
                    <div className="font-mono text-[10px] text-zinc-600 bg-white p-1.5 rounded border border-emerald-200 break-all select-all mt-0.5">
                      {selectedLead.consent_proof_hash}
                    </div>
                  </div>
                )}
                {selectedLead.consent_text && (
                  <div className="pt-1 border-t border-emerald-200/60 mt-2">
                    <span className="font-semibold text-zinc-600 block mb-0.5">Consent Statement:</span>
                    <p className="text-[11px] text-zinc-800 bg-white p-2 rounded border border-emerald-200 italic">
                      "{selectedLead.consent_text}"
                    </p>
                  </div>
                )}
              </div>
            </div>

            {/* Notes / Requirement */}
            {selectedLead.requirement && (
              <div className="p-3 rounded-xl bg-zinc-50 border border-zinc-200 text-xs">
                <span className="text-[10px] uppercase font-semibold text-zinc-400 tracking-wider block mb-1">
                  Requirement / Notes
                </span>
                <p className="text-zinc-800">{selectedLead.requirement}</p>
              </div>
            )}

            <div className="flex justify-end pt-2">
              <button
                type="button"
                onClick={() => setSelectedLead(null)}
                className="px-4 py-2 bg-zinc-900 text-white rounded-xl text-xs font-semibold"
              >
                Close
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Create Lead Modal */}
      {showAddModal && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 backdrop-blur-xs p-4 animate-in fade-in">
          <div className="bg-white rounded-2xl p-6 w-full max-w-md shadow-modal border border-zinc-200">
            <h3 className="text-base font-bold text-zinc-900 mb-4">Add New Lead</h3>
            <form onSubmit={handleCreateLead} className="space-y-3.5">
              <div>
                <label className="text-xs font-medium text-zinc-700 block mb-1">Full Name *</label>
                <input
                  type="text"
                  required
                  value={newLead.name}
                  onChange={(e) => setNewLead({ ...newLead, name: e.target.value })}
                  className="w-full text-xs px-3 py-2 border border-zinc-200 rounded-lg focus:outline-none focus:border-zinc-900"
                  placeholder="e.g. Ramesh Reddy"
                />
              </div>

              <div>
                <label className="text-xs font-medium text-zinc-700 block mb-1">Phone Number *</label>
                <input
                  type="text"
                  required
                  value={newLead.phone}
                  onChange={(e) => setNewLead({ ...newLead, phone: e.target.value })}
                  className="w-full text-xs px-3 py-2 border border-zinc-200 rounded-lg focus:outline-none focus:border-zinc-900 font-mono"
                  placeholder="+91 98480 XXXXX"
                />
              </div>

              <div>
                <label className="text-xs font-medium text-zinc-700 block mb-1">Company / Business</label>
                <input
                  type="text"
                  value={newLead.company}
                  onChange={(e) => setNewLead({ ...newLead, company: e.target.value })}
                  className="w-full text-xs px-3 py-2 border border-zinc-200 rounded-lg focus:outline-none focus:border-zinc-900"
                  placeholder="e.g. Reddy Textiles"
                />
              </div>

              <div>
                <label className="text-xs font-medium text-zinc-700 block mb-1">Requirement / Notes</label>
                <input
                  type="text"
                  value={newLead.requirement}
                  onChange={(e) => setNewLead({ ...newLead, requirement: e.target.value })}
                  className="w-full text-xs px-3 py-2 border border-zinc-200 rounded-lg focus:outline-none focus:border-zinc-900"
                  placeholder="e.g. 3BHK East Facing"
                />
              </div>

              <div>
                <label className="text-xs font-medium text-zinc-700 block mb-1">Preferred Spoken Language</label>
                <select
                  value={newLead.preferred_language}
                  onChange={(e) => setNewLead({ ...newLead, preferred_language: e.target.value })}
                  className="w-full text-xs px-3 py-2 border border-zinc-200 rounded-lg focus:outline-none focus:border-zinc-900 bg-white"
                >
                  <option value="">Default (Agent Language)</option>
                  {SUPPORTED_LANGUAGES.map((l) => (
                    <option key={l.code} value={l.code}>
                      {l.label}
                    </option>
                  ))}
                </select>
                <p className="text-[10px] text-zinc-500 mt-1">
                  Agent will speak in this language when calling this lead.
                </p>
              </div>

              <div className="flex items-center justify-end gap-2 pt-3 border-t border-zinc-100">
                <button
                  type="button"
                  onClick={() => setShowAddModal(false)}
                  className="px-3 py-2 text-xs text-zinc-600 hover:text-zinc-900"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  className="px-4 py-2 bg-zinc-900 hover:bg-zinc-800 text-white rounded-xl text-xs font-semibold shadow-sm transition"
                >
                  Save Lead
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
      {/* Bulk Import Modal */}
      {showBulkModal && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 backdrop-blur-xs p-4 animate-in fade-in">
          <div className="bg-white rounded-2xl p-6 w-full max-w-lg shadow-modal border border-zinc-200">
            <div className="flex items-center justify-between mb-4">
              <div>
                <h3 className="text-base font-bold text-zinc-900">Bulk Import Leads (Multilingual)</h3>
                <p className="text-xs text-zinc-500 mt-0.5">
                  Configure batch spoken language (e.g. Telugu for 100 people, Hindi for 100, or Kannada).
                </p>
              </div>
              <button
                type="button"
                onClick={() => setShowBulkModal(false)}
                className="text-zinc-400 hover:text-zinc-600"
              >
                <X className="w-5 h-5" />
              </button>
            </div>

            <form onSubmit={handleBulkImport} className="space-y-4">
              <div>
                <label className="text-xs font-semibold text-zinc-700 block mb-1">
                  Batch Call Language (Optional)
                </label>
                <select
                  value={bulkLanguage}
                  onChange={(e) => setBulkLanguage(e.target.value)}
                  className="w-full text-xs px-3 py-2 border border-zinc-200 rounded-lg focus:outline-none focus:border-zinc-900 bg-white font-medium"
                >
                  <option value="">Default (Agent Company Default Language)</option>
                  {SUPPORTED_LANGUAGES.map((l) => (
                    <option key={l.code} value={l.code}>
                      Batch: {l.name} ({l.nativeName})
                    </option>
                  ))}
                </select>
                <p className="text-[10px] text-zinc-500 mt-1">
                  Applies to all leads in this batch unless individual lead row has a language column.
                </p>
              </div>

              <div>
                <label className="text-xs font-semibold text-zinc-700 block mb-1">
                  Leads Data (CSV format: Name, Phone, Requirement, Language)
                </label>
                <textarea
                  rows={6}
                  required
                  value={bulkCsvText}
                  onChange={(e) => setBulkCsvText(e.target.value)}
                  className="w-full text-xs font-mono px-3 py-2 border border-zinc-200 rounded-lg focus:outline-none focus:border-zinc-900"
                  placeholder={`Ravi Kumar, +919848012345, 3BHK East Facing, te-IN\nSuresh Sharma, +919876543210, 2BHK Inquiry, hi-IN\nAnand Rao, +919123456789, Commercial Plot, kn-IN`}
                />
                <p className="text-[10px] text-zinc-500 mt-1">
                  Format: Name, Phone, Requirement (optional), Language code (optional: te-IN, hi-IN, kn-IN, etc.)
                </p>
              </div>

              <label className="flex items-center gap-2 cursor-pointer text-xs text-zinc-700">
                <input
                  type="checkbox"
                  checked={bulkQueueCalls}
                  onChange={(e) => setBulkQueueCalls(e.target.checked)}
                  className="rounded border-zinc-300 text-zinc-900 focus:ring-zinc-900"
                />
                <span className="font-medium">Automatically queue outbound AI calls for these leads</span>
              </label>

              {bulkResult && (
                <div
                  className={`p-3 rounded-lg text-xs font-medium ${
                    bulkResult.startsWith('Success')
                      ? 'bg-emerald-50 text-emerald-800 border border-emerald-200'
                      : 'bg-rose-50 text-rose-800 border border-rose-200'
                  }`}
                >
                  {bulkResult}
                </div>
              )}

              <div className="flex items-center justify-end gap-2 pt-3 border-t border-zinc-100">
                <button
                  type="button"
                  onClick={() => setShowBulkModal(false)}
                  className="px-3.5 py-2 text-xs text-zinc-600 hover:text-zinc-900 font-medium"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={bulkImporting}
                  className="px-4 py-2 bg-zinc-900 hover:bg-zinc-800 text-white rounded-xl text-xs font-semibold shadow-sm transition disabled:opacity-50"
                >
                  {bulkImporting ? 'Importing...' : 'Start Batch Import & Calling'}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
};
