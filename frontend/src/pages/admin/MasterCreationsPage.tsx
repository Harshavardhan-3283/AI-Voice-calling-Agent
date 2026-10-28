import React, { useEffect, useState } from 'react';
import {
  UserPlus,
  Building2,
  CheckCircle2,
  ArrowRight,
  ArrowLeft,
  RefreshCw,
  ShieldAlert,
  Shield,
  Inbox,
} from 'lucide-react';
import { api } from '../../services/api';
import { MasterClientCreatePayload, PlatformPermissions } from '../../types';
import { validateEmailField, validatePhoneField, requireTrimmed } from '../../utils/validation';
import {
  DEFAULT_PLATFORM_PERMISSIONS,
  PlatformPermissionsEditor,
  validatePlatformPermissionsForm,
} from '../../components/PlatformPermissionsEditor';

interface MasterCreationsPageProps {
  onClientCreated: (clientId: string) => void;
  onNavigateToClients: () => void;
}

const PREFILL_STORAGE_KEY = 'master_creation_prefill';

const DEFAULT_PERMISSIONS: PlatformPermissions = { ...DEFAULT_PLATFORM_PERMISSIONS };

const DEFAULT_FORM: MasterClientCreatePayload = {
  business_name: '',
  phone: '',
  address: '',
  name: '',
  email: '',
  billing_status: 'ACTIVE',
  status: 'ACTIVE',
  platform_permissions: { ...DEFAULT_PERMISSIONS },
};

const inputClass =
  'w-full px-3.5 py-2.5 bg-zinc-50 border border-zinc-200 rounded-xl text-zinc-900 placeholder:text-zinc-400 focus:outline-none focus:ring-1 focus:ring-zinc-900';

