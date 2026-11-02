import React, { useEffect, useRef, useState } from 'react';
import {
  ArrowUpCircle,
  AlertCircle,
  X,
  Sparkles,
  Building,
  User,
  Phone,
  Mail,
  MapPin,
  Send,
  Lock,
  CheckCircle2,
  Clock,
} from 'lucide-react';
import { api } from '../../services/api';
import {
  getAuthUser,
  isPayAsYouGoClient,
  isSubscriptionClient,
  needsSubscriptionAccessGate,
  updateAuthUser,
} from '../../services/authContext';

const PLANS = [
  {
    key: 'starter',
    name: 'Starter',
    amount: '₹1,999 / month',
    minutes: '250 min',
    blurb: 'Solo owner · core calling',
  },
  {
    key: 'growth',
    name: 'Growth',
    amount: '₹7,999 / month',
    minutes: '1,000 min',
    blurb: 'Team seats · WhatsApp',
  },
  {
    key: 'business',
    name: 'Business',
    amount: '₹19,999 / month',
    minutes: '2,500 min',
    blurb: 'Unlimited projects · bulk calling',
  },
  {
    key: 'custom',
    name: 'Custom (Pay as you go)',
    amount: 'Pay as you go',
    minutes: 'Unlimited min',
    blurb: 'Flexible enterprise usage · custom billing',
  },
] as const;

type PlanKey = 'starter' | 'growth' | 'business' | 'custom';
type PlanLifecycle = 'active' | 'expired' | 'setup';

const PLAN_RANK: Record<PlanKey, number> = {
  starter: 1,
  growth: 2,
  business: 3,
  custom: 4,
};

function normalizePlanKey(raw?: string | null): PlanKey {
  const t = (raw || '').toLowerCase();
  if (t.includes('custom') || t.includes('payg') || t.includes('pay as you')) return 'custom';
  if (t.includes('starter') || t.includes('basic')) return 'starter';
  if (t.includes('business') || t.includes('enterprise')) return 'business';
  return 'growth';
}

function planMeta(key: PlanKey) {
  return PLANS.find((p) => p.key === key) || PLANS[1];
}

/** While active: only higher tiers. Expired / first-time setup: any plan. */
function isPlanSelectable(
  plan: PlanKey,
  current: PlanKey,
  lifecycle: PlanLifecycle,
  firstTime: boolean
): boolean {
  if (firstTime || lifecycle !== 'active') return true;
  if (current === 'custom') return plan !== 'custom';
  return PLAN_RANK[plan] > PLAN_RANK[current];
}

function firstAllowedUpgrade(current: PlanKey): PlanKey | null {
  if (current === 'custom') return 'business';
  return PLANS.map((p) => p.key).find((k) => PLAN_RANK[k] > PLAN_RANK[current]) || null;
}

function upgradeHint(current: PlanKey): string {
  if (current === 'starter') return 'Upgrade to Growth, Business, or Custom while Starter is active.';
  if (current === 'growth') return 'Upgrade to Business or Custom while Growth is active. Starter is locked until Growth expires.';
  if (current === 'business') return 'Upgrade to Custom (Pay as you go) while Business is active. Starter and Growth are locked until Business expires.';
  return 'You are on Custom (Pay as you go). You can switch to any subscription plan below.';
}

interface UpgradePlanModalProps {
  open: boolean;
  onClose: () => void;
  /** submitted=true only after the in-modal form is posted (subscribed / renew). */
  onUpdated?: (planTier: string, meta?: { submitted?: boolean }) => void;
}

