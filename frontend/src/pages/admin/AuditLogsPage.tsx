import React, { useState, useEffect } from 'react';
import {
  ShieldAlert,
  ShieldCheck,
  History,
  Filter,
  Search,
  RefreshCw,
  Eye,
  X,
  Layers,
  Calendar,
  UserCheck
} from 'lucide-react';
import { api } from '../../services/api';
import { AuditLogItem } from '../../types';

export const AuditLogsPage: React.FC = () => {
  const [logs, setLogs] = useState<AuditLogItem[]>([]);
  const [loading, setLoading] = useState<boolean>(false);
  const [moduleFilter, setModuleFilter] = useState<string>('ALL');
  const [search, setSearch] = useState<string>('');
  const [selectedLog, setSelectedLog] = useState<AuditLogItem | null>(null);

  const fetchLogs = async () => {
    try {
      const list = await api.getCompanyAuditLogs(moduleFilter);
      if (list && list.length > 0) {
        setLogs(list);
      }
    } catch (err) {
      setLogs([]);
    }
  };

  useEffect(() => {
    fetchLogs();
  }, [moduleFilter]);

  const filteredLogs = logs.filter((l) => {
    if (search) {
      const q = search.toLowerCase();
      return (
        l.action.toLowerCase().includes(q) ||
        l.admin_user.toLowerCase().includes(q) ||
        l.client_name.toLowerCase().includes(q) ||
        l.new_value.toLowerCase().includes(q)
      );
    }
    return true;
  });

  const modules = [
    'ALL',
    'Master',
    'Billing',
    'Finance Setup',
    'API & Integrations',
    'Settings',
  ];

  return (
    <div className="space-y-6">
      {/* Header Banner */}
      <div className="flex flex-col md:flex-row md:items-center justify-between gap-4 bg-white p-6 rounded-2xl border border-zinc-200/90 shadow-xs">
        <div>
          <div className="flex items-center gap-2 mb-1">
            <span className="px-2.5 py-0.5 rounded-full text-[10px] font-semibold uppercase tracking-wider bg-zinc-100 text-zinc-800 border border-zinc-200">
              Compliance & Security
            </span>
            <span className="text-xs text-zinc-400 font-mono">Immutable Audit Trail</span>
          </div>
          <h1 className="text-xl font-bold tracking-tight text-zinc-900">
            Administrative Audit Logs
          </h1>
          <p className="text-xs text-zinc-500 mt-0.5">
            Full accountability ledger recording every administrative mutation, rate change, client status toggle, and security configuration.
          </p>
        </div>

        <button
          onClick={fetchLogs}
          className="flex items-center gap-1.5 px-3 py-2 bg-zinc-100 hover:bg-zinc-200 text-zinc-800 rounded-xl text-xs font-medium transition"
        >
          <RefreshCw className={`w-3.5 h-3.5 ${loading ? 'animate-spin' : ''}`} />
          <span>Refresh Logs</span>
        </button>
      </div>

      {/* Filter & Search Bar */}
      <div className="bg-white p-4 rounded-xl border border-zinc-200/90 shadow-xs flex flex-col md:flex-row md:items-center justify-between gap-3">
        {/* Search */}
        <div className="relative flex-1 max-w-md">
          <Search className="w-4 h-4 text-zinc-400 absolute left-3 top-1/2 -translate-y-1/2" />
          <input
            type="text"
            placeholder="Search by action, admin name, client, or values..."
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            className="w-full pl-9 pr-4 py-2 bg-zinc-50 border border-zinc-200 rounded-lg text-xs text-zinc-900 placeholder:text-zinc-400 focus:outline-none focus:ring-1 focus:ring-zinc-900"
          />
        </div>

        {/* Module Filter Tabs */}
        <div className="flex items-center gap-1.5 overflow-x-auto text-xs">
          {modules.map((mod) => (
            <button
              key={mod}
              onClick={() => setModuleFilter(mod)}
              className={`px-3 py-1.5 rounded-lg font-medium transition whitespace-nowrap ${
                moduleFilter === mod
                  ? 'bg-zinc-900 text-white shadow-xs'
                  : 'bg-zinc-50 text-zinc-600 hover:bg-zinc-100 border border-zinc-200'
              }`}
            >
              {mod}
            </button>
          ))}
        </div>
      </div>

      {/* Audit Log Table */}
      <div className="bg-white rounded-2xl border border-zinc-200/90 shadow-xs overflow-hidden">
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs text-zinc-600">
            <thead className="bg-zinc-50/90 border-b border-zinc-200 text-zinc-700 font-semibold uppercase tracking-wider text-[10px]">
              <tr>
                <th className="py-3.5 px-4">Timestamp</th>
                <th className="py-3.5 px-3">Admin User</th>
                <th className="py-3.5 px-3">Action</th>
                <th className="py-3.5 px-3">Module</th>
                <th className="py-3.5 px-3">Client</th>
                <th className="py-3.5 px-3">Previous Value</th>
                <th className="py-3.5 px-3">New Value</th>
                <th className="py-3.5 px-4 text-right">Details</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-zinc-100">
              {loading ? (
                <tr>
                  <td colSpan={8} className="py-12 text-center text-zinc-400 text-xs">
                    <RefreshCw className="w-5 h-5 animate-spin mx-auto mb-2 text-zinc-500" />
                    Loading audit events...
                  </td>
                </tr>
              ) : filteredLogs.length === 0 ? (
                <tr>
                  <td colSpan={8} className="py-10 text-center text-zinc-400 text-xs">
                    No audit log records found.
                  </td>
                </tr>
              ) : (
                filteredLogs.map((log) => (
                  <tr key={log.id} className="hover:bg-zinc-50/70 transition">
                    <td className="py-3.5 px-4 font-mono text-zinc-500 text-[11px] whitespace-nowrap">
                      {log.timestamp}
                    </td>
                    <td className="py-3.5 px-3 font-bold text-zinc-900">
                      {log.admin_user}
                    </td>
                    <td className="py-3.5 px-3">
                      <span className="font-semibold text-zinc-800">
                        {log.action}
                      </span>
                    </td>
                    <td className="py-3.5 px-3">
                      <span className="px-2 py-0.5 rounded-full bg-zinc-100 text-zinc-700 font-medium text-[10px]">
                        {log.module}
                      </span>
                    </td>
                    <td className="py-3.5 px-3 text-zinc-700 font-medium">
                      {log.client_name}
                    </td>
                    <td className="py-3.5 px-3 text-zinc-400 font-mono text-[11px] max-w-xs truncate">
                      {log.previous_value}
                    </td>
                    <td className="py-3.5 px-3 text-emerald-800 font-mono text-[11px] max-w-xs truncate font-semibold">
                      {log.new_value}
                    </td>
                    <td className="py-3.5 px-4 text-right">
                      <button
                        onClick={() => setSelectedLog(log)}
                        className="p-1.5 text-zinc-500 hover:text-zinc-900 hover:bg-zinc-100 rounded-md transition"
                        title="View Full Details"
                      >
                        <Eye className="w-3.5 h-3.5" />
                      </button>
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </div>

      {/* DETAIL MODAL */}
      {selectedLog && (
        <div className="fixed inset-0 z-50 bg-black/50 backdrop-blur-xs flex items-center justify-center p-4">
          <div className="bg-white rounded-2xl max-w-md w-full p-6 space-y-4 shadow-2xl">
            <div className="flex items-center justify-between border-b border-zinc-100 pb-3">
              <div>
                <h3 className="text-sm font-bold text-zinc-900">Audit Log Event</h3>
                <p className="text-xs text-zinc-500 font-mono">{selectedLog.timestamp}</p>
              </div>
              <button onClick={() => setSelectedLog(null)} className="text-zinc-400 hover:text-zinc-700">
                <X className="w-4 h-4" />
              </button>
            </div>

            <div className="p-4 bg-zinc-50 rounded-xl border border-zinc-200 space-y-2.5 text-xs">
              <div className="flex justify-between">
                <span className="text-zinc-500">Admin User:</span>
                <span className="font-bold text-zinc-900">{selectedLog.admin_user}</span>
              </div>
              <div className="flex justify-between">
                <span className="text-zinc-500">Action:</span>
                <span className="font-semibold text-zinc-900">{selectedLog.action}</span>
              </div>
              <div className="flex justify-between">
                <span className="text-zinc-500">Module:</span>
                <span className="font-semibold text-zinc-800">{selectedLog.module}</span>
              </div>
              <div className="flex justify-between">
                <span className="text-zinc-500">Client / Scope:</span>
                <span className="font-semibold text-zinc-800">{selectedLog.client_name}</span>
              </div>
              <div className="pt-2 border-t border-zinc-200 space-y-1">
                <span className="text-zinc-500 block text-[11px]">Previous Value</span>
                <div className="bg-white p-2 rounded border border-zinc-200 font-mono text-[11px] text-zinc-600">
                  {selectedLog.previous_value}
                </div>
              </div>
              <div className="space-y-1">
                <span className="text-zinc-500 block text-[11px]">New Value</span>
                <div className="bg-white p-2 rounded border border-emerald-200 font-mono text-[11px] text-emerald-900 font-bold">
                  {selectedLog.new_value}
                </div>
              </div>
              {selectedLog.details && (
                <div className="pt-2 border-t border-zinc-200 space-y-1">
                  <span className="text-zinc-500 block text-[11px]">Metadata Payload</span>
                  <pre className="bg-zinc-900 text-zinc-100 p-2.5 rounded-lg text-[10px] font-mono overflow-x-auto">
                    {JSON.stringify(selectedLog.details, null, 2)}
                  </pre>
                </div>
              )}
            </div>

            <div className="flex justify-end pt-2">
              <button
                onClick={() => setSelectedLog(null)}
                className="px-4 py-2 bg-zinc-100 hover:bg-zinc-200 text-zinc-700 rounded-xl text-xs font-medium transition"
              >
                Close
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