export const MasterCreationsPage: React.FC<MasterCreationsPageProps> = ({
  onClientCreated,
  onNavigateToClients,
}) => {
  const [step, setStep] = useState<1 | 2>(1);
  const [formData, setFormData] = useState<MasterClientCreatePayload>({ ...DEFAULT_FORM });
  const [perms, setPerms] = useState<PlatformPermissions>({ ...DEFAULT_PERMISSIONS });
  const [ratePerMinute, setRatePerMinute] = useState<number | ''>('');
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [sourceEnquiryId, setSourceEnquiryId] = useState<string | null>(null);
  const [successResult, setSuccessResult] = useState<{
    client_id: string;
    client_name: string;
    message: string;
    login_email?: string;
    one_time_password?: string;
  } | null>(null);

  useEffect(() => {
    try {
      const raw = sessionStorage.getItem(PREFILL_STORAGE_KEY);
      if (!raw) return;
      sessionStorage.removeItem(PREFILL_STORAGE_KEY);
      const data = JSON.parse(raw) as {
        source_enquiry_id?: string;
        business_name?: string;
        address?: string;
        name?: string;
        phone?: string;
        email?: string;
      };
      setFormData((prev) => ({
        ...prev,
        business_name: data.business_name || prev.business_name,
        address: data.address || prev.address,
        name: data.name || prev.name,
        phone: data.phone || prev.phone,
        email: data.email || prev.email,
        source_enquiry_id: data.source_enquiry_id || undefined,
      }));
      if (data.source_enquiry_id) {
        setSourceEnquiryId(data.source_enquiry_id);
      }
      setStep(1);
    } catch {
      // ignore malformed prefill
    }
  }, []);

  const validateStep1 = (): string | null => {
    return (
      requireTrimmed(formData.business_name, 'Business name') ||
      requireTrimmed(formData.address || '', 'Business address') ||
      requireTrimmed(formData.name, 'Authorized signatory name') ||
      validatePhoneField(formData.phone, true) ||
      validateEmailField(formData.email, true)
    );
  };

  const goNext = () => {
    const err = validateStep1();
    if (err) {
      setError(err);
      return;
    }
    setError(null);
    setStep(2);
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    const permErr = validatePlatformPermissionsForm(perms, ratePerMinute);
    if (permErr) {
      setError(permErr);
      return;
    }

    setLoading(true);
    try {
      const rate =
        typeof ratePerMinute === 'number' ? ratePerMinute : parseFloat(String(ratePerMinute));
      const payload: MasterClientCreatePayload = {
        ...formData,
        business_name: formData.business_name.trim(),
        name: formData.name.trim(),
        email: formData.email.trim().toLowerCase(),
        phone: formData.phone.trim(),
        address: formData.address?.trim(),
        status: 'ACTIVE',
        billing_status: 'ACTIVE',
        rate_per_minute: rate,
        billing_type: perms.billing_type || 'PAYG',
        source_enquiry_id: sourceEnquiryId || formData.source_enquiry_id || undefined,
        platform_permissions: {
          ...perms,
          auto_call_on: {
            connection_failed: false,
            busy: false,
            not_answered: false,
          },
        },
      };
      const res = await api.createMasterClient(payload);
      setSuccessResult(res);
      setSourceEnquiryId(null);
      onClientCreated(res.client_id);
    } catch (err: any) {
      setError(err.message || 'Unable to create client account.');
    } finally {
      setLoading(false);
    }
  };

  if (successResult) {
    return (
      <div className="bg-white rounded-2xl border border-zinc-200/90 p-8 max-w-xl mx-auto shadow-xs text-center space-y-5">
        <div className="w-14 h-14 rounded-2xl bg-emerald-100 text-emerald-700 flex items-center justify-center mx-auto">
          <CheckCircle2 className="w-8 h-8" />
        </div>
        <div>
          <span className="text-[10px] font-semibold uppercase tracking-wider text-emerald-700 bg-emerald-50 px-2.5 py-0.5 rounded-full border border-emerald-200">
            Account provisioned
          </span>
          <h2 className="text-xl font-bold text-zinc-900 mt-2">{successResult.client_name}</h2>
          <p className="text-xs text-zinc-500 mt-1">
            Share the login email and one-time password with the client. They sign in on port 3000 and
            change the password once.
          </p>
        </div>
        <div className="p-4 bg-zinc-50 rounded-xl border border-zinc-200 text-left space-y-2 text-xs">
          <div className="flex justify-between gap-2">
            <span className="text-zinc-500">Client ID</span>
            <span className="font-mono font-bold text-zinc-900">{successResult.client_id}</span>
          </div>
          <div className="flex justify-between gap-2">
            <span className="text-zinc-500">Login email</span>
            <span className="font-mono font-bold text-zinc-900 break-all text-right">
              {successResult.login_email || formData.email}
            </span>
          </div>
          <div className="flex justify-between gap-2">
            <span className="text-zinc-500">One-time password</span>
            <span className="font-mono font-bold text-emerald-800 bg-emerald-50 border border-emerald-200 px-2 py-0.5 rounded">
              {successResult.one_time_password}
            </span>
          </div>
        </div>
        <div className="flex items-center gap-3 pt-2">
          <button
            onClick={() => {
              setSuccessResult(null);
              setFormData({ ...DEFAULT_FORM });
              setPerms({ ...DEFAULT_PERMISSIONS });
              setRatePerMinute('');
              setSourceEnquiryId(null);
              setStep(1);
            }}
            className="flex-1 py-2.5 px-4 bg-zinc-100 hover:bg-zinc-200 text-zinc-800 font-semibold rounded-xl text-xs"
          >
            Create another
          </button>
          <button
            onClick={onNavigateToClients}
            className="flex-1 py-2.5 px-4 bg-zinc-900 hover:bg-zinc-800 text-white font-semibold rounded-xl text-xs flex items-center justify-center gap-1.5"
          >
            Master Clients <ArrowRight className="w-3.5 h-3.5" />
          </button>
        </div>
      </div>
    );
  }

  return (
    <div className="space-y-6 max-w-3xl mx-auto">
      {sourceEnquiryId && (
        <div className="flex items-start gap-2.5 px-4 py-3 rounded-xl bg-emerald-50 border border-emerald-200 text-xs text-emerald-900">
          <Inbox className="w-4 h-4 shrink-0 mt-0.5" />
          <div>
            <div className="font-semibold">Prefill from business enquiry</div>
            <p className="text-emerald-800/80 mt-0.5">
              Enquiry <span className="font-mono font-bold">{sourceEnquiryId}</span> details are loaded
              below. Review and complete remaining fields, then submit to create the client. Cancelling
              leaves the enquiry unchanged.
            </p>
          </div>
        </div>
      )}
      <div className="bg-white p-6 rounded-2xl border border-zinc-200/90 shadow-xs flex items-center justify-between gap-4">
        <div>
          <div className="flex items-center gap-2 mb-1">
            <span className="px-2.5 py-0.5 rounded-full text-[10px] font-semibold uppercase tracking-wider bg-emerald-50 text-emerald-800 border border-emerald-200">
              Master Creations
            </span>
            <span className="text-xs text-zinc-400 font-mono">
              Step {step} of 2
            </span>
          </div>
          <h1 className="text-xl font-bold tracking-tight text-zinc-900">
            {step === 1 ? 'Create Client Account' : 'Platform Permissions Setup'}
          </h1>
          <p className="text-xs text-zinc-500 mt-0.5">
            {step === 1
              ? 'Business name, address, signatory, phone, email (portal login).'
              : 'Projects, bulk calling, sub-users, WhatsApp, training, billing.'}
          </p>
        </div>
        <button
          onClick={onNavigateToClients}
          className="px-3 py-1.5 bg-zinc-100 hover:bg-zinc-200 text-zinc-700 rounded-lg text-xs font-medium shrink-0"
        >
          View All Clients →
        </button>
      </div>

      {error && (
        <div className="p-4 bg-red-50 border border-red-200 rounded-xl text-red-800 text-xs flex items-center gap-2">
          <ShieldAlert className="w-4 h-4 shrink-0" />
          <span>{error}</span>
        </div>
      )}

      {step === 1 ? (
        <div className="space-y-6">
          <div className="bg-white rounded-2xl border border-zinc-200/90 p-6 shadow-xs space-y-4">
            <div className="flex items-center gap-2 text-zinc-900 font-bold text-sm border-b border-zinc-100 pb-3">
              <Building2 className="w-4 h-4 text-emerald-600" />
              <span>Business details</span>
            </div>
            <div className="grid grid-cols-1 md:grid-cols-2 gap-4 text-xs">
              <div className="md:col-span-2">
                <label className="block text-zinc-700 font-semibold mb-1">Business name *</label>
                <input
                  type="text"
                  value={formData.business_name}
                  onChange={(e) => setFormData({ ...formData, business_name: e.target.value })}
                  className={inputClass}
                  placeholder="e.g. Acme Healthcare Pvt Ltd"
                  required
                />
              </div>
              <div className="md:col-span-2">
                <label className="block text-zinc-700 font-semibold mb-1">Business address *</label>
                <input
                  type="text"
                  value={formData.address || ''}
                  onChange={(e) => setFormData({ ...formData, address: e.target.value })}
                  className={inputClass}
                  placeholder="Street, city, pincode"
                  required
                />
              </div>
              <div>
                <label className="block text-zinc-700 font-semibold mb-1">
                  Authorized signatory name *
                </label>
                <input
                  type="text"
                  value={formData.name}
                  onChange={(e) => setFormData({ ...formData, name: e.target.value })}
                  className={inputClass}
                  placeholder="Full name"
                  required
                />
              </div>
              <div>
                <label className="block text-zinc-700 font-semibold mb-1">Phone *</label>
                <input
                  type="tel"
                  value={formData.phone}
                  onChange={(e) => setFormData({ ...formData, phone: e.target.value })}
                  className={inputClass}
                  placeholder="+91 …"
                  required
                />
              </div>
              <div className="md:col-span-2">
                <label className="block text-zinc-700 font-semibold mb-1">Email *</label>
                <input
                  type="email"
                  value={formData.email}
                  onChange={(e) => setFormData({ ...formData, email: e.target.value })}
                  className={inputClass}
                  placeholder="name@company.com"
                  pattern="[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}"
                  title="Enter a valid email like name@company.com"
                  required
                />
                <p className="text-[10px] text-zinc-400 mt-1">
                  This email is the Client Portal login. Must be a valid email format.
                </p>
              </div>
            </div>
          </div>

          <div className="flex justify-end gap-3">
            <button
              type="button"
              onClick={onNavigateToClients}
              className="px-5 py-2.5 bg-zinc-100 hover:bg-zinc-200 text-zinc-700 rounded-xl text-xs font-semibold"
            >
              Cancel
            </button>
            <button
              type="button"
              onClick={goNext}
              className="px-6 py-2.5 bg-zinc-900 hover:bg-zinc-800 text-white rounded-xl text-xs font-bold flex items-center gap-2"
            >
              Next: Permissions <ArrowRight className="w-4 h-4" />
            </button>
          </div>
        </div>
      ) : (
        <form onSubmit={handleSubmit} className="space-y-6">
          <div className="bg-white rounded-2xl border border-zinc-200/90 p-6 shadow-xs space-y-5">
            <div className="flex items-center gap-2 text-zinc-900 font-bold text-sm border-b border-zinc-100 pb-3">
              <Shield className="w-4 h-4 text-emerald-600" />
              <span>Platform permissions</span>
            </div>
            <PlatformPermissionsEditor
              perms={perms}
              onChange={setPerms}
              ratePerMinute={ratePerMinute}
              onRateChange={setRatePerMinute}
            />
          </div>

          <div className="flex justify-between gap-3">
            <button
              type="button"
              onClick={() => {
                setError(null);
                setStep(1);
              }}
              className="px-5 py-2.5 bg-zinc-100 hover:bg-zinc-200 text-zinc-700 rounded-xl text-xs font-semibold flex items-center gap-1.5"
            >
              <ArrowLeft className="w-3.5 h-3.5" /> Back
            </button>
            <button
              type="submit"
              disabled={loading}
              className="px-6 py-2.5 bg-zinc-900 hover:bg-zinc-800 text-white rounded-xl text-xs font-bold flex items-center gap-2 disabled:opacity-50"
            >
              {loading ? (
                <>
                  <RefreshCw className="w-4 h-4 animate-spin" /> Creating…
                </>
              ) : (
                <>
                  <UserPlus className="w-4 h-4 text-emerald-400" /> CREATE CLIENT
                </>
              )}
            </button>
          </div>
        </form>
      )}
    </div>
  );
};