export const UpgradePlanModal: React.FC<UpgradePlanModalProps> = ({
  open,
  onClose,
  onUpdated,
}) => {
  const authUser = getAuthUser();
  const isFirstTime = needsSubscriptionAccessGate(authUser);

  const [selected, setSelected] = useState<PlanKey>(normalizePlanKey(authUser?.plan_tier));
  /** Plan currently on the account (does not change when user picks another card). */
  const [currentPlan, setCurrentPlan] = useState<PlanKey>(normalizePlanKey(authUser?.plan_tier));
  /** active = live 30-day window; expired = calling window ended; setup = not activated yet */
  const [planLifecycle, setPlanLifecycle] = useState<PlanLifecycle>('setup');
  const [showForm, setShowForm] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [pendingLocked, setPendingLocked] = useState(false);
  const [pendingPlan, setPendingPlan] = useState<PlanKey | null>(null);
  const [pendingPlanName, setPendingPlanName] = useState<string>('');
  const [isRejected, setIsRejected] = useState(false);
  const [rejectReason, setRejectReason] = useState<string | null>(null);

  const [accountType, setAccountType] = useState<'COMPANY' | 'INDIVIDUAL'>('COMPANY');
  const [companyName, setCompanyName] = useState('');
  const [contactName, setContactName] = useState('');
  const [mobileNumber, setMobileNumber] = useState('');
  const [emailAddress, setEmailAddress] = useState('');
  const [companyAddress, setCompanyAddress] = useState('');

  // Only re-init when the modal opens — not when plan_tier changes after Confirm
  const wasOpen = useRef(false);
  useEffect(() => {
    if (!open) {
      wasOpen.current = false;
      return;
    }
    if (wasOpen.current) return;
    wasOpen.current = true;

    const user = getAuthUser();
    setError(null);
    setLoading(false);
    setShowForm(false);
    setPendingLocked(false);
    setPendingPlan(null);
    setPendingPlanName('');
    setIsRejected(false);
    setRejectReason(null);
    const fromUser = normalizePlanKey(user?.plan_tier);
    setCurrentPlan(fromUser);
    const expired =
      user?.subscription_expired === true ||
      String(user?.subscription_status || '').toUpperCase() === 'EXPIRED';
    const approved = user?.is_access_approved === true;
    const gated = needsSubscriptionAccessGate(user);
    const life: PlanLifecycle = gated ? 'setup' : expired ? 'expired' : approved ? 'active' : 'setup';
    setPlanLifecycle(life);
    // Active: pre-select first higher tier (Growth→Business, Starter→Growth)
    if (!gated && life === 'active') {
      setSelected(firstAllowedUpgrade(fromUser) || fromUser);
    } else {
      setSelected(fromUser);
    }
    setAccountType('COMPANY');
    setCompanyName(user?.organization_name || '');
    setContactName(user?.name || '');
    setMobileNumber(user?.phone || '');
    setEmailAddress(user?.email || '');
    setCompanyAddress('');

    void (async () => {
      try {
        const status = await api.getMyEnquiryStatus();
        const enq = status.enquiry;
        // Authoritative live plan on the account (org), not a draft preference
        const livePlan = normalizePlanKey(
          status.plan_tier || getAuthUser()?.plan_tier
        );
        setCurrentPlan(livePlan);

        const st = (enq?.status || '').toUpperCase();
        const userStatus = String(getAuthUser()?.subscription_status || '').toUpperCase();
        const isPending = (st === 'PENDING' || st === 'UNDER_REVIEW');

        const enqRejected = !isPending && (st === 'REJECTED' || userStatus === 'REJECTED');
        setIsRejected(enqRejected);
        if (enqRejected && enq?.admin_notes) {
          setRejectReason(enq.admin_notes);
        } else {
          setRejectReason(null);
        }

        const reqPlanKey = normalizePlanKey(enq?.selected_plan || livePlan);
        const reqPlanMeta = planMeta(reqPlanKey);

        const locked =
          Boolean(enq?.mobile_number && enq.mobile_number.trim()) && isPending;
        if (locked) {
          setPendingLocked(true);
          setPendingPlan(reqPlanKey);
          setPendingPlanName(enq?.selected_plan || reqPlanMeta.name);
          setSelected(reqPlanKey);
          return;
        } else {
          setPendingLocked(false);
          setPendingPlan(null);
          setPendingPlanName('');
        }
        let nextLife: PlanLifecycle | null = null;
        if (st === 'PLAN_EXPIRED' || st === 'EXPIRED' || status.subscription_expired) {
          nextLife = 'expired';
          setPlanLifecycle('expired');
        } else if (status.is_access_approved || st === 'ACTIVATE') {
          nextLife = 'active';
          setPlanLifecycle((prev) => (prev === 'expired' ? 'expired' : 'active'));
        }
        const effectiveLife =
          nextLife === 'expired'
            ? 'expired'
            : nextLife === 'active'
              ? 'active'
              : life;
        if (!needsSubscriptionAccessGate(getAuthUser()) && effectiveLife === 'active') {
          setSelected(firstAllowedUpgrade(livePlan) || livePlan);
        } else {
          setSelected(livePlan);
        }
        if (!enq) return;
        if (enq.account_type === 'INDIVIDUAL' || enq.account_type === 'COMPANY') {
          setAccountType(enq.account_type);
        }
        if (enq.company_name) setCompanyName(enq.company_name);
        if (enq.contact_name) setContactName(enq.contact_name);
        if (enq.mobile_number) setMobileNumber(enq.mobile_number);
        if (enq.email_address) setEmailAddress(enq.email_address);
        if (enq.company_address) setCompanyAddress(enq.company_address);
      } catch {
        /* ignore — form still works with auth defaults */
      }
    })();
  }, [open]);

  if (!open) return null;

  const chosen = planMeta(selected);
  const currentMeta = planMeta(currentPlan);
  const selectedAllowed = isPlanSelectable(selected, currentPlan, planLifecycle, isFirstTime);
  const hasUpgradePath =
    isFirstTime || planLifecycle !== 'active' || firstAllowedUpgrade(currentPlan) !== null;
  const canProceed = !pendingLocked && selectedAllowed && hasUpgradePath;

  const blockedReason = (plan: PlanKey): string | null => {
    if (isFirstTime || planLifecycle !== 'active') return null;
    if (plan === currentPlan) {
      return `Your ${planMeta(plan).name} plan is already active.`;
    }
    if (PLAN_RANK[plan] < PLAN_RANK[currentPlan]) {
      return `Downgrade to ${planMeta(plan).name} is locked while ${currentMeta.name} is active. Available again after expiry.`;
    }
    return null;
  };

  const applyPlanLocally = () => {
    localStorage.setItem('selected_subscription_plan', selected);
    localStorage.setItem('selected_subscription_price', chosen.amount);
    // First-time only: reflect the preferred plan on the access form.
    // Active accounts keep their live plan_tier until admin Activate (CRM data untouched).
    if (isFirstTime) {
      const current = getAuthUser();
      if (current) {
        updateAuthUser({ ...current, plan_tier: selected.toUpperCase() });
      }
    }
  };

  const handleConfirmPlan = async () => {
    if (pendingLocked) return;
    if (!hasUpgradePath) {
      setError(upgradeHint(currentPlan));
      return;
    }
    if (!selectedAllowed) {
      setError(blockedReason(selected) || upgradeHint(currentPlan));
      return;
    }
    setError(null);
    applyPlanLocally();

    // First-time / unsubmitted (gated): only change the plan and return to the
    // CRM access form — do NOT open the in-modal submission form.
    if (isFirstTime) {
      setLoading(true);
      try {
        try {
          await api.changeMySubscriptionPlan({ plan_tier: selected });
        } catch (err: any) {
          const msg = String(err?.message || '');
          if (msg.toLowerCase().includes('already pending')) {
            setPendingLocked(true);
            setError(msg);
            return;
          }
          // Incomplete shell — local plan still drives the CRM form
        }
        onUpdated?.(selected.toUpperCase(), { submitted: false });
        onClose();
      } finally {
        setLoading(false);
      }
      return;
    }

    // Subscribed / active / expired: show the upgrade form immediately (one click)
    setShowForm(true);
  };

  const validatePhone = (p: string) => /^[0-9+() -]{7,16}$/.test(p.trim());
  const validateEmail = (e: string) => /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(e.trim());

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);

    if (!selectedAllowed) {
      setError(blockedReason(selected) || upgradeHint(currentPlan));
      return;
    }

    if (accountType === 'COMPANY') {
      if (!companyName.trim()) {
        setError('Company name is required.');
        return;
      }
      if (!contactName.trim()) {
        setError('Authorized signatory name is required.');
        return;
      }
      if (!companyAddress.trim()) {
        setError('Business address is required.');
        return;
      }
    } else {
      if (!contactName.trim()) {
        setError('Full name is required.');
        return;
      }
      if (!companyAddress.trim()) {
        setError('Address is required.');
        return;
      }
    }
    if (!mobileNumber.trim() || !validatePhone(mobileNumber)) {
      setError('Please provide a valid mobile number.');
      return;
    }
    if (!emailAddress.trim() || !validateEmail(emailAddress)) {
      setError('Please provide a valid email address.');
      return;
    }

    setLoading(true);
    try {
      await api.submitEnquiry({
        account_type: accountType,
        company_name: accountType === 'COMPANY' ? companyName.trim() : undefined,
        contact_name: contactName.trim(),
        mobile_number: mobileNumber.trim(),
        email_address: emailAddress.trim(),
        company_address: companyAddress.trim(),
        selected_plan: chosen.name,
        plan_tier: selected,
        subscription_amount: chosen.amount,
        billing_period: 'Monthly',
      });

      applyPlanLocally();
      setShowForm(false);
      setPendingLocked(true);
      setPendingPlan(selected);
      setPendingPlanName(chosen.name);
      setIsRejected(false);
      setRejectReason(null);
      onUpdated?.(selected.toUpperCase(), { submitted: true });
      onClose();
    } catch (err: any) {
      setError(err?.message || 'Could not submit plan change. Try again.');
    } finally {
      setLoading(false);
    }
  };

  const isPlanLocked = (planKey: PlanKey): boolean => {
    if (isFirstTime || planLifecycle !== 'active') return false;
    if (currentPlan === 'custom') return false;
    return PLAN_RANK[planKey] < PLAN_RANK[currentPlan];
  };

  const visiblePlans = PLANS.filter((plan) => !isPlanLocked(plan.key));

  return (
    <div className="fixed inset-0 z-[60] bg-black/60 backdrop-blur-xs flex items-center justify-center p-4 overflow-y-auto">
      <div className="w-full max-w-lg bg-white rounded-2xl border border-zinc-200 shadow-2xl p-6 relative my-8 text-zinc-900">
        <button
          type="button"
          onClick={onClose}
          className="absolute top-5 right-5 p-1 text-zinc-400 hover:text-zinc-600 rounded-lg hover:bg-zinc-100 transition"
          aria-label="Close"
        >
          <X className="w-5 h-5" />
        </button>

        <div className="space-y-4">
          <div>
            <div className="flex items-center gap-2 mb-1">
              <Sparkles className="w-4 h-4 text-emerald-600" />
              <h2 className="text-lg font-black text-zinc-900 tracking-tight">
                {isFirstTime ? 'Change selected plan' : 'Upgrade plan'}
              </h2>
            </div>
            <p className="text-xs text-zinc-500">
              {isFirstTime
                ? 'Pick a different plan, then Confirm — you will return to the access request form with that plan selected.'
                : planLifecycle === 'expired'
                  ? 'Your plan has expired. You can renew any of the plans below.'
                  : upgradeHint(currentPlan)}
            </p>
          </div>

          {!isFirstTime && (
            <div
              className={`p-3 rounded-xl border text-xs flex items-start gap-2.5 ${
                planLifecycle === 'expired'
                  ? 'bg-rose-50 border-rose-200 text-rose-900'
                  : planLifecycle === 'active'
                    ? 'bg-emerald-50 border-emerald-200 text-emerald-950'
                    : 'bg-zinc-50 border-zinc-200 text-zinc-800'
              }`}
            >
              {planLifecycle === 'expired' ? (
                <Clock className="w-4 h-4 text-rose-600 shrink-0 mt-0.5" />
              ) : (
                <CheckCircle2 className="w-4 h-4 text-emerald-600 shrink-0 mt-0.5" />
              )}
              <div>
                <div className="font-bold">
                  Current plan: {currentMeta.name}
                  <span
                    className={`ml-2 inline-flex items-center px-1.5 py-0.5 rounded text-[10px] font-semibold uppercase tracking-wide ${
                      planLifecycle === 'expired'
                        ? 'bg-rose-100 text-rose-800'
                        : 'bg-emerald-100 text-emerald-800'
                    }`}
                  >
                    {planLifecycle === 'expired' ? 'Expired' : 'Active'}
                  </span>
                </div>
                <div className="text-[11px] mt-0.5 opacity-80">
                  {currentMeta.amount}
                  {planLifecycle === 'active'
                    ? currentPlan === 'business'
                      ? ' · Highest tier — change plans after expiry'
                      : currentPlan === 'growth'
                        ? ' · Upgrade path: Business only'
                        : ' · Upgrade path: Growth or Business'
                    : ' · All plans available to renew'}
                </div>
              </div>
            </div>
          )}

          {pendingLocked && (
            <div className="p-3.5 rounded-xl bg-amber-50 border border-amber-200 text-amber-900 text-xs flex items-start gap-3">
              <Clock className="w-4 h-4 text-amber-600 shrink-0 mt-0.5" />
              <div className="space-y-0.5">
                <div className="font-bold text-amber-950">Upgrade request awaiting approval</div>
                <p className="text-[11px] text-amber-800 leading-relaxed">
                  You have already requested to switch to the <strong>{pendingPlanName || planMeta(pendingPlan || selected).name}</strong> plan.
                  It is currently waiting for administrator approval.
                  Your active {currentMeta.name} plan remains in effect in the meantime.
                </p>
              </div>
            </div>
          )}

          {isRejected && !pendingLocked && (
            <div className="p-3.5 rounded-xl bg-rose-50 border border-rose-200 text-rose-900 text-xs flex items-start gap-3">
              <AlertCircle className="w-4 h-4 text-rose-600 shrink-0 mt-0.5" />
              <div className="space-y-0.5">
                <div className="font-bold text-rose-950">Previous upgrade request declined</div>
                <p className="text-[11px] text-rose-800 leading-relaxed">
                  {rejectReason || 'Your previous upgrade request was declined by the administrator. You can select a plan below and submit a new request.'}
                </p>
              </div>
            </div>
          )}

          {error && (
            <div className="p-3 rounded-xl bg-red-50 border border-red-200 text-red-700 text-xs flex items-center gap-2">
              <AlertCircle className="w-4 h-4 shrink-0" />
              <span>{error}</span>
            </div>
          )}

          <div className="space-y-2">
            {visiblePlans.map((plan) => {
              const isSelected = selected === plan.key;
              const isCurrent = !isFirstTime && plan.key === currentPlan;
              const isRequestedPending = pendingLocked && (pendingPlan ? plan.key === pendingPlan : isSelected);
              const allowed = isPlanSelectable(plan.key, currentPlan, planLifecycle, isFirstTime);
              const locked = !allowed;
              const reason = blockedReason(plan.key);
              return (
                <button
                  key={plan.key}
                  type="button"
                  disabled={pendingLocked || locked || (showForm && loading)}
                  onClick={() => {
                    if (pendingLocked) return;
                    if (locked) {
                      setError(reason || upgradeHint(currentPlan));
                      return;
                    }
                    setError(null);
                    setSelected(plan.key);
                    if (showForm) {
                      localStorage.setItem('selected_subscription_plan', plan.key);
                      localStorage.setItem('selected_subscription_price', plan.amount);
                    }
                  }}
                  className={`w-full text-left p-3.5 rounded-xl border transition cursor-pointer ${
                    isRequestedPending
                      ? 'border-amber-400 bg-amber-50/70 ring-1 ring-amber-400'
                      : locked
                        ? isCurrent
                          ? 'border-emerald-300 bg-emerald-50/40 opacity-90 cursor-not-allowed'
                          : 'border-zinc-200 bg-zinc-100/80 opacity-60 cursor-not-allowed'
                        : isSelected
                          ? 'border-emerald-500 bg-emerald-50/70 ring-1 ring-emerald-500/40'
                          : 'border-zinc-200 bg-zinc-50 hover:border-zinc-300'
                  }`}
                >
                  <div className="flex items-start justify-between gap-3">
                    <div>
                      <div className="text-sm font-bold text-zinc-900 flex items-center gap-2 flex-wrap">
                        {plan.name}
                        {isCurrent && (
                          <span
                            className={`text-[10px] font-semibold uppercase px-1.5 py-0.5 rounded ${
                              planLifecycle === 'expired'
                                ? 'bg-rose-100 text-rose-700'
                                : 'bg-emerald-100 text-emerald-700'
                            }`}
                          >
                            {planLifecycle === 'expired' ? 'Expired' : 'Active'}
                          </span>
                        )}
                        {isRequestedPending && (
                          <span className="text-[10px] font-bold uppercase px-1.5 py-0.5 rounded bg-amber-100 text-amber-800 border border-amber-300 flex items-center gap-1">
                            <Clock className="w-3 h-3 text-amber-600" />
                            Awaiting Approval
                          </span>
                        )}
                        {locked && !isCurrent && planLifecycle === 'active' && !isRequestedPending && (
                          <span className="text-[10px] font-semibold uppercase px-1.5 py-0.5 rounded bg-zinc-200 text-zinc-600">
                            Locked
                          </span>
                        )}
                      </div>
                      <div className="text-[11px] text-zinc-500 mt-0.5">
                        {isRequestedPending
                          ? 'Request submitted · Awaiting administrator approval'
                          : locked && reason
                            ? reason
                            : plan.blurb}
                      </div>
                    </div>
                    <div className="text-right shrink-0">
                      <div className="text-xs font-bold text-emerald-700">{plan.amount}</div>
                      <div className="text-[10px] text-zinc-500">{plan.minutes}</div>
                    </div>
                  </div>
                </button>
              );
            })}
          </div>

          {pendingLocked ? (
            <button
              type="button"
              disabled
              className="w-full py-2.5 bg-zinc-100 border border-zinc-200 text-zinc-500 text-xs font-bold rounded-xl transition flex items-center justify-center gap-2 cursor-not-allowed shadow-none"
            >
              <Clock className="w-3.5 h-3.5 text-amber-600" />
              <span>{pendingPlanName || planMeta(pendingPlan || selected).name} request awaiting approval</span>
            </button>
          ) : !showForm ? (
            <button
              type="button"
              disabled={loading || !canProceed}
              onClick={() => void handleConfirmPlan()}
              className="w-full py-2.5 bg-zinc-950 hover:bg-zinc-800 disabled:opacity-60 text-white text-xs font-bold rounded-xl transition flex items-center justify-center gap-2 cursor-pointer shadow-md"
            >
              <ArrowUpCircle className="w-3.5 h-3.5" />
              <span>
                {loading
                  ? 'Updating…'
                  : !hasUpgradePath
                    ? 'Available after plan expires'
                    : !selectedAllowed
                      ? 'Select an upgrade plan'
                      : planLifecycle === 'expired' && selected === currentPlan
                        ? 'Confirm renewal'
                        : isRejected
                          ? 'Resubmit plan request'
                          : planLifecycle === 'active'
                            ? 'Confirm upgrade'
                            : 'Confirm plan change'}
              </span>
            </button>
          ) : (
            <form onSubmit={handleSubmit} className="space-y-3.5 border-t border-zinc-100 pt-4">
              <div>
                <h3 className="text-sm font-bold text-zinc-900">Submit upgrade request</h3>
                <p className="text-[11px] text-zinc-500 mt-0.5">
                  Confirm your details for <strong>{chosen.name}</strong> ({chosen.amount}).
                </p>
              </div>

              <div>
                <label className="block text-[10px] font-bold text-zinc-600 uppercase tracking-wider mb-1.5">
                  Account type
                </label>
                <div className="grid grid-cols-2 gap-2 p-1 bg-zinc-100 rounded-xl">
                  <button
                    type="button"
                    onClick={() => setAccountType('COMPANY')}
                    className={`py-2 text-xs font-bold rounded-lg transition cursor-pointer ${
                      accountType === 'COMPANY'
                        ? 'bg-white text-zinc-950 shadow-xs'
                        : 'text-zinc-600 hover:text-zinc-900'
                    }`}
                  >
                    Company
                  </button>
                  <button
                    type="button"
                    onClick={() => setAccountType('INDIVIDUAL')}
                    className={`py-2 text-xs font-bold rounded-lg transition cursor-pointer ${
                      accountType === 'INDIVIDUAL'
                        ? 'bg-white text-zinc-950 shadow-xs'
                        : 'text-zinc-600 hover:text-zinc-900'
                    }`}
                  >
                    Individual
                  </button>
                </div>
              </div>

              {accountType === 'COMPANY' ? (
                <div className="space-y-3">
                  <div>
                    <label className="block text-xs font-semibold text-zinc-700 mb-1">
                      Company name <span className="text-red-500">*</span>
                    </label>
                    <div className="relative">
                      <Building className="w-4 h-4 text-zinc-400 absolute left-3 top-1/2 -translate-y-1/2" />
                      <input
                        type="text"
                        required
                        value={companyName}
                        onChange={(e) => setCompanyName(e.target.value)}
                        className="w-full pl-9 pr-3 py-2 bg-zinc-50 border border-zinc-200 rounded-xl text-xs text-zinc-900 focus:outline-none focus:ring-1 focus:ring-zinc-900"
                      />
                    </div>
                  </div>
                  <div>
                    <label className="block text-xs font-semibold text-zinc-700 mb-1">
                      Authorized signatory <span className="text-red-500">*</span>
                    </label>
                    <div className="relative">
                      <User className="w-4 h-4 text-zinc-400 absolute left-3 top-1/2 -translate-y-1/2" />
                      <input
                        type="text"
                        required
                        value={contactName}
                        onChange={(e) => setContactName(e.target.value)}
                        className="w-full pl-9 pr-3 py-2 bg-zinc-50 border border-zinc-200 rounded-xl text-xs text-zinc-900 focus:outline-none focus:ring-1 focus:ring-zinc-900"
                      />
                    </div>
                  </div>
                </div>
              ) : (
                <div>
                  <label className="block text-xs font-semibold text-zinc-700 mb-1">
                    Full name <span className="text-red-500">*</span>
                  </label>
                  <div className="relative">
                    <User className="w-4 h-4 text-zinc-400 absolute left-3 top-1/2 -translate-y-1/2" />
                    <input
                      type="text"
                      required
                      value={contactName}
                      onChange={(e) => setContactName(e.target.value)}
                      className="w-full pl-9 pr-3 py-2 bg-zinc-50 border border-zinc-200 rounded-xl text-xs text-zinc-900 focus:outline-none focus:ring-1 focus:ring-zinc-900"
                    />
                  </div>
                </div>
              )}

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <div>
                  <label className="block text-xs font-semibold text-zinc-700 mb-1">
                    Mobile number <span className="text-red-500">*</span>
                  </label>
                  <div className="relative">
                    <Phone className="w-4 h-4 text-zinc-400 absolute left-3 top-1/2 -translate-y-1/2" />
                    <input
                      type="tel"
                      required
                      value={mobileNumber}
                      onChange={(e) => setMobileNumber(e.target.value)}
                      placeholder="+91 …"
                      className="w-full pl-9 pr-3 py-2 bg-zinc-50 border border-zinc-200 rounded-xl text-xs text-zinc-900 focus:outline-none focus:ring-1 focus:ring-zinc-900"
                    />
                  </div>
                </div>
                <div>
                  <label className="block text-xs font-semibold text-zinc-700 mb-1">
                    Email address <span className="text-red-500">*</span>
                  </label>
                  <div className="relative">
                    <Mail className="w-4 h-4 text-zinc-400 absolute left-3 top-1/2 -translate-y-1/2" />
                    <input
                      type="email"
                      required
                      value={emailAddress}
                      onChange={(e) => setEmailAddress(e.target.value)}
                      className="w-full pl-9 pr-3 py-2 bg-zinc-50 border border-zinc-200 rounded-xl text-xs text-zinc-900 focus:outline-none focus:ring-1 focus:ring-zinc-900"
                    />
                  </div>
                </div>
              </div>

              <div>
                <label className="block text-xs font-semibold text-zinc-700 mb-1">
                  {accountType === 'COMPANY' ? 'Business address' : 'Address'}{' '}
                  <span className="text-red-500">*</span>
                </label>
                <div className="relative">
                  <MapPin className="w-4 h-4 text-zinc-400 absolute left-3 top-3" />
                  <textarea
                    required
                    rows={2}
                    value={companyAddress}
                    onChange={(e) => setCompanyAddress(e.target.value)}
                    placeholder="Street, city, state, postal code"
                    className="w-full pl-9 pr-3 py-2 bg-zinc-50 border border-zinc-200 rounded-xl text-xs text-zinc-900 focus:outline-none focus:ring-1 focus:ring-zinc-900"
                  />
                </div>
              </div>

              <div className="p-3 bg-zinc-50 border border-zinc-200/90 rounded-xl">
                <div className="flex items-center gap-1.5 text-[10px] font-bold text-zinc-600 uppercase tracking-wider mb-2">
                  <Lock className="w-3.5 h-3.5" />
                  Selected plan
                </div>
                <div className="text-xs font-bold text-zinc-900">
                  {chosen.name} — {chosen.amount} — Monthly
                </div>
              </div>

              <button
                type="submit"
                disabled={loading}
                className="w-full py-2.5 bg-zinc-950 hover:bg-zinc-800 disabled:opacity-60 text-white text-xs font-bold rounded-xl transition flex items-center justify-center gap-2 cursor-pointer shadow-md"
              >
                <Send className="w-3.5 h-3.5" />
                <span>{loading ? 'Submitting…' : 'Submit upgrade request'}</span>
              </button>
            </form>
          )}
        </div>
      </div>
    </div>
  );
};
