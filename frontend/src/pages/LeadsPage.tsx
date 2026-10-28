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
  Plus
} from 'lucide-react';
import { Lead } from '../types';
import { api } from '../services/api';
import { CallStatusBadge } from '../components/calls/CallStatusBadge';
import { requireTrimmed, validatePhoneField, validateEmailField } from '../utils/validation';

interface LeadsPageProps {
  onSelectLead: (leadId: string) => void;
}

export const LeadsPage: React.FC<LeadsPageProps> = ({ onSelectLead }) => {
  const [leads, setLeads] = useState<Lead[]>([]);
  const [statusFilter, setStatusFilter] = useState('ALL');
  const [searchQuery, setSearchQuery] = useState('');
  const [loading, setLoading] = useState(true);
  const [showAddModal, setShowAddModal] = useState(false);
  const [newLead, setNewLead] = useState({
    name: '',
    phone: '',
    email: '',
    company: '',
    requirement: '',
    source: 'Website Form',
  });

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
      });
      loadLeads();
    });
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

  return (
    <div className="space-y-6 pb-12">
      {/* Header Bar */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 bg-white p-5 rounded-2xl border border-zinc-200/80 shadow-subtle">
        <div>
          <h2 className="text-xl font-bold text-zinc-950 tracking-tight">
            Leads & Voice Calling Attempts
          </h2>
          <p className="text-xs text-zinc-600 mt-0.5">
            Every call attempt is recorded cleanly per lead with full chronological timeline tracking
          </p>
        </div>

        <button
          onClick={() => setShowAddModal(true)}
          className="px-3.5 py-2 bg-zinc-900 hover:bg-zinc-800 text-white rounded-xl text-xs font-semibold flex items-center gap-2 transition shadow-sm"
        >
          <Plus className="w-4 h-4" />
          <span>Add New Lead</span>
        </button>
      </div>

      {/* Filter Tabs & Search */}
      <div className="bg-white border border-zinc-200/80 rounded-xl p-4 shadow-card space-y-3">
        <div className="flex flex-col sm:flex-row gap-3 items-center justify-between">
          <div className="relative w-full sm:w-80">
            <Search className="w-4 h-4 text-zinc-400 absolute left-3 top-1/2 -translate-y-1/2" />
            <input
              type="text"
              placeholder="Search by name, phone, or company..."
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              className="w-full pl-9 pr-4 py-1.5 text-xs bg-zinc-50 border border-zinc-200 rounded-lg focus:outline-none focus:border-zinc-900 focus:bg-white transition"
            />
          </div>

          <button
            onClick={loadLeads}
            className="flex items-center gap-1.5 text-xs text-zinc-600 hover:text-zinc-900 px-3 py-1.5 rounded-lg border border-zinc-200 hover:bg-zinc-50 transition ml-auto"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${loading ? 'animate-spin' : ''}`} />
            <span>Refresh</span>
          </button>
        </div>

        {/* Filter Badges */}
        <div className="flex items-center gap-1.5 overflow-x-auto pb-1 border-t border-zinc-100 pt-3">
          {leadStatuses.map((tab) => (
            <button
              key={tab.id}
              onClick={() => setStatusFilter(tab.id)}
              className={`px-3 py-1.5 rounded-lg text-xs font-medium whitespace-nowrap transition ${
                statusFilter === tab.id
                  ? 'bg-zinc-900 text-white shadow-xs'
                  : 'bg-zinc-100 text-zinc-600 hover:text-zinc-900 hover:bg-zinc-200/80'
              }`}
            >
              {tab.label}
            </button>
          ))}
        </div>
      </div>

      {/* Leads Table */}
      <div className="bg-white border border-zinc-200/80 rounded-xl shadow-card overflow-hidden">
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="bg-zinc-50/75 border-b border-zinc-200/80 text-zinc-600 uppercase font-semibold text-[11px] tracking-wider">
              <tr>
                <th className="py-3 px-4">Lead</th>
                <th className="py-3 px-4">Phone</th>
                <th className="py-3 px-4">Source</th>
                <th className="py-3 px-4 text-center">AI Calls</th>
                <th className="py-3 px-4">Last Call Status</th>
                <th className="py-3 px-4">Status</th>
                <th className="py-3 px-4 text-center">Appointment</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-zinc-100">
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
                    onClick={() => onSelectLead(lead.id)}
                    className="hover:bg-zinc-50/80 cursor-pointer transition group"
                  >
                    <td className="py-3.5 px-4">
                      <div className="font-semibold text-zinc-900 group-hover:text-black">
                        {lead.name}
                      </div>
                      <div className="text-[11px] text-zinc-600">{lead.company || lead.requirement || 'Direct Lead'}</div>
                    </td>

                    <td className="py-3.5 px-4 font-mono text-zinc-600">
                      {lead.phone}
                    </td>

                    <td className="py-3.5 px-4">
                      <span className="px-2 py-0.5 rounded bg-zinc-100 text-zinc-700 font-medium">
                        {lead.source}
                      </span>
                    </td>

                    <td className="py-3.5 px-4 text-center font-mono font-bold text-zinc-800">
                      {lead.total_calls_count || 1}
                    </td>

                    <td className="py-3.5 px-4">
                      {lead.last_call_status ? (
                        <CallStatusBadge status={lead.last_call_status} size="sm" />
                      ) : (
                        <span className="text-zinc-600 font-mono text-xs">No calls yet</span>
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
                  placeholder="e.g. E-Commerce Website Development"
                />
              </div>

              <div className="flex items-center justify-end gap-2 pt-3 border-t border-zinc-100">
                <button
                  type="button"
                  onClick={() => setShowAddModal(false)}
                  className="px-3.5 py-1.5 rounded-lg border border-zinc-200 text-xs font-medium text-zinc-600 hover:bg-zinc-50"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  className="px-4 py-1.5 rounded-lg bg-zinc-900 text-white text-xs font-semibold hover:bg-zinc-800"
                >
                  Save Lead
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
};
