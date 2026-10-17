import React from 'react';
import { LogOut } from 'lucide-react';

interface HeaderProps {
  currentPage: string;
  onOpenSimulator?: () => void;
  liveCallActive?: boolean;
  userName?: string | null;
  userEmail?: string | null;
  onLogout?: () => void;
}

export const Header: React.FC<HeaderProps> = ({
  currentPage,
  userName,
  userEmail,
  onLogout,
}) => {
  const getPageTitle = (page: string) => {
    switch (page) {
      case 'dashboard':
      case 'calls':
      case 'calls-forms':
        return 'Dashboard';
      case 'number-calls':
      case 'calls-number':
      case 'direct-call':
      case 'direct-called':
        return 'Number Calls';
      case 'form-calls':
      case 'forms':
        return 'Forms';
      case 'instant-call':
      case 'instant-call-auto':
      case 'instant-call-manual':
      case 'dialer':
      case 'leads':
        return 'Instant Call';
      case 'appointments':
      case 'appointments-number':
      case 'appointments-instant':
        return 'Appointments';
      case 'api-key':
      case 'api-keys':
        return 'API Key';
      case 'analytics':
        return 'AI Analytics';
      case 'settings':
        return 'Client Profile';
      default:
        return 'Dashboard';
    }
  };

  return (
    <header className="h-16 bg-white border-b border-zinc-200/80 px-6 flex items-center justify-between sticky top-0 z-20">
      <h1 className="text-base font-semibold text-zinc-900 tracking-tight">
        {getPageTitle(currentPage)}
      </h1>

      {(userName || userEmail || onLogout) && (
        <div className="flex items-center gap-3">
          <div className="text-right hidden sm:block">
            {userName && <p className="text-xs font-semibold text-zinc-800">{userName}</p>}
            {userEmail && <p className="text-[10px] text-zinc-500">{userEmail}</p>}
          </div>
          {onLogout && (
            <button
              type="button"
              onClick={onLogout}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium text-zinc-600 hover:text-zinc-900 hover:bg-zinc-100 rounded-lg transition"
              title="Sign out"
            >
              <LogOut className="w-3.5 h-3.5" />
              Sign out
            </button>
          )}
        </div>
      )}
    </header>
  );
};
