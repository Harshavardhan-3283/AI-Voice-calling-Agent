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
    <div className="bg-[#fdfaf7] border border-[#e6d8ce] rounded-2xl md:rounded-3xl p-5 shadow-xs hover:border-[#dbc7ba] transition flex flex-col justify-between group">
      <div>
        <div className="flex items-center justify-between gap-2 mb-2">
          <span className="text-xs font-semibold text-[#716a65] tracking-wide uppercase">{title}</span>
          {badge && (
            <span className="text-[10px] font-semibold px-2.5 py-0.5 rounded-full bg-[#fde9a8] text-[#855800] border border-[#f7d070]/60">
              {badge}
            </span>
          )}
          {Icon && !badge && (
            <div className="w-7 h-7 rounded-full bg-[#f4ebe3] flex items-center justify-center text-[#716a65] group-hover:text-[#111113] group-hover:bg-[#f7c2d2]/40 transition">
              <Icon className="w-3.5 h-3.5" />
            </div>
          )}
        </div>

        <div className="text-2xl font-bold text-[#111113] tracking-tight">{value}</div>
      </div>

      <div className="mt-3 pt-2.5 border-t border-[#ede0d5] flex items-center justify-between text-xs">
        {subtitle && <span className="text-[#716a65]">{subtitle}</span>}
        {trend && (
          <span
            className={`font-semibold px-2 py-0.5 rounded-full text-[11px] flex items-center gap-0.5 ${
              isPositive
                ? 'bg-[#e6f7ec] text-emerald-800 border border-[#86efac]/50'
                : 'bg-rose-50 text-rose-800 border border-rose-200/50'
            }`}
          >
            {trend}
          </span>
        )}
      </div>

      {description && (
        <div className="text-[11px] text-[#716a65] mt-1.5">{description}</div>
      )}
    </div>
  );
};
