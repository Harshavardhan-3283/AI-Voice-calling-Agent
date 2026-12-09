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
  PhoneIncoming,
  FileSpreadsheet,
  Key,
  Briefcase,
  GraduationCap,
  Users,
  LayoutGrid,
  ArrowUpCircle,
  Clock,
  LogOut,
  FolderDot,
} from 'lucide-react';
import { ProjectSwitcher } from '../projects/ProjectSwitcher';
import { getAuthUser } from '../../services/authContext';
import { canUseWebsiteIntegrations } from '../../services/platformAccess';

interface SidebarProps {
  currentPage: string;
  onSelectPage: (page: string) => void;
  isCollapsed: boolean;
  onToggleCollapse: () => void;
  onOpenSimulator: () => void;
  liveCallActive?: boolean;
  onLogout?: () => void;
  onUpgradePlan?: () => void;
  canUpgradePlan?: boolean;
  upgradePlanPending?: boolean;
  isAccessApproved?: boolean;
  hasSubmittedEnquiry?: boolean;
  onRestrictedClick?: (itemLabel: string) => void;
  showAllNavWhilePending?: boolean;
}

export const Sidebar: React.FC<SidebarProps> = ({
  currentPage,
  onSelectPage,
  isCollapsed,
  onToggleCollapse,
  onOpenSimulator: _onOpenSimulator,
  liveCallActive: _liveCallActive = false,
  onLogout,
  onUpgradePlan,
  canUpgradePlan = true,
  upgradePlanPending = false,
  isAccessApproved = true,
  hasSubmittedEnquiry = false,
  onRestrictedClick: _onRestrictedClick,
  showAllNavWhilePending = false,
}) => {
  // Navigation structure with General and Tools sections (matching the image)
  const generalNavItems = [
    { id: 'dashboard', label: 'Dashboard', icon: LayoutDashboard },
    { id: 'projects', label: 'Projects', icon: Briefcase },
    { id: 'training-room', label: 'Training Room', icon: GraduationCap },
    { id: 'overall-dashboard', label: 'Overall Dashboard', icon: LayoutGrid },
    { id: 'number-calls', label: 'Number Calls', icon: PhoneIncoming },
    { id: 'appointments', label: 'Appointments', icon: CalendarCheck },
  ];

  const toolsNavItems = [
    { id: 'instant-call', label: 'Instant Call', icon: Zap, badge: '⚡ Call' },
    { id: 'api-key', label: 'API & Forms', icon: Key },
    { id: 'analytics', label: 'AI Analytics', icon: BarChart3 },
    { id: 'manage-users', label: 'Manage Users', icon: Users },
    { id: 'settings', label: 'Settings', icon: Settings },
  ];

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

  const filterItem = (item: { id: string }) => {
    const p = sessionUser?.platform_permissions;
    if (item.id === 'manage-users') {
      if (!p || p.sub_users_enabled !== true) return false;
    }
    if (item.id === 'api-key') {
      if (!canUseWebsiteIntegrations(sessionUser)) return false;
    }
    if (showAllNavWhilePending || sessionUser?.is_super_admin || !effectivePages) {
      return true;
    }
    return effectivePages[item.id] !== false;
  };

  const visibleGeneralItems = generalNavItems.filter(filterItem);
  const visibleToolsItems = toolsNavItems.filter(filterItem);

  const renderNavItem = (item: { id: string; label: string; icon: any; badge?: string }) => {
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
      (isNumberCalls &&
        (currentPage === 'number-calls' ||
          currentPage === 'direct-call' ||
          currentPage === 'direct-called' ||
          currentPage === 'calls-number')) ||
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
                currentPage === 'instant-call-manual' ? 'instant-call-manual' : 'instant-call-auto'
              );
            } else if (isAppointments) {
              onSelectPage(
                currentPage === 'appointments-instant' ? 'appointments-instant' : 'appointments-number'
              );
            } else {
              onSelectPage(item.id);
            }
          }}
          className={`w-full flex items-center gap-3 px-3 py-2 rounded-2xl text-xs font-semibold transition-all group relative cursor-pointer ${
            isActive
              ? 'bg-neutral-800/90 text-white shadow-xs'
              : 'text-neutral-400 hover:text-white hover:bg-neutral-900/60'
          } ${isCollapsed ? 'justify-center px-0' : ''}`}
          title={isCollapsed ? item.label : undefined}
        >
          <Icon
            className={`w-4 h-4 shrink-0 transition-colors ${
              isActive ? 'text-pink-300' : 'text-neutral-400 group-hover:text-neutral-200'
            }`}
          />

          {!isCollapsed && <span className="truncate flex-1 text-left">{item.label}</span>}

          {!isCollapsed && item.badge && isAccessApproved && (
            <span className="text-[10px] px-1.5 py-0.5 rounded-full bg-pink-500/20 text-pink-300 border border-pink-500/30 font-semibold font-mono">
              {item.badge}
            </span>
          )}

          {isActive && (
            <div className="absolute left-1 top-2.5 bottom-2.5 w-1 bg-pink-400 rounded-full" />
          )}
        </button>

        {/* Sub-items for Instant Call */}
        {isInstantCall && !isCollapsed && (
          <div className="ml-5 pl-2.5 my-1 space-y-1 border-l border-neutral-800">
            <button
              type="button"
              onClick={() => onSelectPage('instant-call-auto')}
              className={`w-full flex items-center justify-between px-2.5 py-1.5 rounded-xl text-xs font-medium transition cursor-pointer relative ${
                currentPage === 'instant-call' || currentPage === 'instant-call-auto'
                  ? 'bg-neutral-800 text-pink-300 font-semibold'
                  : 'text-neutral-400 hover:text-white hover:bg-neutral-900/60'
              }`}
            >
              <div className="flex items-center gap-2 min-w-0">
                <Bot className="w-3.5 h-3.5 shrink-0" />
                <span className="truncate">Auto</span>
              </div>
              <span className="text-[9px] font-mono px-1 rounded bg-neutral-900 text-neutral-400">
                Form
              </span>
            </button>

            <button
              type="button"
              onClick={() => onSelectPage('instant-call-manual')}
              className={`w-full flex items-center justify-between px-2.5 py-1.5 rounded-xl text-xs font-medium transition cursor-pointer relative ${
                currentPage === 'instant-call-manual'
                  ? 'bg-neutral-800 text-pink-300 font-semibold'
                  : 'text-neutral-400 hover:text-white hover:bg-neutral-900/60'
              }`}
            >
              <div className="flex items-center gap-2 min-w-0">
                <FileSpreadsheet className="w-3.5 h-3.5 shrink-0" />
                <span className="truncate">Bulk</span>
              </div>
              <span className="text-[9px] font-mono px-1 rounded bg-neutral-900 text-neutral-400">
                Excel
              </span>
            </button>
          </div>
        )}

        {/* Sub-items for Appointments */}
        {isAppointments && !isCollapsed && (
          <div className="ml-5 pl-2.5 my-1 space-y-1 border-l border-neutral-800">
            <button
              type="button"
              onClick={() => onSelectPage('appointments-number')}
              className={`w-full flex items-center justify-between px-2.5 py-1.5 rounded-xl text-xs font-medium transition cursor-pointer relative ${
                currentPage === 'appointments-number' || currentPage === 'appointments'
                  ? 'bg-neutral-800 text-pink-300 font-semibold'
                  : 'text-neutral-400 hover:text-white hover:bg-neutral-900/60'
              }`}
            >
              <div className="flex items-center gap-2 min-w-0">
                <PhoneIncoming className="w-3.5 h-3.5 shrink-0" />
                <span className="truncate">Number Calls</span>
              </div>
              <span className="text-[9px] font-mono px-1 rounded bg-neutral-900 text-neutral-400">
                Inbound
              </span>
            </button>

            <button
              type="button"
              onClick={() => onSelectPage('appointments-instant')}
              className={`w-full flex items-center justify-between px-2.5 py-1.5 rounded-xl text-xs font-medium transition cursor-pointer relative ${
                currentPage === 'appointments-instant'
                  ? 'bg-neutral-800 text-pink-300 font-semibold'
                  : 'text-neutral-400 hover:text-white hover:bg-neutral-900/60'
              }`}
            >
              <div className="flex items-center gap-2 min-w-0">
                <Zap className="w-3.5 h-3.5 shrink-0" />
                <span className="truncate">Instant Call</span>
              </div>
              <span className="text-[9px] font-mono px-1 rounded bg-neutral-900 text-neutral-400">
                Outbound
              </span>
            </button>
          </div>
        )}
      </div>
    );
  };

  return (
    <aside
      className={`fixed top-3 left-3 bottom-3 z-30 bg-[#0d0d0f] rounded-3xl border border-neutral-800/80 flex flex-col transition-all duration-200 select-none text-white shadow-xl ${
        isCollapsed ? 'w-16' : 'w-64'
      }`}
    >
      {/* Brand Header — Rounded capsule icon + app name matching image */}
      <div
        className={`h-16 flex items-center ${
          isCollapsed ? 'justify-center px-0' : 'justify-between px-4'
        } border-b border-neutral-800/60 shrink-0`}
      >
        {!isCollapsed ? (
          <>
            <div className="flex items-center gap-3 min-w-0">
              <div className="w-8 h-8 rounded-full bg-gradient-to-tr from-pink-400 to-rose-300 text-neutral-950 flex items-center justify-center font-bold text-xs shrink-0 shadow-sm">
                <Bot className="w-4 h-4 text-neutral-950" />
              </div>
              <div className="min-w-0">
                <div className="text-base font-bold text-white tracking-tight flex items-center gap-1.5">
                  <span>VoiceCRM</span>
                </div>
              </div>
            </div>

            <button
              type="button"
              onClick={onToggleCollapse}
              className="p-1.5 rounded-xl text-neutral-400 hover:text-white hover:bg-neutral-800/60 transition cursor-pointer"
              title="Collapse sidebar"
            >
              <ChevronLeft className="w-4 h-4" />
            </button>
          </>
        ) : (
          <button
            type="button"
            onClick={onToggleCollapse}
            className="p-1.5 rounded-xl text-neutral-400 hover:text-white hover:bg-neutral-800/60 transition cursor-pointer"
            title="Expand sidebar"
          >
            <ChevronRight className="w-4 h-4" />
          </button>
        )}
      </div>

      {/* Project Switcher */}
      <div className="pt-2 border-b border-neutral-800/60">
        <ProjectSwitcher
          isCollapsed={isCollapsed}
          onManageProjects={() => onSelectPage('projects')}
        />
      </div>

      {/* Navigation Groups — General & Tools */}
      <div className="flex-1 py-3 px-3 space-y-4 overflow-y-auto">
        {/* General Group */}
        <div>
          {!isCollapsed && (
            <div className="px-3 pb-1.5 text-[10px] font-semibold text-neutral-500 uppercase tracking-wider">
              General
            </div>
          )}
          <div className="space-y-0.5">
            {visibleGeneralItems.map(renderNavItem)}
          </div>
        </div>

        {/* Tools Group */}
        <div>
          {!isCollapsed && (
            <div className="px-3 pb-1.5 text-[10px] font-semibold text-neutral-500 uppercase tracking-wider">
              Tools
            </div>
          )}
          <div className="space-y-0.5">
            {visibleToolsItems.map(renderNavItem)}
          </div>
        </div>
      </div>

      {/* Footer Area — Upgrade and Logout (matching image style) */}
      <div className="border-t border-neutral-800/60 p-3 space-y-1 bg-[#0d0d0f] rounded-b-3xl">
        {onUpgradePlan && canUpgradePlan && (
          <button
            type="button"
            onClick={onUpgradePlan}
            className={`w-full flex items-center gap-3 px-3 py-2.5 rounded-2xl text-xs font-semibold transition group cursor-pointer shadow-sm ${
              upgradePlanPending
                ? 'bg-amber-500/15 border border-amber-500/40 text-amber-300'
                : 'bg-neutral-800/80 hover:bg-neutral-800 text-white border border-neutral-700/60 hover:border-[#f7c2d2]/40'
            } ${isCollapsed ? 'justify-center px-0' : ''}`}
            title="Upgrade plan"
          >
            <ArrowUpCircle className="w-4 h-4 text-[#f7c2d2] group-hover:scale-110 transition-transform shrink-0" />
            {!isCollapsed && (
              <span className="truncate flex-1 text-left flex items-center justify-between">
                <span>{upgradePlanPending ? 'Upgrade Pending' : 'Upgrade Plan'}</span>
                {!upgradePlanPending && (
                  <span className="text-[10px] uppercase font-bold tracking-wider px-1.5 py-0.5 rounded-full bg-[#f7c2d2]/15 text-[#f7c2d2] border border-[#f7c2d2]/20">
                    Pro
                  </span>
                )}
              </span>
            )}
          </button>
        )}

        {onLogout && (
          <button
            type="button"
            onClick={onLogout}
            className={`w-full flex items-center gap-3 px-3 py-2 rounded-2xl text-xs font-semibold text-neutral-400 hover:text-rose-400 hover:bg-neutral-900/60 transition group cursor-pointer ${
              isCollapsed ? 'justify-center px-0' : ''
            }`}
            title="Log out"
          >
            <LogOut className="w-4 h-4 shrink-0" />
            {!isCollapsed && <span className="truncate flex-1 text-left">Log out</span>}
          </button>
        )}
      </div>
    </aside>
  );
};
