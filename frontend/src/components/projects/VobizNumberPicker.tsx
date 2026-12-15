import React, { useEffect, useState } from 'react';
import {
  Search,
  RefreshCw,
  ShoppingCart,
  CheckCircle2,
  AlertCircle,
  Wallet,
  Link2,
  Trash2,
} from 'lucide-react';
import { api } from '../../services/api';
import { ProjectItem, VobizInventoryNumber, VobizOwnedNumber } from '../../types';

export interface VobizNumberPickerProps {
  project: ProjectItem;
  onUpdated: () => Promise<void> | void;
  allowUnassign?: boolean;
  allowManualAssign?: boolean;
  maxListHeightClass?: string;
}

function formatMoney(amount: number | string | null | undefined, currency = 'INR'): string {
  if (amount === null || amount === undefined || amount === '') return '—';
  const symbol = currency === 'INR' ? '₹' : currency === 'USD' ? '$' : `${currency} `;
  return `${symbol}${amount}`;
}

export const VobizNumberPicker: React.FC<VobizNumberPickerProps> = ({
  project,
  onUpdated,
  allowUnassign = true,
  allowManualAssign = true,
  maxListHeightClass = 'max-h-[320px]',
}) => {
  const [tab, setTab] = useState<'buy' | 'owned'>('buy');
  const [country, setCountry] = useState('IN');
  const [search, setSearch] = useState('');

  const [inventory, setInventory] = useState<VobizInventoryNumber[]>([]);
  const [balance, setBalance] = useState<{ balance: number | string | null; currency: string } | null>(null);
  const [owned, setOwned] = useState<VobizOwnedNumber[]>([]);

  const [loading, setLoading] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [successMsg, setSuccessMsg] = useState<string | null>(null);
  const [confirmBuy, setConfirmBuy] = useState<VobizInventoryNumber | null>(null);
  const [confirmRelease, setConfirmRelease] = useState<VobizOwnedNumber | null>(null);
  const [manualPhone, setManualPhone] = useState(project.receiving_phone_number || '');

  useEffect(() => {
    setError(null);
    setSuccessMsg(null);
    setConfirmBuy(null);
    setConfirmRelease(null);
    setManualPhone(project.receiving_phone_number || '');
  }, [project.id, project.receiving_phone_number]);

  const loadTabData = async (activeTab = tab) => {
    setLoading(true);
    setError(null);
    try {
      if (activeTab === 'buy') {
        const res = await api.getVobizInventory({ country, search: search.trim(), per_page: 25 });
        setInventory(Array.isArray(res.items) ? res.items : []);
        setBalance(res.balance ?? null);
      } else {
        const res = await api.getVobizOwnedNumbers({ search: search.trim(), per_page: 50 });
        setOwned(Array.isArray(res.items) ? res.items : []);
      }
    } catch (e: any) {
      setError(e?.message || 'Could not load Vobiz numbers.');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadTabData(tab);
  }, [project.id, tab, country]);

  const handleConfirmPurchase = async () => {
    if (!confirmBuy) return;
    setSubmitting(true);
    setError(null);
    setSuccessMsg(null);
    try {
      const res = await api.buyProjectNumber(project.id, {
        e164: confirmBuy.e164,
        currency: confirmBuy.currency || 'INR',
      });
      setConfirmBuy(null);
      const note = res.purchase?.activation_note || 'New Vobiz numbers take ~2 minutes to activate.';
      setSuccessMsg(`Purchased ${confirmBuy.e164} and assigned to ${project.name}. ${note}`);
      await onUpdated();
    } catch (e: any) {
      setError(e?.message || 'Failed to purchase number.');
    } finally {
      setSubmitting(false);
    }
  };

  const handleAssignNumber = async (phone: string | null) => {
    setSubmitting(true);
    setError(null);
    setSuccessMsg(null);
    try {
      await api.assignProjectNumber(project.id, phone);
      setSuccessMsg(
        phone
          ? `Assigned ${phone} to ${project.name}. Outbound AI calls for this project will use ${phone}.`
          : `Cleared dedicated number from ${project.name}. Calls will use the default fallback number.`
      );
      await onUpdated();
      if (tab === 'owned') loadTabData('owned');
    } catch (e: any) {
      setError(e?.message || 'Failed to assign number.');
    } finally {
      setSubmitting(false);
    }
  };

  const handleConfirmRelease = async () => {
    if (!confirmRelease) return;
    setSubmitting(true);
    setError(null);
    setSuccessMsg(null);
    try {
      await api.releaseProjectNumber(project.id, confirmRelease.e164);
      setSuccessMsg(`Released ${confirmRelease.e164} from Vobiz. Monthly billing for this number has stopped.`);
      setConfirmRelease(null);
      await onUpdated();
      loadTabData('owned');
    } catch (e: any) {
      setError(e?.message || 'Failed to release number.');
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="space-y-3.5">
      <div className="flex flex-wrap items-center justify-between gap-2 px-3.5 py-2.5 rounded-xl bg-zinc-50 border border-zinc-200/80 text-xs">
        <div className="flex items-center gap-2">
          <span className="text-[#716a65] font-medium">Current Project Number:</span>
          {project.receiving_phone_number ? (
            <span className="font-mono font-semibold text-emerald-700 bg-emerald-50 border border-emerald-200 px-2 py-0.5 rounded-md">
              {project.receiving_phone_number}
            </span>
          ) : (
            <span className="text-zinc-500 italic">Not assigned yet</span>
          )}
        </div>
        <div className="flex items-center gap-3">
          {balance && balance.balance !== null && (
            <span className="inline-flex items-center gap-1 text-[#111113] font-medium bg-white border border-zinc-200 px-2.5 py-1 rounded-lg">
              <Wallet className="w-3.5 h-3.5 text-emerald-600" />
              Vobiz Wallet: {formatMoney(balance.balance, balance.currency)}
            </span>
          )}
          {allowUnassign && project.receiving_phone_number && (
            <button
              type="button"
              onClick={() => handleAssignNumber(null)}
              disabled={submitting}
              className="inline-flex items-center gap-1 text-[11px] text-rose-600 hover:bg-rose-50 px-2 py-1 rounded-lg border border-rose-200 cursor-pointer disabled:opacity-50"
            >
              <Trash2 className="w-3 h-3" /> Unassign
            </button>
          )}
        </div>
      </div>

      <div className="flex items-center justify-between gap-3 border-b border-zinc-200 pb-2">
        <div className="flex gap-1.5">
          <button
            type="button"
            onClick={() => setTab('buy')}
            className={`px-3 py-1.5 rounded-lg text-xs font-semibold cursor-pointer transition ${
              tab === 'buy'
                ? 'bg-zinc-900 text-white'
                : 'text-[#716a65] hover:bg-zinc-100'
            }`}
          >
            Buy New Number (Vobiz)
          </button>
          <button
            type="button"
            onClick={() => setTab('owned')}
            className={`px-3 py-1.5 rounded-lg text-xs font-semibold cursor-pointer transition ${
              tab === 'owned'
                ? 'bg-zinc-900 text-white'
                : 'text-[#716a65] hover:bg-zinc-100'
            }`}
          >
            {allowManualAssign ? 'Assign Owned / Manual' : 'Use Already-Owned Number'}
          </button>
        </div>
      </div>

      {error && (
        <div className="rounded-xl bg-rose-50 border border-rose-200 px-3.5 py-2.5 text-xs text-rose-700 flex items-center gap-2">
          <AlertCircle className="w-4 h-4 shrink-0" />
          <span>{error}</span>
        </div>
      )}

      {successMsg && (
        <div className="rounded-xl bg-emerald-50 border border-emerald-200 px-3.5 py-2.5 text-xs text-emerald-800 flex items-center gap-2">
          <CheckCircle2 className="w-4 h-4 shrink-0 text-emerald-600" />
          <span>{successMsg}</span>
        </div>
      )}

      {confirmBuy && (
        <div className="rounded-xl bg-amber-50 border border-amber-300 p-3.5 text-xs space-y-2.5">
          <div className="font-semibold text-amber-950">
            Confirm purchase of <span className="font-mono">{confirmBuy.e164}</span> for {project.name}
          </div>
          <p className="text-amber-900">
            Buying immediately reserves this number via Vobiz (
            <b>{formatMoney(confirmBuy.setup_fee, confirmBuy.currency)} setup</b> +{' '}
            <b>{formatMoney(confirmBuy.monthly_fee, confirmBuy.currency)}/mo</b>) and assigns it to {project.name}.
          </p>
          <div className="flex items-center justify-end gap-2">
            <button
              type="button"
              onClick={() => setConfirmBuy(null)}
              disabled={submitting}
              className="px-3 py-1.5 rounded-lg border border-amber-300 bg-white text-zinc-800 font-medium cursor-pointer"
            >
              Cancel
            </button>
            <button
              type="button"
              onClick={handleConfirmPurchase}
              disabled={submitting}
              className="px-3.5 py-1.5 rounded-lg bg-zinc-900 text-white font-semibold flex items-center gap-1.5 cursor-pointer disabled:opacity-50"
            >
              {submitting && <RefreshCw className="w-3.5 h-3.5 animate-spin" />}
              <span>Confirm Buy & Assign</span>
            </button>
          </div>
        </div>
      )}

      {confirmRelease && (
        <div className="rounded-xl bg-rose-50 border border-rose-300 p-3.5 text-xs space-y-2.5">
          <div className="font-semibold text-rose-950">
            Permanently release <span className="font-mono">{confirmRelease.e164}</span> from Vobiz?
          </div>
          <p className="text-rose-900">
            Releasing returns this number to Vobiz inventory and stops future monthly charges. You cannot undo this action.
          </p>
          <div className="flex items-center justify-end gap-2">
            <button
              type="button"
              onClick={() => setConfirmRelease(null)}
              disabled={submitting}
              className="px-3 py-1.5 rounded-lg border border-rose-300 bg-white text-zinc-800 font-medium cursor-pointer"
            >
              Cancel
            </button>
            <button
              type="button"
              onClick={handleConfirmRelease}
              disabled={submitting}
              className="px-3.5 py-1.5 rounded-lg bg-rose-600 text-white font-semibold flex items-center gap-1.5 cursor-pointer disabled:opacity-50"
            >
              {submitting && <RefreshCw className="w-3.5 h-3.5 animate-spin" />}
              <span>Yes, Release Number</span>
            </button>
          </div>
        </div>
      )}

      <form
        onSubmit={(e) => {
          e.preventDefault();
          loadTabData(tab);
        }}
        className="flex flex-wrap items-center gap-2"
      >
        {tab === 'buy' && (
          <select
            value={country}
            onChange={(e) => setCountry(e.target.value)}
            className="rounded-lg border border-zinc-200 px-2.5 py-1.5 text-xs bg-white text-[#111113]"
          >
            <option value="IN">India (+91)</option>
            <option value="US">United States (+1)</option>
            <option value="GB">United Kingdom (+44)</option>
            <option value="AE">UAE (+971)</option>
            <option value="SG">Singapore (+65)</option>
          </select>
        )}
        <div className="relative flex-1 min-w-[200px]">
          <Search className="w-3.5 h-3.5 text-zinc-400 absolute left-2.5 top-1/2 -translate-y-1/2" />
          <input
            type="text"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder={
              tab === 'buy'
                ? 'Search prefix or state (e.g. +9180, Gujarat)...'
                : 'Search owned numbers...'
            }
            className="w-full rounded-lg border border-zinc-200 pl-8 pr-3 py-1.5 text-xs focus:outline-none focus:border-zinc-400"
          />
        </div>
        <button
          type="submit"
          disabled={loading}
          className="px-3 py-1.5 rounded-lg border border-zinc-200 text-xs font-medium hover:bg-zinc-50 flex items-center gap-1.5 cursor-pointer disabled:opacity-50"
        >
          <RefreshCw className={`w-3.5 h-3.5 ${loading ? 'animate-spin' : ''}`} />
          Search
        </button>
      </form>

      <div className={`overflow-y-auto min-h-[200px] ${maxListHeightClass} border border-zinc-200 rounded-xl divide-y divide-zinc-100 bg-white`}>
        {loading ? (
          <div className="p-8 text-center text-xs text-zinc-500">Loading Vobiz numbers...</div>
        ) : tab === 'buy' ? (
          inventory.length === 0 ? (
            <div className="p-8 text-center text-xs text-zinc-500">
              No available numbers matched your search in Vobiz inventory.
            </div>
          ) : (
            inventory.map((num) => (
              <div
                key={num.id || num.e164}
                className="px-3.5 py-2.5 flex items-center justify-between gap-3 hover:bg-zinc-50/80 text-xs"
              >
                <div>
                  <div className="font-mono font-semibold text-[#111113] flex items-center gap-2">
                    <span>{num.e164}</span>
                    <span className="text-[10px] font-sans font-medium px-1.5 py-0.5 rounded bg-emerald-50 text-emerald-700 border border-emerald-200/70">
                      Voice
                    </span>
                  </div>
                  <div className="text-[11px] text-[#716a65] mt-0.5">
                    {num.region ? `${num.region} · ` : ''}
                    {num.country}
                  </div>
                </div>
                <div className="flex items-center gap-3 shrink-0">
                  <div className="text-right">
                    <div className="font-semibold text-[#111113]">
                      {formatMoney(num.monthly_fee, num.currency)}/mo
                    </div>
                    <div className="text-[10px] text-[#716a65]">
                      +{formatMoney(num.setup_fee, num.currency)} setup
                    </div>
                  </div>
                  <button
                    type="button"
                    onClick={() => setConfirmBuy(num)}
                    disabled={submitting}
                    className="px-3 py-1.5 rounded-lg bg-zinc-900 text-white font-semibold text-[11px] hover:bg-zinc-800 flex items-center gap-1 cursor-pointer disabled:opacity-50"
                  >
                    <ShoppingCart className="w-3 h-3" /> Buy
                  </button>
                </div>
              </div>
            ))
          )
        ) : owned.length === 0 ? (
          <div className="p-8 text-center text-xs text-zinc-500">
            No owned numbers found on this Vobiz account yet. Buy one from the first tab.
          </div>
        ) : (
          owned.map((num) => {
            const isThisProject = num.assigned_project_id === project.id;
            const disabledAssign = Boolean(num.assigned_elsewhere) || submitting;
            return (
              <div
                key={num.id || num.e164}
                className="px-3.5 py-2.5 flex items-center justify-between gap-3 hover:bg-zinc-50/80 text-xs"
              >
                <div>
                  <div className="font-mono font-semibold text-[#111113]">{num.e164}</div>
                  <div className="text-[11px] text-[#716a65] mt-0.5">
                    {num.region ? `${num.region} · ` : ''}
                    {num.status}
                  </div>
                </div>
                <div className="flex items-center gap-2 shrink-0">
                  {isThisProject ? (
                    <span className="px-2.5 py-1 rounded-lg bg-emerald-50 text-emerald-700 border border-emerald-200 text-[11px] font-semibold">
                      Assigned here
                    </span>
                  ) : num.assigned_project_name ? (
                    <span className="text-[11px] text-amber-700 bg-amber-50 border border-amber-200 px-2 py-0.5 rounded-md">
                      In use: {num.assigned_project_name}
                    </span>
                  ) : num.assigned_elsewhere ? (
                    <span className="text-[11px] text-zinc-500 bg-zinc-100 border border-zinc-200 px-2 py-0.5 rounded-md">
                      In use (other workspace)
                    </span>
                  ) : (
                    <>
                      <button
                        type="button"
                        onClick={() => handleAssignNumber(num.e164)}
                        disabled={disabledAssign}
                        className="px-3 py-1.5 rounded-lg bg-zinc-900 text-white font-semibold text-[11px] hover:bg-zinc-800 flex items-center gap-1 cursor-pointer disabled:opacity-50"
                      >
                        <Link2 className="w-3 h-3" /> Assign
                      </button>
                      {allowUnassign && (
                        <button
                          type="button"
                          onClick={() => setConfirmRelease(num)}
                          disabled={submitting}
                          className="px-2.5 py-1.5 rounded-lg border border-rose-200 text-rose-600 hover:bg-rose-50 font-medium text-[11px] flex items-center gap-1 cursor-pointer disabled:opacity-50"
                          title="Release this unused number back to Vobiz"
                        >
                          <Trash2 className="w-3 h-3" /> Release
                        </button>
                      )}
                    </>
                  )}
                </div>
              </div>
            );
          })
        )}
      </div>

      {allowManualAssign && tab === 'owned' && (
        <div className="pt-1 border-t border-zinc-200 flex flex-wrap items-center gap-2 text-xs">
          <span className="text-[#716a65] font-medium">Or assign existing E.164:</span>
          <input
            type="text"
            value={manualPhone}
            onChange={(e) => setManualPhone(e.target.value)}
            placeholder="+918064273375"
            className="flex-1 min-w-[160px] rounded-lg border border-zinc-200 px-2.5 py-1.5 text-xs font-mono"
          />
          <button
            type="button"
            onClick={() => handleAssignNumber(manualPhone.trim() || null)}
            disabled={submitting || !manualPhone.trim()}
            className="px-3 py-1.5 rounded-lg bg-zinc-900 text-white font-semibold text-xs hover:bg-zinc-800 cursor-pointer disabled:opacity-50"
          >
            Save Number
          </button>
        </div>
      )}
    </div>
  );
};
