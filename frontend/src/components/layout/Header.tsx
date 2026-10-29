import React, { useState, useRef, useEffect } from 'react';
import {
  ChevronDown,
  User,
  Settings,
  KeyRound,
  LogOut,
} from 'lucide-react';
import { getAuthUser, isSubscriptionClient } from '../../services/authContext';

interface HeaderProps {
  currentPage?: string;
  onSelectPage?: (page: string) => void;
  onOpenSimulator?: () => void;
  liveCallActive?: boolean;
  userName?: string | null;
  userEmail?: string | null;
  userRole?: string | null;
  organizationName?: string | null;
  onLogout?: () => void;
  globalCallingSeconds?: number;
  globalCallsCount?: number;
  pageDurationSeconds?: number | null;
  pageDurationCount?: number | null;
  pageDurationLabel?: string | null;
}

export const Header: React.FC<HeaderProps> = ({
  onSelectPage,
  userName,
  userEmail,
  userRole = 'Admin',
  onLogout,
  globalCallingSeconds = 0,
}) => {
  const [dropdownOpen, setDropdownOpen] = useState(false);
  const dropdownRef = useRef<HTMLDivElement>(null);

  const secs = Math.max(0, Math.round(Number(globalCallingSeconds) || 0));
  const m = Math.floor(secs / 60);
  const s = secs % 60;
  const compact = `${m}m ${s.toString().padStart(2, '0')}s`;
  const authUser = getAuthUser();
  const isSubscription = isSubscriptionClient(authUser);
  const included = Number(authUser?.included_minutes || 0);
  const used = Number(authUser?.minutes_used || 0);
  const remaining = authUser?.minutes_remaining;
  const quotaExhausted = Boolean(authUser?.quota_exhausted);
  const subscriptionExpired = Boolean(authUser?.subscription_expired);

  // Initials for avatar
  const initials = (() => {
    const name = (userName || 'Admin').trim();
    const parts = name.split(/\s+/);
    if (parts.length === 1) return parts[0].slice(0, 2).toUpperCase();
    return (parts[0][0] + parts[parts.length - 1][0]).toUpperCase();
  })();

  // Close dropdown when clicking outside
  useEffect(() => {
    const handleClickOutside = (e: MouseEvent) => {
      if (dropdownRef.current && !dropdownRef.current.contains(e.target as Node)) {
        setDropdownOpen(false);
      }
    };
    if (dropdownOpen) {
      document.addEventListener('mousedown', handleClickOutside);
    }
    return () => {
      document.removeEventListener('mousedown', handleClickOutside);
    };
  }, [dropdownOpen]);

  const handleNavigate = (page: string) => {
    setDropdownOpen(false);
    onSelectPage?.(page);
  };

  return (
    <header className="h-16 bg-white border-b border-zinc-200 px-6 flex items-center justify-between sticky top-0 z-40 shadow-2xs shrink-0">
      {/* Left: Empty spacer */}
      <div className="flex-1" />

      {/* Middle: Calling minutes — subscription shows quota, PAYG shows usage only */}
      <div className="flex items-center justify-center gap-1.5 text-sm text-zinc-800 select-none">
        {isSubscription && subscriptionExpired ? (
          <span className="text-[10px] font-semibold text-rose-700 bg-rose-50 border border-rose-200 px-2 py-0.5 rounded">
            Subscription expired — AI calling paused
          </span>
        ) : isSubscription && included > 0 ? (
          <>
            <span className="font-medium text-zinc-600">Plan minutes:</span>
            <span className={`font-bold font-mono ${quotaExhausted ? 'text-rose-600' : 'text-zinc-950'}`}>
              {used.toFixed(0)} / {included}
            </span>
            {quotaExhausted ? (
              <span className="text-[10px] font-semibold text-rose-600 bg-rose-50 border border-rose-200 px-1.5 py-0.5 rounded">
                Exhausted — calling paused
              </span>
            ) : remaining != null ? (
              <span className="text-[10px] text-zinc-500">{remaining.toFixed(0)} left</span>
            ) : null}
          </>
        ) : (
          <>
            <span className="font-medium text-zinc-600">Calling min:</span>
            <span className="font-bold font-mono text-zinc-950">{compact}</span>
          </>
        )}
      </div>

      {/* Right: User Profile & Arrow Dropdown */}
      <div className="flex-1 flex justify-end relative" ref={dropdownRef}>
        {(userName || userEmail || onLogout) && (
          <div className="relative">
            <button
              type="button"
              onClick={() => setDropdownOpen(!dropdownOpen)}
              className="flex items-center gap-3 p-1.5 rounded-xl hover:bg-zinc-100 transition cursor-pointer group"
              title="User Account"
            >
              {/* Circular Avatar */}
              <div className="w-9 h-9 rounded-full bg-blue-600 text-white flex items-center justify-center text-xs font-bold shrink-0 shadow-2xs group-hover:ring-2 group-hover:ring-blue-400/50 transition">
                {initials}
              </div>

              {/* Name & Role */}
              <div className="text-left hidden sm:block leading-tight">
                <div className="text-xs font-bold text-zinc-900 group-hover:text-blue-600 transition truncate max-w-[140px]">
                  {userName || 'Hardik Sai'}
                </div>
                <div className="text-[11px] text-zinc-500 font-medium">
                  {userRole || 'Admin'}
                </div>
              </div>

              {/* Chevron Arrow */}
              <ChevronDown
                className={`w-4 h-4 text-zinc-500 group-hover:text-zinc-800 transition-transform duration-200 ${
                  dropdownOpen ? 'rotate-180' : ''
                }`}
              />
            </button>

            {/* Dropdown Menu */}
            {dropdownOpen && (
              <div className="absolute right-0 top-full mt-2 w-56 bg-white rounded-xl border border-zinc-200 shadow-lg py-1.5 z-[60] animate-in fade-in slide-in-from-top-2 duration-150">
                {/* Pointer Caret */}
                <div className="absolute -top-1.5 right-6 w-3 h-3 bg-white border-t border-l border-zinc-200 rotate-45" />

                {/* User Info Header inside menu */}
                <div className="px-4 py-2 border-b border-zinc-100 sm:hidden">
                  <p className="text-xs font-bold text-zinc-900 truncate">{userName}</p>
                  <p className="text-[10px] text-zinc-500 truncate">{userEmail}</p>
                </div>

                {/* Menu items */}
                <div className="py-1">
                  <button
                    type="button"
                    onClick={() => handleNavigate('profile')}
                    className="w-full px-4 py-2 text-xs text-zinc-700 hover:text-zinc-950 hover:bg-zinc-50 flex items-center gap-2.5 transition cursor-pointer text-left font-medium"
                  >
                    <User className="w-4 h-4 text-zinc-500" />
                    <span>Profile</span>
                  </button>

                  <button
                    type="button"
                    onClick={() => handleNavigate('settings')}
                    className="w-full px-4 py-2 text-xs text-zinc-700 hover:text-zinc-950 hover:bg-zinc-50 flex items-center gap-2.5 transition cursor-pointer text-left font-medium"
                  >
                    <Settings className="w-4 h-4 text-zinc-500" />
                    <span>Settings</span>
                  </button>

                  <button
                    type="button"
                    onClick={() => handleNavigate('profile')}
                    className="w-full px-4 py-2 text-xs text-zinc-700 hover:text-zinc-950 hover:bg-zinc-50 flex items-center gap-2.5 transition cursor-pointer text-left font-medium"
                  >
                    <KeyRound className="w-4 h-4 text-zinc-500" />
                    <span>Change Password</span>
                  </button>

                  {onLogout && (
                    <div className="pt-1 mt-1 border-t border-zinc-100">
                      <button
                        type="button"
                        onClick={() => {
                          setDropdownOpen(false);
                          onLogout();
                        }}
                        className="w-full px-4 py-2 text-xs text-rose-600 hover:text-rose-700 hover:bg-rose-50 flex items-center gap-2.5 transition cursor-pointer text-left font-medium"
                      >
                        <LogOut className="w-4 h-4 text-rose-500" />
                        <span>Sign out</span>
                      </button>
                    </div>
                  )}
                </div>
              </div>
            )}
          </div>
        )}
      </div>
    </header>
  );
};

export default Header;
