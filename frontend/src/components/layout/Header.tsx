import React, { useState, useRef, useEffect } from 'react';
import {
  ChevronDown,
  User,
  Settings,
  KeyRound,
  LogOut,
  ArrowUpCircle,
  Sparkles,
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
  onUpgradePlan?: () => void;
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
  onUpgradePlan,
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
    <header className="h-16 bg-[#fbf7f4]/90 backdrop-blur-md border-b border-[#ebdcd3] px-6 flex items-center justify-between sticky top-0 z-40 shrink-0">
      {/* Left: Empty spacer */}
      <div className="flex-1" />

      {/* Middle: Calling minutes — subscription shows quota, PAYG shows usage only */}
      <div className="flex items-center justify-center gap-2 text-xs text-[#111113] select-none bg-[#f4ebe3] border border-[#e6d8ce] rounded-full px-4 py-1.5 shadow-2xs">
        {isSubscription && subscriptionExpired ? (
          <span className="text-[10px] font-semibold text-rose-700 bg-rose-50 border border-rose-200 px-2 py-0.5 rounded-full">
            Subscription expired — AI calling paused
          </span>
        ) : isSubscription && included > 0 ? (
          <>
            <span className="font-medium text-[#716a65]">Plan minutes:</span>
            <span className={`font-bold font-mono ${quotaExhausted ? 'text-rose-600' : 'text-[#111113]'}`}>
              {used.toFixed(0)} / {included}
            </span>
            {quotaExhausted ? (
              <span className="text-[10px] font-semibold text-rose-600 bg-rose-50 border border-rose-200 px-1.5 py-0.5 rounded-full">
                Exhausted — calling paused
              </span>
            ) : remaining != null ? (
              <span className="text-[10px] text-[#716a65]">{remaining.toFixed(0)} left</span>
            ) : null}
          </>
        ) : (
          <>
            <span className="font-medium text-[#716a65]">Calling min:</span>
            <span className="font-bold font-mono text-[#111113]">{compact}</span>
          </>
        )}
      </div>

      {/* Right: User Profile & Arrow Dropdown */}
      <div className="flex-1 flex items-center justify-end gap-3 relative" ref={dropdownRef}>
        {onUpgradePlan && (
          <button
            type="button"
            onClick={onUpgradePlan}
            className="flex items-center gap-1.5 px-3.5 py-1.5 rounded-full text-xs font-semibold bg-[#111113] hover:bg-neutral-800 text-[#f7c2d2] border border-[#2b2b30] shadow-sm transition hover:scale-105 cursor-pointer"
            title="Upgrade Subscription Plan"
          >
            <Sparkles className="w-3.5 h-3.5 text-[#f7c2d2]" />
            <span>Upgrade</span>
          </button>
        )}

        {(userName || userEmail || onLogout) && (
          <div className="relative">
            <button
              type="button"
              onClick={() => setDropdownOpen(!dropdownOpen)}
              className="flex items-center gap-3 p-1.5 rounded-full hover:bg-[#f4ebe3] transition cursor-pointer group"
              title="User Account"
            >
              {/* Circular Avatar with warm gradient */}
              <div className="w-9 h-9 rounded-full bg-gradient-to-tr from-[#f472b6] to-[#fb923c] text-white flex items-center justify-center text-xs font-bold shrink-0 shadow-sm ring-2 ring-[#e6d8ce] group-hover:scale-105 transition">
                {initials}
              </div>

              {/* Name & Role */}
              <div className="text-left hidden sm:block leading-tight">
                <div className="text-xs font-bold text-[#111113] group-hover:text-[#be185d] transition truncate max-w-[140px]">
                  {userName || 'Hardik Sai'}
                </div>
                <div className="text-[11px] text-[#716a65] font-medium">
                  {userRole || 'Admin'}
                </div>
              </div>

              {/* Chevron Arrow */}
              <ChevronDown
                className={`w-4 h-4 text-[#716a65] group-hover:text-[#111113] transition-transform duration-200 ${
                  dropdownOpen ? 'rotate-180' : ''
                }`}
              />
            </button>

            {/* Dropdown Menu */}
            {dropdownOpen && (
              <div className="absolute right-0 top-full mt-2 w-56 bg-[#fdfaf7] rounded-2xl border border-[#e6d8ce] shadow-xl py-2 z-[60] animate-in fade-in slide-in-from-top-2 duration-150">
                {/* Pointer Caret */}
                <div className="absolute -top-1.5 right-6 w-3 h-3 bg-[#fdfaf7] border-t border-l border-[#e6d8ce] rotate-45" />

                {/* User Info Header inside menu */}
                <div className="px-4 py-2 border-b border-[#e6d8ce]/60 sm:hidden">
                  <p className="text-xs font-bold text-[#111113] truncate">{userName}</p>
                  <p className="text-[10px] text-[#716a65] truncate">{userEmail}</p>
                </div>

                {/* Menu items */}
                <div className="py-1">
                  {onUpgradePlan && (
                    <button
                      type="button"
                      onClick={() => {
                        setDropdownOpen(false);
                        onUpgradePlan();
                      }}
                      className="w-full px-4 py-2 text-xs text-[#be185d] hover:bg-[#fce7f3] flex items-center gap-2.5 transition cursor-pointer text-left font-semibold border-b border-[#ebdcd3]/40"
                    >
                      <ArrowUpCircle className="w-4 h-4 text-[#ec4899]" />
                      <span>Upgrade Plan</span>
                    </button>
                  )}

                  <button
                    type="button"
                    onClick={() => handleNavigate('profile')}
                    className="w-full px-4 py-2 text-xs text-[#111113] hover:bg-[#f4ebe3] flex items-center gap-2.5 transition cursor-pointer text-left font-medium"
                  >
                    <User className="w-4 h-4 text-[#716a65]" />
                    <span>Profile</span>
                  </button>

                  <button
                    type="button"
                    onClick={() => handleNavigate('settings')}
                    className="w-full px-4 py-2 text-xs text-[#111113] hover:bg-[#f4ebe3] flex items-center gap-2.5 transition cursor-pointer text-left font-medium"
                  >
                    <Settings className="w-4 h-4 text-[#716a65]" />
                    <span>Settings</span>
                  </button>

                  <button
                    type="button"
                    onClick={() => handleNavigate('profile')}
                    className="w-full px-4 py-2 text-xs text-[#111113] hover:bg-[#f4ebe3] flex items-center gap-2.5 transition cursor-pointer text-left font-medium"
                  >
                    <KeyRound className="w-4 h-4 text-[#716a65]" />
                    <span>Change Password</span>
                  </button>

                  {onLogout && (
                    <div className="pt-1 mt-1 border-t border-[#e6d8ce]/60">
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
