import React, { useState, useEffect, useCallback } from 'react';
import {
  ShieldAlert,
  Building,
  User,
  Phone,
  Mail,
  MapPin,
  Lock,
  Clock,
  CheckCircle2,
  AlertCircle,
  RefreshCw,
  Send,
  FileText,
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
  warningAlert?: string | null;
  onClearWarning?: () => void;
}

export const SubscriptionAccessGate: React.FC<SubscriptionAccessGateProps> = ({
  user,
  onApproved,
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

  // Resolve plan and price
  const rawPlanKey = (
    user?.plan_tier ||
    localStorage.getItem('selected_subscription_plan') ||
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

  // Prepopulate from user
  useEffect(() => {
    if (user) {
      if (user.email) setEmailAddress(user.email);
      if (user.name) setContactName(user.name);
      if (user.phone) setMobileNumber(user.phone);
      if (user.organization_name && user.organization_name !== 'Client Portal') {
        setCompanyName(user.organization_name);
      }
    }
  }, [user]);

  // Fetch current enquiry status
  const fetchStatus = useCallback(async (isManualRefresh = false) => {
    if (isManualRefresh) setRefreshing(true);
    try {
      const res = await api.getMyEnquiryStatus();
      if (res.is_access_approved) {
        onApproved();
        return;
      }
      if (res.enquiry && res.enquiry.id) {
        setEnquiry(res.enquiry);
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
      }
    } catch (err: any) {
      console.error('Failed to fetch enquiry status:', err);
    } finally {
      setLoading(false);
      if (isManualRefresh) setRefreshing(false);
    }
  }, [onApproved]);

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

  const validatePhone = (p: string) => /^[0-9+() -]{8,16}$/.test(p.trim());
  const validateEmail = (e: string) => /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(e.trim());

  // Form Submit
  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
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
      setError('Please provide a valid mobile number (8-16 digits).');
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
        selected_plan: enquiry?.selected_plan || resolvedPlanName,
        // Amount is display-only; backend stamps the trusted catalog price
        subscription_amount: resolvedPlanAmount,
        billing_period: enquiry?.billing_period || 'Monthly',
      });

      if (res.success) {
        setEditMode(false);
        await fetchStatus(true);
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

  // Determine if details have been submitted:
  // A submitted enquiry has a non-empty mobile number and valid status
  const hasSubmittedDetails = Boolean(
    enquiry &&
    enquiry.id &&
    enquiry.mobile_number &&
    enquiry.mobile_number.trim() !== '' &&
    !editMode
  );

  const enquiryStatus = (enquiry?.status || 'PENDING').toUpperCase();

  return (
    <div className="w-full space-y-4 pb-8 animate-in fade-in duration-200">
      {/* Warning Alert Banner (Shown when user clicks any sidebar item) */}
      {warningAlert && (
        <div className="px-3.5 py-2.5 rounded-xl bg-amber-50 border border-amber-200 text-amber-950 flex items-start justify-between gap-3">
          <div className="flex items-start gap-2.5 min-w-0">
            <ShieldAlert className="w-4 h-4 text-amber-600 shrink-0 mt-0.5" />
            <div className="min-w-0">
              <div className="text-[11px] font-bold uppercase tracking-wide text-amber-900">
                {hasSubmittedDetails
                  ? 'Awaiting administrator approval'
                  : 'Subscription access required'}
              </div>
              <p className="text-[11px] text-amber-900/80 mt-0.5 leading-snug">
                {warningAlert}
              </p>
            </div>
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

      {/* STATE 2: ALREADY SUBMITTED — "PLEASE WAIT UNTIL ADMINISTRATOR APPROVES" */}
      {hasSubmittedDetails ? (
        <div className="bg-white rounded-2xl border border-zinc-200 shadow-sm overflow-hidden text-zinc-900">
          {/* Header Banner */}
          <div className="bg-zinc-950 text-white px-5 py-4 relative overflow-hidden">
            <div className="relative z-10 flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3">
              <div>
                <div className="inline-flex items-center gap-1.5 px-2 py-0.5 rounded-md bg-amber-500/20 text-amber-300 text-[10px] font-semibold border border-amber-500/30 mb-2">
                  <Hourglass className="w-3 h-3" />
                  Awaiting activation
                </div>
                <h1 className="text-lg font-bold tracking-tight text-white">
                  Request submitted
                </h1>
                <p className="text-xs text-zinc-400 mt-1 leading-relaxed">
                  An administrator will review your details and activate access when approved.
                </p>
              </div>

              {/* Status Badge */}
              <div className="shrink-0 flex flex-col items-start sm:items-end gap-1.5">
                <span className="text-[11px] font-bold text-zinc-400 uppercase tracking-wider">
                  Current Status
                </span>
                {enquiryStatus === 'PENDING' && (
                  <span className="inline-flex items-center gap-2 px-4 py-2 rounded-xl bg-amber-500 text-zinc-950 font-black text-xs shadow-md">
                    <span className="w-2 h-2 rounded-full bg-zinc-950 animate-ping" />
                    Pending Approval
                  </span>
                )}
                {enquiryStatus === 'UNDER_REVIEW' && (
                  <span className="inline-flex items-center gap-2 px-4 py-2 rounded-xl bg-sky-500 text-white font-black text-xs shadow-md">
                    <Clock className="w-3.5 h-3.5" />
                    Under Review
                  </span>
                )}
                {enquiryStatus === 'APPROVED' && (
                  <span className="inline-flex items-center gap-2 px-4 py-2 rounded-xl bg-emerald-500 text-white font-black text-xs shadow-md">
                    <CheckCircle2 className="w-3.5 h-3.5" />
                    Approved &bull; Unlocking
                  </span>
                )}
                {enquiryStatus === 'REJECTED' && (
                  <span className="inline-flex items-center gap-2 px-4 py-2 rounded-xl bg-red-600 text-white font-black text-xs shadow-md">
                    <XCircle className="w-3.5 h-3.5" />
                    Rejected
                  </span>
                )}
              </div>
            </div>
          </div>

          {/* Stepper Timeline */}
          <div className="px-5 py-3.5 border-b border-zinc-100 bg-zinc-50/70">
            <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 text-[11px]">
              {/* Step 1 */}
              <div className="flex items-center gap-3">
                <div className="w-8 h-8 rounded-full bg-emerald-500 text-white flex items-center justify-center font-bold shrink-0 shadow-xs">
                  <CheckCircle2 className="w-4 h-4" />
                </div>
                <div>
                  <div className="font-bold text-zinc-900">1. Account Created</div>
                  <div className="text-[11px] text-zinc-500">Sign up complete</div>
                </div>
              </div>

              {/* Step 2 */}
              <div className="flex items-center gap-3">
                <div className="w-8 h-8 rounded-full bg-emerald-500 text-white flex items-center justify-center font-bold shrink-0 shadow-xs">
                  <CheckCircle2 className="w-4 h-4" />
                </div>
                <div>
                  <div className="font-bold text-zinc-900">2. Details Sent</div>
                  <div className="text-[11px] text-zinc-500">Enquiry recorded</div>
                </div>
              </div>

              {/* Step 3 */}
              <div className="flex items-center gap-3">
                <div className={`w-8 h-8 rounded-full flex items-center justify-center font-bold shrink-0 shadow-xs ${
                  enquiryStatus === 'APPROVED'
                    ? 'bg-emerald-500 text-white'
                    : 'bg-amber-500 text-zinc-950 animate-pulse'
                }`}>
                  <Clock className="w-4 h-4" />
                </div>
                <div>
                  <div className="font-bold text-zinc-900">3. Admin Review</div>
                  <div className="text-[11px] text-amber-700 font-medium">In verification</div>
                </div>
              </div>

              {/* Step 4 */}
              <div className="flex items-center gap-3">
                <div className={`w-8 h-8 rounded-full flex items-center justify-center font-bold shrink-0 ${
                  enquiryStatus === 'APPROVED'
                    ? 'bg-emerald-500 text-white shadow-xs'
                    : 'bg-zinc-200 text-zinc-500'
                }`}>
                  <Lock className="w-4 h-4" />
                </div>
                <div>
                  <div className="font-bold text-zinc-900">4. CRM Unlocked</div>
                  <div className="text-[11px] text-zinc-500">Auto-activates</div>
                </div>
              </div>
            </div>
          </div>

          {/* Submitted Request Summary Card */}
          <div className="px-5 py-4 space-y-4">
            <div className="flex items-center justify-between flex-wrap gap-2">
              <h2 className="text-sm font-bold text-zinc-900 flex items-center gap-2">
                <FileText className="w-3.5 h-3.5 text-emerald-600" />
                <span>Submitted details</span>
              </h2>
              <div className="flex items-center gap-2">
                <button
                  type="button"
                  onClick={() => setEditMode(true)}
                  className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl border border-zinc-300 text-zinc-700 hover:bg-zinc-100 font-semibold text-xs transition cursor-pointer"
                >
                  <Edit3 className="w-3.5 h-3.5" />
                  <span>Update Details</span>
                </button>

                <button
                  type="button"
                  onClick={() => fetchStatus(true)}
                  disabled={refreshing}
                  className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl bg-zinc-900 text-white hover:bg-zinc-800 font-semibold text-xs transition cursor-pointer disabled:opacity-50"
                >
                  <RefreshCw className={`w-3.5 h-3.5 ${refreshing ? 'animate-spin' : ''}`} />
                  <span>{refreshing ? 'Checking…' : 'Check Status Now'}</span>
                </button>
              </div>
            </div>

            <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
              <div className="p-4 rounded-2xl bg-zinc-50 border border-zinc-200/80 space-y-3">
                <div className="text-[11px] font-bold text-zinc-500 uppercase tracking-wider">
                  Contact & Organization
                </div>
                <div className="space-y-2 text-xs">
                  <div className="flex items-center justify-between">
                    <span className="text-zinc-500">Account Type</span>
                    <span className="font-bold text-zinc-900 px-2 py-0.5 rounded bg-zinc-200">
                      {enquiry?.account_type || 'COMPANY'}
                    </span>
                  </div>
                  {enquiry?.account_type === 'COMPANY' && enquiry.company_name && (
                    <div className="flex items-center justify-between">
                      <span className="text-zinc-500">Company Name</span>
                      <span className="font-bold text-zinc-900">{enquiry.company_name}</span>
                    </div>
                  )}
                  <div className="flex items-center justify-between">
                    <span className="text-zinc-500">Contact Name</span>
                    <span className="font-bold text-zinc-900">{enquiry?.contact_name || user?.name}</span>
                  </div>
                  <div className="flex items-center justify-between">
                    <span className="text-zinc-500">Mobile Number</span>
                    <span className="font-mono font-bold text-zinc-900">{enquiry?.mobile_number}</span>
                  </div>
                  <div className="flex items-center justify-between">
                    <span className="text-zinc-500">Email Address</span>
                    <span className="font-mono font-bold text-zinc-900">{enquiry?.email_address}</span>
                  </div>
                  {enquiry?.company_address && (
                    <div className="pt-1 border-t border-zinc-200/70">
                      <span className="text-zinc-500 block mb-0.5">
                        {enquiry?.account_type === 'INDIVIDUAL' ? 'Address' : 'Business Address'}
                      </span>
                      <span className="text-zinc-800 font-medium leading-relaxed block">
                        {enquiry.company_address}
                      </span>
                    </div>
                  )}
                </div>
              </div>

              <div className="p-4 rounded-2xl bg-zinc-50 border border-zinc-200/80 space-y-3">
                <div className="text-[11px] font-bold text-zinc-500 uppercase tracking-wider">
                  Subscription package
                </div>
                <div className="space-y-2 text-xs">
                  <div className="flex items-center justify-between">
                    <span className="text-zinc-500">Selected Plan</span>
                    <span className="font-black text-emerald-700 bg-emerald-50 px-2 py-0.5 rounded border border-emerald-200">
                      {enquiry?.selected_plan || resolvedPlanName}
                    </span>
                  </div>
                  <div className="flex items-center justify-between">
                    <span className="text-zinc-500">Subscription Amount</span>
                    <span className="font-mono font-bold text-zinc-900 text-sm">
                      {enquiry?.subscription_amount || resolvedPlanAmount}
                    </span>
                  </div>
                  <div className="flex items-center justify-between">
                    <span className="text-zinc-500">Billing Period</span>
                    <span className="font-medium text-zinc-700">
                      {enquiry?.billing_period || 'Monthly'}
                    </span>
                  </div>
                  {enquiry?.created_at && (
                    <div className="flex items-center justify-between pt-1 border-t border-zinc-200/70">
                      <span className="text-zinc-500">Submitted At</span>
                      <span className="text-zinc-600 font-mono text-[11px]">
                        {new Date(enquiry.created_at).toLocaleString()}
                      </span>
                    </div>
                  )}
                </div>

                <div className="mt-3 p-3 rounded-xl bg-amber-50 border border-amber-200/80 text-[11px] text-amber-900 leading-relaxed">
                  <strong>Notice:</strong> Your CRM actions will automatically unlock here as soon as our administrator approves your access enquiry. No manual page refresh is necessary.
                </div>
              </div>
            </div>

            {/* Admin notes if rejected or under review */}
            {enquiry?.admin_notes && (
              <div className="p-4 rounded-2xl bg-zinc-100 border border-zinc-300 text-xs text-zinc-800">
                <strong className="block text-zinc-900 mb-1">Administrator Notes:</strong>
                <p className="leading-relaxed">{enquiry.admin_notes}</p>
              </div>
            )}

            {enquiryStatus === 'REJECTED' && (
              <div className="p-4 rounded-2xl bg-red-50 border border-red-200 text-xs text-red-900 space-y-2">
                <p className="leading-relaxed">
                  Your access request was rejected. Contact your administrator or update your details and resubmit.
                </p>
                <button
                  type="button"
                  onClick={() => setEditMode(true)}
                  className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl bg-zinc-950 text-white font-semibold text-xs cursor-pointer"
                >
                  <Edit3 className="w-3.5 h-3.5" />
                  Resubmit access request
                </button>
              </div>
            )}
          </div>
        </div>
      ) : (
        /* STATE 1: ACCESS REQUEST FORM — compact professional card */
        <div className="bg-white rounded-2xl border border-zinc-200 shadow-sm overflow-hidden text-zinc-900">
          <div className="px-5 py-4 border-b border-zinc-100">
            <div className="inline-flex items-center gap-1.5 px-2 py-0.5 rounded-md bg-emerald-50 text-emerald-700 text-[10px] font-semibold border border-emerald-100 mb-2">
              <Sparkles className="w-3 h-3" />
              Access setup
            </div>
            <h1 className="text-lg font-bold tracking-tight text-zinc-950">
              Request Access to DevDoes AI Calling
            </h1>
            <p className="text-xs text-zinc-500 mt-1 leading-relaxed">
              Complete this form so an administrator can review and activate your subscription.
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
                  {enquiry?.selected_plan || resolvedPlanName}
                </span>
                <span className="font-mono font-semibold text-emerald-700">
                  {enquiry?.subscription_amount || resolvedPlanAmount}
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
