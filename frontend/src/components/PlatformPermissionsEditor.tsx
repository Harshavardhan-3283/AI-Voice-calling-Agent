import React from 'react';
import { PlatformPermissions } from '../types';

export const DEFAULT_PLATFORM_PERMISSIONS: PlatformPermissions = {
  max_projects: 0,
  project_creation_enabled: false,
  whatsapp_integration: false,
  auto_call_on: { connection_failed: false, busy: false, not_answered: false },
  bulk_calling_enabled: false,
  max_bulk_calling: 0,
  sub_users_enabled: false,
  max_users: 0,
  max_roles: 0,
  training_room_steps: { step1: false, step2: false, step3: false },
  billing_type: 'PAYG',
  minutes_restriction_enabled: false,
  calling_minutes_limit: 0,
};

const inputClass =
  'w-full px-3.5 py-2.5 bg-zinc-50 border border-zinc-200 rounded-xl text-zinc-900 placeholder:text-zinc-400 focus:outline-none focus:ring-1 focus:ring-zinc-900';

const inputErrorClass =
  'w-full px-3.5 py-2.5 bg-rose-50 border border-rose-300 rounded-xl text-zinc-900 placeholder:text-zinc-400 focus:outline-none focus:ring-1 focus:ring-rose-400';

interface PlatformPermissionsEditorProps {
  perms: PlatformPermissions;
  onChange: (next: PlatformPermissions) => void;
  ratePerMinute: number | '';
  onRateChange: (rate: number | '') => void;
}

function hasTrainingStep(perms: PlatformPermissions): boolean {
  const s = perms.training_room_steps;
  return Boolean(s?.step1 || s?.step2 || s?.step3);
}

/** Parse a required positive integer (≥ 1). Empty / invalid → 0 (fails validation). */
function parseRequiredPositive(raw: string): number {
  if (raw.trim() === '') return 0;
  const n = parseInt(raw, 10);
  if (!Number.isFinite(n) || n < 1) return 0;
  return n;
}

export function validatePlatformPermissionsForm(
  perms: PlatformPermissions,
  ratePerMinute: number | ''
): string | null {
  if (perms.project_creation_enabled) {
    if (!perms.max_projects || perms.max_projects < 1) {
      return 'Project access is on — enter a number of projects from 1 upward.';
    }
  }
  if (perms.bulk_calling_enabled) {
    if (!perms.max_bulk_calling || perms.max_bulk_calling < 1) {
      return 'Bulk calling is on — enter how many calls at a time (1 or more). Cannot be empty.';
    }
  }
  if (perms.sub_users_enabled) {
    if (!perms.max_users || perms.max_users < 1) {
      return 'Sub-users is on — enter how many sub-user accounts (1 or more). Cannot be empty.';
    }
    if (perms.max_users !== perms.max_roles) {
      return 'Sub-user count must equal role creation slots.';
    }
  }
  if (!hasTrainingStep(perms)) {
    return 'Training room access — select at least one of Step 1, Step 2, or Step 3.';
  }

  const rateRaw = ratePerMinute === '' || ratePerMinute === null || ratePerMinute === undefined
    ? NaN
    : Number(ratePerMinute);
  if (!Number.isFinite(rateRaw) || rateRaw <= 0) {
    return (perms.billing_type || 'PAYG') === 'RESTRICTED'
      ? 'Restricted billing requires a per-minute rate greater than 0.'
      : 'Pay as you go requires a per-minute rate greater than 0.';
  }
  if ((perms.billing_type || 'PAYG') === 'RESTRICTED') {
    if (!perms.calling_minutes_limit || perms.calling_minutes_limit < 1) {
      return 'Restricted billing — enter max minutes (1 or more). Cannot be empty.';
    }
  }
  return null;
}

