import React from 'react';
import { Shield } from 'lucide-react';
import { PlatformPermissions } from '../types';

const EMPTY: PlatformPermissions = {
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

function yn(v: boolean) {
  return v ? 'Enabled' : 'Disabled';
}

interface PlatformPermissionsPanelProps {
  permissions?: PlatformPermissions | null;
  ratePerMinute?: number | null;
  title?: string;
  subtitle?: string;
  className?: string;
}

export const PlatformPermissionsPanel: React.FC<PlatformPermissionsPanelProps> = ({
  permissions,
  ratePerMinute,
  title = 'Platform Permissions Setup',
  subtitle = 'Limits and features assigned by the platform admin',
  className = '',
}) => {
  const p = permissions || EMPTY;
  const training = [
    p.training_room_steps?.step1 ? 'Step 1' : null,
    p.training_room_steps?.step2 ? 'Step 2' : null,
    p.training_room_steps?.step3 ? 'Step 3' : null,
  ]
    .filter(Boolean)
    .join(', ') || 'None';

  const rows: Array<{ label: string; value: string }> = [
    {
      label: 'Project creation',
      value: p.project_creation_enabled
        ? `Enabled · max ${p.max_projects}`
        : 'Disabled (default project only)',
    },
    {
      label: 'Bulk calling',
      value: p.bulk_calling_enabled
        ? `Enabled · ${p.max_bulk_calling} at a time`
        : 'Disabled',
    },
    {
      label: 'Sub-users & roles',
      value: p.sub_users_enabled
        ? `Enabled · ${p.max_users} users = ${p.max_roles} roles`
        : 'Disabled',
    },
    { label: 'WhatsApp / follow-up', value: yn(!!p.whatsapp_integration) },
    { label: 'Training room', value: training },
    {
      label: 'Billing',
      value:
        (p.billing_type || 'PAYG') === 'RESTRICTED'
          ? `Restricted · ₹${ratePerMinute ?? '—'}/min · max ${p.calling_minutes_limit || 0} min`
          : `Pay as you go · ₹${ratePerMinute ?? '—'}/min`,
    },
  ];

  return (
    <div className={`bg-white rounded-2xl border border-zinc-200/90 shadow-xs overflow-hidden ${className}`}>
      <div className="px-5 py-3.5 border-b border-zinc-100 flex items-start gap-2">
        <Shield className="w-4 h-4 text-emerald-600 mt-0.5 shrink-0" />
        <div>
          <h3 className="text-xs font-bold text-zinc-900 uppercase tracking-wider">{title}</h3>
          <p className="text-[11px] text-zinc-500 mt-0.5">{subtitle}</p>
        </div>
      </div>
      {!permissions ? (
        <p className="p-5 text-xs text-zinc-400">No platform permissions configured for this client.</p>
      ) : (
        <div className="p-5 grid grid-cols-1 sm:grid-cols-2 gap-3 text-xs">
          {rows.map((row) => (
            <div
              key={row.label}
              className="p-3 bg-zinc-50 rounded-xl border border-zinc-200/80"
            >
              <p className="text-[10px] font-semibold uppercase tracking-wider text-zinc-400 mb-0.5">
                {row.label}
              </p>
              <p className="font-semibold text-zinc-900">{row.value}</p>
            </div>
          ))}
        </div>
      )}
    </div>
  );
};
