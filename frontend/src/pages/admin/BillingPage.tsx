import React, { useState, useEffect } from 'react';
import {
  IndianRupee,
  Clock,
  CheckCircle2,
  AlertCircle,
  Clock3,
  Calendar,
  FileText,
  Download,
  Plus,
  Eye,
  RefreshCw,
  Printer,
  ChevronRight,
  Building2,
  Percent,
  X,
  Sparkles
} from 'lucide-react';
import { api } from '../../services/api';
import {
  BillingOverviewResponse,
  ClientBillingTableRow,
  InvoiceItem,
  MasterClientItem
} from '../../types';

interface BillingPageProps {
  initialClientId?: string;
}

export const BillingPage: React.FC<BillingPageProps> = ({ initialClientId }) => {
  const [period, setPeriod] = useState<string>('current_month');
  const [billingData, setBillingData] = useState<BillingOverviewResponse | null>(null);
  const [invoices, setInvoices] = useState<InvoiceItem[]>([]);
  const [clients, setClients] = useState<MasterClientItem[]>([]);
  const [loading, setLoading] = useState<boolean>(false);
  const [invoicesLoading, setInvoicesLoading] = useState<boolean>(false);

  // Selected row for detail modal
  const [selectedBillingRow, setSelectedBillingRow] = useState<ClientBillingTableRow | null>(null);

  // Invoice generate modal
  const [isGenerateModalOpen, setIsGenerateModalOpen] = useState<boolean>(false);
  const [generateForm, setGenerateForm] = useState({
    organization_id: initialClientId || '',
    period_start: '2026-09-01',
    period_end: '2026-09-30',
    additional_charges: 0,
    discount: 0,
    notes: 'Monthly AI Voice Calling Usage - Sep 2026',
  });
  const [generating, setGenerating] = useState<boolean>(false);

  // Invoice view / print modal
  const [viewingInvoice, setViewingInvoice] = useState<InvoiceItem | null>(null);

  const fetchBilling = async () => {
    try {
      const res = await api.getBillingOverview(period);
      setBillingData(res && res.kpis ? res : null);
    } catch {
      setBillingData(null);
    }
  };

  const fetchInvoices = async () => {
    try {
      const list = await api.getInvoices();
      setInvoices(Array.isArray(list) ? list : []);
    } catch {
      setInvoices([]);
    }
  };

  useEffect(() => {
    fetchBilling();
    fetchInvoices();
    api.getMasterClients().then((c) => {
      setClients(c);
      if (!generateForm.organization_id && c.length > 0) {
        setGenerateForm((prev) => ({ ...prev, organization_id: c[0].id }));
      }
    });
  }, [period]);

  const handleGenerateInvoice = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      setGenerating(true);
      await api.generateInvoice(generateForm);
      setIsGenerateModalOpen(false);
      fetchInvoices();
      fetchBilling();
    } catch (err) {
      console.error('Failed to generate invoice:', err);
    } finally {
      setGenerating(false);
    }
  };

  const handleUpdateInvoiceStatus = async (invoiceId: string, status: 'PAID' | 'PENDING' | 'OVERDUE') => {
    try {
      await api.updateInvoiceStatus(invoiceId, status);
      fetchInvoices();
      fetchBilling();
      if (viewingInvoice && viewingInvoice.id === invoiceId) {
        setViewingInvoice({ ...viewingInvoice, status });
      }
    } catch (err) {
      console.error('Failed to update invoice status:', err);
    }
  };

  const kpis = billingData?.kpis;
  const billingRows = billingData?.client_billing_table || [];

  return (
    <div className="space-y-6">
      {/* Header Banner */}
      <div className="flex flex-col md:flex-row md:items-center justify-between gap-4 bg-white p-6 rounded-2xl border border-zinc-200/90 shadow-xs">
        <div>
          <div className="flex items-center gap-2 mb-1">
            <span className="px-2.5 py-0.5 rounded-full text-[10px] font-semibold uppercase tracking-wider bg-emerald-50 text-emerald-800 border border-emerald-200">
              Billing & Invoicing
            </span>
            <span className="text-xs text-zinc-400 font-mono">Automatic Minute Metering</span>
          </div>
          <h1 className="text-xl font-bold tracking-tight text-zinc-900">
            Client Billing & Automated Minute Calculation
          </h1>
          <p className="text-xs text-zinc-500 mt-0.5">
            Usage charges are automatically calculated strictly from real AI call durations in Firebase (<span className="font-mono text-zinc-700">minutes × applicable rate</span>).
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2.5">
          {/* Period Selector */}
          <div className="flex items-center gap-1.5 bg-zinc-50 border border-zinc-200 rounded-xl px-3 py-1.5 text-xs text-zinc-700">
            <Calendar className="w-3.5 h-3.5 text-zinc-500" />
            <select
              value={period}
              onChange={(e) => setPeriod(e.target.value)}
              className="bg-transparent text-xs font-semibold text-zinc-800 focus:outline-none cursor-pointer"
            >
              <option value="current_month">Current Month (Sep 2026)</option>
              <option value="previous_month">Previous Month (Aug 2026)</option>
              <option value="custom">Custom Date Range</option>
            </select>
          </div>

          <button
            onClick={() => setIsGenerateModalOpen(true)}
            className="flex items-center gap-1.5 px-3.5 py-2 bg-zinc-900 hover:bg-zinc-800 text-white rounded-xl text-xs font-semibold shadow-xs transition"
          >
            <Plus className="w-3.5 h-3.5 text-emerald-400" />
            <span>Generate Invoice</span>
          </button>
        </div>
      </div>

      {/* TOP 5 BILLING KPIS */}
      <div className="grid grid-cols-2 md:grid-cols-5 gap-3">
        {/* 1. Total Billable Minutes */}
        <div className="bg-white p-4 rounded-xl border border-zinc-200/90 shadow-xs">
          <div className="flex items-center justify-between text-zinc-500 mb-1.5">
            <span className="text-[10px] font-semibold uppercase tracking-wider text-purple-700">Billable Minutes</span>
            <Clock className="w-4 h-4 text-purple-600" />
          </div>
          <div className="text-2xl font-bold text-zinc-900">
            {loading ? '—' : `${kpis?.total_billable_minutes ?? 0}m`}
          </div>
          <div className="text-[10px] text-zinc-400 mt-0.5">Calculated from AI calls</div>
        </div>

        {/* 2. Total Client Charges */}
        <div className="bg-white p-4 rounded-xl border border-zinc-200/90 shadow-xs bg-emerald-50/20">
          <div className="flex items-center justify-between text-emerald-800 mb-1.5">
            <span className="text-[10px] font-semibold uppercase tracking-wider">Total Charges</span>
            <IndianRupee className="w-4 h-4 text-emerald-700" />
          </div>
          <div className="text-2xl font-bold text-emerald-900">
            {loading ? '—' : `₹${kpis?.total_client_charges?.toLocaleString('en-IN') ?? 0}`}
          </div>
          <div className="text-[10px] text-emerald-700 mt-0.5 font-medium">Gross billable revenue</div>
        </div>

        {/* 3. Paid Amount */}
        <div className="bg-white p-4 rounded-xl border border-zinc-200/90 shadow-xs">
          <div className="flex items-center justify-between text-emerald-600 mb-1.5">
            <span className="text-[10px] font-semibold uppercase tracking-wider text-emerald-700">Paid Amount</span>
            <CheckCircle2 className="w-4 h-4" />
          </div>
          <div className="text-2xl font-bold text-emerald-700">
            {loading ? '—' : `₹${kpis?.paid_amount?.toLocaleString('en-IN') ?? 0}`}
          </div>
          <div className="text-[10px] text-emerald-600 mt-0.5 font-medium">Settled invoices</div>
        </div>

        {/* 4. Pending Amount */}
        <div className="bg-white p-4 rounded-xl border border-zinc-200/90 shadow-xs">
          <div className="flex items-center justify-between text-amber-600 mb-1.5">
            <span className="text-[10px] font-semibold uppercase tracking-wider text-amber-700">Pending</span>
            <Clock3 className="w-4 h-4" />
          </div>
          <div className="text-2xl font-bold text-amber-800">
            {loading ? '—' : `₹${kpis?.pending_amount?.toLocaleString('en-IN') ?? 0}`}
          </div>
          <div className="text-[10px] text-amber-600 mt-0.5 font-medium">Awaiting payment</div>
        </div>

        {/* 5. Overdue Amount */}
        <div className="bg-white p-4 rounded-xl border border-zinc-200/90 shadow-xs">
          <div className="flex items-center justify-between text-red-600 mb-1.5">
            <span className="text-[10px] font-semibold uppercase tracking-wider text-red-700">Overdue</span>
            <AlertCircle className="w-4 h-4" />
          </div>
          <div className="text-2xl font-bold text-red-800">
            {loading ? '—' : `₹${kpis?.overdue_amount?.toLocaleString('en-IN') ?? 0}`}
          </div>
          <div className="text-[10px] text-red-600 mt-0.5 font-medium">Past due date</div>
        </div>
      </div>

      {/* CLIENT BILLING TABLE */}
      <div className="bg-white rounded-2xl border border-zinc-200/90 shadow-xs overflow-hidden">
        <div className="p-5 border-b border-zinc-100 flex items-center justify-between">
          <div>
            <h2 className="text-sm font-bold text-zinc-900">Client Billing Table</h2>
            <p className="text-xs text-zinc-500">Live minute usage metering and automated GST tax calculation.</p>
          </div>
          <span className="text-xs font-mono text-zinc-500 bg-zinc-100 px-2.5 py-1 rounded-lg">
            GST Applied: 18%
          </span>
        </div>

        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs text-zinc-600">
            <thead className="bg-zinc-50/90 border-b border-zinc-200 text-zinc-700 font-semibold uppercase tracking-wider text-[10px]">
              <tr>
                <th className="py-3.5 px-4">Client</th>
                <th className="py-3.5 px-3">Billing Period</th>
                <th className="py-3.5 px-2.5 text-right">AI Calls</th>
                <th className="py-3.5 px-2.5 text-right">Calling Mins</th>
                <th className="py-3.5 px-2.5 text-right">Rate (₹/min)</th>
                <th className="py-3.5 px-2.5 text-right">Usage Charge</th>
                <th className="py-3.5 px-2 text-right">Addl</th>
                <th className="py-3.5 px-2 text-right">Disc</th>
                <th className="py-3.5 px-2.5 text-right">Tax (18%)</th>
                <th className="py-3.5 px-3 text-right">Total (₹)</th>
                <th className="py-3.5 px-3 text-center">Status</th>
                <th className="py-3.5 px-4 text-right">Action</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-zinc-100">
              {billingRows.length === 0 ? (
                <tr>
                  <td colSpan={12} className="py-10 text-center text-zinc-400 text-xs">
                    No billing records for selected period.
                  </td>
                </tr>
              ) : (
                billingRows.map((row) => (
                  <tr key={row.client_id} className="hover:bg-zinc-50/70 transition">
                    <td className="py-3.5 px-4 font-bold text-zinc-900">
                      {row.client_name}
                      <div className="text-[10px] text-zinc-400 font-mono font-normal">{row.client_id}</div>
                    </td>
                    <td className="py-3.5 px-3 text-zinc-600">{row.billing_period}</td>
                    <td className="py-3.5 px-2.5 text-right font-semibold text-emerald-700">{row.ai_calls}</td>
                    <td className="py-3.5 px-2.5 text-right font-semibold text-zinc-900 font-mono">{row.calling_minutes}m</td>
                    <td className="py-3.5 px-2.5 text-right font-mono text-zinc-600">₹{row.rate.toFixed(2)}</td>
                    <td className="py-3.5 px-2.5 text-right font-mono font-semibold text-zinc-900">₹{row.usage_charge.toFixed(2)}</td>
                    <td className="py-3.5 px-2 text-right font-mono text-zinc-500">₹{row.additional_charges.toFixed(2)}</td>
                    <td className="py-3.5 px-2 text-right font-mono text-zinc-500">₹{row.discount.toFixed(2)}</td>
                    <td className="py-3.5 px-2.5 text-right font-mono text-zinc-500">₹{row.tax.toFixed(2)}</td>
                    <td className="py-3.5 px-3 text-right font-mono font-bold text-emerald-800 text-sm">
                      ₹{row.total.toFixed(2)}
                    </td>
                    <td className="py-3.5 px-3 text-center">
                      <span
                        className={`text-[10px] px-2 py-0.5 rounded-full font-semibold ${
                          row.billing_status === 'Paid'
                            ? 'bg-emerald-50 text-emerald-700 border border-emerald-200'
                            : row.billing_status === 'Pending'
                            ? 'bg-amber-50 text-amber-700 border border-amber-200'
                            : 'bg-red-50 text-red-700 border border-red-200'
                        }`}
                      >
                        {row.billing_status}
                      </span>
                    </td>
                    <td className="py-3.5 px-4 text-right">
                      <button
                        onClick={() => setSelectedBillingRow(row)}
                        className="p-1.5 text-zinc-600 hover:text-zinc-900 hover:bg-zinc-100 rounded-md transition"
                        title="View Billing Breakdown"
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

      {/* INVOICES SECTION & INVOICE HISTORY */}
      <div className="bg-white rounded-2xl border border-zinc-200/90 p-5 shadow-xs space-y-4">
        <div className="flex items-center justify-between border-b border-zinc-100 pb-3">
          <div>
            <h2 className="text-sm font-bold text-zinc-900">Generated Invoices & History</h2>
            <p className="text-xs text-zinc-500">Formal company invoices generated from autonomous call duration metering.</p>
          </div>
          <button
            onClick={() => setIsGenerateModalOpen(true)}
            className="text-xs font-semibold text-emerald-600 hover:text-emerald-700 flex items-center gap-1"
          >
            <Plus className="w-3.5 h-3.5" />
            <span>Generate New Invoice</span>
          </button>
        </div>

        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs text-zinc-600">
            <thead className="bg-zinc-50 border-b border-zinc-200 text-zinc-700 font-semibold uppercase tracking-wider text-[10px]">
              <tr>
                <th className="py-3 px-4">Invoice #</th>
                <th className="py-3 px-3">Client</th>
                <th className="py-3 px-3">Billing Period</th>
                <th className="py-3 px-2.5 text-right">AI Calls</th>
                <th className="py-3 px-2.5 text-right">Minutes</th>
                <th className="py-3 px-2.5 text-right">Rate</th>
                <th className="py-3 px-3 text-right">Final Amount (₹)</th>
                <th className="py-3 px-3 text-center">Status</th>
                <th className="py-3 px-4 text-right">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-zinc-100">
              {invoices.length === 0 ? (
                <tr>
                  <td colSpan={9} className="py-8 text-center text-zinc-400 text-xs">
                    No invoices generated yet. Click "Generate Invoice" above.
                  </td>
                </tr>
              ) : (
                invoices.map((inv) => (
                  <tr key={inv.id} className="hover:bg-zinc-50/70 transition">
                    <td className="py-3.5 px-4 font-mono font-bold text-zinc-900">
                      {inv.invoice_number}
                    </td>
                    <td className="py-3.5 px-3 font-semibold text-zinc-900">{inv.client_name}</td>
                    <td className="py-3.5 px-3 text-zinc-500">{inv.billing_period}</td>
                    <td className="py-3.5 px-2.5 text-right text-emerald-700 font-semibold">{inv.total_calls}</td>
                    <td className="py-3.5 px-2.5 text-right font-mono text-zinc-900">{inv.total_minutes}m</td>
                    <td className="py-3.5 px-2.5 text-right font-mono text-zinc-600">₹{inv.rate_applied}/min</td>
                    <td className="py-3.5 px-3 text-right font-mono font-bold text-emerald-800">
                      ₹{inv.final_amount.toFixed(2)}
                    </td>
                    <td className="py-3.5 px-3 text-center">
                      <select
                        value={inv.status}
                        onChange={(e) => handleUpdateInvoiceStatus(inv.id, e.target.value as any)}
                        className={`text-[10px] px-2 py-0.5 rounded-full font-semibold border cursor-pointer ${
                          inv.status === 'PAID'
                            ? 'bg-emerald-50 text-emerald-700 border-emerald-200'
                            : inv.status === 'PENDING'
                            ? 'bg-amber-50 text-amber-700 border-amber-200'
                            : 'bg-red-50 text-red-700 border-red-200'
                        }`}
                      >
                        <option value="PAID">PAID</option>
                        <option value="PENDING">PENDING</option>
                        <option value="OVERDUE">OVERDUE</option>
                      </select>
                    </td>
                    <td className="py-3.5 px-4 text-right">
                      <button
                        onClick={() => setViewingInvoice(inv)}
                        className="px-2.5 py-1 bg-zinc-900 hover:bg-zinc-800 text-white rounded-md text-[11px] font-semibold transition"
                      >
                        View & Print
                      </button>
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </div>

      {/* BILLING BREAKDOWN MODAL */}
      {selectedBillingRow && (
        <div className="fixed inset-0 z-50 bg-black/50 backdrop-blur-xs flex items-center justify-center p-4">
          <div className="bg-white rounded-2xl max-w-lg w-full p-6 space-y-4 shadow-2xl">
            <div className="flex items-center justify-between border-b border-zinc-100 pb-3">
              <div>
                <h3 className="text-sm font-bold text-zinc-900">
                  Billing Breakdown: {selectedBillingRow.client_name}
                </h3>
                <p className="text-xs text-zinc-500 font-mono">{selectedBillingRow.client_id} • {selectedBillingRow.billing_period}</p>
              </div>
              <button onClick={() => setSelectedBillingRow(null)} className="text-zinc-400 hover:text-zinc-700">
                <X className="w-4 h-4" />
              </button>
            </div>

            <div className="p-4 bg-zinc-50 rounded-xl border border-zinc-200 space-y-2 text-xs">
              <div className="flex justify-between">
                <span className="text-zinc-500">Total AI Calls Recorded:</span>
                <span className="font-bold text-zinc-900">{selectedBillingRow.ai_calls} calls</span>
              </div>
              <div className="flex justify-between">
                <span className="text-zinc-500">Total Duration Metered:</span>
                <span className="font-bold text-zinc-900 font-mono">{selectedBillingRow.calling_minutes} minutes</span>
              </div>
              <div className="flex justify-between">
                <span className="text-zinc-500">Applicable Rate:</span>
                <span className="font-bold text-zinc-900 font-mono">₹{selectedBillingRow.rate.toFixed(2)} / min</span>
              </div>
              <div className="flex justify-between pt-2 border-t border-zinc-200">
                <span className="text-zinc-600 font-semibold">Usage Base Charge:</span>
                <span className="font-mono font-bold text-zinc-900">₹{selectedBillingRow.usage_charge.toFixed(2)}</span>
              </div>
              <div className="flex justify-between">
                <span className="text-zinc-500">Additional Charges:</span>
                <span className="font-mono text-zinc-700">₹{selectedBillingRow.additional_charges.toFixed(2)}</span>
              </div>
              <div className="flex justify-between">
                <span className="text-zinc-500">Discount Applied:</span>
                <span className="font-mono text-zinc-700">₹{selectedBillingRow.discount.toFixed(2)}</span>
              </div>
              <div className="flex justify-between">
                <span className="text-zinc-500">GST (18%):</span>
                <span className="font-mono text-zinc-700">₹{selectedBillingRow.tax.toFixed(2)}</span>
              </div>
              <div className="flex justify-between pt-2 border-t border-zinc-200 text-sm font-bold text-emerald-900">
                <span>Final Billed Total:</span>
                <span className="font-mono">₹{selectedBillingRow.total.toFixed(2)}</span>
              </div>
            </div>

            <div className="flex justify-end gap-2 pt-2">
              <button
                onClick={() => setSelectedBillingRow(null)}
                className="px-4 py-2 bg-zinc-100 hover:bg-zinc-200 text-zinc-700 rounded-xl text-xs font-medium transition"
              >
                Close
              </button>
            </div>
          </div>
        </div>
      )}

      {/* GENERATE INVOICE MODAL */}
      {isGenerateModalOpen && (
        <div className="fixed inset-0 z-50 bg-black/50 backdrop-blur-xs flex items-center justify-center p-4">
          <div className="bg-white rounded-2xl max-w-md w-full p-6 space-y-4 shadow-2xl">
            <div className="flex items-center justify-between border-b border-zinc-100 pb-3">
              <h3 className="text-sm font-bold text-zinc-900">Generate Client Invoice</h3>
              <button onClick={() => setIsGenerateModalOpen(false)} className="text-zinc-400 hover:text-zinc-700">
                <X className="w-4 h-4" />
              </button>
            </div>

            <form onSubmit={handleGenerateInvoice} className="space-y-3 text-xs">
              <div>
                <label className="block text-zinc-700 font-semibold mb-1">Select Client *</label>
                <select
                  value={generateForm.organization_id}
                  onChange={(e) => setGenerateForm({ ...generateForm, organization_id: e.target.value })}
                  className="w-full px-3 py-2 bg-zinc-50 border border-zinc-200 rounded-lg text-zinc-900 focus:outline-none"
                  required
                >
                  {clients.map((c) => (
                    <option key={c.id} value={c.id}>
                      {c.client_name} ({c.client_id})
                    </option>
                  ))}
                </select>
              </div>

              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="block text-zinc-700 font-semibold mb-1">Period Start</label>
                  <input
                    type="date"
                    value={generateForm.period_start}
                    onChange={(e) => setGenerateForm({ ...generateForm, period_start: e.target.value })}
                    className="w-full px-3 py-2 bg-zinc-50 border border-zinc-200 rounded-lg text-zinc-900 focus:outline-none"
                  />
                </div>
                <div>
                  <label className="block text-zinc-700 font-semibold mb-1">Period End</label>
                  <input
                    type="date"
                    value={generateForm.period_end}
                    onChange={(e) => setGenerateForm({ ...generateForm, period_end: e.target.value })}
                    className="w-full px-3 py-2 bg-zinc-50 border border-zinc-200 rounded-lg text-zinc-900 focus:outline-none"
                  />
                </div>
              </div>

              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="block text-zinc-700 font-semibold mb-1">Additional Charges (₹)</label>
                  <input
                    type="number"
                    value={generateForm.additional_charges}
                    onChange={(e) => setGenerateForm({ ...generateForm, additional_charges: parseFloat(e.target.value) || 0 })}
                    className="w-full px-3 py-2 bg-zinc-50 border border-zinc-200 rounded-lg text-zinc-900 focus:outline-none font-mono"
                  />
                </div>
                <div>
                  <label className="block text-zinc-700 font-semibold mb-1">Discount (₹)</label>
                  <input
                    type="number"
                    value={generateForm.discount}
                    onChange={(e) => setGenerateForm({ ...generateForm, discount: parseFloat(e.target.value) || 0 })}
                    className="w-full px-3 py-2 bg-zinc-50 border border-zinc-200 rounded-lg text-zinc-900 focus:outline-none font-mono"
                  />
                </div>
              </div>

              <div>
                <label className="block text-zinc-700 font-semibold mb-1">Invoice Notes</label>
                <input
                  type="text"
                  value={generateForm.notes}
                  onChange={(e) => setGenerateForm({ ...generateForm, notes: e.target.value })}
                  className="w-full px-3 py-2 bg-zinc-50 border border-zinc-200 rounded-lg text-zinc-900 focus:outline-none"
                />
              </div>

              <div className="flex justify-end gap-2.5 pt-3 border-t border-zinc-100">
                <button
                  type="button"
                  onClick={() => setIsGenerateModalOpen(false)}
                  className="px-4 py-2 bg-zinc-100 hover:bg-zinc-200 text-zinc-700 rounded-xl font-medium transition"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={generating}
                  className="px-5 py-2 bg-zinc-900 hover:bg-zinc-800 text-white rounded-xl font-bold transition flex items-center gap-1.5"
                >
                  {generating ? 'Generating...' : 'Create Formal Invoice'}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* FORMAL INVOICE PRINT & PREVIEW MODAL */}
      {viewingInvoice && (
        <div className="fixed inset-0 z-50 bg-black/60 backdrop-blur-xs flex items-center justify-center p-4">
          <div className="bg-white rounded-2xl max-w-2xl w-full p-8 space-y-6 shadow-2xl max-h-[90vh] overflow-y-auto">
            {/* Action Bar */}
            <div className="flex items-center justify-between border-b border-zinc-100 pb-4 print:hidden">
              <div className="flex items-center gap-2">
                <span className="text-xs font-semibold px-2.5 py-0.5 rounded-full bg-emerald-50 text-emerald-800 border border-emerald-200 font-mono">
                  TAX INVOICE
                </span>
                <span className="text-xs font-mono text-zinc-500 font-bold">{viewingInvoice.invoice_number}</span>
              </div>

              <div className="flex items-center gap-2">
                <button
                  onClick={() => window.print()}
                  className="flex items-center gap-1.5 px-3 py-1.5 bg-zinc-100 hover:bg-zinc-200 text-zinc-800 rounded-lg text-xs font-medium transition"
                >
                  <Printer className="w-3.5 h-3.5" />
                  <span>Print Invoice</span>
                </button>
                <button onClick={() => setViewingInvoice(null)} className="p-1.5 text-zinc-400 hover:text-zinc-700">
                  <X className="w-5 h-5" />
                </button>
              </div>
            </div>

            {/* Formal Printable Invoice Body */}
            <div className="space-y-6 text-xs text-zinc-800 border border-zinc-200 p-6 rounded-xl bg-white shadow-2xs">
              {/* Header */}
              <div className="flex justify-between items-start border-b border-zinc-200 pb-4">
                <div>
                  <h1 className="text-lg font-black text-zinc-950 tracking-tight">Kar Nipuna Advisors Pvt Ltd</h1>
                  <p className="text-zinc-500 text-[11px] mt-0.5">Autonomous AI Calling & Conversation Intelligence</p>
                  <p className="text-zinc-500 text-[11px]">HiTech City, Hyderabad, Telangana 500081</p>
                  <p className="text-zinc-500 text-[11px] font-mono">GSTIN: 36AAECK9924Q1Z8 • operations@karnipuna.com</p>
                </div>

                <div className="text-right">
                  <div className="text-sm font-bold text-zinc-900">INVOICE</div>
                  <div className="font-mono text-xs text-zinc-600 font-bold">{viewingInvoice.invoice_number}</div>
                  <div className="text-zinc-400 text-[10px] mt-1">Date: {viewingInvoice.created_date || 'Sep 2026'}</div>
                  <div className="mt-1">
                    <span
                      className={`text-[10px] px-2 py-0.5 rounded font-bold uppercase ${
                        viewingInvoice.status === 'PAID'
                          ? 'bg-emerald-100 text-emerald-800'
                          : 'bg-amber-100 text-amber-800'
                      }`}
                    >
                      {viewingInvoice.status}
                    </span>
                  </div>
                </div>
              </div>

              {/* Bill To */}
              <div className="flex justify-between items-start py-2">
                <div>
                  <div className="text-[10px] uppercase font-bold text-zinc-400 tracking-wider">Bill To Client:</div>
                  <div className="text-sm font-bold text-zinc-900 mt-0.5">{viewingInvoice.client_name}</div>
                  <div className="text-zinc-500 font-mono text-[11px]">Client ID: {viewingInvoice.client_id}</div>
                  <div className="text-zinc-500 text-[11px]">Billing Period: {viewingInvoice.billing_period}</div>
                </div>
              </div>

              {/* Line Items Table */}
              <div className="border border-zinc-200 rounded-lg overflow-hidden">
                <table className="w-full text-left text-xs">
                  <thead className="bg-zinc-50 border-b border-zinc-200 font-semibold text-zinc-700">
                    <tr>
                      <th className="py-2.5 px-3">Service Description</th>
                      <th className="py-2.5 px-2 text-right">Calls</th>
                      <th className="py-2.5 px-2 text-right">Minutes</th>
                      <th className="py-2.5 px-2 text-right">Rate / min</th>
                      <th className="py-2.5 px-3 text-right">Amount (₹)</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-zinc-100 font-mono">
                    <tr>
                      <td className="py-3 px-3 font-sans text-zinc-900">
                        <div className="font-semibold">Autonomous Telugu AI Voice Calling</div>
                        <div className="text-[10px] text-zinc-500 font-sans">
                          Metered duration from call session recordings
                        </div>
                      </td>
                      <td className="py-3 px-2 text-right">{viewingInvoice.total_calls}</td>
                      <td className="py-3 px-2 text-right font-bold">{viewingInvoice.total_minutes}m</td>
                      <td className="py-3 px-2 text-right">₹{viewingInvoice.rate_applied.toFixed(2)}</td>
                      <td className="py-3 px-3 text-right font-bold text-zinc-900">₹{viewingInvoice.usage_charge.toFixed(2)}</td>
                    </tr>
                  </tbody>
                </table>
              </div>

              {/* Summary Totals */}
              <div className="flex justify-end pt-2">
                <div className="w-64 space-y-1.5 text-xs">
                  <div className="flex justify-between text-zinc-600">
                    <span>Usage Charge:</span>
                    <span className="font-mono">₹{viewingInvoice.usage_charge.toFixed(2)}</span>
                  </div>
                  {viewingInvoice.additional_charges > 0 && (
                    <div className="flex justify-between text-zinc-600">
                      <span>Additional Charges:</span>
                      <span className="font-mono">₹{viewingInvoice.additional_charges.toFixed(2)}</span>
                    </div>
                  )}
                  {viewingInvoice.discount > 0 && (
                    <div className="flex justify-between text-emerald-600">
                      <span>Discount:</span>
                      <span className="font-mono">-₹{viewingInvoice.discount.toFixed(2)}</span>
                    </div>
                  )}
                  <div className="flex justify-between text-zinc-600">
                    <span>GST Tax (18%):</span>
                    <span className="font-mono">₹{viewingInvoice.tax.toFixed(2)}</span>
                  </div>
                  <div className="flex justify-between font-bold text-sm text-zinc-950 pt-2 border-t border-zinc-200">
                    <span>Total Payable:</span>
                    <span className="font-mono text-emerald-900">₹{viewingInvoice.final_amount.toFixed(2)}</span>
                  </div>
                </div>
              </div>

              {/* Footer Note */}
              <div className="pt-4 border-t border-zinc-100 text-[10px] text-zinc-400">
                Payment is due within 15 days of invoice date. For electronic bank transfer: Kar Nipuna Advisors Pvt Ltd, HDFC Bank, A/C: 50200084920481, IFSC: HDFC0001632.
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