export const PlatformPermissionsEditor: React.FC<PlatformPermissionsEditorProps> = ({
  perms,
  onChange,
  ratePerMinute,
  onRateChange,
}) => {
  const set = <K extends keyof PlatformPermissions>(key: K, value: PlatformPermissions[K]) => {
    onChange({ ...perms, [key]: value });
  };

  const setCap = (n: number) => {
    onChange({ ...perms, max_users: n, max_roles: n });
  };

  const toggleTrainingStep = (key: 'step1' | 'step2' | 'step3') => {
    const steps = perms.training_room_steps || { step1: false, step2: false, step3: false };
    set('training_room_steps', { ...steps, [key]: !steps[key] });
  };

  const projectInvalid =
    !!perms.project_creation_enabled && (!perms.max_projects || perms.max_projects < 1);
  const bulkInvalid =
    !!perms.bulk_calling_enabled && (!perms.max_bulk_calling || perms.max_bulk_calling < 1);
  const usersInvalid =
    !!perms.sub_users_enabled && (!perms.max_users || perms.max_users < 1);
  const rateInvalid =
    ratePerMinute === '' || ratePerMinute === null || Number(ratePerMinute) <= 0;
  const minutesInvalid =
    (perms.billing_type || 'PAYG') === 'RESTRICTED' &&
    (!perms.calling_minutes_limit || perms.calling_minutes_limit < 1);
  const trainingInvalid = !hasTrainingStep(perms);

  return (
    <div className="space-y-5 text-xs">
      <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
        <div className="space-y-2 p-3 rounded-xl border border-zinc-200 bg-zinc-50/50">
          <label className="flex items-center gap-2 font-semibold text-zinc-800 cursor-pointer">
            <input
              type="checkbox"
              checked={!!perms.project_creation_enabled}
              onChange={(e) => {
                const on = e.target.checked;
                onChange({
                  ...perms,
                  project_creation_enabled: on,
                  max_projects: on ? Math.max(1, perms.max_projects || 1) : 0,
                });
              }}
              className="rounded border-zinc-300"
            />
            Project creation access
          </label>
          {perms.project_creation_enabled && (
            <div>
              <label className="block text-zinc-600 mb-1">
                Max projects (1 – ∞) *
              </label>
              <input
                type="number"
                min={1}
                step={1}
                required
                value={perms.max_projects >= 1 ? perms.max_projects : ''}
                onChange={(e) => set('max_projects', parseRequiredPositive(e.target.value))}
                onBlur={() => {
                  if (perms.project_creation_enabled && (!perms.max_projects || perms.max_projects < 1)) {
                    set('max_projects', 1);
                  }
                }}
                className={projectInvalid ? inputErrorClass : inputClass}
                placeholder="e.g. 5"
              />
              {projectInvalid && (
                <p className="text-[10px] text-rose-600 mt-1">Required — enter 1 or more.</p>
              )}
            </div>
          )}
        </div>

        <div className="space-y-2 p-3 rounded-xl border border-zinc-200 bg-zinc-50/50">
          <label className="flex items-center gap-2 font-semibold text-zinc-800 cursor-pointer">
            <input
              type="checkbox"
              checked={!!perms.bulk_calling_enabled}
              onChange={(e) => {
                const on = e.target.checked;
                onChange({
                  ...perms,
                  bulk_calling_enabled: on,
                  max_bulk_calling: on ? Math.max(1, perms.max_bulk_calling || 1) : 0,
                });
              }}
              className="rounded border-zinc-300"
            />
            Bulk calling
          </label>
          {perms.bulk_calling_enabled && (
            <div>
              <label className="block text-zinc-600 mb-1">Calls at a time (1 – ∞) *</label>
              <input
                type="number"
                min={1}
                step={1}
                required
                value={perms.max_bulk_calling >= 1 ? perms.max_bulk_calling : ''}
                onChange={(e) => set('max_bulk_calling', parseRequiredPositive(e.target.value))}
                onBlur={() => {
                  if (perms.bulk_calling_enabled && (!perms.max_bulk_calling || perms.max_bulk_calling < 1)) {
                    set('max_bulk_calling', 1);
                  }
                }}
                className={bulkInvalid ? inputErrorClass : inputClass}
                placeholder="e.g. 10"
              />
              {bulkInvalid && (
                <p className="text-[10px] text-rose-600 mt-1">Required — cannot be empty.</p>
              )}
            </div>
          )}
        </div>

        <div className="space-y-2 p-3 rounded-xl border border-zinc-200 bg-zinc-50/50">
          <label className="flex items-center gap-2 font-semibold text-zinc-800 cursor-pointer">
            <input
              type="checkbox"
              checked={!!perms.sub_users_enabled}
              onChange={(e) => {
                const on = e.target.checked;
                const n = on ? Math.max(1, perms.max_users || 1) : 0;
                onChange({
                  ...perms,
                  sub_users_enabled: on,
                  max_users: n,
                  max_roles: n,
                });
              }}
              className="rounded border-zinc-300"
            />
            Sub-users & roles creation
          </label>
          {perms.sub_users_enabled && (
            <div>
              <label className="block text-zinc-600 mb-1">
                Sub-user accounts (= role slots, 1 – ∞) *
              </label>
              <input
                type="number"
                min={1}
                step={1}
                required
                value={perms.max_users >= 1 ? perms.max_users : ''}
                onChange={(e) => setCap(parseRequiredPositive(e.target.value))}
                onBlur={() => {
                  if (perms.sub_users_enabled && (!perms.max_users || perms.max_users < 1)) {
                    setCap(1);
                  }
                }}
                className={usersInvalid ? inputErrorClass : inputClass}
                placeholder="e.g. 3"
              />
              {usersInvalid ? (
                <p className="text-[10px] text-rose-600 mt-1">Required — cannot be empty.</p>
              ) : (
                <p className="text-[10px] text-zinc-400 mt-1">
                  Max users and max roles stay equal.
                </p>
              )}
            </div>
          )}
        </div>

        <div className="space-y-2 p-3 rounded-xl border border-zinc-200 bg-zinc-50/50">
          <label className="flex items-center gap-2 font-semibold text-zinc-800 cursor-pointer">
            <input
              type="checkbox"
              checked={!!perms.whatsapp_integration}
              onChange={(e) => set('whatsapp_integration', e.target.checked)}
              className="rounded border-zinc-300"
            />
            WhatsApp / auto follow-up
          </label>
          <p className="text-[10px] text-zinc-400">
            When off, WhatsApp settings stay hidden in the client portal.
          </p>
        </div>
      </div>

      <div className={`space-y-2 ${trainingInvalid ? 'p-3 rounded-xl border border-rose-300 bg-rose-50/40' : ''}`}>
        <p className="font-semibold text-zinc-700">Training room access *</p>
        <p className="text-[10px] text-zinc-400">
          Select at least one step (any combination: 1, 1+2, 2+3, all, etc.).
        </p>
        <div className="flex flex-wrap gap-2">
          {(
            [
              ['step1', 'Step 1'],
              ['step2', 'Step 2'],
              ['step3', 'Step 3'],
            ] as const
          ).map(([key, label]) => {
            const on = !!perms.training_room_steps?.[key];
            return (
              <button
                key={key}
                type="button"
                onClick={() => toggleTrainingStep(key)}
                className={`px-3 py-1.5 rounded-lg border text-[11px] font-semibold ${
                  on
                    ? 'bg-zinc-900 text-white border-zinc-900'
                    : 'bg-white text-zinc-600 border-zinc-200'
                }`}
              >
                {label}
              </button>
            );
          })}
        </div>
        {trainingInvalid && (
          <p className="text-[10px] text-rose-600">Select at least one training step.</p>
        )}
      </div>

      <div className="space-y-3 border-t border-zinc-100 pt-4">
        <p className="font-semibold text-zinc-700">Billing *</p>
        <div className="flex flex-wrap gap-2">
          {(
            [
              ['PAYG', 'Pay as you go (rate only)'],
              ['RESTRICTED', 'Restricted (rate + max minutes)'],
            ] as const
          ).map(([id, label]) => (
            <button
              key={id}
              type="button"
              onClick={() =>
                onChange({
                  ...perms,
                  billing_type: id,
                  minutes_restriction_enabled: id === 'RESTRICTED',
                  calling_minutes_limit:
                    id === 'RESTRICTED'
                      ? Math.max(1, perms.calling_minutes_limit || 1)
                      : 0,
                })
              }
              className={`px-3 py-1.5 rounded-lg border text-[11px] font-semibold ${
                (perms.billing_type || 'PAYG') === id
                  ? 'bg-zinc-900 text-white border-zinc-900'
                  : 'bg-zinc-50 text-zinc-600 border-zinc-200'
              }`}
            >
              {label}
            </button>
          ))}
        </div>
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4 max-w-xl">
          <div>
            <label className="block text-zinc-700 font-semibold mb-1">
              Per-minute rate (₹) *{' '}
              <span className="font-normal text-zinc-400">
                ({(perms.billing_type || 'PAYG') === 'RESTRICTED' ? 'Restricted' : 'Pay as you go'})
              </span>
            </label>
            <input
              type="number"
              min={0.01}
              step={0.01}
              required
              value={ratePerMinute}
              onChange={(e) => {
                const v = e.target.value;
                if (v.trim() === '') {
                  onRateChange('');
                  return;
                }
                const n = parseFloat(v);
                onRateChange(Number.isFinite(n) ? n : '');
              }}
              className={rateInvalid ? inputErrorClass : inputClass}
              placeholder="e.g. 4.50"
            />
            {rateInvalid && (
              <p className="text-[10px] text-rose-600 mt-1">Rate is required and must be greater than 0.</p>
            )}
          </div>
          {(perms.billing_type || 'PAYG') === 'RESTRICTED' && (
            <div>
              <label className="block text-zinc-700 font-semibold mb-1">Max minutes (1 – ∞) *</label>
              <input
                type="number"
                min={1}
                step={1}
                required
                value={
                  perms.calling_minutes_limit >= 1 ? perms.calling_minutes_limit : ''
                }
                onChange={(e) =>
                  set('calling_minutes_limit', parseRequiredPositive(e.target.value))
                }
                onBlur={() => {
                  if (!perms.calling_minutes_limit || perms.calling_minutes_limit < 1) {
                    set('calling_minutes_limit', 1);
                  }
                }}
                className={minutesInvalid ? inputErrorClass : inputClass}
                placeholder="e.g. 1000"
              />
              {minutesInvalid && (
                <p className="text-[10px] text-rose-600 mt-1">Required for Restricted billing.</p>
              )}
            </div>
          )}
        </div>
      </div>
    </div>
  );
};
