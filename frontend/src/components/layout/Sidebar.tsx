import React from 'react';
import {
  LayoutDashboard,
  Zap,
  CalendarCheck,
  BarChart3,
  Bot,
  Settings,
  ChevronLeft,
  ChevronRight,
  Building2,
  ShieldCheck,
  PhoneIncoming,
  User,
  Key,
} from 'lucide-react';

interface SidebarProps {
  currentPage: string;
  onSelectPage: (page: string) => void;
  isCollapsed: boolean;
  onToggleCollapse: () => void;
  onOpenSimulator: () => void;
  liveCallActive?: boolean;
}

export const Sidebar: React.FC<SidebarProps> = ({
  currentPage,
  onSelectPage,
  isCollapsed,
  onToggleCollapse,
  onOpenSimulator,
  liveCallActive = false,
}) => {
  // Exact Client Dashboard Navigation Items
  const navItems = [
    { id: 'dashboard', label: 'Dashboard', icon: LayoutDashboard },
    { id: 'number-calls', label: 'Number Calls', icon: PhoneIncoming },
    { id: 'instant-call', label: 'Instant Call', icon: Zap, badge: '⚡ Call Now' },
    { id: 'appointments', label: 'Appointments', icon: CalendarCheck },
    { id: 'api-key', label: 'API Key', icon: Key },
    { id: 'analytics', label: 'AI Analytics', icon: BarChart3 },
  ];

  return (
    <aside
      className={`fixed top-0 left-0 bottom-0 z-30 bg-white border-r border-zinc-200 flex flex-col transition-all duration-200 select-none ${
        isCollapsed ? 'w-16' : 'w-64'
      }`}
    >
      {/* Platform Branding */}
      <div className="h-16 flex items-center justify-between px-4 border-b border-zinc-200/80">
        {!isCollapsed && (
          <div className="flex items-center gap-2.5 min-w-0">
            <div className="w-8 h-8 rounded-lg bg-zinc-900 flex items-center justify-center text-white shrink-0 shadow-sm">
              <Bot className="w-4 h-4 text-emerald-400" />
            </div>
            <div className="min-w-0">
              <div className="text-sm font-semibold text-zinc-900 truncate tracking-tight flex items-center gap-1.5">
                Kar Nipuna <span className="text-[10px] font-mono px-1.5 py-0.5 rounded bg-zinc-100 text-zinc-600 border border-zinc-200">AI</span>
              </div>
              <div className="text-[11px] text-zinc-500 truncate">Voice Agent CRM</div>
            </div>
          </div>
        )}

        {isCollapsed && (
          <div className="w-8 h-8 mx-auto rounded-lg bg-zinc-900 flex items-center justify-center text-white shadow-sm">
            <Bot className="w-4 h-4 text-emerald-400" />
          </div>
        )}

        <button
          onClick={onToggleCollapse}
          className={`p-1.5 rounded-md text-zinc-400 hover:text-zinc-700 hover:bg-zinc-100 transition ${
            isCollapsed ? 'hidden' : 'block'
          }`}
          title="Collapse sidebar"
        >
          <ChevronLeft className="w-4 h-4" />
        </button>
      </div>

      {/* Main Navigation: 6 Focused Sections */}
      <div className="flex-1 py-3 px-2 space-y-0.5 overflow-y-auto">
        {!isCollapsed && (
          <div className="px-3 pb-2 text-[10px] font-semibold uppercase tracking-wider text-zinc-400">
            AI Operations
          </div>
        )}

        {navItems.map((item) => {
          const Icon = item.icon;
          const isDashboard = item.id === 'dashboard';
          const isNumberCalls = item.id === 'number-calls';
          const isInstantCall = item.id === 'instant-call';
          const isAppointments = item.id === 'appointments';
          const isApiKey = item.id === 'api-key';
          const isInstantCallActive =
            currentPage === 'instant-call' ||
            currentPage === 'instant-call-auto' ||
            currentPage === 'instant-call-manual' ||
            currentPage === 'dialer' ||
            currentPage === 'leads';
          const isAppointmentsActive =
            currentPage === 'appointments' ||
            currentPage === 'appointments-number' ||
            currentPage === 'appointments-instant';
          const isActive =
            (isDashboard &&
              (currentPage === 'dashboard' ||
                currentPage === 'calls' ||
                currentPage === 'calls-forms' ||
                currentPage === 'form-calls')) ||
            (isNumberCalls && (currentPage === 'number-calls' || currentPage === 'direct-call' || currentPage === 'direct-called' || currentPage === 'calls-number')) ||
            (isInstantCall && isInstantCallActive) ||
            (isAppointments && isAppointmentsActive) ||
            (isApiKey && (currentPage === 'api-key' || currentPage === 'api-keys')) ||
            (!isDashboard && !isNumberCalls && !isInstantCall && !isAppointments && !isApiKey && currentPage === item.id);

          return (
            <div key={item.id} className="space-y-0.5">
              <button
                onClick={() => {
                  if (isInstantCall) {
                    onSelectPage(
                      currentPage === 'instant-call-manual'
                        ? 'instant-call-manual'
                        : 'instant-call-auto'
                    );
                  } else if (isAppointments) {
                    onSelectPage(currentPage === 'appointments-instant' ? 'appointments-instant' : 'appointments-number');
                  } else {
                    onSelectPage(item.id);
                  }
                }}
                className={`w-full flex items-center gap-3 px-3 py-2.5 rounded-lg text-xs font-medium transition group relative ${
                  isActive
                    ? 'bg-zinc-100 text-zinc-950 font-semibold'
                    : 'text-zinc-600 hover:text-zinc-950 hover:bg-zinc-50'
                } ${isCollapsed ? 'justify-center px-0' : ''}`}
                title={isCollapsed ? item.label : undefined}
              >
                <Icon
                  className={`w-4 h-4 shrink-0 transition-colors ${
                    isActive ? 'text-zinc-950' : 'text-zinc-500 group-hover:text-zinc-800'
                  }`}
                />

                {!isCollapsed && (
                  <span className="truncate flex-1 text-left">{item.label}</span>
                )}

                {!isCollapsed && item.badge && (
                  <span className="text-[10px] px-1.5 py-0.5 rounded-full bg-emerald-100 text-emerald-800 font-semibold font-mono">
                    {item.badge}
                  </span>
                )}

                {isActive && (
                  <div className="absolute left-0 top-1.5 bottom-1.5 w-1 bg-zinc-900 rounded-r" />
                )}
              </button>

              {/* Sub-items for Instant Call: Auto & Manual */}
              {isInstantCall && !isCollapsed && (
                <div className="ml-5 pl-2.5 my-1 space-y-1 border-l-2 border-zinc-200">
                  <button
                    type="button"
                    onClick={() => onSelectPage('instant-call-auto')}
                    className={`w-full flex items-center justify-between px-2.5 py-1.5 rounded-md text-xs font-medium transition cursor-pointer ${
                      currentPage === 'instant-call' || currentPage === 'instant-call-auto'
                        ? 'bg-zinc-900 text-white font-semibold shadow-2xs'
                        : 'text-zinc-600 hover:text-zinc-950 hover:bg-zinc-100'
                    }`}
                    title="Auto: System calls directly when form submission triggered"
                  >
                    <div className="flex items-center gap-2 min-w-0">
                      <Bot className={`w-3.5 h-3.5 shrink-0 ${
                        currentPage === 'instant-call' || currentPage === 'instant-call-auto'
                          ? 'text-emerald-400'
                          : 'text-zinc-500'
                      }`} />
                      <span className="truncate">Auto</span>
                    </div>
                    <span className={`text-[9px] font-mono px-1 rounded ${
                      currentPage === 'instant-call' || currentPage === 'instant-call-auto'
                        ? 'bg-zinc-800 text-zinc-300'
                        : 'bg-zinc-100 text-zinc-500'
                    }`}>
                      Form
                    </span>
                  </button>

                  <button
                    type="button"
                    onClick={() => onSelectPage('instant-call-manual')}
                    className={`w-full flex items-center justify-between px-2.5 py-1.5 rounded-md text-xs font-medium transition cursor-pointer ${
                      currentPage === 'instant-call-manual'
                        ? 'bg-zinc-900 text-white font-semibold shadow-2xs'
                        : 'text-zinc-600 hover:text-zinc-950 hover:bg-zinc-100'
                    }`}
                    title="Manual: User fills form and calls lead"
                  >
                    <div className="flex items-center gap-2 min-w-0">
                      <User className={`w-3.5 h-3.5 shrink-0 ${
                        currentPage === 'instant-call-manual'
                          ? 'text-emerald-400'
                          : 'text-zinc-500'
                      }`} />
                      <span className="truncate">Manual</span>
                    </div>
                    <span className={`text-[9px] font-mono px-1 rounded ${
                      currentPage === 'instant-call-manual'
                        ? 'bg-zinc-800 text-zinc-300'
                        : 'bg-zinc-100 text-zinc-500'
                    }`}>
                      Direct
                    </span>
                  </button>
                </div>
              )}

              {/* Sub-items for Appointments: Number calls & Instant call */}
              {isAppointments && !isCollapsed && (
                <div className="ml-5 pl-2.5 my-1 space-y-1 border-l-2 border-zinc-200">
                  <button
                    type="button"
                    onClick={() => onSelectPage('appointments-number')}
                    className={`w-full flex items-center justify-between px-2.5 py-1.5 rounded-md text-xs font-medium transition cursor-pointer ${
                      currentPage === 'appointments-number' || currentPage === 'appointments'
                        ? 'bg-zinc-900 text-white font-semibold shadow-2xs'
                        : 'text-zinc-600 hover:text-zinc-950 hover:bg-zinc-100'
                    }`}
                    title="Number calls: Leads call our number, AI answers & talks -> Appointments feed here"
                  >
                    <div className="flex items-center gap-2 min-w-0">
                      <PhoneIncoming className={`w-3.5 h-3.5 shrink-0 ${
                        currentPage === 'appointments-number' || currentPage === 'appointments'
                          ? 'text-emerald-400'
                          : 'text-zinc-500'
                      }`} />
                      <span className="truncate">Number Calls</span>
                    </div>
                    <span className={`text-[9px] font-mono px-1 rounded ${
                      currentPage === 'appointments-number' || currentPage === 'appointments'
                        ? 'bg-zinc-800 text-zinc-300'
                        : 'bg-zinc-100 text-zinc-500'
                    }`}>
                      Inbound
                    </span>
                  </button>

                  <button
                    type="button"
                    onClick={() => onSelectPage('appointments-instant')}
                    className={`w-full flex items-center justify-between px-2.5 py-1.5 rounded-md text-xs font-medium transition cursor-pointer ${
                      currentPage === 'appointments-instant'
                        ? 'bg-zinc-900 text-white font-semibold shadow-2xs'
                        : 'text-zinc-600 hover:text-zinc-950 hover:bg-zinc-100'
                    }`}
                    title="Instant Call: Auto (enquiry form) & Manual (CRM dialer) → appointments"
                  >
                    <div className="flex items-center gap-2 min-w-0">
                      <Zap className={`w-3.5 h-3.5 shrink-0 ${
                        currentPage === 'appointments-instant'
                          ? 'text-emerald-400'
                          : 'text-zinc-500'
                      }`} />
                      <span className="truncate">Instant Call</span>
                    </div>
                    <span className={`text-[9px] font-mono px-1 rounded ${
                      currentPage === 'appointments-instant'
                        ? 'bg-zinc-800 text-zinc-300'
                        : 'bg-zinc-100 text-zinc-500'
                    }`}>
                      Auto/Manual
                    </span>
                  </button>
                </div>
              )}
            </div>
          );
        })}
      </div>

      {/* Expand Button for Collapsed State */}
      {isCollapsed && (
        <div className="p-2 border-t border-zinc-100 flex justify-center">
          <button
            onClick={onToggleCollapse}
            className="p-1.5 text-zinc-400 hover:text-zinc-700 hover:bg-zinc-100 rounded-md transition"
            title="Expand sidebar"
          >
            <ChevronRight className="w-4 h-4" />
          </button>
        </div>
      )}

      {/* Bottom Profile Section */}
      <div className="border-t border-zinc-200/80 p-3 bg-zinc-50/50">
        {!isCollapsed ? (
          <div className="space-y-2">
            <div className="flex items-center gap-2 px-1 text-[11px] text-zinc-600">
              <Building2 className="w-3.5 h-3.5 text-zinc-500" />
              <span className="truncate font-medium">Kar Nipuna Advisors</span>
            </div>

            <div className="flex items-center justify-between pt-1 border-t border-zinc-200/50">
              <div className="flex items-center gap-2 min-w-0">
                <div className="w-7 h-7 rounded-full bg-zinc-800 text-white flex items-center justify-center text-xs font-semibold shrink-0">
                  HV
                </div>
                <div className="min-w-0">
                  <div className="text-xs font-medium text-zinc-900 truncate">Harsha Vardhan</div>
                  <div className="text-[10px] text-zinc-500 truncate flex items-center gap-1">
                    <ShieldCheck className="w-3 h-3 text-emerald-600" />
                    <span>Client Manager</span>
                  </div>
                </div>
              </div>

              <button
                onClick={() => onSelectPage('settings')}
                className="p-1 text-zinc-400 hover:text-zinc-700 transition rounded"
                title="Client Profile"
              >
                <Settings className="w-3.5 h-3.5" />
              </button>
            </div>
          </div>
        ) : (
          <div className="flex flex-col items-center gap-2">
            <button
              type="button"
              onClick={() => onSelectPage('settings')}
              className="w-7 h-7 rounded-full bg-zinc-800 text-white flex items-center justify-center text-xs font-semibold hover:bg-zinc-700 transition"
              title="Client Profile"
            >
              HV
            </button>
            <button
              type="button"
              onClick={() => onSelectPage('settings')}
              className="p-1 text-zinc-400 hover:text-zinc-700 transition rounded"
              title="Client Profile"
            >
              <Settings className="w-3.5 h-3.5" />
            </button>
          </div>
        )}
      </div>
    </aside>
  );
};
