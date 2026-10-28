import React from 'react';

export type HistoryColumn = {
  key: string;
  label: string;
  render: (row: Record<string, unknown>) => React.ReactNode;
};

interface ChangeHistoryTableProps {
  title: string;
  columns: HistoryColumn[];
  rows: Array<Record<string, unknown>>;
  emptyText?: string;
}

/** Compact previous / current / effective-from history (billing & permissions). */
export const ChangeHistoryTable: React.FC<ChangeHistoryTableProps> = ({
  title,
  columns,
  rows,
  emptyText = 'No history yet.',
}) => {
  return (
    <div className="bg-white rounded-2xl border border-zinc-200/90 overflow-hidden shadow-xs">
      <div className="px-4 py-3 border-b border-zinc-100">
        <h3 className="text-xs font-bold uppercase tracking-wider text-zinc-800">{title}</h3>
      </div>
      {rows.length === 0 ? (
        <p className="p-4 text-xs text-zinc-400">{emptyText}</p>
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full text-xs border-collapse">
            <thead>
              <tr className="bg-sky-50 text-sky-900">
                {columns.map((c) => (
                  <th
                    key={c.key}
                    className="text-left font-bold uppercase tracking-wider px-4 py-2.5 border-b border-sky-100"
                  >
                    {c.label}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {rows.map((row, i) => (
                <tr key={i} className="border-b border-zinc-100 last:border-0">
                  {columns.map((c) => (
                    <td key={c.key} className="px-4 py-3 text-zinc-800 align-top">
                      {c.render(row)}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
};

export function formatMoneyInr(value: number | null | undefined): string {
  if (value === null || value === undefined || Number.isNaN(Number(value))) return '—';
  return `₹ ${Number(value).toLocaleString('en-IN', {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  })}`;
}

export function formatEffectiveDate(iso: string | null | undefined): string {
  if (!iso) return '—';
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleString('en-IN', {
    day: '2-digit',
    month: 'short',
    year: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  });
}

export function summarizePermissions(p: unknown): string {
  if (!p || typeof p !== 'object') return '—';
  const x = p as Record<string, unknown>;
  const train = x.training_room_steps as Record<string, boolean> | undefined;
  const steps = [
    train?.step1 ? 'S1' : null,
    train?.step2 ? 'S2' : null,
    train?.step3 ? 'S3' : null,
  ]
    .filter(Boolean)
    .join('+') || 'none';
  return [
    `Projects: ${x.project_creation_enabled ? x.max_projects : 0}`,
    `Bulk: ${x.bulk_calling_enabled ? x.max_bulk_calling : 'off'}`,
    `Users/Roles: ${x.sub_users_enabled ? `${x.max_users}/${x.max_roles}` : 'off'}`,
    `WhatsApp: ${x.whatsapp_integration ? 'on' : 'off'}`,
    `Training: ${steps}`,
    `Billing: ${x.billing_type || 'PAYG'}${
      x.minutes_restriction_enabled ? ` · ${x.calling_minutes_limit}m` : ''
    }`,
  ].join(' · ');
}
