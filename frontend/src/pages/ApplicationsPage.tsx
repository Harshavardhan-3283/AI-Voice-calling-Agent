import React, { useState, useEffect } from 'react';
import {
  FileSpreadsheet,
  Globe,
  PhoneCall,
  CalendarCheck,
  CheckCircle2,
  Clock,
  Sparkles,
  Bot,
  User,
  Phone,
  Mail,
  ExternalLink,
  ArrowRight,
  RotateCcw,
  Flame,
  Search,
  Filter,
  X,
  Database,
  Building2
} from 'lucide-react';
import { Application, ApplicationDetail, CallSession } from '../types';
import { api } from '../services/api';

interface ApplicationsPageProps {
  onSelectCall: (call: CallSession) => void;
  organizationId?: string;
}

export const ApplicationsPage: React.FC<ApplicationsPageProps> = ({ onSelectCall, organizationId }) => {
  const [applications, setApplications] = useState<Application[]>([]);
  const [loading, setLoading] = useState(true);
  const [searchTerm, setSearchTerm] = useState('');
  const [statusFilter, setStatusFilter] = useState('ALL');
  // Detail Modal State
  const [selectedAppId, setSelectedAppId] = useState<string | null>(null);
  const [appDetail, setAppDetail] = useState<ApplicationDetail | null>(null);
  const [loadingDetail, setLoadingDetail] = useState(false);

  const fetchApplications = async () => {
    try {
      setLoading(true);
      const data = await api.getApplications(
        statusFilter === 'ALL' ? undefined : statusFilter,
        organizationId
      );
      setApplications(data);
    } catch (e) {
      console.error('Error fetching applications:', e);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    fetchApplications();
  }, [statusFilter, organizationId]);

  const handleOpenDetail = async (appId: string) => {
    setSelectedAppId(appId);
    setLoadingDetail(true);
    try {
      const data = await api.getApplicationDetails(appId);
      setAppDetail(data);
    } catch (e) {
      console.error('Error loading application detail:', e);
    } finally {
      setLoadingDetail(false);
    }
  };

  const filteredApps = applications.filter((app) => {
    const q = searchTerm.toLowerCase();
    return (
      app.customer_name.toLowerCase().includes(q) ||
      app.phone.includes(q) ||
      app.form_name.toLowerCase().includes(q)
    );
  });

  return (
    <div className="space-y-8 pb-16 max-w-7xl mx-auto">
      {/* Top Banner: Workflow Overview */}
      <div className="bg-gradient-to-r from-zinc-900 via-zinc-800 to-zinc-900 text-white rounded-2xl p-6 sm:p-8 border border-zinc-800 shadow-lg relative overflow-hidden">
        <div className="absolute top-0 right-0 p-8 opacity-10 pointer-events-none">
          <Globe className="w-64 h-64 text-emerald-400" />
        </div>
        <div className="relative z-10 space-y-4 max-w-3xl">
          <div className="inline-flex items-center gap-2 px-3 py-1 rounded-full bg-emerald-500/20 text-emerald-300 border border-emerald-500/30 text-xs font-semibold uppercase tracking-wider">
            <Globe className="w-3.5 h-3.5 text-emerald-400" /> Automated Website Ingestion & AI Dialing
          </div>
          <h1 className="text-2xl sm:text-3xl font-bold tracking-tight text-white">
            Incoming Website Inquiries
          </h1>
          <p className="text-zinc-300 text-sm sm:text-base leading-relaxed">
            Whenever a customer submits their information on your client's website, that submission lands here in real time. Based on that submitted data, the <strong>Telugu AI Voice Agent immediately calls the customer</strong>, understands their needs, and confirms appointments.
          </p>

          {/* Step Progression Pill */}
          <div className="flex flex-wrap items-center gap-2 pt-2 text-xs font-medium text-zinc-300">
            <span className="px-2.5 py-1 rounded-lg bg-zinc-800 border border-zinc-700 text-white flex items-center gap-1.5">
              <Globe className="w-3.5 h-3.5 text-blue-400" /> 1. Customer Submits Form
            </span>
            <ArrowRight className="w-3.5 h-3.5 text-zinc-500 shrink-0" />
            <span className="px-2.5 py-1 rounded-lg bg-zinc-800 border border-zinc-700 text-white flex items-center gap-1.5">
              <FileSpreadsheet className="w-3.5 h-3.5 text-amber-400" /> 2. Data Arrives in Tab
            </span>
            <ArrowRight className="w-3.5 h-3.5 text-zinc-500 shrink-0" />
            <span className="px-2.5 py-1 rounded-lg bg-emerald-950/80 border border-emerald-500/40 text-emerald-300 flex items-center gap-1.5">
              <Bot className="w-3.5 h-3.5 text-emerald-400" /> 3. AI Calls Customer with Data
            </span>
          </div>
        </div>
      </div>

      {/* Action Header & Filter Controls */}
      <div className="flex flex-col sm:flex-row items-start sm:items-center justify-between gap-4 bg-white p-4 rounded-xl border border-zinc-200 shadow-sm">
        <div className="flex flex-wrap items-center gap-3 w-full sm:w-auto">
          <div className="relative flex-1 sm:w-72">
            <Search className="w-4 h-4 text-zinc-400 absolute left-3 top-2.5" />
            <input
              type="text"
              value={searchTerm}
              onChange={(e) => setSearchTerm(e.target.value)}
              placeholder="Search by name, phone, or form..."
              className="w-full pl-9 pr-3 py-1.5 text-xs border border-zinc-200 rounded-lg focus:outline-none focus:ring-2 focus:ring-zinc-900"
            />
          </div>

          <div className="flex items-center gap-1 bg-zinc-100 p-1 rounded-lg text-xs">
            {['ALL', 'COMPLETED', 'CALL_IN_PROGRESS'].map((st) => (
              <button
                key={st}
                onClick={() => setStatusFilter(st)}
                className={`px-3 py-1 rounded-md font-medium transition ${
                  statusFilter === st ? 'bg-white text-zinc-900 shadow-xs' : 'text-zinc-600 hover:text-zinc-900'
                }`}
              >
                {st === 'ALL' ? 'All' : st === 'COMPLETED' ? 'Called' : 'In Progress'}
              </button>
            ))}
          </div>
        </div>

        <div className="flex items-center gap-2 w-full sm:w-auto justify-end">
          <button
            onClick={fetchApplications}
            className="p-2 rounded-lg border border-zinc-200 text-zinc-600 hover:bg-zinc-50 transition"
            title="Refresh submissions"
          >
            <RotateCcw className="w-4 h-4" />
          </button>
        </div>
      </div>

      {/* Applications Table */}
      <div className="bg-white border border-zinc-200 rounded-2xl shadow-sm overflow-hidden">
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="bg-zinc-50/80 border-b border-zinc-200 text-zinc-500 font-medium">
              <tr>
                <th className="px-4 py-3">Customer Name</th>
                <th className="px-4 py-3">Phone Number</th>
                <th className="px-4 py-3">Website Form / Source</th>
                <th className="px-4 py-3">Submitted At</th>
                <th className="px-4 py-3">AI Call Status</th>
                <th className="px-4 py-3">Call Outcome</th>
                <th className="px-4 py-3 text-right">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-zinc-100">
              {loading ? (
                <tr>
                  <td colSpan={7} className="px-4 py-12 text-center text-zinc-400">
                    <RotateCcw className="w-6 h-6 animate-spin mx-auto mb-2 text-zinc-300" />
                    Loading incoming website applications...
                  </td>
                </tr>
              ) : filteredApps.length === 0 ? (
                <tr>
                  <td colSpan={7} className="px-4 py-12 text-center text-zinc-400">
                    No form applications found matching your criteria.
                  </td>
                </tr>
              ) : (
                filteredApps.map((app) => (
                  <tr
                    key={app.id}
                    onClick={() => handleOpenDetail(app.id)}
                    className="hover:bg-zinc-50/80 transition cursor-pointer group"
                  >
                    <td className="px-4 py-3.5">
                      <div className="font-semibold text-zinc-900 group-hover:text-emerald-700 transition">
                        {app.customer_name}
                      </div>
                      {app.email && <div className="text-[11px] text-zinc-400 truncate">{app.email}</div>}
                    </td>

                    <td className="px-4 py-3.5 font-mono text-zinc-700 font-medium">
                      {app.phone}
                    </td>

                    <td className="px-4 py-3.5">
                      <div className="font-medium text-zinc-900">{app.form_name}</div>
                      {app.source_url && (
                        <div className="text-[11px] text-zinc-400 truncate max-w-xs">{app.source_url}</div>
                      )}
                    </td>

                    <td className="px-4 py-3.5 text-zinc-500 whitespace-nowrap">
                      {app.submitted_at
                        ? new Date(app.submitted_at).toLocaleDateString('en-IN', {
                            day: 'numeric',
                            month: 'short',
                            hour: '2-digit',
                            minute: '2-digit'
                          })
                        : 'Just now'}
                    </td>

                    <td className="px-4 py-3.5 whitespace-nowrap">
                      <span className="inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full text-[10px] font-semibold uppercase tracking-wider bg-emerald-50 text-emerald-700 border border-emerald-200">
                        <Bot className="w-3 h-3 text-emerald-600" /> Auto-Called
                      </span>
                    </td>

                    <td className="px-4 py-3.5 whitespace-nowrap">
                      <span
                        className={`inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-[10px] font-semibold ${
                          app.call_outcome === 'APPOINTMENT_BOOKED'
                            ? 'bg-emerald-50 text-emerald-700 border border-emerald-200'
                            : 'bg-zinc-100 text-zinc-700'
                        }`}
                      >
                        {app.call_outcome === 'APPOINTMENT_BOOKED' ? (
                          <>
                            <CalendarCheck className="w-3 h-3 text-emerald-600" /> Appointment Confirmed
                          </>
                        ) : (
                          <>
                            <Flame className="w-3 h-3 text-amber-500" /> Qualified Hot
                          </>
                        )}
                      </span>
                    </td>

                    <td className="px-4 py-3.5 text-right whitespace-nowrap">
                      <button
                        onClick={(e) => {
                          e.stopPropagation();
                          handleOpenDetail(app.id);
                        }}
                        className="px-3 py-1.5 bg-zinc-100 hover:bg-zinc-900 hover:text-white rounded-lg text-xs font-medium text-zinc-700 transition"
                      >
                        View Details
                      </button>
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </div>

      {/* Application Detail Modal / Drawer */}
      {selectedAppId && (
        <div className="fixed inset-0 z-50 bg-zinc-950/60 backdrop-blur-xs flex items-center justify-center p-4">
          <div className="bg-white rounded-2xl border border-zinc-200 shadow-2xl max-w-4xl w-full max-h-[90vh] flex flex-col overflow-hidden animate-in fade-in zoom-in-95 duration-150">
            {/* Modal Header */}
            <div className="px-6 py-4 border-b border-zinc-200 flex items-center justify-between bg-zinc-50">
              <div className="flex items-center gap-2.5">
                <div className="w-8 h-8 rounded-lg bg-zinc-900 text-white flex items-center justify-center">
                  <FileSpreadsheet className="w-4 h-4 text-emerald-400" />
                </div>
                <div>
                  <h3 className="text-sm font-semibold text-zinc-900">
                    Application Details — {appDetail?.customer_name || 'Loading...'}
                  </h3>
                  <div className="text-xs text-zinc-500 font-mono">
                    {appDetail?.form_name} • {appDetail?.phone}
                  </div>
                </div>
              </div>

              <button
                onClick={() => {
                  setSelectedAppId(null);
                  setAppDetail(null);
                }}
                className="p-1.5 rounded-lg text-zinc-400 hover:text-zinc-700 hover:bg-zinc-200 transition"
              >
                <X className="w-5 h-5" />
              </button>
            </div>

            {/* Modal Content */}
            <div className="p-6 overflow-y-auto space-y-6">
              {loadingDetail || !appDetail ? (
                <div className="py-16 text-center text-zinc-400">
                  <RotateCcw className="w-6 h-6 animate-spin mx-auto mb-2 text-zinc-300" />
                  Loading submission and AI call details...
                </div>
              ) : (
                <div className="grid grid-cols-1 md:grid-cols-12 gap-6">
                  {/* Left Column: Form Details (5 cols) */}
                  <div className="md:col-span-5 space-y-4">
                    <div className="bg-zinc-50 rounded-xl p-4 border border-zinc-200 space-y-3">
                      <h4 className="text-xs font-bold text-zinc-900 uppercase tracking-wider flex items-center gap-1.5">
                        <Globe className="w-3.5 h-3.5 text-zinc-600" /> Website Form Submission
                      </h4>

                      <div className="space-y-2 text-xs">
                        <div>
                          <span className="text-zinc-500 block">Customer Name</span>
                          <span className="font-semibold text-zinc-900">{appDetail.customer_name}</span>
                        </div>
                        <div>
                          <span className="text-zinc-500 block">Phone</span>
                          <span className="font-mono text-zinc-900 font-semibold">{appDetail.phone}</span>
                        </div>
                        {appDetail.email && (
                          <div>
                            <span className="text-zinc-500 block">Email</span>
                            <span className="text-zinc-800">{appDetail.email}</span>
                          </div>
                        )}
                        <div>
                          <span className="text-zinc-500 block">Form Name</span>
                          <span className="text-zinc-900 font-medium">{appDetail.form_name}</span>
                        </div>
                        {appDetail.source_url && (
                          <div>
                            <span className="text-zinc-500 block">Source Page</span>
                            <a
                              href={appDetail.source_url}
                              target="_blank"
                              rel="noreferrer"
                              className="text-emerald-600 hover:underline flex items-center gap-1 text-[11px] truncate"
                            >
                              {appDetail.source_url} <ExternalLink className="w-3 h-3 shrink-0" />
                            </a>
                          </div>
                        )}
                      </div>
                    </div>

                    {/* Submitted Custom Form Fields */}
                    {appDetail.form_data && Object.keys(appDetail.form_data).length > 0 && (
                      <div className="bg-zinc-50 rounded-xl p-4 border border-zinc-200 space-y-2">
                        <h4 className="text-xs font-bold text-zinc-900 uppercase tracking-wider">
                          Submitted Form Fields
                        </h4>
                        <div className="space-y-2 text-xs">
                          {Object.entries(appDetail.form_data).map(([k, v]) => (
                            <div key={k} className="border-b border-zinc-100 last:border-0 pb-1.5">
                              <span className="text-zinc-500 capitalize block text-[11px]">
                                {k.replace(/_/g, ' ')}
                              </span>
                              <span className="font-medium text-zinc-900">{String(v)}</span>
                            </div>
                          ))}
                        </div>
                      </div>
                    )}
                  </div>

                  {/* Right Column: Linked Autonomous AI Call Details (7 cols) */}
                  <div className="md:col-span-7 space-y-4">
                    {appDetail.call_session ? (
                      <div className="space-y-4">
                        {/* AI Call Summary Card */}
                        <div className="bg-zinc-900 text-white rounded-xl p-4 border border-zinc-800 space-y-3">
                          <div className="flex items-center justify-between">
                            <div className="flex items-center gap-2">
                              <div className="w-7 h-7 rounded-lg bg-emerald-500/20 text-emerald-400 flex items-center justify-center font-bold text-xs">
                                <Bot className="w-4 h-4" />
                              </div>
                              <div>
                                <span className="font-mono text-xs font-bold text-white">
                                  {appDetail.call_session.call_code}
                                </span>
                                <span className="text-[11px] text-zinc-400 ml-2">
                                  Duration: {appDetail.call_session.duration_seconds}s
                                </span>
                              </div>
                            </div>
                            <span className="px-2.5 py-0.5 rounded-full text-[10px] font-semibold bg-emerald-500/20 text-emerald-300 border border-emerald-500/30">
                              {appDetail.call_session.outcome}
                            </span>
                          </div>

                          {appDetail.call_session.intelligence?.summary && (
                            <p className="text-xs text-zinc-300 leading-relaxed bg-zinc-800/80 p-3 rounded-lg border border-zinc-700/60">
                              {appDetail.call_session.intelligence.summary}
                            </p>
                          )}
                        </div>

                        {/* Appointment Card if Confirmed */}
                        {appDetail.call_session.appointment && (
                          <div className="p-4 rounded-xl bg-emerald-50 border border-emerald-200 flex items-center justify-between gap-3 text-xs">
                            <div className="flex items-center gap-2.5">
                              <div className="w-8 h-8 rounded-lg bg-emerald-600 text-white flex items-center justify-center font-bold shrink-0">
                                <CalendarCheck className="w-4 h-4" />
                              </div>
                              <div>
                                <div className="font-semibold text-emerald-900">
                                  {appDetail.call_session.appointment.title}
                                </div>
                                <div className="text-emerald-700 text-[11px]">
                                  {new Date(appDetail.call_session.appointment.scheduled_at).toLocaleDateString('en-IN', {
                                    weekday: 'short',
                                    month: 'short',
                                    day: 'numeric',
                                    hour: '2-digit',
                                    minute: '2-digit'
                                  })}
                                </div>
                              </div>
                            </div>
                            <span className="text-[10px] font-mono px-2 py-1 rounded bg-emerald-100 text-emerald-800 font-bold border border-emerald-300">
                              CONFIRMED
                            </span>
                          </div>
                        )}

                        {/* Multi-turn Telugu Conversation Transcript */}
                        <div className="space-y-2">
                          <h4 className="text-xs font-bold text-zinc-900 uppercase tracking-wider flex items-center gap-1.5">
                            <Sparkles className="w-3.5 h-3.5 text-emerald-600" /> Telugu Conversation Transcript
                          </h4>
                          <div className="space-y-2 max-h-56 overflow-y-auto pr-1">
                            {appDetail.call_session.messages.map((m) => {
                              const isAI = m.speaker === 'AI';
                              return (
                                <div
                                  key={m.id}
                                  className={`p-3 rounded-lg text-xs space-y-1 ${
                                    isAI
                                      ? 'bg-zinc-100 border border-zinc-200 text-zinc-900 mr-4'
                                      : 'bg-emerald-50 border border-emerald-200 text-emerald-950 ml-4'
                                  }`}
                                >
                                  <div className="text-[10px] font-semibold text-zinc-500">
                                    {isAI ? '🤖 Telugu AI Voice Agent' : `👤 ${appDetail.customer_name}`}
                                  </div>
                                  <div className="font-medium text-zinc-900">{m.text}</div>
                                  {m.translation_en && (
                                    <div className="text-[11px] text-zinc-500 italic">
                                      "{m.translation_en}"
                                    </div>
                                  )}
                                </div>
                              );
                            })}
                          </div>
                        </div>
                      </div>
                    ) : (
                      <div className="p-8 text-center text-xs text-zinc-400 bg-zinc-50 rounded-xl border border-zinc-200">
                        No call session linked yet.
                      </div>
                    )}
                  </div>
                </div>
              )}
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
