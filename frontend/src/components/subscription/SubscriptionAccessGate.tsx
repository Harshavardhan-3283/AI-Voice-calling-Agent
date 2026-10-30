import React, { useState, useEffect, useCallback } from 'react';
import {
  ShieldAlert,
  Building,
  User,
  Phone,
  Mail,
  MapPin,
  AlertCircle,
  RefreshCw,
  Send,
  Hourglass,
  XCircle,
  Edit3,
  Sparkles,
} from 'lucide-react';
import { api } from '../../services/api';
import { AuthUser } from '../../services/authContext';

const PLAN_RATES: Record<string, { name: string; amount: string }> = {
  starter: { name: 'Starter', amount: '₹1,999 / month' },
  growth: { name: 'Growth', amount: '₹7,999 / month' },
  business: { name: 'Business', amount: '₹19,999 / month' },
};

interface SubscriptionAccessGateProps {
  user: AuthUser | null;
  onApproved: () => void;
  onSubmissionStateChange?: (submitted: boolean) => void;
  pageLabel?: string;
  warningAlert?: string | null;
  onClearWarning?: () => void;
}

export const SubscriptionAccessGate: React.FC<SubscriptionAccessGateProps> = ({
  user,
  onApproved,
  onSubmissionStateChange,
  pageLabel,
  warningAlert,
  onClearWarning,
}) => {
  const [loading, setLoading] = useState<boolean>(true);
  const [submitting, setSubmitting] = useState<boolean>(false);
  const [refreshing, setRefreshing] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);
  const [editMode, setEditMode] = useState<boolean>(false);

  // Enquiry data from backend
  const [enquiry, setEnquiry] = useState<{
    id?: string;
    account_type?: string;
    company_name?: string;
    contact_name?: string;
    mobile_number?: string;
    email_address?: string;
    company_address?: string;
    selected_plan?: string;
    subscription_amount?: string;
    billing_period?: string;
    status?: string;
    admin_notes?: string;
    created_at?: string;
  } | null>(null);

  // Form Fields
  const [accountType, setAccountType] = useState<'COMPANY' | 'INDIVIDUAL'>('COMPANY');
  const [companyName, setCompanyName] = useState<string>('');
  const [contactName, setContactName] = useState<string>('');
  const [mobileNumber, setMobileNumber] = useState<string>('');
  const [emailAddress, setEmailAddress] = useState<string>('');
  const [companyAddress, setCompanyAddress] = useState<string>('');

  // Prefer plan chosen via Upgrade (localStorage) over stale signup tier
  const rawPlanKey = (
    localStorage.getItem('selected_subscription_plan') ||
    user?.plan_tier ||
    ''
  ).toLowerCase();

  let resolvedPlanName = 'Growth';
  let resolvedPlanAmount = PLAN_RATES.growth.amount;

  if (rawPlanKey.includes('starter') || rawPlanKey.includes('basic')) {
    resolvedPlanName = 'Starter';
    resolvedPlanAmount = PLAN_RATES.starter.amount;
  } else if (rawPlanKey.includes('business') || rawPlanKey.includes('enterprise')) {
    resolvedPlanName = 'Business';
    resolvedPlanAmount = PLAN_RATES.business.amount;
  } else if (rawPlanKey.includes('growth') || !rawPlanKey) {
    resolvedPlanName = 'Growth';
    resolvedPlanAmount = PLAN_RATES.growth.amount;
  }

  // Prepopulate from user + signup account type (Business / Individual)
  useEffect(() => {
    if (user) {
      if (user.email) setEmailAddress(user.email);
      if (user.name) setContactName(user.name);
      if (user.phone) setMobileNumber(user.phone);
      if (user.organization_name && user.organization_name !== 'Client Portal') {
        setCompanyName(user.organization_name);
      }
    }
    try {
      const stored = (localStorage.getItem('signup_account_type') || '').toUpperCase();
      if (stored === 'INDIVIDUAL') setAccountType('INDIVIDUAL');
      else if (stored === 'COMPANY' || stored === 'BUSINESS') setAccountType('COMPANY');
    } catch {
      /* ignore */
    }
  }, [user]);

  // Fetch current enquiry status
  const fetchStatus = useCallback(async (isManualRefresh = false) => {
    if (isManualRefresh) setRefreshing(true);
    try {
      const res = await api.getMyEnquiryStatus();
      if (res.is_access_approved) {
        onSubmissionStateChange?.(true);
        onApproved();
        return;
      }
      if (res.enquiry && res.enquiry.id) {
        setEnquiry(res.enquiry);
        const submitted = Boolean(
          res.enquiry.mobile_number && String(res.enquiry.mobile_number).trim() !== ''
        );
        onSubmissionStateChange?.(submitted);
        // Pre-fill form from existing enquiry
        if (res.enquiry.account_type === 'INDIVIDUAL') {
          setAccountType('INDIVIDUAL');
        } else {
          setAccountType('COMPANY');
        }
        if (res.enquiry.company_name) setCompanyName(res.enquiry.company_name);
        if (res.enquiry.contact_name) setContactName(res.enquiry.contact_name);
        if (res.enquiry.mobile_number) setMobileNumber(res.enquiry.mobile_number);
        if (res.enquiry.email_address) setEmailAddress(res.enquiry.email_address);
        if (res.enquiry.company_address) setCompanyAddress(res.enquiry.company_address);
      } else {
        onSubmissionStateChange?.(false);
      }
    } catch (err: any) {
      console.error('Failed to fetch enquiry status:', err);
    } finally {
      setLoading(false);
      if (isManualRefresh) setRefreshing(false);
    }
  }, [onApproved, onSubmissionStateChange]);

  // Initial load
  useEffect(() => {
    fetchStatus();
  }, [fetchStatus]);

  // Real-time polling every 3 seconds to auto-unlock when admin approves
  useEffect(() => {
    const timer = setInterval(() => {
      fetchStatus();
    }, 3000);
    return () => clearInterval(timer);
  }, [fetchStatus]);

  const validatePhone = (p: string) => {
    const digits = p.replace(/\D/g, '');
    return digits.length >= 7 && digits.length <= 15;
  };
  const validateEmail = (e: string) => /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(e.trim());

  // Form Submit
  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    e.stopPropagation();
    if (submitting) return;
    setError(null);

    if (accountType === 'COMPANY') {
      if (!companyName.trim()) {
        setError('Company Name is required.');
        return;
      }
      if (!contactName.trim()) {
        setError('Authorized Signatory Name is required.');
        return;
      }
      if (!companyAddress.trim()) {
        setError('Business Address is required.');
        return;
      }
    } else {
      if (!contactName.trim()) {
        setError('Full Name is required.');
        return;
      }
      if (!companyAddress.trim()) {
        setError('Address is required.');
        return;
      }
    }

    if (!mobileNumber.trim() || !validatePhone(mobileNumber)) {
      setError('Please provide a valid mobile number (7–15 digits).');
      return;
    }

    if (!emailAddress.trim() || !validateEmail(emailAddress)) {
      setError('Please provide a valid email address.');
      return;
    }

    setSubmitting(true);
    try {
      const res = await api.submitEnquiry({
        account_type: accountType,
        company_name: accountType === 'COMPANY' ? companyName.trim() : undefined,
        contact_name: contactName.trim(),
        mobile_number: mobileNumber.trim(),
        email_address: emailAddress.trim(),
        company_address: companyAddress.trim(),
        selected_plan: resolvedPlanName || enquiry?.selected_plan,
        // Amount is display-only; backend stamps the trusted catalog price
        subscription_amount: resolvedPlanAmount,
        billing_period: enquiry?.billing_period || 'Monthly',
        plan_tier: resolvedPlanName,
      });

      if (res.success) {
        setEditMode(false);
        // Optimistic UI — show pending state immediately even before refetch
        setEnquiry({
          id: res.enquiry_id,
          account_type: accountType,
          company_name: accountType === 'COMPANY' ? companyName.trim() : undefined,
          contact_name: contactName.trim(),
          mobile_number: mobileNumber.trim(),
          email_address: emailAddress.trim(),
          company_address: companyAddress.trim(),
          selected_plan: resolvedPlanName || enquiry?.selected_plan,
          subscription_amount: resolvedPlanAmount,
          billing_period: 'Monthly',
          status: res.status || 'PENDING',
          created_at: new Date().toISOString(),
        });
        onSubmissionStateChange?.(true);
        await fetchStatus(true);
      } else {
        setError('Submission did not complete. Please try again.');
      }
    } catch (err: any) {
      setError(err?.message || 'Failed to submit request. Please verify your details.');
    } finally {
      setSubmitting(false);
    }
  };

  if (loading) {
    return (
      <div className="min-h-[480px] flex flex-col items-center justify-center p-8 text-center">
        <div className="w-10 h-10 border-3 border-emerald-500 border-t-transparent rounded-full animate-spin mb-4" />
        <p className="text-sm font-semibold text-zinc-600">Verifying subscription access status…</p>
        <p className="text-xs text-zinc-400 mt-1">Checking administrator approval credentials</p>
      </div>
    );
  }

  // Submitted = complete enquiry with phone (form gone; pending/rejected message instead)
  const hasSubmittedDetails = Boolean(
    enquiry &&
    enquiry.id &&
    enquiry.mobile_number &&
    enquiry.mobile_number.trim() !== '' &&
    !editMode
  );

  const enquiryStatus = (enquiry?.status || 'PENDING').toUpperCase();
  const pageTitle = (pageLabel || 'dashboard').replace(/-/g, ' ');

  return (
    <div className="w-full space-y-4 pb-8 animate-in fade-in duration-200">
      {warningAlert && (
        <div className="px-3.5 py-2.5 rounded-xl bg-amber-50 border border-amber-200 text-amber-950 flex items-start justify-between gap-3">
          <div className="flex items-start gap-2.5 min-w-0">
            <ShieldAlert className="w-4 h-4 text-amber-600 shrink-0 mt-0.5" />
            <p className="text-[11px] text-amber-900/80 leading-snug">{warningAlert}</p>
          </div>
          {onClearWarning && (
            <button
              type="button"
              onClick={onClearWarning}
              className="text-amber-700 hover:text-amber-950 text-[11px] font-semibold px-1.5 py-0.5 rounded hover:bg-amber-100/80 transition cursor-pointer shrink-0"
            >
              Dismiss
            </button>
          )}
        </div>
      )}

      {/* After submit: pending / rejection message on every CRM page (no form) */}
      {hasSubmittedDetails ? (
        <div className="bg-white rounded-2xl border border-zinc-200 shadow-sm overflow-hidden text-zinc-900">
          <div className="px-5 py-4 border-b border-zinc-100 flex items-start justify-between gap-3">
            <div>
              <div className="text-[10px] font-semibold uppercase tracking-wide text-zinc-400 mb-1">
                {pageTitle} · subscription access
              </div>
              {enquiryStatus === 'REJECTED' ? (
                <>
                  <div className="inline-flex items-center gap-1.5 px-2 py-0.5 rounded-md bg-red-50 text-red-700 text-[10px] font-semibold border border-red-100 mb-2">
                    <XCircle className="w-3 h-3" />
                    Rejected
                  </div>
                  <h1 className="text-lg font-bold tracking-tight text-zinc-950">
                    Access request declined
                  </h1>
                  <p className="text-xs text-zinc-600 mt-2 leading-relaxed">
                    Your subscription access request was rejected. Operational CRM features remain locked.
                    Contact your administrator or resubmit an updated request.
                  </p>
                </>
              ) : enquiryStatus === 'PLAN_EXPIRED' ? (
                <>
                  <div className="inline-flex items-center gap-1.5 px-2 py-0.5 rounded-md bg-rose-50 text-rose-700 text-[10px] font-semibold border border-rose-100 mb-2">
                    <AlertCircle className="w-3 h-3" />
                    Plan Expired
                  </div>
                  <h1 className="text-lg font-bold tracking-tight text-zinc-950">
                    Subscription plan expired
                  </h1>
                  <p className="text-xs text-zinc-600 mt-2 leading-relaxed">
                    Your 30-day calling period has ended. Inbound and outbound AI calling are paused until
                    an administrator renews your subscription. CRM access, history, and reports remain available.
                  </p>
                </>
              ) : enquiryStatus === 'ACTIVATE' || enquiryStatus === 'APPROVED' ? (
                <>
                  <div className="inline-flex items-center gap-1.5 px-2 py-0.5 rounded-md bg-emerald-50 text-emerald-700 text-[10px] font-semibold border border-emerald-100 mb-2">
                    <Sparkles className="w-3 h-3" />
                    Active
                  </div>
                  <h1 className="text-lg font-bold tracking-tight text-zinc-950">
                    Subscription active
                  </h1>
                  <p className="text-xs text-zinc-600 mt-2 leading-relaxed">
                    Your subscription is activated. Refresh if pages have not unlocked yet.
                  </p>
                </>
              ) : (
                <>
                  <div className="inline-flex items-center gap-1.5 px-2 py-0.5 rounded-md bg-amber-50 text-amber-800 text-[10px] font-semibold border border-amber-100 mb-2">
                    <Hourglass className="w-3 h-3" />
                    Pending
                  </div>
                  <h1 className="text-lg font-bold tracking-tight text-zinc-950">
                    Request submitted successfully
                  </h1>
                  <p className="text-xs text-zinc-600 mt-2 leading-relaxed">
                    Your subscription access request has been submitted successfully. Please wait while our
                    administrator reviews your request and activates your account. You will gain access to
                    your subscribed features once activation is complete.
                  </p>
                </>
              )}
            </div>
            <button
              type="button"
              onClick={() => fetchStatus(true)}
              disabled={refreshing}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl bg-zinc-900 text-white hover:bg-zinc-800 font-semibold text-xs transition cursor-pointer disabled:opacity-50 shrink-0"
            >
              <RefreshCw className={`w-3.5 h-3.5 ${refreshing ? 'animate-spin' : ''}`} />
              {refreshing ? 'Checking…' : 'Refresh status'}
            </button>
          </div>

          <div className="px-5 py-4 grid grid-cols-1 sm:grid-cols-3 gap-3 text-xs">
            <div className="rounded-xl border border-zinc-200 bg-zinc-50 px-3.5 py-3">
              <div className="text-[10px] font-semibold uppercase tracking-wide text-zinc-500 mb-1">Selected plan</div>
              <div className="font-bold text-zinc-900">{resolvedPlanName || enquiry?.selected_plan}</div>
              <div className="font-mono text-emerald-700 mt-0.5">{resolvedPlanAmount || enquiry?.subscription_amount}</div>
            </div>
            <div className="rounded-xl border border-zinc-200 bg-zinc-50 px-3.5 py-3">
              <div className="text-[10px] font-semibold uppercase tracking-wide text-zinc-500 mb-1">Submission date</div>
              <div className="font-medium text-zinc-900">
                {enquiry?.created_at ? new Date(enquiry.created_at).toLocaleString() : '—'}
              </div>
            </div>
            <div className="rounded-xl border border-zinc-200 bg-zinc-50 px-3.5 py-3">
              <div className="text-[10px] font-semibold uppercase tracking-wide text-zinc-500 mb-1">Current status</div>
              <div className="font-bold text-zinc-900">{enquiryStatus.replace(/_/g, ' ')}</div>
            </div>
          </div>

          {enquiry?.admin_notes && (
            <div className="px-5 pb-3">
              <div className="p-3 rounded-xl bg-zinc-100 border border-zinc-200 text-xs text-zinc-800">
                <strong className="block text-zinc-900 mb-1">Administrator notes</strong>
                {enquiry.admin_notes}
              </div>
            </div>
          )}

          {enquiryStatus === 'REJECTED' && (
            <div className="px-5 pb-5">
              <button
                type="button"
                onClick={() => setEditMode(true)}
                className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl bg-zinc-950 text-white font-semibold text-xs cursor-pointer"
              >
                <Edit3 className="w-3.5 h-3.5" />
                Resubmit access request
              </button>
            </div>
          )}
        </div>
      ) : (
        /* Before submit: access request form replaces every page's feature content */
        <div className="bg-white rounded-2xl border border-zinc-200 shadow-sm overflow-hidden text-zinc-900">
          <div className="px-5 py-4 border-b border-zinc-100">
            <div className="text-[10px] font-semibold uppercase tracking-wide text-zinc-400 mb-1">
              {pageTitle} · subscription access
            </div>
            <div className="inline-flex items-center gap-1.5 px-2 py-0.5 rounded-md bg-emerald-50 text-emerald-700 text-[10px] font-semibold border border-emerald-100 mb-2">
              <Sparkles className="w-3 h-3" />
              Access setup
            </div>
            <h1 className="text-lg font-bold tracking-tight text-zinc-950">
              Request Access to DevDoes AI Calling
            </h1>
            <p className="text-xs text-zinc-500 mt-1 leading-relaxed">
              Complete this form so an administrator can review and activate your subscription.
              Feature content for this page unlocks after approval.
            </p>
          </div>

          <form onSubmit={handleSubmit} className="px-5 py-4 space-y-4">
            {error && (
              <div className="px-3 py-2 rounded-lg bg-red-50 border border-red-200 text-red-700 text-[11px] flex items-center gap-2">
                <AlertCircle className="w-3.5 h-3.5 shrink-0" />
                <span className="font-medium">{error}</span>
              </div>
            )}

            <div>
              <label className="block text-[11px] font-semibold text-zinc-600 mb-1.5">
                Account type <span className="text-red-500">*</span>
              </label>
              <div className="grid grid-cols-2 gap-1 p-1 bg-zinc-100 rounded-lg border border-zinc-200">
                <button
                  type="button"
                  onClick={() => setAccountType('COMPANY')}
                  className={`py-1.5 px-3 rounded-md text-[11px] font-semibold transition flex items-center justify-center gap-1.5 cursor-pointer ${
                    accountType === 'COMPANY'
                      ? 'bg-zinc-950 text-white shadow-sm'
                      : 'text-zinc-600 hover:text-zinc-950'
                  }`}
                >
                  <Building className="w-3.5 h-3.5" />
                  Company
                </button>
                <button
                  type="button"
                  onClick={() => setAccountType('INDIVIDUAL')}
                  className={`py-1.5 px-3 rounded-md text-[11px] font-semibold transition flex items-center justify-center gap-1.5 cursor-pointer ${
                    accountType === 'INDIVIDUAL'
                      ? 'bg-zinc-950 text-white shadow-sm'
                      : 'text-zinc-600 hover:text-zinc-950'
                  }`}
                >
                  <User className="w-3.5 h-3.5" />
                  Individual
                </button>
              </div>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              {accountType === 'COMPANY' ? (
                <>
                  <div className="sm:col-span-2">
                    <label className="block text-[11px] font-semibold text-zinc-600 mb-1">
                      Company name <span className="text-red-500">*</span>
                    </label>
                    <div className="relative">
                      <Building className="w-3.5 h-3.5 text-zinc-400 absolute left-2.5 top-2.5" />
                      <input
                        type="text"
                        value={companyName}
                        onChange={(e) => setCompanyName(e.target.value)}
                        placeholder="Company legal name"
                        required
                        className="w-full pl-8 pr-3 py-2 rounded-lg border border-zinc-200 focus:outline-none focus:border-emerald-500 text-xs font-medium transition"
                      />
                    </div>
                  </div>

                  <div>
                    <label className="block text-[11px] font-semibold text-zinc-600 mb-1">
                      Authorized signatory name <span className="text-red-500">*</span>
                    </label>
                    <div className="relative">
                      <User className="w-3.5 h-3.5 text-zinc-400 absolute left-2.5 top-2.5" />
                      <input
                        type="text"
                        value={contactName}
                        onChange={(e) => setContactName(e.target.value)}
                        placeholder="Authorized signatory full name"
                        required
                        className="w-full pl-8 pr-3 py-2 rounded-lg border border-zinc-200 focus:outline-none focus:border-emerald-500 text-xs font-medium transition"
                      />
                    </div>
                  </div>

                  <div>
                    <label className="block text-[11px] font-semibold text-zinc-600 mb-1">
                      Mobile number <span className="text-red-500">*</span>
                    </label>
                    <div className="relative">
                      <Phone className="w-3.5 h-3.5 text-zinc-400 absolute left-2.5 top-2.5" />
                      <input
                        type="tel"
                        value={mobileNumber}
                        onChange={(e) => setMobileNumber(e.target.value)}
                        placeholder="+91 …"
                        required
                        className="w-full pl-8 pr-3 py-2 rounded-lg border border-zinc-200 focus:outline-none focus:border-emerald-500 text-xs font-medium transition"
                      />
                    </div>
                  </div>

                  <div className="sm:col-span-2">
                    <label className="block text-[11px] font-semibold text-zinc-600 mb-1">
                      Email address <span className="text-red-500">*</span>
                    </label>
                    <div className="relative">
                      <Mail className="w-3.5 h-3.5 text-zinc-400 absolute left-2.5 top-2.5" />
                      <input
                        type="email"
                        value={emailAddress}
                        onChange={(e) => setEmailAddress(e.target.value)}
                        placeholder="contact@company.com"
                        required
                        className="w-full pl-8 pr-3 py-2 rounded-lg border border-zinc-200 focus:outline-none focus:border-emerald-500 text-xs font-medium transition"
                      />
                    </div>
                  </div>

                  <div className="sm:col-span-2">
                    <label className="block text-[11px] font-semibold text-zinc-600 mb-1">
                      Business address <span className="text-red-500">*</span>
                    </label>
                    <div className="relative">
                      <MapPin className="w-3.5 h-3.5 text-zinc-400 absolute left-2.5 top-2.5" />
                      <textarea
                        value={companyAddress}
                        onChange={(e) => setCompanyAddress(e.target.value)}
                        placeholder="Street, city, state, postal code"
                        rows={2}
                        required
                        className="w-full pl-8 pr-3 py-2 rounded-lg border border-zinc-200 focus:outline-none focus:border-emerald-500 text-xs font-medium transition resize-none"
                      />
                    </div>
                  </div>
                </>
              ) : (
                <>
                  <div className="sm:col-span-2">
                    <label className="block text-[11px] font-semibold text-zinc-600 mb-1">
                      Full name <span className="text-red-500">*</span>
                    </label>
                    <div className="relative">
                      <User className="w-3.5 h-3.5 text-zinc-400 absolute left-2.5 top-2.5" />
                      <input
                        type="text"
                        value={contactName}
                        onChange={(e) => setContactName(e.target.value)}
                        placeholder="Your full name"
                        required
                        className="w-full pl-8 pr-3 py-2 rounded-lg border border-zinc-200 focus:outline-none focus:border-emerald-500 text-xs font-medium transition"
                      />
                    </div>
                  </div>

                  <div>
                    <label className="block text-[11px] font-semibold text-zinc-600 mb-1">
                      Phone number <span className="text-red-500">*</span>
                    </label>
                    <div className="relative">
                      <Phone className="w-3.5 h-3.5 text-zinc-400 absolute left-2.5 top-2.5" />
                      <input
                        type="tel"
                        value={mobileNumber}
                        onChange={(e) => setMobileNumber(e.target.value)}
                        placeholder="+91 …"
                        required
                        className="w-full pl-8 pr-3 py-2 rounded-lg border border-zinc-200 focus:outline-none focus:border-emerald-500 text-xs font-medium transition"
                      />
                    </div>
                  </div>

                  <div>
                    <label className="block text-[11px] font-semibold text-zinc-600 mb-1">
                      Email address <span className="text-red-500">*</span>
                    </label>
                    <div className="relative">
                      <Mail className="w-3.5 h-3.5 text-zinc-400 absolute left-2.5 top-2.5" />
                      <input
                        type="email"
                        value={emailAddress}
                        onChange={(e) => setEmailAddress(e.target.value)}
                        placeholder="you@email.com"
                        required
                        className="w-full pl-8 pr-3 py-2 rounded-lg border border-zinc-200 focus:outline-none focus:border-emerald-500 text-xs font-medium transition"
                      />
                    </div>
                  </div>

                  <div className="sm:col-span-2">
                    <label className="block text-[11px] font-semibold text-zinc-600 mb-1">
                      Address <span className="text-red-500">*</span>
                    </label>
                    <div className="relative">
                      <MapPin className="w-3.5 h-3.5 text-zinc-400 absolute left-2.5 top-2.5" />
                      <textarea
                        value={companyAddress}
                        onChange={(e) => setCompanyAddress(e.target.value)}
                        placeholder="Street, city, state, postal code"
                        rows={2}
                        required
                        className="w-full pl-8 pr-3 py-2 rounded-lg border border-zinc-200 focus:outline-none focus:border-emerald-500 text-xs font-medium transition resize-none"
                      />
                    </div>
                  </div>
                </>
              )}
            </div>

            {/* Selected plan summary */}
            <div className="rounded-xl border border-zinc-200 bg-zinc-50 px-3.5 py-3">
              <div className="text-[10px] font-semibold uppercase tracking-wide text-zinc-500 mb-2">
                Selected subscription
              </div>
              <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-xs">
                <span className="font-semibold text-zinc-900">
                  {resolvedPlanName || enquiry?.selected_plan}
                </span>
                <span className="font-mono font-semibold text-emerald-700">
                  {resolvedPlanAmount || enquiry?.subscription_amount}
                </span>
                <span className="text-zinc-500">
                  {enquiry?.billing_period || 'Monthly'}
                </span>
              </div>
            </div>

            <div className="flex items-center justify-between gap-2 pt-1">
              {editMode ? (
                <button
                  type="button"
                  onClick={() => setEditMode(false)}
                  className="px-3 py-2 rounded-lg border border-zinc-200 text-zinc-700 hover:bg-zinc-50 font-semibold text-[11px] transition cursor-pointer"
                >
                  Cancel
                </button>
              ) : (
                <span />
              )}

              <button
                type="submit"
                disabled={submitting}
                className="px-4 py-2 rounded-lg bg-zinc-950 hover:bg-zinc-800 text-white font-semibold text-[11px] transition flex items-center gap-1.5 cursor-pointer disabled:opacity-60 ml-auto"
              >
                {submitting ? (
                  <>
                    <RefreshCw className="w-3.5 h-3.5 animate-spin" />
                    Submitting…
                  </>
                ) : (
                  <>
                    <Send className="w-3.5 h-3.5 text-emerald-400" />
                    Submit access request
                  </>
                )}
              </button>
            </div>
          </form>
        </div>
      )}
    </div>
  );
};
