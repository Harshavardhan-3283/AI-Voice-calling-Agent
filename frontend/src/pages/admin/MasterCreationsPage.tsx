import React, { useEffect, useState } from 'react';
import {
  UserPlus,
  Building2,
  Lock,
  Bot,
  IndianRupee,
  CheckCircle2,
  ArrowRight,
  RefreshCw,
  ShieldAlert,
} from 'lucide-react';
import { api } from '../../services/api';
import { FinanceRateItem, MasterClientCreatePayload } from '../../types';

interface MasterCreationsPageProps {
  onClientCreated: (clientId: string) => void;
  onNavigateToClients: () => void;
}

const DEFAULT_FORM: MasterClientCreatePayload = {
  business_name: '',
  phone: '',
  ai_calling_number: '',
  address: '',
  name: '',
  email: '',
  business_type: 'Luxury Real Estate',
  ai_service_name: 'Telugu Sales Agent (తెలుగు సేల్స్ అసిస్టెంట్)',
  ai_language: 'Telugu (తెలుగు)',
  ai_voice: 'te-IN-Standard-A (Female)',
  selected_rate_id: '',
  billing_unit: 'Per Minute',
  rate_per_minute: 4.5,
  billing_status: 'ACTIVE',
  status: 'ACTIVE',
  login_email: '',
  initial_password: '',
  monthly_budget_inr: 25000.0,
};

