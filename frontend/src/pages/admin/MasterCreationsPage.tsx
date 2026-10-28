import React, { useState } from 'react';
import {
  UserPlus,
  Building2,
  CheckCircle2,
  ArrowRight,
  ArrowLeft,
  RefreshCw,
  ShieldAlert,
  Shield,
} from 'lucide-react';
import { api } from '../../services/api';
import { MasterClientCreatePayload, PlatformPermissions } from '../../types';
import { validateEmailField, validatePhoneField, requireTrimmed } from '../../utils/validation';

interface MasterCreationsPageProps {
  onClientCreated: (clientId: string) => void;
  onNavigateToClients: () => void;
}

const LANGUAGE_OPTIONS = [
  'Telugu',
  'English',
  'Hindi',
  'Kannada',
  'Tamil',
  'Malayalam',
];

const DEFAULT_PERMISSIONS: PlatformPermissions = {
  languages: ['English'],
  max_projects: 0,
  whatsapp_integration: false,
  auto_call_on: {
    connection_failed: false,
    busy: false,
    not_answered: false,
  },
  max_bulk_calling: 0,
  max_users: 1,
  max_roles: 1,
  training_room_steps: {
    step1: false,
    step2: false,
    step3: false,
  },
  minutes_restriction_enabled: false,
  calling_minutes_limit: 0,
};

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
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [successResult, setSuccessResult] = useState<{
    client_id: string;
    client_name: string;
    message: string;
    login_email?: string;
    one_time_password?: string;
  } | null>(null);

  const updatePerm = <K extends keyof PlatformPermissions>(key: K, value: PlatformPermissions[K]) => {
    setPerms((prev) => ({ ...prev, [key]: value }));
  };

  const toggleLanguage = (lang: string) => {
    setPerms((prev) => {
      const has = prev.languages.includes(lang);
      const next = has ? prev.languages.filter((l) => l !== lang) : [...prev.languages, lang];
      return { ...prev, languages: next.length ? next : ['English'] };
    });
  };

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
    if (!perms.languages.length) {
      setError('Select at least one language.');
      return;
    }
    if (perms.minutes_restriction_enabled && (!perms.calling_minutes_limit || perms.calling_minutes_limit <= 0)) {
      setError('Enter calling minutes limit when minutes restriction is enabled.');
      return;
    }

    setLoading(true);
    try {
      const payload: MasterClientCreatePayload = {
        ...formData,
        business_name: formData.business_name.trim(),
        name: formData.name.trim(),
        email: formData.email.trim().toLowerCase(),
        phone: formData.phone.trim(),
        address: formData.address?.trim(),
        status: 'ACTIVE',
        billing_status: 'ACTIVE',
        // No rate UI — backend applies its PAYG default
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
              ? 'Business details and rate. Email is the portal login.'
              : 'Set languages, project/user caps, WhatsApp, training, and minutes access.'}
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

            <div className="text-xs space-y-2">
              <label className="block text-zinc-700 font-semibold">Languages (client can use only these)</label>
              <div className="flex flex-wrap gap-2">
                {LANGUAGE_OPTIONS.map((lang) => {
                  const on = perms.languages.includes(lang);
                  return (
                    <button
                      key={lang}
                      type="button"
                      onClick={() => toggleLanguage(lang)}
                      className={`px-3 py-1.5 rounded-lg border text-[11px] font-semibold transition ${
                        on
                          ? 'bg-zinc-900 text-white border-zinc-900'
                          : 'bg-zinc-50 text-zinc-600 border-zinc-200 hover:border-zinc-400'
                      }`}
                    >
                      {lang}
                    </button>
                  );
                })}
              </div>
            </div>

            <div className="grid grid-cols-1 md:grid-cols-2 gap-4 text-xs">
              <div>
                <label className="block text-zinc-700 font-semibold mb-1">
                  Multi-project access (number)
                </label>
                <input
                  type="number"
                  min={0}
                  value={perms.max_projects}
                  onChange={(e) => updatePerm('max_projects', Math.max(0, parseInt(e.target.value, 10) || 0))}
                  className={inputClass}
                />
                <p className="text-[10px] text-zinc-400 mt-1">
                  0 = only the default project; client cannot create more.
                </p>
              </div>
              <div>
                <label className="block text-zinc-700 font-semibold mb-1">
                  Bulk calling limit (number)
                </label>
                <input
                  type="number"
                  min={0}
                  value={perms.max_bulk_calling}
                  onChange={(e) =>
                    updatePerm('max_bulk_calling', Math.max(0, parseInt(e.target.value, 10) || 0))
                  }
                  className={inputClass}
                />
              </div>
              <div>
                <label className="block text-zinc-700 font-semibold mb-1">
                  Max users client can create
                </label>
                <input
                  type="number"
                  min={0}
                  value={perms.max_users}
                  onChange={(e) => updatePerm('max_users', Math.max(0, parseInt(e.target.value, 10) || 0))}
                  className={inputClass}
                />
              </div>
              <div>
                <label className="block text-zinc-700 font-semibold mb-1">
                  Max roles client can create
                </label>
                <input
                  type="number"
                  min={0}
                  value={perms.max_roles}
                  onChange={(e) => updatePerm('max_roles', Math.max(0, parseInt(e.target.value, 10) || 0))}
                  className={inputClass}
                />
                <p className="text-[10px] text-zinc-400 mt-1">
                  e.g. 1 = only one custom role and one extra user.
                </p>
              </div>
            </div>

            <label className="flex items-center gap-2 text-xs font-semibold text-zinc-800 cursor-pointer">
              <input
                type="checkbox"
                checked={perms.whatsapp_integration}
                onChange={(e) => updatePerm('whatsapp_integration', e.target.checked)}
                className="rounded border-zinc-300"
              />
              WhatsApp integration
            </label>

            <div className="space-y-2 text-xs">
              <p className="font-semibold text-zinc-700">Training room (3 steps)</p>
              {(
                [
                  ['step1', 'Step 1'],
                  ['step2', 'Step 2'],
                  ['step3', 'Step 3'],
                ] as const
              ).map(([key, label]) => (
                <label key={key} className="flex items-center gap-2 text-zinc-700 cursor-pointer">
                  <input
                    type="checkbox"
                    checked={perms.training_room_steps[key]}
                    onChange={(e) =>
                      updatePerm('training_room_steps', {
                        ...perms.training_room_steps,
                        [key]: e.target.checked,
                      })
                    }
                    className="rounded border-zinc-300"
                  />
                  {label}
                </label>
              ))}
            </div>

            <div className="space-y-3 text-xs border-t border-zinc-100 pt-4">
              <label className="flex items-center gap-2 font-semibold text-zinc-800 cursor-pointer">
                <input
                  type="checkbox"
                  checked={perms.minutes_restriction_enabled}
                  onChange={(e) => updatePerm('minutes_restriction_enabled', e.target.checked)}
                  className="rounded border-zinc-300"
                />
                Calling minutes restriction mode
              </label>
              {perms.minutes_restriction_enabled && (
                <div className="max-w-xs">
                  <label className="block text-zinc-700 font-semibold mb-1">Minutes limit *</label>
                  <input
                    type="number"
                    min={1}
                    value={perms.calling_minutes_limit || ''}
                    onChange={(e) =>
                      updatePerm(
                        'calling_minutes_limit',
                        Math.max(0, parseInt(e.target.value, 10) || 0)
                      )
                    }
                    className={inputClass}
                    placeholder="e.g. 1000"
                  />
                  <p className="text-[10px] text-zinc-400 mt-1">
                    When used minutes reach this limit, the client cannot place new calls.
                  </p>
                </div>
              )}
            </div>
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
