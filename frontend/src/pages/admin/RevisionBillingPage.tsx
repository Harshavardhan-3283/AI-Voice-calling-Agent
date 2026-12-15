import React, { useEffect, useMemo, useState } from 'react';
import {
  Search,
  RefreshCw,
  AlertCircle,
  Building2,
  ArrowLeft,
  Calendar,
  CheckCircle2,
  Clock3,
  PhoneCall,
} from 'lucide-react';
import { api } from '../../services/api';
import { ProjectAvatar } from '../../components/projects/ProjectAvatar';

type PaymentStatus = 'ONGOING' | 'PAID' | 'PENDING' | 'OVERDUE';

interface BillingClient {
  id: string;
  business_name: string;
  client_name: string;
  email: string;
  status: string;
  project_count: number;
}

interface MonthRow {
  period: string;
  period_key: string;
  all_calls: number;
  duration_seconds: number;
  duration: string;
  bill: number;
  status: string;
}

interface BillingProject {
  id: string;
  name: string;
  color: string;
  avatar?: string;
  status: string;
  monthly_records: MonthRow[];
}

const MONTH_NAMES = [
  'January', 'February', 'March', 'April', 'May', 'June',
  'July', 'August', 'September', 'October', 'November', 'December',
];

function formatCurrency(amount: number) {
  return new Intl.NumberFormat('en-IN', {
    style: 'currency',
    currency: 'INR',
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  }).format(amount || 0);
}

function statusBadge(status: string, bill = 0) {
  const value = (status || '').toUpperCase();
  if (value === 'ONGOING') {
    return (
      <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] font-semibold bg-sky-50 text-sky-700 border border-sky-200">
        <Clock3 className="w-3 h-3 text-sky-600" />
        Ongoing
      </span>
    );
  }
  if (value === 'PAID' && bill <= 0) {
    return (
      <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] font-semibold bg-zinc-100 text-zinc-700 border border-zinc-200">
        <CheckCircle2 className="w-3 h-3 text-emerald-600" />
        No Dues
      </span>
    );
  }
  if (value === 'PAID') {
    return (
      <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] font-semibold bg-emerald-50 text-emerald-700 border border-emerald-200">
        <CheckCircle2 className="w-3 h-3 text-emerald-600" />
        Paid
      </span>
    );
  }
  if (value === 'OVERDUE' || value === 'DUE') {
    return (
      <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] font-semibold bg-rose-50 text-rose-700 border border-rose-200">
        <AlertCircle className="w-3 h-3 text-rose-600" />
        Overdue
      </span>
    );
  }
  return (
    <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] font-semibold bg-amber-50 text-amber-700 border border-amber-200">
      <Clock3 className="w-3 h-3 text-amber-600" />
      Pending
    </span>
  );
}

/**
 * Admin Revision & Billing:
 * client groups → client projects → project monthly billing with editable payment status.
 */