export const MasterCreationsPage: React.FC<MasterCreationsPageProps> = ({
  onClientCreated,
  onNavigateToClients,
}) => {
  const [formData, setFormData] = useState<MasterClientCreatePayload>({ ...DEFAULT_FORM });
  const [financeRates, setFinanceRates] = useState<FinanceRateItem[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [successResult, setSuccessResult] = useState<{
    client_id: string;
    client_name: string;
    message: string;
    login_email?: string;
    email_sent?: boolean;
    email_detail?: string;
    one_time_password?: string;
  } | null>(null);

  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        const rates = await api.getFinanceRates();
        if (cancelled || !rates?.active_rates?.length) return;
        setFinanceRates(rates.active_rates);
        const preferred =
          rates.active_rates.find((r) => r.billing_unit === 'Per Minute') || rates.active_rates[0];
        setFormData((prev) => {
          if (prev.selected_rate_id) return prev;
          return {
            ...prev,
            selected_rate_id: preferred.id,
            billing_unit: preferred.billing_unit || 'Per Minute',
            rate_per_minute: preferred.client_rate,
          };
        });
      } catch {
        /* Finance catalog optional — admin can still type a rate */
      }
    })();
    return () => {
      cancelled = true;
    };
  }, []);

  const handleLanguageChange = (lang: string) => {
    const defaultVoice = lang.startsWith('Telugu')
      ? 'te-IN-Standard-A (Female)'
      : 'en-IN-Standard-A (Female)';
    const defaultServiceName = lang.startsWith('Telugu')
      ? 'Telugu Sales Agent (తెలుగు సేల్స్ అసిస్టెంట్)'
      : 'English Customer Support Agent';

    setFormData((prev) => ({
      ...prev,
      ai_language: lang,
      ai_voice: defaultVoice,
      ai_service_name: defaultServiceName,
    }));
  };

  const handleEmailChange = (val: string) => {
    setFormData((prev) => ({
      ...prev,
      email: val,
      login_email:
        prev.login_email === prev.email || !prev.login_email ? val : prev.login_email,
    }));
  };

  const handleFinanceRateSelect = (rateId: string) => {
    if (!rateId) {
      setFormData((prev) => ({ ...prev, selected_rate_id: '' }));
      return;
    }
    const rate = financeRates.find((r) => r.id === rateId);
    if (!rate) {
      setFormData((prev) => ({ ...prev, selected_rate_id: rateId }));
      return;
    }
    setFormData((prev) => ({
      ...prev,
      selected_rate_id: rate.id,
      billing_unit: rate.billing_unit || 'Per Minute',
      rate_per_minute: rate.client_rate,
    }));
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setLoading(true);

    try {
      const loginEmail = (formData.login_email || formData.email || '').trim();
      const initialPassword = (formData.initial_password || '').trim();
      if (!loginEmail) {
        setError('Login email is required.');
        setLoading(false);
        return;
      }
      if (initialPassword.length < 8) {
        setError('Initial password must be at least 8 characters.');
        setLoading(false);
        return;
      }

      const payload: MasterClientCreatePayload = {
        ...formData,
        business_name: formData.business_name || formData.name,
        login_email: loginEmail,
        initial_password: initialPassword,
        status: formData.status || 'ACTIVE',
        billing_status: formData.billing_status || 'ACTIVE',
      };

      const res = await api.createMasterClient(payload);
      setSuccessResult(res);
      onClientCreated(res.client_id);
    } catch (err: any) {
      console.error('Failed to create client:', err);
      setError(err.message || 'Unable to create client account.');
    } finally {
      setLoading(false);
    }
  };

  if (successResult) {
    return (
      <div className="bg-white rounded-2xl border border-zinc-200/90 p-8 max-w-xl mx-auto shadow-xs text-center space-y-5 animate-in fade-in zoom-in-95 duration-200">
        <div className="w-14 h-14 rounded-2xl bg-emerald-100 text-emerald-700 flex items-center justify-center mx-auto shadow-xs">
          <CheckCircle2 className="w-8 h-8" />
        </div>

        <div>
          <span className="text-[10px] font-semibold uppercase tracking-wider text-emerald-700 bg-emerald-50 px-2.5 py-0.5 rounded-full border border-emerald-200">
            Account Provisioned Successfully
          </span>
          <h2 className="text-xl font-bold text-zinc-900 mt-2">{successResult.client_name}</h2>
          <p className="text-xs text-zinc-500 mt-1">
            Share the login email and password below with the client. They sign in on the Client
            Portal, change the password once, then access their CRM.
          </p>
        </div>

        <div className="p-4 bg-zinc-50 rounded-xl border border-zinc-200 text-left space-y-2 text-xs">
          <div className="flex justify-between">
            <span className="text-zinc-500">Assigned Client ID:</span>
            <span className="font-mono font-bold text-zinc-900 bg-zinc-200/70 px-2 py-0.5 rounded text-[11px]">
              {successResult.client_id}
            </span>
          </div>
          <div className="flex justify-between">
            <span className="text-zinc-500">Business Name:</span>
            <span className="font-medium text-zinc-800">{formData.business_name}</span>
          </div>
          <div className="flex justify-between">
            <span className="text-zinc-500">Language:</span>
            <span className="font-medium text-zinc-800">{formData.ai_language}</span>
          </div>
          <div className="pt-2 border-t border-zinc-200 space-y-2">
            <p className="text-[10px] font-semibold uppercase tracking-wider text-emerald-700">
              Share these credentials · Client Portal (port 3000)
            </p>
            <div className="flex justify-between items-center gap-2">
              <span className="text-zinc-500">Login email</span>
              <span className="font-mono font-bold text-zinc-900 text-[11px] break-all text-right">
                {successResult.login_email || formData.login_email || formData.email}
              </span>
            </div>
            <div className="flex justify-between items-center gap-2">
              <span className="text-zinc-500">Password (set by admin)</span>
              <span className="font-mono font-bold text-zinc-900 bg-emerald-50 border border-emerald-200 px-2 py-0.5 rounded text-[11px]">
                {successResult.one_time_password || formData.initial_password}
              </span>
            </div>
            <p className="text-[10px] text-zinc-400">
              No email is sent. Give these credentials to the client manually.
            </p>
          </div>
          <div className="flex justify-between">
            <span className="text-zinc-500">Service Rate:</span>
            <span className="font-bold text-emerald-800 font-mono">
              ₹{formData.rate_per_minute} /{' '}
              {formData.billing_unit === 'Per Hour' ? 'hour' : 'min'}
            </span>
          </div>
        </div>

        <div className="flex items-center gap-3 pt-2">
          <button
            onClick={() => {
              setSuccessResult(null);
              const preferred =
                financeRates.find((r) => r.billing_unit === 'Per Minute') || financeRates[0];
              setFormData({
                ...DEFAULT_FORM,
                selected_rate_id: preferred ? preferred.id : '',
                billing_unit: preferred ? preferred.billing_unit || 'Per Minute' : 'Per Minute',
                rate_per_minute: preferred ? preferred.client_rate : 4.0,
              });
            }}
            className="flex-1 py-2.5 px-4 bg-zinc-100 hover:bg-zinc-200 text-zinc-800 font-semibold rounded-xl text-xs transition"
          >
            Create Another Client
          </button>
          <button
            onClick={onNavigateToClients}
            className="flex-1 py-2.5 px-4 bg-zinc-900 hover:bg-zinc-800 text-white font-semibold rounded-xl text-xs transition flex items-center justify-center gap-1.5 shadow-xs"
          >
            <span>Go to Master Clients</span>
            <ArrowRight className="w-3.5 h-3.5" />
          </button>
        </div>
      </div>
    );
  }

  return (
    <div className="space-y-6 max-w-4xl mx-auto">
      <div className="bg-white p-6 rounded-2xl border border-zinc-200/90 shadow-xs flex items-center justify-between">
        <div>
          <div className="flex items-center gap-2 mb-1">
            <span className="px-2.5 py-0.5 rounded-full text-[10px] font-semibold uppercase tracking-wider bg-emerald-50 text-emerald-800 border border-emerald-200">
              Master Creations
            </span>
            <span className="text-xs text-zinc-400 font-mono">Onboard New Client</span>
          </div>
          <h1 className="text-xl font-bold tracking-tight text-zinc-900">Create Client Account</h1>
          <p className="text-xs text-zinc-500 mt-0.5">
            Business profile, Finance Setup rate linking, AI calling, and portal login (email +
            password you set — share with the client; no mail send).
          </p>
        </div>

        <button
          onClick={onNavigateToClients}
          className="px-3 py-1.5 bg-zinc-100 hover:bg-zinc-200 text-zinc-700 rounded-lg text-xs font-medium transition"
        >
          View All Clients →
        </button>
      </div>

      {error && (
        <div className="p-4 bg-red-50 border border-red-200 rounded-xl text-red-800 text-xs flex items-center gap-2">
          <ShieldAlert className="w-4 h-4 shrink-0 text-red-600" />
          <span>{error}</span>
        </div>
      )}

      <div className="p-4 rounded-xl border border-sky-200 bg-sky-50 text-sky-950 text-xs flex items-start gap-2">
        <Lock className="w-4 h-4 mt-0.5 shrink-0 text-sky-700" />
        <div>
          <p className="font-semibold">Portal access (no email send)</p>
          <p className="text-[11px] mt-0.5 opacity-90">
            Set Login Email + Password below. After create, share those credentials with the client.
            They log in at <span className="font-mono">localhost:3000</span>, change password once,
            then use their CRM.
          </p>
        </div>
      </div>

      <form onSubmit={handleSubmit} className="space-y-6">
        {/* 1. Client & Business Identity */}
        <div className="bg-white rounded-2xl border border-zinc-200/90 p-6 shadow-xs space-y-4">
          <div className="flex items-center gap-2 text-zinc-900 font-bold text-sm border-b border-zinc-100 pb-3">
            <Building2 className="w-4 h-4 text-emerald-600" />
            <span>Client & Business Identity</span>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 gap-4 text-xs">
            <div>
              <label className="block text-zinc-700 font-semibold mb-1">Business Name *</label>
              <input
                type="text"
                placeholder="e.g. My Home Group Real Estate"
                value={formData.business_name}
                onChange={(e) => setFormData({ ...formData, business_name: e.target.value })}
                className="w-full px-3.5 py-2.5 bg-zinc-50 border border-zinc-200 rounded-xl text-zinc-900 placeholder:text-zinc-400 focus:outline-none focus:ring-1 focus:ring-zinc-900"
                required
              />
            </div>

            <div>
              <label className="block text-zinc-700 font-semibold mb-1">
                Client Contact Name (Primary) *
              </label>
              <input
                type="text"
                placeholder="e.g. Rajesh Kumar"
                value={formData.name}
                onChange={(e) => setFormData({ ...formData, name: e.target.value })}
                className="w-full px-3.5 py-2.5 bg-zinc-50 border border-zinc-200 rounded-xl text-zinc-900 placeholder:text-zinc-400 focus:outline-none focus:ring-1 focus:ring-zinc-900"
                required
              />
            </div>

            <div>
              <label className="block text-zinc-700 font-semibold mb-1">Contact Email *</label>
              <input
                type="email"
                placeholder="contact@business.com"
                value={formData.email}
                onChange={(e) => handleEmailChange(e.target.value)}
                className="w-full px-3.5 py-2.5 bg-zinc-50 border border-zinc-200 rounded-xl text-zinc-900 placeholder:text-zinc-400 focus:outline-none focus:ring-1 focus:ring-zinc-900"
                required
              />
            </div>

            <div>
              <label className="block text-zinc-700 font-semibold mb-1">Contact Phone Number *</label>
              <input
                type="tel"
                placeholder="+91 98480 12345"
                value={formData.phone}
                onChange={(e) => setFormData({ ...formData, phone: e.target.value })}
                className="w-full px-3.5 py-2.5 bg-zinc-50 border border-zinc-200 rounded-xl text-zinc-900 placeholder:text-zinc-400 focus:outline-none focus:ring-1 focus:ring-zinc-900"
                required
              />
            </div>

            <div>
              <label className="block text-zinc-700 font-semibold mb-1">Business Type</label>
              <select
                value={formData.business_type}
                onChange={(e) => setFormData({ ...formData, business_type: e.target.value })}
                className="w-full px-3.5 py-2.5 bg-zinc-50 border border-zinc-200 rounded-xl text-zinc-900 focus:outline-none font-medium"
              >
                <option value="Luxury Real Estate">Luxury Real Estate</option>
                <option value="Healthcare & Diagnostics">Healthcare & Diagnostics</option>
                <option value="Corporate Tax & Advisory">Corporate Tax & Advisory</option>
                <option value="EdTech & Career Coaching">EdTech & Career Coaching</option>
                <option value="Automobile Dealership">Automobile Dealership</option>
                <option value="Solar & Renewable Energy">Solar & Renewable Energy</option>
                <option value="Banking & Financial Services">Banking & Financial Services</option>
                <option value="General Commercial">General Commercial</option>
              </select>
            </div>

            <div>
              <label className="block text-zinc-700 font-semibold mb-1">Business Address</label>
              <input
                type="text"
                placeholder="e.g. Hitech City, Madhapur, Hyderabad - 500081"
                value={formData.address || ''}
                onChange={(e) => setFormData({ ...formData, address: e.target.value })}
                className="w-full px-3.5 py-2.5 bg-zinc-50 border border-zinc-200 rounded-xl text-zinc-900 placeholder:text-zinc-400 focus:outline-none focus:ring-1 focus:ring-zinc-900"
              />
            </div>
          </div>
        </div>

        {/* 2. Client Portal Access Setup — Master design */}
        <div className="bg-white rounded-2xl border border-zinc-200/90 p-6 shadow-xs space-y-4">
          <div className="flex items-center gap-2 text-zinc-900 font-bold text-sm border-b border-zinc-100 pb-3">
            <Lock className="w-4 h-4 text-blue-600" />
            <span>Client Portal Access Setup</span>
          </div>

          <div className="flex items-start gap-2 p-3 rounded-xl bg-blue-50/80 border border-blue-100 text-[11px] text-blue-900">
            <Lock className="w-3.5 h-3.5 mt-0.5 shrink-0" />
            <p>
              You set the login email and password here. After create, copy them from the success
              screen and give them to the client. They sign in on port 3000, change the password once,
              then get CRM access.
            </p>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 gap-4 text-xs">
            <div>
              <label className="block text-zinc-700 font-semibold mb-1">Login Email *</label>
              <input
                type="email"
                value={formData.login_email}
                onChange={(e) => setFormData({ ...formData, login_email: e.target.value })}
                placeholder="login@clientcompany.com"
                className="w-full px-3.5 py-2.5 bg-zinc-50 border border-zinc-200 rounded-xl text-zinc-900 placeholder:text-zinc-400 focus:outline-none focus:ring-1 focus:ring-zinc-900 font-mono"
                required
              />
              <p className="text-[10px] text-zinc-400 mt-1">Client uses this email to log in.</p>
            </div>

            <div>
              <label className="block text-zinc-700 font-semibold mb-1">Password (admin sets) *</label>
              <input
                type="text"
                value={formData.initial_password || ''}
                onChange={(e) => setFormData({ ...formData, initial_password: e.target.value })}
                placeholder="e.g. TempPass@2026"
                minLength={8}
                className="w-full px-3.5 py-2.5 bg-zinc-50 border border-zinc-200 rounded-xl text-zinc-900 focus:outline-none font-mono"
                required
              />
              <p className="text-[10px] text-zinc-400 mt-1">
                Min 8 characters. Share with the client — they must change it on first login.
              </p>
            </div>
          </div>
        </div>

        {/* 3. AI Calling Service Configuration */}
        <div className="bg-white rounded-2xl border border-zinc-200/90 p-6 shadow-xs space-y-4">
          <div className="flex items-center gap-2 text-zinc-900 font-bold text-sm border-b border-zinc-100 pb-3">
            <Bot className="w-4 h-4 text-purple-600" />
            <span>AI Calling Service Configuration</span>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 gap-4 text-xs">
            <div>
              <label className="block text-zinc-700 font-semibold mb-1">Language</label>
              <select
                value={formData.ai_language}
                onChange={(e) => handleLanguageChange(e.target.value)}
                className="w-full px-3.5 py-2.5 bg-zinc-50 border border-zinc-200 rounded-xl text-zinc-900 focus:outline-none font-medium"
              >
                <option value="Telugu (తెలుగు)">Telugu (తెలుగు)</option>
                <option value="English">English</option>
              </select>
            </div>

            <div>
              <label className="block text-zinc-700 font-semibold mb-1">AI Voice</label>
              <select
                value={formData.ai_voice}
                onChange={(e) => setFormData({ ...formData, ai_voice: e.target.value })}
                className="w-full px-3.5 py-2.5 bg-zinc-50 border border-zinc-200 rounded-xl text-zinc-900 focus:outline-none font-medium"
              >
                {formData.ai_language?.startsWith('Telugu') ? (
                  <>
                    <option value="te-IN-Standard-A (Female)">te-IN-Standard-A (Female)</option>
                    <option value="te-IN-Standard-B (Male)">te-IN-Standard-B (Male)</option>
                  </>
                ) : (
                  <>
                    <option value="en-IN-Standard-A (Female)">en-IN-Standard-A (Female)</option>
                    <option value="en-IN-Standard-B (Male)">en-IN-Standard-B (Male)</option>
                  </>
                )}
              </select>
            </div>
          </div>
        </div>

        {/* 4. Billing — Finance Setup rate linking + status */}
        <div className="bg-white rounded-2xl border border-zinc-200/90 p-6 shadow-xs space-y-4">
          <div className="flex items-center gap-2 text-zinc-900 font-bold text-sm border-b border-zinc-100 pb-3">
            <IndianRupee className="w-4 h-4 text-emerald-600" />
            <span>Billing Configuration & Rate Setup</span>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 gap-4 text-xs">
            <div className="md:col-span-2">
              <label className="block text-zinc-700 font-semibold mb-1">
                Active Service Rate (from Finance Setup)
              </label>
              {financeRates.length > 0 ? (
                <select
                  value={formData.selected_rate_id || ''}
                  onChange={(e) => handleFinanceRateSelect(e.target.value)}
                  className="w-full px-3.5 py-2.5 bg-zinc-50 border border-zinc-200 rounded-xl text-zinc-900 font-medium focus:outline-none"
                >
                  {financeRates.map((rate) => (
                    <option key={rate.id} value={rate.id}>
                      {rate.service_name} — ₹{rate.client_rate.toFixed(2)} / {rate.billing_unit}
                      {rate.description ? ` · ${rate.description}` : ''}
                    </option>
                  ))}
                </select>
              ) : (
                <div className="p-3 bg-amber-50 border border-amber-200 rounded-xl text-amber-800 text-xs">
                  No active rates found in Finance Setup. Please configure a rate in{' '}
                  <span className="font-semibold">Finance → Finance Setup</span> first.
                </div>
              )}
              <p className="text-[10px] text-zinc-400 mt-1">
                Only active service rates configured in Finance Setup appear here.
              </p>
            </div>

            <div>
              <label className="block text-zinc-700 font-semibold mb-1">Billing Unit</label>
              <div className="w-full px-3.5 py-2.5 bg-zinc-100/80 border border-zinc-200 rounded-xl text-zinc-900 font-semibold flex items-center justify-between">
                <span>{formData.billing_unit || 'Per Minute'}</span>
                <span className="text-[10px] text-emerald-700 bg-emerald-50 border border-emerald-200 font-medium px-2 py-0.5 rounded-full">
                  From Finance Catalog
                </span>
              </div>
            </div>

            <div>
              <label className="block text-zinc-700 font-semibold mb-1">
                Rate Amount (₹ / {formData.billing_unit === 'Per Hour' ? 'Hour' : 'Minute'}) *
              </label>
              <div className="relative">
                <span className="absolute left-3.5 top-1/2 -translate-y-1/2 text-zinc-500 font-bold">
                  ₹
                </span>
                <input
                  type="number"
                  step="0.05"
                  min="0"
                  placeholder="e.g. 4.50"
                  value={formData.rate_per_minute ?? ''}
                  onChange={(e) =>
                    setFormData({
                      ...formData,
                      rate_per_minute: parseFloat(e.target.value) || 0,
                    })
                  }
                  className="w-full pl-8 pr-3.5 py-2.5 bg-zinc-50 border border-zinc-200 rounded-xl text-zinc-900 font-mono font-bold text-sm focus:outline-none focus:ring-1 focus:ring-zinc-900"
                  required
                />
              </div>
            </div>

          </div>
        </div>

        <div className="flex items-center justify-end gap-3 pt-2">
          <button
            type="button"
            onClick={onNavigateToClients}
            className="px-5 py-2.5 bg-zinc-100 hover:bg-zinc-200 text-zinc-700 rounded-xl text-xs font-semibold transition"
          >
            Cancel
          </button>

          <button
            type="submit"
            disabled={loading}
            className="px-6 py-2.5 bg-zinc-900 hover:bg-zinc-800 text-white rounded-xl text-xs font-bold transition flex items-center gap-2 shadow-sm disabled:opacity-50"
          >
            {loading ? (
              <>
                <RefreshCw className="w-4 h-4 animate-spin text-emerald-400" />
                <span>Creating Client Account...</span>
              </>
            ) : (
              <>
                <UserPlus className="w-4 h-4 text-emerald-400" />
                <span>CREATE CLIENT</span>
              </>
            )}
          </button>
        </div>
      </form>
    </div>
  );
};
