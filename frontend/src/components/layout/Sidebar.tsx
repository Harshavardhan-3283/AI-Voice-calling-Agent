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
  Briefcase,
  GraduationCap,
  Users,
  LayoutGrid,
} from 'lucide-react';
import { ProjectSwitcher } from '../projects/ProjectSwitcher';
import { getAuthUser } from '../../services/authContext';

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
  onOpenSimulator: _onOpenSimulator,
  liveCallActive: _liveCallActive = false,
}) => {
  // Exact Client Dashboard Navigation Items
  const navItems = [
    { id: 'projects', label: 'Projects', icon: Briefcase },
    { id: 'training-room', label: 'Training Room', icon: GraduationCap },
    { id: 'dashboard', label: 'Dashboard', icon: LayoutDashboard },
    { id: 'overall-dashboard', label: 'Overall Dashboard', icon: LayoutGrid },
    { id: 'number-calls', label: 'Number Calls', icon: PhoneIncoming },
    { id: 'instant-call', label: 'Instant Call', icon: Zap, badge: '⚡ Call Now' },
    { id: 'appointments', label: 'Appointments', icon: CalendarCheck },
    { id: 'api-key', label: 'API Key', icon: Key },
    { id: 'analytics', label: 'AI Analytics', icon: BarChart3 },
    { id: 'manage-users', label: 'Manage Users & Roles', icon: Users },
  ];

  // Dynamic project-aware permissions:
  // Sub-admins only see pages their role/user allows for the currently selected project workspace.
  // Super Admin (and un-configured sessions) sees everything.
  const sessionUser = getAuthUser();
  const [currentProjectId, setCurrentProjectId] = React.useState<string>(() => {
    try {
      return localStorage.getItem('client_project_id') || 'ALL';
    } catch {
      return 'ALL';
    }
  });

  React.useEffect(() => {
    const onProjectChanged = () => {
      try {
        setCurrentProjectId(localStorage.getItem('client_project_id') || 'ALL');
      } catch {
        setCurrentProjectId('ALL');
      }
    };
    window.addEventListener('client_project_changed', onProjectChanged);
    return () => window.removeEventListener('client_project_changed', onProjectChanged);
  }, []);

  const effectivePages = React.useMemo(() => {
    if (sessionUser?.is_super_admin) return null;
    const base = sessionUser?.permissions?.pages;
    if (!base) return null;
    if (
      currentProjectId !== 'ALL' &&
      sessionUser?.permissions?.project_permissions &&
      sessionUser.permissions.project_permissions[currentProjectId]
    ) {
      return { ...base, ...sessionUser.permissions.project_permissions[currentProjectId] };
    }
    return base;
  }, [sessionUser, currentProjectId]);

  const visibleNavItems =
    sessionUser?.is_super_admin || !effectivePages
      ? navItems
      : navItems.filter((item) => effectivePages[item.id] !== false);

  return (
    <aside
      className={`fixed top-0 left-0 bottom-0 z-30 bg-zinc-950 border-r border-zinc-800 flex flex-col transition-all duration-200 select-none text-white ${
        isCollapsed ? 'w-16' : 'w-64'
      }`}
    >
      {/* Platform Branding */}
      <div className="h-16 flex items-center justify-between px-3 border-b border-zinc-800/80 shrink-0">
        {!isCollapsed ? (
          <>
            <div className="flex items-center gap-2.5 min-w-0">
              <div className="w-8 h-8 rounded-xl bg-emerald-500 text-zinc-950 flex items-center justify-center font-black text-xs shrink-0 shadow-sm">
                <Bot className="w-4 h-4 text-zinc-950" />
              </div>
              <div className="min-w-0">
                <div className="text-sm font-bold text-white truncate tracking-tight flex items-center gap-1.5">
                  <span>Agent</span>
                  <span className="text-[10px] font-mono px-1.5 py-0.5 rounded bg-zinc-800 text-emerald-400 border border-emerald-500/30">
                    AI
                  </span>
                </div>
                <div className="text-[10px] text-zinc-400 truncate">Voice Agent CRM</div>
              </div>
            </div>

            <button
              type="button"
              onClick={onToggleCollapse}
              className="p-1.5 rounded-lg text-zinc-400 hover:text-white hover:bg-zinc-800 transition cursor-pointer"
              title="Collapse sidebar"
            >
              <ChevronLeft className="w-4 h-4" />
            </button>
          </>
        ) : (
          <button
            type="button"
            onClick={onToggleCollapse}
            className="w-full h-full flex items-center justify-center gap-1 text-zinc-400 hover:text-white hover:bg-zinc-900/80 rounded-lg transition group cursor-pointer"
            title="Expand sidebar"
          >
            <div className="w-8 h-8 rounded-xl bg-emerald-500 text-zinc-950 flex items-center justify-center font-black text-xs shrink-0 shadow-sm">
              <Bot className="w-4 h-4 text-zinc-950" />
            </div>
            <ChevronRight className="w-4 h-4 text-zinc-400 group-hover:text-emerald-400 group-hover:translate-x-0.5 transition-all" />
          </button>
        )}
      </div>

      {/* Project workspace switcher */}
      <div className="pt-3 border-b border-zinc-800/80">
        <ProjectSwitcher isCollapsed={isCollapsed} onManageProjects={() => onSelectPage('projects')} />
      </div>

      {/* Main Navigation */}
      <div className="flex-1 py-3 px-2 space-y-1 overflow-y-auto">
        {!isCollapsed && (
          <div className="px-3 pb-2 text-[10px] font-semibold uppercase tracking-wider text-zinc-400">
            AI Operations
          </div>
        )}

        {visibleNavItems.map((item) => {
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
                className={`w-full flex items-center gap-3 px-3 py-2.5 rounded-xl text-xs font-medium transition group relative cursor-pointer ${
                  isActive
                    ? 'bg-zinc-800 text-white font-semibold'
                    : 'text-zinc-400 hover:text-white hover:bg-zinc-900'
                } ${isCollapsed ? 'justify-center px-0' : ''}`}
                title={isCollapsed ? item.label : undefined}
              >
                <Icon
                  className={`w-4 h-4 shrink-0 transition-colors ${
                    isActive ? 'text-emerald-400' : 'text-zinc-400 group-hover:text-zinc-200'
                  }`}
                />

                {!isCollapsed && (
                  <span className="truncate flex-1 text-left">{item.label}</span>
                )}

                {!isCollapsed && item.badge && (
                  <span className="text-[10px] px-1.5 py-0.5 rounded bg-zinc-800 text-emerald-400 border border-emerald-500/30 font-semibold font-mono">
                    {item.badge}
                  </span>
                )}

                {isActive && (
                  <div className="absolute left-0 top-2 bottom-2 w-1 bg-emerald-400 rounded-r" />
                )}
              </button>

              {/* Sub-items for Instant Call: Auto & Manual */}
              {isInstantCall && !isCollapsed && (
                <div className="ml-5 pl-2.5 my-1 space-y-1 border-l-2 border-zinc-800">
                  {(!effectivePages || effectivePages['instant-call-auto'] !== false) && (
                    <button
                      type="button"
                      onClick={() => onSelectPage('instant-call-auto')}
                      className={`w-full flex items-center justify-between px-2.5 py-1.5 rounded-lg text-xs font-medium transition cursor-pointer relative ${
                        currentPage === 'instant-call' || currentPage === 'instant-call-auto'
                          ? 'bg-zinc-800/80 text-white font-semibold'
                          : 'text-zinc-400 hover:text-white hover:bg-zinc-900/60'
                      }`}
                      title="Auto: System calls directly when form submission triggered"
                    >
                      <div className="flex items-center gap-2 min-w-0">
                        <Bot className={`w-3.5 h-3.5 shrink-0 ${
                          currentPage === 'instant-call' || currentPage === 'instant-call-auto'
                            ? 'text-emerald-400'
                            : 'text-zinc-400'
                        }`} />
                        <span className="truncate">Auto</span>
                      </div>
                      <span className={`text-[9px] font-mono px-1 rounded ${
                        currentPage === 'instant-call' || currentPage === 'instant-call-auto'
                          ? 'bg-zinc-900 text-zinc-300 border border-zinc-700/50'
                          : 'bg-zinc-900/80 text-zinc-500 border border-zinc-800'
                      }`}>
                        Form
                      </span>
                      {(currentPage === 'instant-call' || currentPage === 'instant-call-auto') && (
                        <div className="absolute left-0 top-1.5 bottom-1.5 w-1 bg-emerald-400 rounded-r" />
                      )}
                    </button>
                  )}

                  {(!effectivePages || effectivePages['instant-call-manual'] !== false) && (
                    <button
                      type="button"
                      onClick={() => onSelectPage('instant-call-manual')}
                      className={`w-full flex items-center justify-between px-2.5 py-1.5 rounded-lg text-xs font-medium transition cursor-pointer relative ${
                        currentPage === 'instant-call-manual'
                          ? 'bg-zinc-800/80 text-white font-semibold'
                          : 'text-zinc-400 hover:text-white hover:bg-zinc-900/60'
                      }`}
                      title="Manual: User fills form and calls lead"
                    >
                      <div className="flex items-center gap-2 min-w-0">
                        <User className={`w-3.5 h-3.5 shrink-0 ${
                          currentPage === 'instant-call-manual'
                            ? 'text-emerald-400'
                            : 'text-zinc-400'
                        }`} />
                        <span className="truncate">Manual</span>
                      </div>
                      <span className={`text-[9px] font-mono px-1 rounded ${
                        currentPage === 'instant-call-manual'
                          ? 'bg-zinc-900 text-zinc-300 border border-zinc-700/50'
                          : 'bg-zinc-900/80 text-zinc-500 border border-zinc-800'
                      }`}>
                        Direct
                      </span>
                      {currentPage === 'instant-call-manual' && (
                        <div className="absolute left-0 top-1.5 bottom-1.5 w-1 bg-emerald-400 rounded-r" />
                      )}
                    </button>
                  )}
                </div>
              )}

              {/* Sub-items for Appointments: Number calls & Instant call */}
              {isAppointments && !isCollapsed && (
                <div className="ml-5 pl-2.5 my-1 space-y-1 border-l-2 border-zinc-800">
                  {(!effectivePages || effectivePages['appointments-number'] !== false) && (
                    <button
                      type="button"
                      onClick={() => onSelectPage('appointments-number')}
                      className={`w-full flex items-center justify-between px-2.5 py-1.5 rounded-lg text-xs font-medium transition cursor-pointer relative ${
                        currentPage === 'appointments-number' || currentPage === 'appointments'
                          ? 'bg-zinc-800/80 text-white font-semibold'
                          : 'text-zinc-400 hover:text-white hover:bg-zinc-900/60'
                      }`}
                      title="Number calls: Leads call our number, AI answers & talks -> Appointments feed here"
                    >
                      <div className="flex items-center gap-2 min-w-0">
                        <PhoneIncoming className={`w-3.5 h-3.5 shrink-0 ${
                          currentPage === 'appointments-number' || currentPage === 'appointments'
                            ? 'text-emerald-400'
                            : 'text-zinc-400'
                        }`} />
                        <span className="truncate">Number Calls</span>
                      </div>
                      <span className={`text-[9px] font-mono px-1 rounded ${
                        currentPage === 'appointments-number' || currentPage === 'appointments'
                          ? 'bg-zinc-900 text-zinc-300 border border-zinc-700/50'
                          : 'bg-zinc-900/80 text-zinc-500 border border-zinc-800'
                      }`}>
                        Inbound
                      </span>
                      {(currentPage === 'appointments-number' || currentPage === 'appointments') && (
                        <div className="absolute left-0 top-1.5 bottom-1.5 w-1 bg-emerald-400 rounded-r" />
                      )}
                    </button>
                  )}

                  {(!effectivePages || effectivePages['appointments-instant'] !== false) && (
                    <button
                      type="button"
                      onClick={() => onSelectPage('appointments-instant')}
                      className={`w-full flex items-center justify-between px-2.5 py-1.5 rounded-lg text-xs font-medium transition cursor-pointer relative ${
                        currentPage === 'appointments-instant'
                          ? 'bg-zinc-800/80 text-white font-semibold'
                          : 'text-zinc-400 hover:text-white hover:bg-zinc-900/60'
                      }`}
                      title="Instant Call: Auto (enquiry form) & Manual (CRM dialer) → appointments"
                    >
                      <div className="flex items-center gap-2 min-w-0">
                        <Zap className={`w-3.5 h-3.5 shrink-0 ${
                          currentPage === 'appointments-instant'
                            ? 'text-emerald-400'
                            : 'text-zinc-400'
                        }`} />
                        <span className="truncate">Instant Call</span>
                      </div>
                      <span className={`text-[9px] font-mono px-1 rounded ${
                        currentPage === 'appointments-instant'
                          ? 'bg-zinc-900 text-zinc-300 border border-zinc-700/50'
                          : 'bg-zinc-900/80 text-zinc-500 border border-zinc-800'
                      }`}>
                        Auto/Manual
                      </span>
                      {currentPage === 'appointments-instant' && (
                        <div className="absolute left-0 top-1.5 bottom-1.5 w-1 bg-emerald-400 rounded-r" />
                      )}
                    </button>
                  )}
                </div>
              )}
            </div>
          );
        })}
      </div>

      {/* Bottom Profile Section */}
      <div className="border-t border-zinc-800/80 p-3 bg-zinc-950">
        {!isCollapsed ? (
          <div className="space-y-2">
            <div className="flex items-center gap-2 px-1 text-[11px] text-zinc-400">
              <Building2 className="w-3.5 h-3.5 text-zinc-500" />
              <span className="truncate font-medium">{sessionUser?.organization_name || 'Workspace'}</span>
            </div>

            <div className="flex items-center justify-between pt-1 border-t border-zinc-800/60">
              <div className="flex items-center gap-2.5 min-w-0">
                <div className="w-7 h-7 rounded-lg bg-emerald-600 text-white flex items-center justify-center text-xs font-bold shrink-0 shadow-xs">
                  {(() => {
                    const name = sessionUser?.name || 'U';
                    const parts = name.trim().split(/\s+/);
                    if (parts.length === 1) return parts[0].slice(0, 2).toUpperCase();
                    return (parts[0][0] + parts[parts.length - 1][0]).toUpperCase();
                  })()}
                </div>
                <div className="min-w-0">
                  <div className="text-xs font-semibold text-white truncate">
                    {sessionUser?.name || 'User'}
                  </div>
                  <div className="text-[10px] text-zinc-400 truncate flex items-center gap-1">
                    <ShieldCheck className="w-3 h-3 text-emerald-400" />
                    <span>{sessionUser?.client_role_name || (sessionUser?.is_super_admin ? 'Super Admin' : 'Sub Admin')}</span>
                  </div>
                </div>
              </div>

              <button
                onClick={() => onSelectPage('settings')}
                className="p-1.5 text-zinc-400 hover:text-white hover:bg-zinc-800 transition rounded-lg cursor-pointer"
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
              className="w-7 h-7 rounded-lg bg-emerald-600 text-white flex items-center justify-center text-xs font-bold hover:bg-emerald-500 transition cursor-pointer shadow-xs"
              title="Client Profile"
            >
              {(() => {
                const name = sessionUser?.name || 'U';
                const parts = name.trim().split(/\s+/);
                if (parts.length === 1) return parts[0].slice(0, 2).toUpperCase();
                return (parts[0][0] + parts[parts.length - 1][0]).toUpperCase();
              })()}
            </button>
            <button
              type="button"
              onClick={() => onSelectPage('settings')}
              className="p-1.5 text-zinc-400 hover:text-white hover:bg-zinc-800 transition rounded-lg cursor-pointer"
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