export const RevisionBillingPage: React.FC = () => {
  const [clients, setClients] = useState<BillingClient[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [searchQuery, setSearchQuery] = useState('');
  const [selectedClient, setSelectedClient] = useState<BillingClient | null>(null);
  const [clientBusinessName, setClientBusinessName] = useState('');
  const [recordsFrom, setRecordsFrom] = useState('');
  const [projects, setProjects] = useState<BillingProject[]>([]);
  const [projectsLoading, setProjectsLoading] = useState(false);
  const [selectedProjectId, setSelectedProjectId] = useState<string | null>(null);
  const [selectedYear, setSelectedYear] = useState(() => new Date().getFullYear());
  const [selectedMonth, setSelectedMonth] = useState<number | null>(null);
  const [savingKey, setSavingKey] = useState<string | null>(null);

  const loadClients = async () => {
    setLoading(true);
    setError(null);
    try {
      const rows = await api.getBillingClients();
      setClients(Array.isArray(rows) ? rows : []);
    } catch (err: any) {
      setClients([]);
      setError(err?.message || 'Failed to load clients');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadClients();
  }, []);

  const filteredClients = useMemo(() => {
    const query = searchQuery.trim().toLowerCase();
    if (!query) return clients;
    return clients.filter((client) =>
      [client.business_name, client.client_name, client.email]
        .filter(Boolean)
        .some((value) => value.toLowerCase().includes(query))
    );
  }, [clients, searchQuery]);

  const selectedProject = projects.find((project) => project.id === selectedProjectId) || null;

  const projectMonthRows = useMemo(() => {
    if (!selectedProject) return [];
    return selectedProject.monthly_records.filter((row) => {
      const key = row.period_key || '';
      if (!key.startsWith(String(selectedYear))) return false;
      if (selectedMonth == null) return true;
      return key === `${selectedYear}-${String(selectedMonth).padStart(2, '0')}`;
    });
  }, [selectedProject, selectedYear, selectedMonth]);

  const yearOptions = useMemo(() => {
    const years = new Set<number>([new Date().getFullYear()]);
    for (const row of selectedProject?.monthly_records || []) {
      const year = Number((row.period_key || '').slice(0, 4));
      if (year) years.add(year);
    }
    return Array.from(years).sort((a, b) => b - a);
  }, [selectedProject]);

  const openClient = async (client: BillingClient) => {
    setSelectedClient(client);
    setSelectedProjectId(null);
    setSelectedMonth(null);
    setSelectedYear(new Date().getFullYear());
    setProjectsLoading(true);
    setError(null);
    try {
      const detail = await api.getClientBillingProjects(client.id);
      setClientBusinessName(detail.business_name || client.business_name);
      setRecordsFrom(detail.records_from_period || '');
      setProjects(detail.projects || []);
    } catch (err: any) {
      setProjects([]);
      setError(err?.message || 'Failed to load client projects');
    } finally {
      setProjectsLoading(false);
    }
  };

  const changePayment = async (row: MonthRow, status: PaymentStatus) => {
    if (!selectedClient) return;
    setSavingKey(row.period_key);
    setError(null);
    try {
      await api.upsertPaymentPeriod({
        organization_id: selectedClient.id,
        period_mode: 'monthly',
        period_key: row.period_key,
        status,
      });
      setProjects((prev) =>
        prev.map((project) => ({
          ...project,
          monthly_records: project.monthly_records.map((month) =>
            month.period_key === row.period_key ? { ...month, status } : month
          ),
        }))
      );
    } catch (err: any) {
      setError(err?.message || 'Failed to update payment status');
    } finally {
      setSavingKey(null);
    }
  };

  return (
    <div className="space-y-5 pb-12">
      <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-4">
        <div>
          <div className="flex items-center gap-2 mb-1">
            <span className="px-2.5 py-0.5 rounded-full text-[10px] font-semibold uppercase tracking-wider bg-emerald-50 text-emerald-800 border border-emerald-200">
              Revision &amp; Billing
            </span>
          </div>
          <h2 className="text-xl font-bold text-zinc-950 tracking-tight flex items-center gap-2">
            <PhoneCall className="w-5 h-5 text-zinc-700" />
            Client Calls &amp; Payment Status
          </h2>
          <p className="text-xs text-zinc-600 mt-0.5">
            {selectedProject
              ? 'Change a month payment status. The client portal uses the same status for that month.'
              : selectedClient
                ? 'Open a project to see its monthly billing status.'
                : 'Choose a client group to see that client’s projects.'}
          </p>
        </div>
        <button
          type="button"
          onClick={() => {
            if (selectedClient) openClient(selectedClient);
            else loadClients();
          }}
          className="flex items-center gap-1.5 text-xs font-bold text-[#111113] hover:text-[#554f4b] px-3.5 py-1.5 rounded-full bg-[#f4ebe3] border border-[#e6d8ce] transition cursor-pointer self-start"
        >
          <RefreshCw className={`w-3.5 h-3.5 ${loading || projectsLoading ? 'animate-spin' : ''}`} />
          Refresh
        </button>
      </div>

      {error && (
        <div className="text-xs text-red-600 flex items-center gap-2">
          <AlertCircle className="w-4 h-4" />
          {error}
        </div>
      )}

      {!selectedClient && (
        <>
          <div className="relative max-w-sm">
            <Search className="w-3.5 h-3.5 text-zinc-400 absolute left-2.5 top-1/2 -translate-y-1/2" />
            <input
              type="text"
              placeholder="Search clients…"
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              className="w-full pl-8 pr-3 py-1.5 rounded-full bg-[#f4ebe3] border border-[#e6d8ce] text-xs text-[#111113] placeholder:text-[#9c9189] focus:bg-white focus:border-[#111113] focus:outline-none font-medium"
            />
          </div>

          {loading ? (
            <div className="p-10 text-center text-xs text-zinc-400">Loading clients…</div>
          ) : filteredClients.length === 0 ? (
            <div className="p-10 text-center text-xs text-zinc-400 bg-[#fdfaf7] border border-[#e6d8ce] rounded-3xl">
              No clients match this search.
            </div>
          ) : (
            <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-3">
              {filteredClients.map((client) => (
                <button
                  key={client.id}
                  type="button"
                  onClick={() => openClient(client)}
                  className="text-left bg-[#fdfaf7] rounded-2xl border border-[#e6d8ce] p-4 shadow-xs hover:border-[#111113] transition cursor-pointer"
                >
                  <div className="flex items-center gap-2 mb-2">
                    <Building2 className="w-4 h-4 text-zinc-500" />
                    <span className="text-sm font-bold text-[#111113]">{client.business_name}</span>
                  </div>
                  <div className="text-xs text-zinc-600">{client.client_name}</div>
                  <div className="mt-2 flex items-center justify-between text-[11px] text-zinc-500">
                    <span>{client.project_count} project{client.project_count === 1 ? '' : 's'}</span>
                    <span>{client.status}</span>
                  </div>
                </button>
              ))}
            </div>
          )}
        </>
      )}

      {selectedClient && !selectedProject && (
        <div className="space-y-3">
          <button
            type="button"
            onClick={() => {
              setSelectedClient(null);
              setSelectedProjectId(null);
              setProjects([]);
            }}
            className="inline-flex items-center gap-1.5 text-xs font-semibold text-zinc-700 hover:text-zinc-950"
          >
            <ArrowLeft className="w-3.5 h-3.5" />
            All clients
          </button>
          <div className="text-sm font-bold text-[#111113]">{clientBusinessName || selectedClient.business_name}</div>
          {projectsLoading ? (
            <div className="p-10 text-center text-xs text-zinc-400">Loading projects…</div>
          ) : projects.length === 0 ? (
            <div className="p-10 text-center text-xs text-zinc-400 bg-[#fdfaf7] border border-[#e6d8ce] rounded-3xl">
              This client has no projects.
            </div>
          ) : (
            <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-3">
              {projects.map((project) => {
                const calls = project.monthly_records.reduce((sum, row) => sum + row.all_calls, 0);
                const bill = project.monthly_records.reduce((sum, row) => sum + row.bill, 0);
                return (
                  <button
                    key={project.id}
                    type="button"
                    onClick={() => {
                      setSelectedProjectId(project.id);
                      setSelectedMonth(null);
                      setSelectedYear(new Date().getFullYear());
                    }}
                    className="text-left bg-white rounded-xl border border-zinc-200/80 p-3.5 shadow-sm hover:border-zinc-300 transition cursor-pointer"
                  >
                    <div className="flex items-center gap-2.5 mb-3">
                      <ProjectAvatar
                        avatar={project.avatar}
                        name={project.name}
                        color={project.color}
                        size="sm"
                      />
                      <span className="text-sm font-bold text-[#111113]">{project.name}</span>
                    </div>
                    <div className="grid grid-cols-2 gap-2 text-xs">
                      <div>
                        <div className="text-[10px] uppercase tracking-wider text-[#716a65] font-semibold">All Calls</div>
                        <div className="mt-0.5 font-bold font-mono text-[#111113]">{calls}</div>
                      </div>
                      <div>
                        <div className="text-[10px] uppercase tracking-wider text-[#716a65] font-semibold">Total Billed</div>
                        <div className="mt-0.5 font-bold font-mono text-[#111113]">{formatCurrency(bill)}</div>
                      </div>
                    </div>
                  </button>
                );
              })}
            </div>
          )}
        </div>
      )}

      {selectedClient && selectedProject && (
        <div className="space-y-3">
          <button
            type="button"
            onClick={() => setSelectedProjectId(null)}
            className="inline-flex items-center gap-1.5 text-xs font-semibold text-zinc-700 hover:text-zinc-950"
          >
            <ArrowLeft className="w-3.5 h-3.5" />
            {clientBusinessName || selectedClient.business_name} projects
          </button>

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
              {yearOptions.map((year) => (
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

          <div className="bg-white rounded-xl border border-zinc-200/80 overflow-hidden shadow-sm">
            <div className="px-4 py-3 border-b border-zinc-200 flex flex-col sm:flex-row sm:items-center sm:justify-between gap-2.5 bg-zinc-50/70">
              <div>
                <h2 className="text-xs font-bold text-[#111113] flex items-center gap-1.5">
                  <Calendar className="w-3.5 h-3.5 text-[#716a65]" />
                  Monthly Billing &amp; Usage Records
                </h2>
                <p className="text-[11px] text-[#716a65] mt-0.5">
                  {clientBusinessName || selectedClient.business_name}
                  {recordsFrom ? ` · Since ${recordsFrom} (subscription start)` : ''}
                </p>
              </div>
              <span className="text-[11px] font-medium text-[#716a65] bg-white border border-zinc-200 px-2 py-0.5 rounded-md">
                {`${projectMonthRows.length} Month${projectMonthRows.length === 1 ? '' : 's'}`}
              </span>
            </div>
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
                    projectMonthRows.map((row) => (
                      <tr key={row.period_key} className="hover:bg-[#f9f3ee]/80 transition-colors">
                        <td className="py-2.5 px-3 font-semibold text-[#111113]">
                          <span className="inline-flex items-center gap-1.5">
                            <Calendar className="w-3.5 h-3.5 text-zinc-400" />
                            {row.period}
                          </span>
                        </td>
                        <td className="py-2.5 px-3 text-center font-bold text-[#111113] font-mono">{row.all_calls}</td>
                        <td className="py-2.5 px-3 text-right font-medium text-[#111113] font-mono">{row.duration}</td>
                        <td className="py-2.5 px-3 text-right font-bold text-[#111113] font-mono">{formatCurrency(row.bill)}</td>
                        <td className="py-2.5 px-3">
                          <div className="flex items-center justify-center gap-2">
                            {statusBadge(row.status, row.bill)}
                            <select
                              value={(row.status || 'ONGOING').toUpperCase()}
                              disabled={savingKey === row.period_key}
                              onChange={(e) => changePayment(row, e.target.value as PaymentStatus)}
                              className="px-2 py-1 rounded-md border border-zinc-200 bg-zinc-50 text-[11px] font-medium"
                              title="Change payment status for this month"
                            >
                              {row.period_key >= `${new Date().getFullYear()}-${String(new Date().getMonth() + 1).padStart(2, '0')}` && (
                                <option value="ONGOING">Ongoing</option>
                              )}
                              <option value="PENDING">Pending</option>
                              <option value="PAID">Paid</option>
                              <option value="OVERDUE">Overdue</option>
                            </select>
                          </div>
                        </td>
                      </tr>
                    ))
                  )}
                </tbody>
              </table>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};

export default RevisionBillingPage;
