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

const PLAN_PRICE: Record<string, string> = {
  starter: '₹1,999',
  basic: '₹1,999',
  growth: '₹7,999',
  pro: '₹7,999',
  business: '₹19,999',
  enterprise: '₹19,999',
};

function yn(v: boolean) {
  return v ? 'Enabled' : 'Disabled';
}

function planDisplayName(raw?: string | null): string {
  const key = String(raw || '')
    .toLowerCase()
    .replace(/[-_]/g, ' ')
    .trim();
  if (key.includes('starter') || key.includes('basic') || key.includes('1999')) return 'Starter';
  if (key.includes('business') || key.includes('enterprise') || key.includes('19999')) return 'Business';
  if (key.includes('growth') || key.includes('pro') || key.includes('7999')) return 'Growth';
  if (!key) return 'Subscription';
  return key.replace(/\b\w/g, (c) => c.toUpperCase());
}

function planPriceLabel(raw?: string | null, explicit?: string | null): string {
  if (explicit && String(explicit).trim()) {
    // Normalize "₹7,999 / month" → "₹7,999"
    return String(explicit).replace(/\s*\/\s*month/i, '').trim();
  }
  const key = String(raw || '')
    .toLowerCase()
    .replace(/[-_\s]/g, '');
  for (const [id, price] of Object.entries(PLAN_PRICE)) {
    if (key.includes(id) || key.includes(price.replace(/[₹,]/g, ''))) return price;
  }
  if (key.includes('1999')) return PLAN_PRICE.starter;
  if (key.includes('19999')) return PLAN_PRICE.business;
  if (key.includes('7999')) return PLAN_PRICE.growth;
  return '—';
}

interface PlatformPermissionsPanelProps {
  permissions?: PlatformPermissions | null;
  ratePerMinute?: number | null;
  /** PAYG | SUBSCRIPTION | RESTRICTED */
  billingMode?: string | null;
  planTier?: string | null;
  subscriptionAmount?: string | null;
  title?: string;
  subtitle?: string;
  className?: string;
}

export const PlatformPermissionsPanel: React.FC<PlatformPermissionsPanelProps> = ({
  permissions,
  ratePerMinute,
  billingMode,
  planTier,
  subscriptionAmount,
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

  const mode = String(billingMode || '').toUpperCase();
  const isSubscription =
    mode === 'SUBSCRIPTION' ||
    Boolean(p.subscription_plan_id) ||
    Boolean(p.subscription_plan_name);

  const planName =
    p.subscription_plan_name ||
    planDisplayName(planTier || p.subscription_plan_id);
  const price = planPriceLabel(
    planTier || p.subscription_plan_id || p.subscription_plan_name,
    subscriptionAmount
  );

  const billingValue = isSubscription
    ? `Subscription · ${planName} · ${price}`
    : (p.billing_type || 'PAYG') === 'RESTRICTED'
      ? `Restricted · ₹${ratePerMinute ?? '—'}/min · max ${p.calling_minutes_limit || 0} min`
      : `Pay as you go · ₹${ratePerMinute ?? '—'}/min`;

  const rows: Array<{ label: string; value: string }> = [
    {
      label: 'Project creation',
      value: p.unlimited_projects
        ? 'Enabled · unlimited'
        : p.project_creation_enabled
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
      label: isSubscription ? 'Subscription' : 'Billing',
      value: billingValue,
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
