import React from 'react';
import { LogOut } from 'lucide-react';

interface HeaderProps {
  currentPage?: string;
  onOpenSimulator?: () => void;
  liveCallActive?: boolean;
  userName?: string | null;
  userEmail?: string | null;
  organizationName?: string | null;
  onLogout?: () => void;
  globalCallingSeconds?: number;
  globalCallsCount?: number;
  pageDurationSeconds?: number | null;
  pageDurationCount?: number | null;
  pageDurationLabel?: string | null;
}

export const Header: React.FC<HeaderProps> = ({
  userName,
  userEmail,
  onLogout,
  globalCallingSeconds = 0,
}) => {
  const secs = Math.max(0, Math.round(Number(globalCallingSeconds) || 0));
  const m = Math.floor(secs / 60);
  const s = secs % 60;
  const compact = `${m}m ${s.toString().padStart(2, '0')}s`;

  return (
    <header className="h-16 bg-white border-b border-zinc-200 px-6 flex items-center justify-between sticky top-0 z-20 shadow-2xs shrink-0">
      {/* Left: Empty spacer */}
      <div className="flex-1" />

      {/* Middle: Calling min: 3m 13s (clean text, no card) */}
      <div className="flex items-center justify-center gap-1.5 text-sm text-zinc-800 select-none">
        <span className="font-medium text-zinc-600">Calling min:</span>
        <span className="font-bold font-mono text-zinc-950">{compact}</span>
      </div>

      {/* Right: User profile and Sign out */}
      <div className="flex-1 flex justify-end">
        {(userName || userEmail || onLogout) && (
          <div className="flex items-center gap-3">
            <div className="text-right hidden sm:block">
              {userName && <p className="text-xs font-semibold text-zinc-900">{userName}</p>}
              {userEmail && <p className="text-[10px] text-zinc-500">{userEmail}</p>}
            </div>
            {onLogout && (
              <button
                type="button"
                onClick={onLogout}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium text-zinc-600 hover:text-zinc-900 hover:bg-zinc-100 rounded-lg border border-zinc-200 transition cursor-pointer"
                title="Sign out"
              >
                <LogOut className="w-3.5 h-3.5" />
                Sign out
              </button>
            )}
          </div>
        )}
      </div>
    </header>
  );
};

