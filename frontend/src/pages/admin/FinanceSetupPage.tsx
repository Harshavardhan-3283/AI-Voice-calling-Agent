import React, { useState, useEffect } from 'react';
import {
  Plus,
  History,
  RefreshCw,
  X,
  Edit2,
  Power,
  CheckCircle2,
  Sparkles,
  AlertCircle,
  IndianRupee,
  Layers
} from 'lucide-react';
import { api } from '../../services/api';
import {
  FinanceRatesResponse,
  FinanceRateItem
} from '../../types';

export const FinanceSetupPage: React.FC = () => {
  const [ratesData, setRatesData] = useState<FinanceRatesResponse | null>(null);
  const [loading, setLoading] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);

  // Add Modal state
  const [isAddModalOpen, setIsAddModalOpen] = useState<boolean>(false);
  const [addForm, setAddForm] = useState({
    service_name: 'AI Voice Calling',
    billing_unit: 'Per Minute',
    client_rate: 4.50,
    internal_cost: 0,
    description: 'Standard AI voice agent telephony & calling rate',
  });

  // Edit Modal state
  const [isEditModalOpen, setIsEditModalOpen] = useState<boolean>(false);
  const [editingRateId, setEditingRateId] = useState<string | null>(null);
  const [editForm, setEditForm] = useState({
    service_name: '',
    billing_unit: 'Per Minute',
    client_rate: 0,
    internal_cost: 0,
    description: '',
  });

  const [submitting, setSubmitting] = useState<boolean>(false);

  const fetchData = async () => {
    setLoading(true);
    setError(null);
    try {
      const rates = await api.getFinanceRates();
      setRatesData(rates && rates.active_rates ? rates : null);
    } catch (err: any) {
      setError(err?.message || 'Failed to load finance rates');
      setRatesData(null);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    fetchData();
  }, []);

  const handleCreateRate = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      setSubmitting(true);
      await api.createFinanceRate(addForm);
      setIsAddModalOpen(false);
      setAddForm({
        service_name: 'AI Voice Calling',
        billing_unit: 'Per Minute',
        client_rate: 4.50,
        internal_cost: 0,
        description: 'Standard AI voice agent telephony & calling rate',
      });
      await fetchData();
    } catch (err: any) {
      console.error('Failed to create finance rate:', err);
      setError(err.message || 'Failed to create rate.');
    } finally {
      setSubmitting(false);
    }
  };

  const handleOpenEdit = (rate: FinanceRateItem) => {
    setEditingRateId(rate.id);
    setEditForm({
      service_name: rate.service_name,
      billing_unit: rate.billing_unit,
      client_rate: rate.client_rate,
      internal_cost: 0,
      description: rate.description || '',
    });
    setIsEditModalOpen(true);
  };

  const handleUpdateRate = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!editingRateId) return;
    try {
      setSubmitting(true);
      await api.updateFinanceRate(editingRateId, editForm);
      setIsEditModalOpen(false);
      setEditingRateId(null);
      await fetchData();
    } catch (err: any) {
      console.error('Failed to update finance rate:', err);
      setError(err.message || 'Failed to update rate.');
    } finally {
      setSubmitting(false);
    }
  };

  const handleToggleStatus = async (rate: FinanceRateItem) => {
    const newStatus = rate.status === 'ACTIVE' ? 'DEACTIVATED' : 'ACTIVE';
    try {
      await api.updateFinanceRateStatus(rate.id, newStatus);
      await fetchData();
    } catch (err: any) {
      console.error('Failed to update rate status:', err);
      setError(err.message || 'Failed to update rate status.');
    }
  };

  const activeRates = ratesData?.active_rates || [];
  const historyRates = ratesData?.rate_history || [];

  return (
    <div className="space-y-6">
      {/* Header Banner */}
      <div className="flex flex-col md:flex-row md:items-center justify-between gap-4 bg-white p-6 rounded-2xl border border-zinc-200/90 shadow-xs">
        <div>
          <div className="flex items-center gap-2 mb-1">
            <span className="px-2.5 py-0.5 rounded-full text-[10px] font-semibold uppercase tracking-wider bg-emerald-50 text-emerald-800 border border-emerald-200">
              Finance Setup
            </span>
            <span className="text-xs text-zinc-400 font-mono">Service Pricing Catalog</span>
          </div>
          <h1 className="text-xl font-bold tracking-tight text-zinc-900">
            Finance Setup & Service Rates Matrix
          </h1>
          <p className="text-xs text-zinc-500 mt-0.5">
            Configure platform service rates, edit rate parameters, toggle active status, and maintain immutable rate history.
          </p>
        </div>

        <div className="flex items-center gap-2.5">
          <button
            onClick={fetchData}
            disabled={loading}
            className="p-2 bg-white hover:bg-zinc-50 border border-zinc-200 text-zinc-600 rounded-xl transition text-xs"
            title="Refresh"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${loading ? 'animate-spin' : ''}`} />
          </button>

          <button
            onClick={() => setIsAddModalOpen(true)}
            className="flex items-center gap-1.5 px-3.5 py-2 bg-zinc-900 hover:bg-zinc-800 text-white rounded-xl text-xs font-semibold shadow-xs transition"
          >
            <Plus className="w-3.5 h-3.5 text-emerald-400" />
            <span>Create New Service Rate</span>
          </button>
        </div>
      </div>

      {error && (
        <div className="p-4 bg-red-50 border border-red-200 rounded-xl text-red-800 text-xs flex items-center gap-2">
          <AlertCircle className="w-4 h-4 text-red-600 shrink-0" />
          <span>{error}</span>
        </div>
      )}

      {/* ACTIVE SERVICE RATES */}
      <div className="bg-white rounded-2xl border border-zinc-200/90 shadow-xs overflow-hidden">
        <div className="p-5 border-b border-zinc-100 flex items-center justify-between">
          <div>
            <h2 className="text-sm font-bold text-zinc-900">Active Platform Service Rates</h2>
            <p className="text-xs text-zinc-500">Currently active pricing applied to client onboarding and call session billing.</p>
          </div>
          <span className="text-xs font-semibold px-2.5 py-0.5 rounded-full bg-emerald-50 text-emerald-700 border border-emerald-200">
            {activeRates.length} Active Services
          </span>
        </div>

        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs text-zinc-600">
            <thead className="bg-zinc-50/90 border-b border-zinc-200 text-zinc-700 font-semibold uppercase tracking-wider text-[10px]">
              <tr>
                <th className="py-3.5 px-4">Service</th>
                <th className="py-3.5 px-3">Billing Unit</th>
                <th className="py-3.5 px-4 text-right">Rate (₹)</th>
                <th className="py-3.5 px-3">Effective From</th>
                <th className="py-3.5 px-3 text-center">Status</th>
                <th className="py-3.5 px-3">Created By</th>
                <th className="py-3.5 px-4 text-right">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-zinc-100">
              {loading ? (
                <tr>
                  <td colSpan={7} className="py-10 text-center text-zinc-400 text-xs">
                    Loading service rates...
                  </td>
                </tr>
              ) : activeRates.length === 0 ? (
                <tr>
                  <td colSpan={7} className="py-10 text-center text-zinc-400 text-xs">
                    No active rates found. Click "Create New Service Rate" above.
                  </td>
                </tr>
              ) : (
                activeRates.map((rate) => (
                  <tr key={rate.id} className="hover:bg-zinc-50/70 transition">
                    <td className="py-3.5 px-4 font-bold text-zinc-900">
                      <div>{rate.service_name}</div>
                      {rate.description && (
                        <div className="text-[10px] text-zinc-400 font-normal mt-0.5">{rate.description}</div>
                      )}
                    </td>
                    <td className="py-3.5 px-3 font-medium text-zinc-700">
                      <span className="px-2.5 py-0.5 rounded-full bg-zinc-100 border border-zinc-200 text-[11px] font-semibold">
                        {rate.billing_unit}
                      </span>
                    </td>
                    <td className="py-3.5 px-4 text-right font-mono font-bold text-emerald-800 text-sm">
                      ₹{rate.client_rate.toFixed(2)}
                    </td>
                    <td className="py-3.5 px-3 text-zinc-600 font-mono text-[11px]">
                      {rate.effective_from}
                    </td>
                    <td className="py-3.5 px-3 text-center">
                      <span
                        className={`text-[10px] px-2.5 py-0.5 rounded-full font-semibold ${
                          rate.status === 'ACTIVE'
                            ? 'bg-emerald-50 text-emerald-700 border border-emerald-200'
                            : 'bg-zinc-100 text-zinc-600 border border-zinc-200'
                        }`}
                      >
                        {rate.status === 'ACTIVE' ? 'Active' : 'Deactivated'}
                      </span>
                    </td>
                    <td className="py-3.5 px-3 text-zinc-500 font-medium">
                      {rate.created_by}
                    </td>
                    <td className="py-3.5 px-4 text-right">
                      <div className="flex items-center justify-end gap-1.5">
                        <button
                          onClick={() => handleOpenEdit(rate)}
                          className="px-2.5 py-1 bg-zinc-100 hover:bg-zinc-200 text-zinc-800 rounded-lg text-[11px] font-medium transition flex items-center gap-1 shadow-2xs"
                          title="Edit Rate"
                        >
                          <Edit2 className="w-3 h-3 text-zinc-500" />
                          <span>Edit</span>
                        </button>
                        <button
                          onClick={() => handleToggleStatus(rate)}
                          className={`px-2 py-1 rounded-lg text-[11px] font-medium transition flex items-center gap-1 shadow-2xs ${
                            rate.status === 'ACTIVE'
                              ? 'bg-amber-50 hover:bg-amber-100 text-amber-700 border border-amber-200'
                              : 'bg-emerald-50 hover:bg-emerald-100 text-emerald-700 border border-emerald-200'
                          }`}
                          title={rate.status === 'ACTIVE' ? 'Deactivate Rate' : 'Activate Rate'}
                        >
                          <Power className="w-3 h-3" />
                          <span>{rate.status === 'ACTIVE' ? 'Deactivate' : 'Activate'}</span>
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

      {/* IMMUTABLE RATE HISTORY LEDGER */}
      <div className="bg-white rounded-2xl border border-zinc-200/90 shadow-xs overflow-hidden">
        <div className="p-5 border-b border-zinc-100 flex items-center justify-between">
          <div className="flex items-center gap-2">
            <History className="w-4 h-4 text-zinc-600" />
            <div>
              <h2 className="text-sm font-bold text-zinc-900">Historical Rate Ledger</h2>
              <p className="text-xs text-zinc-500">
                Immutable rate history. Past billing calculations always reference the rate active during that specific period.
              </p>
            </div>
          </div>
          <span className="text-xs text-zinc-400 font-mono">Preserved History</span>
        </div>

        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs text-zinc-600">
            <thead className="bg-zinc-50/90 border-b border-zinc-200 text-zinc-700 font-semibold uppercase tracking-wider text-[10px]">
              <tr>
                <th className="py-3 px-4">Service</th>
                <th className="py-3 px-3">Billing Unit</th>
                <th className="py-3 px-4 text-right">Historical Rate (₹)</th>
                <th className="py-3 px-3">Effective Period</th>
                <th className="py-3 px-3 text-center">Status</th>
                <th className="py-3 px-3">Created By</th>
                <th className="py-3 px-4 text-right">Created Date</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-zinc-100 font-sans">
              {historyRates.length === 0 ? (
                <tr>
                  <td colSpan={7} className="py-8 text-center text-zinc-400 text-xs">
                    No archived historical rates. Active rates are currently the latest revision.
                  </td>
                </tr>
              ) : (
                historyRates.map((hist) => (
                  <tr key={hist.id} className="hover:bg-zinc-50/70 transition opacity-85">
                    <td className="py-3 px-4 font-semibold text-zinc-800">{hist.service_name}</td>
                    <td className="py-3 px-3">
                      <span className="px-2 py-0.5 rounded bg-zinc-100 text-zinc-700 text-[11px]">
                        {hist.billing_unit}
                      </span>
                    </td>
                    <td className="py-3 px-4 text-right font-mono font-bold text-zinc-800">₹{hist.client_rate.toFixed(2)}</td>
                    <td className="py-3 px-3 font-mono text-[11px] text-zinc-600">
                      {hist.effective_from} – {hist.effective_until || 'Archived'}
                    </td>
                    <td className="py-3 px-3 text-center">
                      <span className="text-[10px] px-2 py-0.5 rounded-full font-medium bg-zinc-100 text-zinc-600 border border-zinc-200">
                        {hist.status || 'Archived'}
                      </span>
                    </td>
                    <td className="py-3 px-3 text-zinc-500">{hist.created_by}</td>
                    <td className="py-3 px-4 text-right text-zinc-400">{hist.created_date}</td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </div>

      {/* CREATE SERVICE RATE MODAL */}
      {isAddModalOpen && (
        <div className="fixed inset-0 z-50 bg-black/50 backdrop-blur-xs flex items-center justify-center p-4">
          <div className="bg-white rounded-2xl max-w-md w-full p-6 space-y-4 shadow-2xl">
            <div className="flex items-center justify-between border-b border-zinc-100 pb-3">
              <h3 className="text-sm font-bold text-zinc-900">Create New Service Rate</h3>
              <button onClick={() => setIsAddModalOpen(false)} className="text-zinc-400 hover:text-zinc-700">
                <X className="w-4 h-4" />
              </button>
            </div>

            <form onSubmit={handleCreateRate} className="space-y-3.5 text-xs">
              <div>
                <label className="block text-zinc-700 font-semibold mb-1">Service Name *</label>
                <input
                  type="text"
                  value={addForm.service_name}
                  onChange={(e) => setAddForm({ ...addForm, service_name: e.target.value })}
                  placeholder="e.g. AI Voice Calling (Telugu)"
                  className="w-full px-3.5 py-2.5 bg-zinc-50 border border-zinc-200 rounded-xl text-zinc-900 focus:outline-none"
                  required
                />
              </div>

              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="block text-zinc-700 font-semibold mb-1">Billing Unit *</label>
                  <select
                    value={addForm.billing_unit}
                    onChange={(e) => setAddForm({ ...addForm, billing_unit: e.target.value })}
                    className="w-full px-3.5 py-2.5 bg-zinc-50 border border-zinc-200 rounded-xl text-zinc-900 focus:outline-none font-medium"
                  >
                    <option value="Per Minute">Per Minute</option>
                    <option value="Per Hour">Per Hour</option>
                  </select>
                </div>

                <div>
                  <label className="block text-zinc-700 font-semibold mb-1">Rate (₹) *</label>
                  <div className="relative">
                    <span className="absolute left-3 top-1/2 -translate-y-1/2 text-zinc-500 font-bold">₹</span>
                    <input
                      type="number"
                      step="0.05"
                      min="0"
                      value={addForm.client_rate}
                      onChange={(e) => setAddForm({ ...addForm, client_rate: parseFloat(e.target.value) || 0 })}
                      className="w-full pl-7 pr-3.5 py-2.5 bg-zinc-50 border border-zinc-200 rounded-xl text-zinc-900 font-mono font-bold focus:outline-none focus:ring-1 focus:ring-zinc-900"
                      required
                    />
                  </div>
                </div>
              </div>

              <div>
                <label className="block text-zinc-700 font-semibold mb-1">Description</label>
                <input
                  type="text"
                  value={addForm.description}
                  onChange={(e) => setAddForm({ ...addForm, description: e.target.value })}
                  placeholder="e.g. Standard rate for outbound voice agent calling"
                  className="w-full px-3.5 py-2.5 bg-zinc-50 border border-zinc-200 rounded-xl text-zinc-900 focus:outline-none"
                />
              </div>

              <div className="p-3 bg-zinc-50 rounded-xl border border-zinc-200 text-[11px] text-zinc-600">
                ℹ️ Creating a new rate will register it in the dynamic rate catalog for client onboarding and ledger calculations.
              </div>

              <div className="flex justify-end gap-2.5 pt-3 border-t border-zinc-100">
                <button
                  type="button"
                  onClick={() => setIsAddModalOpen(false)}
                  className="px-4 py-2 bg-zinc-100 hover:bg-zinc-200 text-zinc-700 rounded-xl font-medium transition"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={submitting}
                  className="px-5 py-2 bg-zinc-900 hover:bg-zinc-800 text-white rounded-xl font-bold transition flex items-center gap-1.5 shadow-xs"
                >
                  {submitting ? 'Saving...' : 'Create Rate'}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* EDIT SERVICE RATE MODAL */}
      {isEditModalOpen && (
        <div className="fixed inset-0 z-50 bg-black/50 backdrop-blur-xs flex items-center justify-center p-4">
          <div className="bg-white rounded-2xl max-w-md w-full p-6 space-y-4 shadow-2xl">
            <div className="flex items-center justify-between border-b border-zinc-100 pb-3">
              <h3 className="text-sm font-bold text-zinc-900">Edit Service Rate</h3>
              <button onClick={() => setIsEditModalOpen(false)} className="text-zinc-400 hover:text-zinc-700">
                <X className="w-4 h-4" />
              </button>
            </div>

            <form onSubmit={handleUpdateRate} className="space-y-3.5 text-xs">
              <div>
                <label className="block text-zinc-700 font-semibold mb-1">Service Name *</label>
                <input
                  type="text"
                  value={editForm.service_name}
                  onChange={(e) => setEditForm({ ...editForm, service_name: e.target.value })}
                  className="w-full px-3.5 py-2.5 bg-zinc-50 border border-zinc-200 rounded-xl text-zinc-900 focus:outline-none"
                  required
                />
              </div>

              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="block text-zinc-700 font-semibold mb-1">Billing Unit *</label>
                  <select
                    value={editForm.billing_unit}
                    onChange={(e) => setEditForm({ ...editForm, billing_unit: e.target.value })}
                    className="w-full px-3.5 py-2.5 bg-zinc-50 border border-zinc-200 rounded-xl text-zinc-900 focus:outline-none font-medium"
                  >
                    <option value="Per Minute">Per Minute</option>
                    <option value="Per Hour">Per Hour</option>
                  </select>
                </div>

                <div>
                  <label className="block text-zinc-700 font-semibold mb-1">Rate (₹) *</label>
                  <div className="relative">
                    <span className="absolute left-3 top-1/2 -translate-y-1/2 text-zinc-500 font-bold">₹</span>
                    <input
                      type="number"
                      step="0.05"
                      min="0"
                      value={editForm.client_rate}
                      onChange={(e) => setEditForm({ ...editForm, client_rate: parseFloat(e.target.value) || 0 })}
                      className="w-full pl-7 pr-3.5 py-2.5 bg-zinc-50 border border-zinc-200 rounded-xl text-zinc-900 font-mono font-bold focus:outline-none focus:ring-1 focus:ring-zinc-900"
                      required
                    />
                  </div>
                </div>
              </div>

              <div>
                <label className="block text-zinc-700 font-semibold mb-1">Description</label>
                <input
                  type="text"
                  value={editForm.description}
                  onChange={(e) => setEditForm({ ...editForm, description: e.target.value })}
                  className="w-full px-3.5 py-2.5 bg-zinc-50 border border-zinc-200 rounded-xl text-zinc-900 focus:outline-none"
                />
              </div>

              <div className="flex justify-end gap-2.5 pt-3 border-t border-zinc-100">
                <button
                  type="button"
                  onClick={() => setIsEditModalOpen(false)}
                  className="px-4 py-2 bg-zinc-100 hover:bg-zinc-200 text-zinc-700 rounded-xl font-medium transition"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={submitting}
                  className="px-5 py-2 bg-zinc-900 hover:bg-zinc-800 text-white rounded-xl font-bold transition flex items-center gap-1.5 shadow-xs"
                >
                  {submitting ? 'Updating...' : 'Update Rate'}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
};
