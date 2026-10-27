import React, { useState, useEffect } from 'react';
import {
  Mail,
  Phone,
  Building,
  User,
  MapPin,
  Lock,
  Send,
  CheckCircle2,
  AlertCircle,
  X,
  Sparkles,
} from 'lucide-react';
import { api } from '../../services/api';
import { getAuthUser } from '../../services/authContext';

const PLAN_RATES: Record<string, { name: string; amount: string }> = {
  starter: { name: 'Starter', amount: '₹1,999 / month · 250 min' },
  growth: { name: 'Growth', amount: '₹7,999 / month · 1,000 min' },
  business: { name: 'Business', amount: '₹19,999 / month · 2,500 min' },
};

interface FloatingEnquiryFormProps {
  onSuccess?: () => void;
}

export const FloatingEnquiryForm: React.FC<FloatingEnquiryFormProps> = ({ onSuccess }) => {
  const [isOpen, setIsOpen] = useState(false);
  const [accountType, setAccountType] = useState<'COMPANY' | 'INDIVIDUAL'>('COMPANY');

  const [companyName, setCompanyName] = useState('');
  const [contactName, setContactName] = useState('');
  const [mobileNumber, setMobileNumber] = useState('');
  const [emailAddress, setEmailAddress] = useState('');
  const [companyAddress, setCompanyAddress] = useState('');

  const [loading, setLoading] = useState(false);
  const [success, setSuccess] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const authUser = getAuthUser();
  const rawPlanKey = (
    authUser?.plan_tier ||
    localStorage.getItem('selected_subscription_plan') ||
    'growth'
  ).toLowerCase();

  const planKey = rawPlanKey.includes('starter') || rawPlanKey.includes('basic')
    ? 'starter'
    : rawPlanKey.includes('business') || rawPlanKey.includes('enterprise')
    ? 'business'
    : 'growth';

  const storedPrice = localStorage.getItem('selected_subscription_price');
  const planInfo = {
    name: PLAN_RATES[planKey]?.name || 'Growth',
    amount: storedPrice
      ? (storedPrice.includes('/') ? storedPrice : `${storedPrice} / month`)
      : PLAN_RATES[planKey]?.amount || '₹7,999 / month',
    billingPeriod: 'Monthly',
  };

  useEffect(() => {
    if (authUser) {
      if (authUser.name) setContactName(authUser.name);
      if (authUser.email) setEmailAddress(authUser.email);
      if (authUser.phone) setMobileNumber(authUser.phone);
      if (authUser.organization_name && authUser.organization_name !== 'Client Portal') {
        setCompanyName(authUser.organization_name);
      }
    }
  }, [authUser]);

  const validatePhone = (p: string) => /^[0-9+() -]{8,16}$/.test(p.trim());
  const validateEmail = (e: string) => /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(e.trim());

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);

    if (accountType === 'COMPANY') {
      if (!companyName.trim()) {
        setError('Company Name is required.');
        return;
      }
      if (!companyAddress.trim()) {
        setError('Company Address is required.');
        return;
      }
    } else {
      if (!contactName.trim()) {
        setError('Full Name is required.');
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

    setLoading(true);
    try {
      await api.submitEnquiry({
        account_type: accountType,
        company_name: accountType === 'COMPANY' ? companyName.trim() : undefined,
        contact_name: accountType === 'INDIVIDUAL' ? contactName.trim() : (contactName.trim() || companyName.trim()),
        mobile_number: mobileNumber.trim(),
        email_address: emailAddress.trim(),
        company_address: accountType === 'COMPANY' ? companyAddress.trim() : undefined,
        selected_plan: planInfo.name,
        subscription_amount: planInfo.amount,
        billing_period: planInfo.billingPeriod,
      });

      setSuccess(true);
      onSuccess?.();
    } catch (err: any) {
      setError(err?.message || 'Error submitting access request. Please verify details.');
    } finally {
      setLoading(false);
    }
  };

  const handleReset = () => {
    setSuccess(false);
    setError(null);
    setIsOpen(false);
  };

  return (
    <>
      {/* Floating CTA Trigger Button (Bottom Right) */}
      <div className="fixed bottom-6 right-6 z-40">
        <button
          type="button"
          onClick={() => {
            setIsOpen(true);
            setSuccess(false);
            setError(null);
          }}
          className="px-4 py-3 bg-zinc-950 text-white rounded-full font-bold text-xs sm:text-sm shadow-2xl hover:bg-zinc-800 border border-zinc-700/80 flex items-center gap-2 cursor-pointer transition-all hover:scale-105 active:scale-95 group"
        >
          <span className="relative flex h-2.5 w-2.5">
            <span className="animate-ping absolute inline-flex h-full w-full rounded-full bg-emerald-400 opacity-75"></span>
            <span className="relative inline-flex rounded-full h-2.5 w-2.5 bg-emerald-500"></span>
          </span>
          <Sparkles className="w-4 h-4 text-emerald-400 group-hover:rotate-12 transition-transform" />
          <span>Request Access</span>
        </button>
      </div>

      {/* Modal Dialog */}
      {isOpen && (
        <div className="fixed inset-0 z-50 bg-black/60 backdrop-blur-xs flex items-center justify-center p-4 overflow-y-auto animate-in fade-in duration-150">
          <div className="w-full max-w-lg bg-white rounded-2xl border border-zinc-200 shadow-2xl p-6 sm:p-7 relative my-8 text-black">
            <button
              type="button"
              onClick={handleReset}
              className="absolute top-5 right-5 p-1 text-zinc-400 hover:text-zinc-600 rounded-lg hover:bg-zinc-100 transition"
              aria-label="Close modal"
            >
              <X className="w-5 h-5" />
            </button>

            {success ? (
              <div className="text-center py-6 space-y-4">
                <div className="w-14 h-14 rounded-full bg-emerald-50 text-emerald-600 flex items-center justify-center mx-auto ring-8 ring-emerald-50/50">
                  <CheckCircle2 className="w-8 h-8" />
                </div>
                <div className="space-y-1.5">
                  <h3 className="text-lg font-bold text-zinc-900">
                    Request Submitted to Administrator
                  </h3>
                  <p className="text-xs text-zinc-600 max-w-sm mx-auto leading-relaxed">
                    Thank you. Your subscription access request for <strong>{planInfo.name}</strong> ({planInfo.amount}) has been submitted. Our admin team will review and activate your workspace shortly.
                  </p>
                </div>
                <div className="pt-2">
                  <button
                    type="button"
                    onClick={handleReset}
                    className="px-5 py-2.5 bg-zinc-900 hover:bg-zinc-800 text-white text-xs font-bold rounded-xl transition cursor-pointer"
                  >
                    Done
                  </button>
                </div>
              </div>
            ) : (
              <form onSubmit={handleSubmit} className="space-y-4.5">
                <div>
                  <h2 className="text-lg sm:text-xl font-black text-zinc-900 tracking-tight">
                    Request Subscription Access
                  </h2>
                  <p className="text-xs text-zinc-500 mt-1">
                    Fill in your details to request administrator verification and activate your AI calling subscription.
                  </p>
                </div>

                {error && (
                  <div className="p-3 rounded-xl bg-red-50 border border-red-200 text-red-700 text-xs flex items-center gap-2">
                    <AlertCircle className="w-4 h-4 shrink-0" />
                    <span>{error}</span>
                  </div>
                )}

                {/* Account Type Switcher */}
                <div>
                  <label className="block text-xs font-bold text-zinc-700 uppercase tracking-wider mb-1.5">
                    Account Type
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

                {/* Conditional Fields */}
                {accountType === 'COMPANY' ? (
                  <div className="space-y-3">
                    <div>
                      <label className="block text-xs font-semibold text-zinc-700 mb-1">
                        Company Name <span className="text-red-500">*</span>
                      </label>
                      <div className="relative">
                        <Building className="w-4 h-4 text-zinc-400 absolute left-3 top-1/2 -translate-y-1/2" />
                        <input
                          type="text"
                          required
                          value={companyName}
                          onChange={(e) => setCompanyName(e.target.value)}
                          placeholder="Acme Enterprises Pvt Ltd"
                          className="w-full pl-9 pr-3 py-2 bg-zinc-50 border border-zinc-200 rounded-xl text-xs text-zinc-900 focus:outline-none focus:ring-1 focus:ring-zinc-900"
                        />
                      </div>
                    </div>
                    <div>
                      <label className="block text-xs font-semibold text-zinc-700 mb-1">
                        Company Address <span className="text-red-500">*</span>
                      </label>
                      <div className="relative">
                        <MapPin className="w-4 h-4 text-zinc-400 absolute left-3 top-3" />
                        <textarea
                          required
                          rows={2}
                          value={companyAddress}
                          onChange={(e) => setCompanyAddress(e.target.value)}
                          placeholder="Full office address, City, State, PIN"
                          className="w-full pl-9 pr-3 py-2 bg-zinc-50 border border-zinc-200 rounded-xl text-xs text-zinc-900 focus:outline-none focus:ring-1 focus:ring-zinc-900"
                        />
                      </div>
                    </div>
                  </div>
                ) : (
                  <div>
                    <label className="block text-xs font-semibold text-zinc-700 mb-1">
                      Full Name <span className="text-red-500">*</span>
                    </label>
                    <div className="relative">
                      <User className="w-4 h-4 text-zinc-400 absolute left-3 top-1/2 -translate-y-1/2" />
                      <input
                        type="text"
                        required
                        value={contactName}
                        onChange={(e) => setContactName(e.target.value)}
                        placeholder="John Doe"
                        className="w-full pl-9 pr-3 py-2 bg-zinc-50 border border-zinc-200 rounded-xl text-xs text-zinc-900 focus:outline-none focus:ring-1 focus:ring-zinc-900"
                      />
                    </div>
                  </div>
                )}

                {/* Common Fields */}
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                  <div>
                    <label className="block text-xs font-semibold text-zinc-700 mb-1">
                      Mobile Number <span className="text-red-500">*</span>
                    </label>
                    <div className="relative">
                      <Phone className="w-4 h-4 text-zinc-400 absolute left-3 top-1/2 -translate-y-1/2" />
                      <input
                        type="tel"
                        required
                        value={mobileNumber}
                        onChange={(e) => setMobileNumber(e.target.value)}
                        placeholder="+91 98765 43210"
                        className="w-full pl-9 pr-3 py-2 bg-zinc-50 border border-zinc-200 rounded-xl text-xs text-zinc-900 focus:outline-none focus:ring-1 focus:ring-zinc-900"
                      />
                    </div>
                  </div>
                  <div>
                    <label className="block text-xs font-semibold text-zinc-700 mb-1">
                      Email Address <span className="text-red-500">*</span>
                    </label>
                    <div className="relative">
                      <Mail className="w-4 h-4 text-zinc-400 absolute left-3 top-1/2 -translate-y-1/2" />
                      <input
                        type="email"
                        required
                        value={emailAddress}
                        onChange={(e) => setEmailAddress(e.target.value)}
                        placeholder={accountType === 'COMPANY' ? 'contact@company.com' : 'user@gmail.com'}
                        className="w-full pl-9 pr-3 py-2 bg-zinc-50 border border-zinc-200 rounded-xl text-xs text-zinc-900 focus:outline-none focus:ring-1 focus:ring-zinc-900"
                      />
                    </div>
                  </div>
                </div>

                {/* Locked Subscription Details */}
                <div className="p-3 bg-zinc-50 border border-zinc-200/90 rounded-xl space-y-2">
                  <div className="flex items-center justify-between text-xs">
                    <span className="font-bold text-zinc-700 flex items-center gap-1.5">
                      <Lock className="w-3.5 h-3.5 text-zinc-500" />
                      <span>Subscription details</span>
                    </span>
                    <span className="text-[10px] font-semibold text-zinc-500 uppercase tracking-wider bg-zinc-200/80 px-2 py-0.5 rounded">
                      Read Only
                    </span>
                  </div>
                  <div className="grid grid-cols-3 gap-2 pt-1 text-xs">
                    <div className="bg-white p-2 rounded-lg border border-zinc-200/70">
                      <span className="text-[10px] text-zinc-500 block">Plan</span>
                      <span className="font-bold text-zinc-900">{planInfo.name}</span>
                    </div>
                    <div className="bg-white p-2 rounded-lg border border-zinc-200/70">
                      <span className="text-[10px] text-zinc-500 block">Amount</span>
                      <span className="font-bold text-emerald-700">{planInfo.amount}</span>
                    </div>
                    <div className="bg-white p-2 rounded-lg border border-zinc-200/70">
                      <span className="text-[10px] text-zinc-500 block">Billing Period</span>
                      <span className="font-bold text-zinc-900">{planInfo.billingPeriod}</span>
                    </div>
                  </div>
                </div>

                {/* Submit Button */}
                <button
                  type="submit"
                  disabled={loading}
                  className="w-full py-2.5 bg-zinc-950 hover:bg-zinc-800 disabled:opacity-60 text-white text-xs font-bold rounded-xl transition flex items-center justify-center gap-2 cursor-pointer shadow-md"
                >
                  <Send className="w-3.5 h-3.5" />
                  <span>{loading ? 'Submitting Request...' : 'Submit Request'}</span>
                </button>
              </form>
            )}
          </div>
        </div>
      )}
    </>
  );
};
