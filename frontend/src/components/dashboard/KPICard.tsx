import React from 'react';
import { LucideIcon } from 'lucide-react';

interface KPICardProps {
  title: string;
  value: string | number;
  subtitle?: string;
  trend?: string;
  isPositive?: boolean;
  icon?: LucideIcon;
  description?: string;
  badge?: string;
}

export const KPICard: React.FC<KPICardProps> = ({
  title,
  value,
  subtitle,
  trend,
  isPositive = true,
  icon: Icon,
  description,
  badge,
}) => {
  return (
    <div className="bg-white border border-zinc-200/80 rounded-xl p-4 shadow-card hover:border-zinc-300 transition flex flex-col justify-between group">
      <div>
        <div className="flex items-center justify-between gap-2 mb-2">
          <span className="text-xs font-medium text-zinc-600 tracking-wide uppercase">{title}</span>
          {badge && (
            <span className="text-[10px] font-mono px-2 py-0.5 rounded-full bg-zinc-100 text-zinc-600 font-medium">
              {badge}
            </span>
          )}
          {Icon && !badge && (
            <div className="w-6 h-6 rounded-md bg-zinc-100 flex items-center justify-center text-zinc-500 group-hover:text-zinc-900 group-hover:bg-zinc-200 transition">
              <Icon className="w-3.5 h-3.5" />
            </div>
          )}
        </div>

        <div className="text-2xl font-bold text-zinc-950 tracking-tight">{value}</div>
      </div>

      <div className="mt-3 pt-2.5 border-t border-zinc-100 flex items-center justify-between text-xs">
        {subtitle && <span className="text-zinc-600">{subtitle}</span>}
        {trend && (
          <span
            className={`font-medium flex items-center gap-0.5 ${
              isPositive ? 'text-emerald-700' : 'text-rose-700'
            }`}
          >
            {trend}
          </span>
        )}
      </div>

      {description && (
        <div className="text-[11px] text-zinc-600 mt-1">{description}</div>
      )}
    </div>
  );
};
