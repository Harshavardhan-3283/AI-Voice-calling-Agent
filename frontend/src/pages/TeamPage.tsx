import React, { useCallback, useEffect, useMemo, useState } from 'react';
import {
  AlertCircle,
  Briefcase,
  Check,
  CheckCircle2,
  Copy,
  ChevronDown,
  ChevronLeft,
  Filter,
  KeyRound,
  Layers,
  Loader2,
  Lock,
  Mail,
  MoreVertical,
  Pencil,
  Plus,
  RotateCcw,
  Search,
  Shield,
  ShieldCheck,
  Sparkles,
  Trash2,
  User,
  UserCheck,
  UserPlus,
  Users,
  X,
  Zap,
} from 'lucide-react';
import { api } from '../services/api';
import { getAuthUser } from '../services/authContext';
import {
  canBulkCall,
  canEnquiryCall,
  canManageSubUsers,
  canQuickCall,
} from '../services/platformAccess';
import { ProjectAvatar } from '../components/projects/ProjectAvatar';
import {
  capitalizeFirst,
  clampDescription,
  DEFAULT_INDIAN_PHONE_PREFIX,
  enforceIndianPhonePrefix,
  formatPhoneWithDefaultPrefix,
  MAX_DESCRIPTION_LENGTH,
  protectPhonePrefixKeyDown,
  stripBarePhonePrefix,
  validateEmailField,
  validatePhoneField,
} from '../utils/validation';
import type {
  PermissionCatalogItem,
  ProjectItem,
  TeamOverview,
  TeamPermissions,
  TeamRole,
  TeamUser,
} from '../types';

// Helper for initial empty permissions
const emptyPermissions = (): TeamPermissions => ({
  pages: {
    projects: false,
    'buy-number': false,
    'manage-users': false,
    dashboard: false,
    'overall-dashboard': false,
    'training-room': false,
    'number-calls': false,
    'instant-call': false,
    'instant-call-auto': false,
    'instant-call-form': false,
    'instant-call-manual': false,
    appointments: false,
    'appointments-number': false,
    'appointments-instant': false,
    'api-key': false,
    analytics: false,
  },
  projects: 'ALL',
  project_permissions: {},
});

// Helper for user avatar initials
const initials = (name: string) => {
  if (!name) return 'U';
  const parts = name.trim().split(/\s+/);
  if (parts.length === 1) return parts[0].slice(0, 2).toUpperCase();
  return (parts[0][0] + parts[parts.length - 1][0]).toUpperCase();
};

// Deterministic pastel color for avatars
const avatarColor = (name: string) => {
  const colors = [
    'bg-zinc-100 text-zinc-800 border-zinc-200',
    'bg-emerald-50 text-emerald-800 border-emerald-200',
    'bg-sky-50 text-sky-800 border-sky-200',
    'bg-purple-50 text-purple-800 border-purple-200',
    'bg-amber-50 text-amber-800 border-amber-200',
    'bg-rose-50 text-rose-800 border-rose-200',
  ];
  let hash = 0;
  for (let i = 0; i < name.length; i++) hash = name.charCodeAt(i) + ((hash << 5) - hash);
  return colors[Math.abs(hash) % colors.length];
};

// Role badge styling matching CRM theme
const roleBadgeClass = (name: string, isSystem: boolean) => {
  if (isSystem) return 'bg-rose-50 text-rose-700 border border-rose-200';
  const lower = name.toLowerCase();
  if (lower.includes('finance') || lower.includes('account')) {
    return 'bg-emerald-50 text-emerald-800 border border-emerald-200';
  }
  if (lower.includes('admin')) {
    return 'bg-purple-50 text-purple-800 border border-purple-200';
  }
  if (lower.includes('sales') || lower.includes('lead')) {
    return 'bg-amber-50 text-amber-800 border border-amber-200';
  }
  if (lower.includes('support') || lower.includes('op')) {
    return 'bg-sky-50 text-sky-800 border border-sky-200';
  }
  return 'bg-zinc-100 text-zinc-800 border border-zinc-200';
};

const inputCls =
  'w-full px-3.5 py-2.5 rounded-xl bg-white border border-zinc-200 text-xs sm:text-sm text-zinc-900 placeholder:text-zinc-400 outline-none focus:border-zinc-900 focus:ring-1 focus:ring-zinc-900 transition';

const inputErrorCls =
  'w-full px-3.5 py-2.5 rounded-xl bg-rose-50 border border-rose-300 text-xs sm:text-sm text-zinc-900 placeholder:text-zinc-400 outline-none focus:border-rose-500 focus:ring-1 focus:ring-rose-500 transition';

function Modal({
  title,
  subtitle,
  onClose,
  error,
  onClearError,
  maxWidth = 'max-w-3xl',
  children,
}: {
  title: string;
  subtitle?: string;
  onClose: () => void;
  error?: string;
  onClearError?: () => void;
  maxWidth?: string;
  children: React.ReactNode;
}) {
  return (
    <div
      className="fixed inset-0 z-50 flex items-start justify-center bg-black/40 p-4 sm:p-6 overflow-y-auto backdrop-blur-xs"
      onClick={onClose}
    >
      <div
        className={`bg-white rounded-2xl shadow-xl w-full ${maxWidth} my-6 sm:my-8 p-5 sm:p-6 border border-zinc-200/80 animate-in fade-in zoom-in-95`}
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-start justify-between pb-3.5 border-b border-zinc-100">
          <div>
            <h3 className="text-base font-bold text-zinc-950 tracking-tight">{title}</h3>
            {subtitle && <p className="text-xs text-zinc-500 mt-0.5">{subtitle}</p>}
          </div>
          <button
            onClick={onClose}
            className="p-1.5 rounded-lg text-zinc-400 hover:text-zinc-700 hover:bg-zinc-100 transition"
          >
            <X size={17} />
          </button>
        </div>
        {error && (
          <div className="mt-4 flex items-center justify-between gap-2 px-3.5 py-2.5 rounded-xl bg-rose-50 border border-rose-200 text-rose-700 text-xs sm:text-sm">
            <div className="flex items-center gap-2 min-w-0">
              <AlertCircle size={15} className="shrink-0" />
              <span>{error}</span>
            </div>
            {onClearError && (
              <button
                type="button"
                onClick={onClearError}
                className="p-1 hover:text-rose-900 shrink-0"
              >
                <X size={14} />
              </button>
            )}
          </div>
        )}
        <div className="mt-4">{children}</div>
      </div>
    </div>
  );
}

// ─────────────────────────────────────────────────────────────────────────────
// PERMISSIONS EDITOR COMPONENT
// ─────────────────────────────────────────────────────────────────────────────
// Clean 3-Step Flow matching CRM Theme:
// 1. Global / All-Projects Permissions:
//    - Overall Dashboard (all-project stats & billing totals)
//    - Buy Numbers (all projects number purchase & assignment)
//    - Manage Users & Roles (all team & role administration)
// 2. Project-wise Selection:
//    - All Projects vs Selected Projects Only (checkbox grid)
// 3. Particular Project Permissions (for the selected project):
//    - Dashboard
//    - Projects
//    - Training Room
//    - Instant Call (Quick Calls, Enquiry Calls, Bulk Calls)
//    - API & Forms (interlinked with Enquiry Calls)
//    - AI Analytics
// ─────────────────────────────────────────────────────────────────────────────

interface ProjectModuleConfig {
  [key: string]: boolean;
  dashboard: boolean;
  projects: boolean;
  'training-room': boolean;
  'number-calls': boolean;
  'instant-call': boolean;
  'instant-call-auto': boolean;
  'instant-call-form': boolean;
  'instant-call-manual': boolean;
  appointments: boolean;
  'appointments-number': boolean;
  'appointments-instant': boolean;
  'api-key': boolean;
  analytics: boolean;
}

const defaultProjectModuleConfig: ProjectModuleConfig = {
  dashboard: false,
  projects: false,
  'training-room': false,
  'number-calls': false,
  'instant-call': false,
  'instant-call-auto': false,
  'instant-call-form': false,
  'instant-call-manual': false,
  appointments: false,
  'appointments-number': false,
  'appointments-instant': false,
  'api-key': false,
  analytics: false,
};

function PermissionsCheckboxes({
  value,
  onChange,
  projects,
  isUserOverride = false,
  canSelectAllProjects = true,
}: {
  value: TeamPermissions;
  onChange: (p: TeamPermissions) => void;
  projects: ProjectItem[] | TeamOverview['projects'];
  isUserOverride?: boolean;
  canSelectAllProjects?: boolean;
}) {
  const authUser = getAuthUser();
  const planAllowsQuick = canQuickCall(authUser);
  const planAllowsEnquiry = canEnquiryCall(authUser);
  const planAllowsBulk = canBulkCall(authUser);
  const isAllMode = canSelectAllProjects && value.projects === 'ALL';
  const selectedProjectIds: string[] = useMemo(() => {
    if (isAllMode || value.projects === 'ALL') return [];
    const allowedIds = new Set(projects.map((p) => p.id));
    return value.projects.filter((id) => allowedIds.has(id));
  }, [isAllMode, value.projects, projects]);
  const selectedProjectObjects = useMemo(
    () => projects.filter((p) => selectedProjectIds.includes(p.id)),
    [projects, selectedProjectIds]
  );

  // Active project tab for per-project configuration
  const [activeTabProjId, setActiveTabProjId] = useState<string>(() => {
    return selectedProjectIds[0] || (canSelectAllProjects ? 'ALL_TEMPLATE' : projects[0]?.id || '');
  });

  const [copiedMessage, setCopiedMessage] = useState<string>('');

  // Keep activeTabProjId valid if projects change
  useEffect(() => {
    if (isAllMode) {
      setActiveTabProjId('ALL_TEMPLATE');
    } else if (selectedProjectIds.length > 0) {
      if (!selectedProjectIds.includes(activeTabProjId)) {
        setActiveTabProjId(selectedProjectIds[0]);
      }
    }
  }, [isAllMode, selectedProjectIds, activeTabProjId]);

  const flashCopied = (msg: string) => {
    setCopiedMessage(msg);
    window.setTimeout(() => setCopiedMessage(''), 3500);
  };

  // 1. Toggle Global Page Permission (Overall Dashboard, Buy Numbers, Manage Users & Roles)
  const toggleGlobal = (pageId: string, checked: boolean) => {
    const cleanedProjPerms: Record<string, Record<string, boolean>> = {};
    for (const [pid, cfg] of Object.entries(value.project_permissions || {})) {
      const copy = { ...cfg };
      delete copy[pageId];
      cleanedProjPerms[pid] = copy;
    }
    onChange({
      ...value,
      pages: {
        ...value.pages,
        [pageId]: checked,
      },
      project_permissions: cleanedProjPerms,
    });
  };

  // Helper to recompute union for top-level pages
  const computeUnionPages = (
    basePages: Record<string, boolean>,
    projPerms: Record<string, Record<string, boolean>>
  ) => {
    const union = { ...basePages };
    Object.keys(defaultProjectModuleConfig).forEach((key) => {
      union[key] = Object.values(projPerms).some((p) => Boolean(p[key]));
    });
    return union;
  };

  // 2. Toggle Project Selection in "Selected Projects Only" mode
  const toggleProjectSelection = (projId: string, checked: boolean) => {
    let nextSelected: string[];
    const nextProjPerms = { ...(value.project_permissions || {}) };

    if (checked) {
      nextSelected = [...selectedProjectIds, projId];
      // Fresh clean empty permissions — DO NOT copy from first project automatically.
      // Copying only happens when the user clicks "Copy as first".
      if (!nextProjPerms[projId]) {
        nextProjPerms[projId] = { ...defaultProjectModuleConfig };
      }
      setActiveTabProjId(projId);
    } else {
      nextSelected = selectedProjectIds.filter((id) => id !== projId);
      delete nextProjPerms[projId];
      if (activeTabProjId === projId && nextSelected.length > 0) {
        setActiveTabProjId(nextSelected[0]);
      }
    }

    const nextPages = computeUnionPages(value.pages, nextProjPerms);

    onChange({
      ...value,
      pages: nextPages,
      projects: nextSelected,
      project_permissions: nextProjPerms,
    });
  };

  // Switch between "ALL" and "SELECTED" mode
  const setProjectMode = (mode: 'ALL' | 'SELECTED') => {
    if (mode === 'ALL') {
      onChange({
        ...value,
        projects: 'ALL',
      });
      setActiveTabProjId('ALL_TEMPLATE');
    } else {
      const initial = projects.length > 0 ? [projects[0].id] : [];
      const initialPerms = { ...(value.project_permissions || {}) };
      if (initial[0] && !initialPerms[initial[0]]) {
        initialPerms[initial[0]] = { ...defaultProjectModuleConfig };
      }
      const nextPages = computeUnionPages(value.pages, initialPerms);
      onChange({
        ...value,
        pages: nextPages,
        projects: initial,
        project_permissions: initialPerms,
      });
      if (initial[0]) setActiveTabProjId(initial[0]);
    }
  };

  // Get current module configuration for a project or for ALL template
  const getProjectConfig = (projId: string): ProjectModuleConfig => {
    if (projId === 'ALL_TEMPLATE') {
      const enquiryOn = Boolean(value.pages['instant-call-form'] ?? value.pages['api-key']);
      return {
        dashboard: Boolean(value.pages['dashboard']),
        projects: Boolean(value.pages['projects']),
        'training-room': Boolean(value.pages['training-room']),
        'number-calls': Boolean(value.pages['number-calls']),
        'instant-call': Boolean(value.pages['instant-call']),
        'instant-call-auto': Boolean(value.pages['instant-call-auto']),
        'instant-call-form': enquiryOn,
        'instant-call-manual': Boolean(value.pages['instant-call-manual']),
        appointments: Boolean(value.pages['appointments']),
        'appointments-number': Boolean(value.pages['appointments-number']),
        'appointments-instant': Boolean(value.pages['appointments-instant']),
        'api-key': enquiryOn,
        analytics: Boolean(value.pages['analytics']),
      };
    }
    const current = (value.project_permissions && value.project_permissions[projId]) || {};
    const enquiryOn = Boolean(current['instant-call-form'] ?? current['api-key']);
    return {
      dashboard: Boolean(current['dashboard']),
      projects: Boolean(current['projects']),
      'training-room': Boolean(current['training-room']),
      'number-calls': Boolean(current['number-calls']),
      'instant-call': Boolean(current['instant-call']),
      'instant-call-auto': Boolean(current['instant-call-auto']),
      'instant-call-form': enquiryOn,
      'instant-call-manual': Boolean(current['instant-call-manual']),
      appointments: Boolean(current['appointments']),
      'appointments-number': Boolean(current['appointments-number']),
      'appointments-instant': Boolean(current['appointments-instant']),
      'api-key': enquiryOn,
      analytics: Boolean(current['analytics']),
    };
  };

  const applyModuleToggle = (
    target: Record<string, boolean>,
    moduleId: keyof ProjectModuleConfig,
    checked: boolean
  ) => {
    target[moduleId] = checked;

    if (moduleId === 'instant-call') {
      target['instant-call-auto'] = checked && planAllowsQuick;
      target['instant-call-form'] = checked && planAllowsEnquiry;
      target['instant-call-manual'] = checked && planAllowsBulk;
      target['api-key'] = checked && planAllowsEnquiry;
    } else if (moduleId === 'instant-call-form') {
      target['instant-call-form'] = checked && planAllowsEnquiry;
      target['api-key'] = checked && planAllowsEnquiry;
    } else if (moduleId === 'api-key') {
      target['instant-call-form'] = checked && planAllowsEnquiry;
      target['api-key'] = checked && planAllowsEnquiry;
    } else if (moduleId === 'instant-call-auto') {
      target['instant-call-auto'] = checked && planAllowsQuick;
    } else if (moduleId === 'instant-call-manual') {
      target['instant-call-manual'] = checked && planAllowsBulk;
    }

    if (
      moduleId === 'instant-call-auto' ||
      moduleId === 'instant-call-form' ||
      moduleId === 'instant-call-manual' ||
      moduleId === 'api-key'
    ) {
      target['instant-call'] = Boolean(
        target['instant-call-auto'] ||
          target['instant-call-form'] ||
          target['instant-call-manual']
      );
    }

    if (moduleId === 'appointments') {
      target['appointments-number'] = checked;
      target['appointments-instant'] = checked;
    } else if (moduleId === 'appointments-number' || moduleId === 'appointments-instant') {
      target['appointments'] = Boolean(
        target['appointments-number'] || target['appointments-instant']
      );
    }
  };

  // Toggle a module for a project (or for ALL template)
  const toggleProjectModule = (
    projId: string,
    moduleId: keyof ProjectModuleConfig,
    checked: boolean
  ) => {
    if (projId === 'ALL_TEMPLATE') {
      const nextPages = { ...value.pages };
      applyModuleToggle(nextPages, moduleId, checked);
      onChange({ ...value, pages: nextPages });
      return;
    }

    const updatedConfig: ProjectModuleConfig = { ...getProjectConfig(projId) };
    applyModuleToggle(updatedConfig, moduleId, checked);

    const nextProjectPerms = {
      ...(value.project_permissions || {}),
      [projId]: updatedConfig,
    };

    const unionPages = computeUnionPages(value.pages, nextProjectPerms);

    onChange({
      ...value,
      pages: unionPages,
      project_permissions: nextProjectPerms,
    });
  };

  // Copy permissions from first project to a target project
  const copyPermissionsFromFirst = (targetProjId: string) => {
    const firstId = selectedProjectIds[0];
    if (!firstId || firstId === targetProjId) return;

    const sourceConfig = getProjectConfig(firstId);
    const firstName = projects.find((p) => p.id === firstId)?.name || 'First Project';
    const targetName = projects.find((p) => p.id === targetProjId)?.name || 'Target Project';

    const nextProjectPerms = {
      ...(value.project_permissions || {}),
      [targetProjId]: { ...sourceConfig },
    };

    const unionPages = computeUnionPages(value.pages, nextProjectPerms);

    onChange({
      ...value,
      pages: unionPages,
      project_permissions: nextProjectPerms,
    });

    flashCopied(`Copied permissions from "${firstName}" into "${targetName}"!`);
  };

  // Copy permissions from previous project tab
  const copyPermissionsFromPrevious = (targetProjId: string) => {
    const targetIdx = selectedProjectIds.indexOf(targetProjId);
    if (targetIdx <= 0) return;
    const prevId = selectedProjectIds[targetIdx - 1];
    const sourceConfig = getProjectConfig(prevId);
    const prevName = projects.find((p) => p.id === prevId)?.name || 'Previous Project';
    const targetName = projects.find((p) => p.id === targetProjId)?.name || 'Target Project';

    const nextProjectPerms = {
      ...(value.project_permissions || {}),
      [targetProjId]: { ...sourceConfig },
    };

    const unionPages = computeUnionPages(value.pages, nextProjectPerms);

    onChange({
      ...value,
      pages: unionPages,
      project_permissions: nextProjectPerms,
    });

    flashCopied(`Copied permissions from "${prevName}" into "${targetName}"!`);
  };

  // Apply active project permissions to ALL selected projects
  const applyPermissionsToAllSelected = (sourceProjId: string) => {
    const sourceConfig = getProjectConfig(sourceProjId);
    const sourceName = projects.find((p) => p.id === sourceProjId)?.name || 'Selected Project';
    const nextProjectPerms = { ...(value.project_permissions || {}) };

    selectedProjectIds.forEach((id) => {
      nextProjectPerms[id] = { ...sourceConfig };
    });

    const unionPages = computeUnionPages(value.pages, nextProjectPerms);

    onChange({
      ...value,
      pages: unionPages,
      project_permissions: nextProjectPerms,
    });

    flashCopied(`Applied "${sourceName}" permissions to all ${selectedProjectIds.length} projects!`);
  };

  const applySelectAllFlags = (target: Record<string, boolean>, enableAll: boolean) => {
    Object.keys(defaultProjectModuleConfig).forEach((k) => {
      if (!enableAll) {
        target[k] = false;
      } else if (k === 'instant-call-auto') {
        target[k] = planAllowsQuick;
      } else if (k === 'instant-call-form' || k === 'api-key') {
        target[k] = planAllowsEnquiry;
      } else if (k === 'instant-call-manual') {
        target[k] = planAllowsBulk;
      } else if (k === 'instant-call') {
        target[k] = planAllowsQuick || planAllowsEnquiry || planAllowsBulk;
      } else {
        target[k] = true;
      }
    });
  };

  // Toggle all modules on/off for active project
  const toggleAllForProject = (projId: string, enableAll: boolean) => {
    if (projId === 'ALL_TEMPLATE') {
      const nextPages = { ...value.pages };
      applySelectAllFlags(nextPages, enableAll);
      onChange({ ...value, pages: nextPages });
      return;
    }

    const updatedConfig: ProjectModuleConfig = {} as any;
    applySelectAllFlags(updatedConfig, enableAll);

    const nextProjectPerms = {
      ...(value.project_permissions || {}),
      [projId]: updatedConfig,
    };

    const unionPages = computeUnionPages(value.pages, nextProjectPerms);

    onChange({
      ...value,
      pages: unionPages,
      project_permissions: nextProjectPerms,
    });
  };

  const activeConfig = getProjectConfig(activeTabProjId);
  const firstProjectId = selectedProjectIds[0];
  const firstProjectName = projects.find((p) => p.id === firstProjectId)?.name || 'First Project';
  const isSecondOrSubsequent =
    value.projects !== 'ALL' &&
    selectedProjectIds.length > 1 &&
    activeTabProjId !== firstProjectId;
  const activeProjectIdx = selectedProjectIds.indexOf(activeTabProjId);

  return (
    <div className="space-y-4">
      {/* ─────────────────────────────────────────────────────────────
          STEP 1: ALL-PROJECTS & ADMINISTRATION PERMISSIONS (Global)
      ───────────────────────────────────────────────────────────── */}
      <div className="rounded-xl bg-zinc-50 border border-zinc-200/80 p-4 space-y-3">
        <div className="flex items-center justify-between pb-2 border-b border-zinc-200/60">
          <div className="flex items-center gap-2">
            <span className="w-5 h-5 rounded-md bg-zinc-900 text-white font-mono text-[10px] font-bold flex items-center justify-center">
              1
            </span>
            <span className="text-xs font-bold text-zinc-900 tracking-tight">
              All-Projects &amp; Administration Permissions
            </span>
          </div>
          <span className="text-[11px] text-zinc-400 font-medium">Global</span>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-3 gap-2.5">
          {/* Overall Dashboard */}
          <label className="flex items-start gap-2.5 p-3 rounded-xl bg-white border border-zinc-200/90 cursor-pointer hover:border-zinc-300 transition select-none">
            <input
              type="checkbox"
              checked={Boolean(value.pages['overall-dashboard'])}
              onChange={(e) => toggleGlobal('overall-dashboard', e.target.checked)}
              className="mt-0.5 w-4 h-4 rounded text-zinc-900 accent-zinc-900 border-zinc-300 cursor-pointer"
            />
            <div>
              <div className="text-xs font-bold text-zinc-900">Overall Dashboard</div>
              <div className="text-[11px] text-zinc-500 mt-0.5 leading-relaxed">
                All-project dashboard status, monthly &amp; yearly call and billing totals
              </div>
            </div>
          </label>

          {/* Buy Numbers */}
          <label className="flex items-start gap-2.5 p-3 rounded-xl bg-white border border-zinc-200/90 cursor-pointer hover:border-zinc-300 transition select-none">
            <input
              type="checkbox"
              checked={Boolean(value.pages['buy-number'])}
              onChange={(e) => toggleGlobal('buy-number', e.target.checked)}
              className="mt-0.5 w-4 h-4 rounded text-zinc-900 accent-zinc-900 border-zinc-300 cursor-pointer"
            />
            <div>
              <div className="text-xs font-bold text-zinc-900">Buy Numbers</div>
              <div className="text-[11px] text-zinc-500 mt-0.5 leading-relaxed">
                All projects buy &amp; assign Vobiz numbers access
              </div>
            </div>
          </label>

          {/* Manage Users & Roles */}
          <label className="flex items-start gap-2.5 p-3 rounded-xl bg-white border border-zinc-200/90 cursor-pointer hover:border-zinc-300 transition select-none">
            <input
              type="checkbox"
              checked={Boolean(value.pages['manage-users'])}
              onChange={(e) => toggleGlobal('manage-users', e.target.checked)}
              className="mt-0.5 w-4 h-4 rounded text-zinc-900 accent-zinc-900 border-zinc-300 cursor-pointer"
            />
            <div>
              <div className="text-xs font-bold text-zinc-900">Manage Users &amp; Roles</div>
              <div className="text-[11px] text-zinc-500 mt-0.5 leading-relaxed">
                All manage users and roles administration access
              </div>
            </div>
          </label>
        </div>

        <div className="flex items-center gap-1.5 text-[11px] text-zinc-500 pt-1">
          <span className="w-1.5 h-1.5 rounded-full bg-emerald-500 shrink-0" />
          <span>These sidebar sections apply across all projects in the workspace. Project creation and editing stays reserved for Super Admins and full-system administrators.</span>
        </div>
      </div>

      {/* ─────────────────────────────────────────────────────────────
          STEP 2: PROJECT-WISE SELECTION (All Projects vs Selected)
      ───────────────────────────────────────────────────────────── */}
      <div className="rounded-xl bg-zinc-50 border border-zinc-200/80 p-4 space-y-3">
        <div className="flex items-center justify-between pb-2 border-b border-zinc-200/60">
          <div className="flex items-center gap-2">
            <span className="w-5 h-5 rounded-md bg-zinc-900 text-white font-mono text-[10px] font-bold flex items-center justify-center">
              2
            </span>
            <span className="text-xs font-bold text-zinc-900 tracking-tight">
              Project-wise Selection
            </span>
          </div>
          <span className="text-[11px] font-semibold text-zinc-600">
            {isAllMode
              ? 'All Projects Access'
              : `${selectedProjectIds.length} of ${projects.length} Selected`}
          </span>
        </div>

        {/* Mode Segmented Control */}
        <div className="flex gap-2 p-1 bg-zinc-200/60 rounded-xl w-fit">
          {canSelectAllProjects && (
            <button
              type="button"
              onClick={() => setProjectMode('ALL')}
              className={`px-3.5 py-1.5 rounded-lg text-xs font-bold transition flex items-center gap-1.5 ${
                isAllMode
                  ? 'bg-zinc-900 text-white shadow-xs'
                  : 'text-zinc-600 hover:text-zinc-950'
              }`}
            >
              <Layers size={13} />
              <span>All Projects</span>
            </button>
          )}

          <button
            type="button"
            onClick={() => setProjectMode('SELECTED')}
            className={`px-3.5 py-1.5 rounded-lg text-xs font-bold transition flex items-center gap-1.5 ${
              !isAllMode
                ? 'bg-zinc-900 text-white shadow-xs'
                : 'text-zinc-600 hover:text-zinc-950'
            }`}
          >
            <Briefcase size={13} />
            <span>Selected Projects Only</span>
          </button>
        </div>

        {/* Checkbox grid for projects when "Selected Projects Only" is active */}
        {!isAllMode && (
          <div className="mt-2.5 pt-2.5 border-t border-zinc-200/60 space-y-2">
            <div className="text-[11px] font-medium text-zinc-500">
              Check all projects this {isUserOverride ? 'user' : 'role'} can view:
            </div>

            {projects.length === 0 ? (
              <div className="p-3 text-center text-xs text-zinc-400 bg-white rounded-xl border border-zinc-200">
                No active projects found in workspace.
              </div>
            ) : (
              <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-2">
                {projects.map((p, idx) => {
                  const isChecked = selectedProjectIds.includes(p.id);
                  return (
                    <label
                      key={p.id}
                      className={`flex items-center gap-2.5 p-2 rounded-xl border cursor-pointer select-none transition ${
                        isChecked
                          ? 'bg-white border-zinc-900 text-zinc-950 font-semibold shadow-2xs'
                          : 'bg-white/80 border-zinc-200 text-zinc-700 hover:border-zinc-300'
                      }`}
                    >
                      <input
                        type="checkbox"
                        checked={isChecked}
                        onChange={(e) => toggleProjectSelection(p.id, e.target.checked)}
                        className="w-4 h-4 rounded text-zinc-900 accent-zinc-900 border-zinc-300 cursor-pointer"
                      />
                      <ProjectAvatar
                        avatar={p.avatar}
                        name={p.name}
                        color={p.color}
                        size="xs"
                      />
                      <span className="truncate text-xs">{p.name}</span>
                      {p.code && (
                        <span className="text-[10px] text-zinc-400 font-mono ml-auto">
                          {p.code}
                        </span>
                      )}
                    </label>
                  );
                })}
              </div>
            )}
          </div>
        )}
      </div>

      {/* ─────────────────────────────────────────────────────────────
          STEP 3: PARTICULAR PROJECT PERMISSIONS (NO DUPLICATE USERS&ROLES)
      ───────────────────────────────────────────────────────────── */}
      <div className="rounded-xl bg-zinc-50 border border-zinc-200/80 p-4 space-y-3.5">
        <div className="flex flex-wrap items-center justify-between gap-2 pb-2 border-b border-zinc-200/60">
          <div className="flex items-center gap-2">
            <span className="w-5 h-5 rounded-md bg-zinc-900 text-white font-mono text-[10px] font-bold flex items-center justify-center">
              3
            </span>
            <span className="text-xs font-bold text-zinc-900 tracking-tight">
              Particular Project Permissions
            </span>
          </div>

          {copiedMessage && (
            <div className="text-xs font-bold text-emerald-800 bg-emerald-50 border border-emerald-200 px-2.5 py-0.5 rounded-lg flex items-center gap-1.5 animate-in fade-in">
              <Check size={13} className="text-emerald-600" />
              <span>{copiedMessage}</span>
            </div>
          )}
        </div>

        {/* Project Tabs when "Selected Projects Only" is active */}
        {!isAllMode && selectedProjectObjects.length > 0 && (
          <div className="space-y-2.5">
            <div className="flex items-center justify-between">
              <span className="text-[11px] font-medium text-zinc-500">
                Click a project tab to configure its permissions:
              </span>
              <div className="flex gap-2">
                <button
                  type="button"
                  onClick={() => toggleAllForProject(activeTabProjId, true)}
                  className="text-[11px] font-bold text-zinc-900 hover:underline"
                >
                  Select All
                </button>
                <span className="text-zinc-300">·</span>
                <button
                  type="button"
                  onClick={() => toggleAllForProject(activeTabProjId, false)}
                  className="text-[11px] font-bold text-zinc-500 hover:underline"
                >
                  Clear All
                </button>
              </div>
            </div>

            {/* Tab Bar */}
            <div className="flex items-center gap-1.5 overflow-x-auto pb-1">
              {selectedProjectObjects.map((p) => {
                const isActive = activeTabProjId === p.id;
                const pConfig = getProjectConfig(p.id);
                const enabledCount = Object.values(pConfig).filter(Boolean).length;

                return (
                  <button
                    key={p.id}
                    type="button"
                    onClick={() => setActiveTabProjId(p.id)}
                    className={`flex items-center gap-2 px-3 py-1.5 rounded-xl text-xs font-semibold whitespace-nowrap border transition ${
                      isActive
                        ? 'bg-zinc-900 text-white border-zinc-900 shadow-2xs font-bold'
                        : 'bg-white text-zinc-700 border-zinc-200 hover:bg-zinc-100'
                    }`}
                  >
                    <ProjectAvatar
                      avatar={p.avatar}
                      name={p.name}
                      color={p.color}
                      size="xs"
                    />
                    <span>{p.name}</span>
                    <span
                      className={`text-[10px] px-1.5 py-0.2 rounded font-mono ${
                        isActive ? 'bg-zinc-800 text-emerald-400 font-bold' : 'bg-zinc-100 text-zinc-500'
                      }`}
                    >
                      {enabledCount}
                    </span>
                  </button>
                );
              })}
            </div>

            {/* Copy button banner for 2nd and subsequent projects */}
            {isSecondOrSubsequent && (
              <div className="p-2.5 rounded-xl bg-emerald-50/80 border border-emerald-200/70 flex flex-wrap items-center justify-between gap-2.5">
                <div className="flex items-center gap-2 text-xs text-emerald-950 font-medium">
                  <Sparkles size={14} className="text-emerald-600 shrink-0" />
                  <span>
                    Configuring <b>Project #{activeProjectIdx + 1}</b> ({projects.find((p) => p.id === activeTabProjId)?.name}).
                  </span>
                </div>

                <div className="flex items-center gap-2">
                  <button
                    type="button"
                    onClick={() => copyPermissionsFromFirst(activeTabProjId)}
                    className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-emerald-600 hover:bg-emerald-700 text-white text-xs font-bold shadow-2xs transition"
                  >
                    <Copy size={13} />
                    <span>Copy as first ({firstProjectName})</span>
                  </button>

                  {activeProjectIdx > 1 && (
                    <button
                      type="button"
                      onClick={() => copyPermissionsFromPrevious(activeTabProjId)}
                      className="flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg bg-white border border-emerald-300 text-emerald-900 hover:bg-emerald-50 text-xs font-semibold transition"
                    >
                      <RotateCcw size={12} />
                      <span>Copy from previous</span>
                    </button>
                  )}

                  <button
                    type="button"
                    onClick={() => applyPermissionsToAllSelected(firstProjectId)}
                    className="flex items-center gap-1 px-2.5 py-1.5 rounded-lg bg-white border border-emerald-300 text-emerald-900 hover:bg-emerald-50 text-xs font-semibold transition"
                    title="Apply Project 1's setup to all selected projects"
                  >
                    <span>⚡ Apply to all</span>
                  </button>
                </div>
              </div>
            )}
          </div>
        )}

        {/* If no project selected yet in Selected mode */}
        {!isAllMode && selectedProjectObjects.length === 0 && (
          <div className="p-5 text-center text-xs text-zinc-400 bg-white rounded-xl border border-zinc-200">
            Please check at least one project in step 2 above to configure its permissions.
          </div>
        )}

        {/* ── Particular Project Module Checkboxes (EXACTLY 7 MODULES, ZERO DUPLICATION) ── */}
        {(isAllMode || selectedProjectObjects.length > 0) && (
          <div className="bg-white rounded-xl border border-zinc-200 p-4 space-y-3">
            <div className="flex items-center justify-between pb-2.5 border-b border-zinc-100">
              <div className="flex items-center gap-2">
                <span className="text-xs font-semibold text-zinc-500">Configuring:</span>
                <span className="px-2 py-0.5 rounded-md bg-zinc-100 text-zinc-900 text-xs font-bold border border-zinc-200">
                  {isAllMode
                    ? 'All Projects (Default Template)'
                    : projects.find((p) => p.id === activeTabProjId)?.name || 'Project'}
                </span>
              </div>

              {isAllMode && (
                <div className="flex gap-2">
                  <button
                    type="button"
                    onClick={() => toggleAllForProject('ALL_TEMPLATE', true)}
                    className="text-[11px] font-bold text-zinc-900 hover:underline"
                  >
                    Select All
                  </button>
                  <span className="text-zinc-300">·</span>
                  <button
                    type="button"
                    onClick={() => toggleAllForProject('ALL_TEMPLATE', false)}
                    className="text-[11px] font-bold text-zinc-500 hover:underline"
                  >
                    Clear All
                  </button>
                </div>
              )}
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
              {/* 1. Dashboard */}
              <label className="flex items-start gap-2.5 p-3 rounded-xl bg-zinc-50/60 border border-zinc-200/80 cursor-pointer hover:bg-white hover:border-zinc-300 transition select-none">
                <input
                  type="checkbox"
                  checked={Boolean(activeConfig['dashboard'])}
                  onChange={(e) => toggleProjectModule(activeTabProjId, 'dashboard', e.target.checked)}
                  className="mt-0.5 w-4 h-4 rounded text-zinc-900 accent-zinc-900 border-zinc-300 cursor-pointer"
                />
                <div>
                  <div className="text-xs font-bold text-zinc-900">Dashboard</div>
                  <div className="text-[11px] text-zinc-500 mt-0.5">
                    Individual project calls, lead feeds and stats for the selected project
                  </div>
                </div>
              </label>

              {/* 2. Projects */}
              <label className="flex items-start gap-2.5 p-3 rounded-xl bg-zinc-50/60 border border-zinc-200/80 cursor-pointer hover:bg-white hover:border-zinc-300 transition select-none">
                <input
                  type="checkbox"
                  checked={Boolean(activeConfig['projects'])}
                  onChange={(e) => toggleProjectModule(activeTabProjId, 'projects', e.target.checked)}
                  className="mt-0.5 w-4 h-4 rounded text-zinc-900 accent-zinc-900 border-zinc-300 cursor-pointer"
                />
                <div>
                  <div className="text-xs font-bold text-zinc-900">Projects</div>
                  <div className="text-[11px] text-zinc-500 mt-0.5">
                    Individual project details and workspace view for the selected project
                  </div>
                </div>
              </label>

              {/* 3. Training Room */}
              <label className="flex items-start gap-2.5 p-3 rounded-xl bg-zinc-50/60 border border-zinc-200/80 cursor-pointer hover:bg-white hover:border-zinc-300 transition select-none">
                <input
                  type="checkbox"
                  checked={Boolean(activeConfig['training-room'])}
                  onChange={(e) => toggleProjectModule(activeTabProjId, 'training-room', e.target.checked)}
                  className="mt-0.5 w-4 h-4 rounded text-zinc-900 accent-zinc-900 border-zinc-300 cursor-pointer"
                />
                <div>
                  <div className="text-xs font-bold text-zinc-900">Training Room</div>
                  <div className="text-[11px] text-zinc-500 mt-0.5">
                    Agent configuration, prompt tuning, and FAQs
                  </div>
                </div>
              </label>

              {/* 4. Instant Call (AUTO & BULK) */}
              <div className="p-3 rounded-xl bg-zinc-50/60 border border-zinc-200/80 space-y-2">
                <div className="flex items-center justify-between">
                  <label className="flex items-center gap-2.5 cursor-pointer select-none">
                    <input
                      type="checkbox"
                      checked={Boolean(activeConfig['instant-call'])}
                      onChange={(e) => toggleProjectModule(activeTabProjId, 'instant-call', e.target.checked)}
                      className="w-4 h-4 rounded text-zinc-900 accent-zinc-900 border-zinc-300 cursor-pointer"
                    />
                    <div className="text-xs font-bold text-zinc-900">Instant Call</div>
                  </label>
                  <span className="text-[10px] text-zinc-400 font-mono">Dialer &amp; Leads</span>
                </div>

                <div className="ml-5 pl-2.5 border-l-2 border-zinc-200 space-y-1.5 pt-0.5">
                  <label className={`flex items-center gap-2 select-none ${planAllowsQuick ? 'cursor-pointer' : 'opacity-50 cursor-not-allowed'}`}>
                    <input
                      type="checkbox"
                      disabled={!planAllowsQuick}
                      checked={planAllowsQuick && Boolean(activeConfig['instant-call-auto'])}
                      onChange={(e) => toggleProjectModule(activeTabProjId, 'instant-call-auto', e.target.checked)}
                      className="w-3.5 h-3.5 rounded text-zinc-900 accent-zinc-900 border-zinc-300 cursor-pointer disabled:cursor-not-allowed"
                    />
                    <span className="text-xs font-medium text-zinc-800">Quick Calls</span>
                    <span className="text-[10px] text-zinc-400">
                      {planAllowsQuick ? '(Manual lead entry)' : '(Not enabled for account)'}
                    </span>
                  </label>

                  <label className={`flex items-center gap-2 select-none ${planAllowsEnquiry ? 'cursor-pointer' : 'opacity-50 cursor-not-allowed'}`}>
                    <input
                      type="checkbox"
                      disabled={!planAllowsEnquiry}
                      checked={planAllowsEnquiry && Boolean(activeConfig['instant-call-form'])}
                      onChange={(e) => toggleProjectModule(activeTabProjId, 'instant-call-form', e.target.checked)}
                      className="w-3.5 h-3.5 rounded text-zinc-900 accent-zinc-900 border-zinc-300 cursor-pointer disabled:cursor-not-allowed"
                    />
                    <span className="text-xs font-medium text-zinc-800">Enquiry Calls</span>
                    <span className="text-[10px] text-zinc-400">
                      {planAllowsEnquiry ? '(Links API & Forms)' : '(Not enabled for account)'}
                    </span>
                  </label>

                  <label className={`flex items-center gap-2 select-none ${planAllowsBulk ? 'cursor-pointer' : 'opacity-50 cursor-not-allowed'}`}>
                    <input
                      type="checkbox"
                      disabled={!planAllowsBulk}
                      checked={planAllowsBulk && Boolean(activeConfig['instant-call-manual'])}
                      onChange={(e) => toggleProjectModule(activeTabProjId, 'instant-call-manual', e.target.checked)}
                      className="w-3.5 h-3.5 rounded text-zinc-900 accent-zinc-900 border-zinc-300 cursor-pointer disabled:cursor-not-allowed"
                    />
                    <span className="text-xs font-medium text-zinc-800">Bulk Calls</span>
                    <span className="text-[10px] text-zinc-400">
                      {planAllowsBulk ? '(Excel / CSV upload)' : '(Not enabled for account)'}
                    </span>
                  </label>
                </div>
              </div>

              {/* 5. API & Forms (interlinked with Enquiry Calls) */}
              <label className={`flex items-start gap-2.5 p-3 rounded-xl bg-zinc-50/60 border border-zinc-200/80 transition select-none ${planAllowsEnquiry ? 'cursor-pointer hover:bg-white hover:border-zinc-300' : 'opacity-50 cursor-not-allowed'}`}>
                <input
                  type="checkbox"
                  disabled={!planAllowsEnquiry}
                  checked={planAllowsEnquiry && Boolean(activeConfig['api-key'])}
                  onChange={(e) => toggleProjectModule(activeTabProjId, 'api-key', e.target.checked)}
                  className="mt-0.5 w-4 h-4 rounded text-zinc-900 accent-zinc-900 border-zinc-300 cursor-pointer disabled:cursor-not-allowed"
                />
                <div>
                  <div className="text-xs font-bold text-zinc-900 flex items-center gap-1.5">
                    <span>API &amp; Forms</span>
                    <span className="text-[10px] font-medium px-1.5 py-0.2 rounded bg-zinc-200/70 text-zinc-700">
                      Linked with Enquiry Calls
                    </span>
                  </div>
                  <div className="text-[11px] text-zinc-500 mt-0.5">
                    {planAllowsEnquiry
                      ? 'Auto-enabled when Enquiry Calls is granted (and removed when Enquiry Calls is off)'
                      : 'Disabled because Enquiry Calls is not enabled for this client account'}
                  </div>
                </div>
              </label>

              {/* 6. AI Analytics */}
              <label className="flex items-start gap-2.5 p-3 rounded-xl bg-zinc-50/60 border border-zinc-200/80 cursor-pointer hover:bg-white hover:border-zinc-300 transition select-none">
                <input
                  type="checkbox"
                  checked={Boolean(activeConfig['analytics'])}
                  onChange={(e) => toggleProjectModule(activeTabProjId, 'analytics', e.target.checked)}
                  className="mt-0.5 w-4 h-4 rounded text-zinc-900 accent-zinc-900 border-zinc-300 cursor-pointer"
                />
                <div>
                  <div className="text-xs font-bold text-zinc-900">AI Analytics</div>
                  <div className="text-[11px] text-zinc-500 mt-0.5">
                    Conversion rates, duration metrics, and analytics for the selected project
                  </div>
                </div>
              </label>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}

// ─────────────────────────────────────────────────────────────────────────────
// MAIN TEAMPAGE COMPONENT (Matching CRM Theme)
// ─────────────────────────────────────────────────────────────────────────────
export const TeamPage = () => {
  const sessionUser = getAuthUser();
  const platformAllowsSubUsers = canManageSubUsers(sessionUser);
  const canManageUsers =
    platformAllowsSubUsers &&
    Boolean(sessionUser?.is_super_admin || sessionUser?.permissions?.pages?.['manage-users']);

  const [data, setData] = useState<TeamOverview | null>(null);
  const [loading, setLoading] = useState(canManageUsers);
  const [error, setError] = useState('');
  const [savedMsg, setSavedMsg] = useState('');
  const [copiedTempPass, setCopiedTempPass] = useState(false);

  // Tab: 'users' (Manage Users) or 'roles' (Manage Roles)
  const [tab, setTab] = useState<'users' | 'roles'>('users');
  const [search, setSearch] = useState('');
  const [statusFilter, setStatusFilter] = useState('ALL');
  const [saving, setSaving] = useState(false);
  const [modalError, setModalError] = useState('');

  // Floating action menu state (fixed positioning so it NEVER gets clipped by table/card overflow)
  const [menuAnchor, setMenuAnchor] = useState<{
    id: string;
    type: 'user' | 'role';
    user?: TeamUser;
    role?: TeamRole;
    top: number;
    right: number;
    openUpwards: boolean;
  } | null>(null);

  // Role Modal state (New / Edit Role)
  const [roleModal, setRoleModal] = useState<null | { editing?: TeamRole }>(null);
  const [roleName, setRoleName] = useState('');
  const [roleDesc, setRoleDesc] = useState('');
  const [rolePerms, setRolePerms] = useState<TeamPermissions>(emptyPermissions());

  // Add Sub Admin Modal state
  const [userModal, setUserModal] = useState(false);
  const [newUser, setNewUser] = useState({
    name: '',
    email: '',
    phone: DEFAULT_INDIAN_PHONE_PREFIX,
    password: '',
    client_role_id: '',
  });
  const [isCustomizingPermissions, setIsCustomizingPermissions] = useState(false);
  const [newUserCustomPerms, setNewUserCustomPerms] = useState<TeamPermissions>(emptyPermissions());
  const [tempPassword, setTempPassword] = useState<string | null>(null);
  const [createdUserEmail, setCreatedUserEmail] = useState<string | null>(null);
  const [emailSentStatus, setEmailSentStatus] = useState<boolean | null>(null);

  // Edit Permissions Modal state (for existing user)
  const [editPermsUser, setEditPermsUser] = useState<TeamUser | null>(null);
  const [editPermsValue, setEditPermsValue] = useState<TeamPermissions>(emptyPermissions());

  // Edit User Details Modal state
  const [editDetailsUser, setEditDetailsUser] = useState<TeamUser | null>(null);
  const [editDetailsBasics, setEditDetailsBasics] = useState({
    name: '',
    phone: '',
    client_role_id: '',
  });

  // Close floating menu on outside click, scroll, or resize
  useEffect(() => {
    const handleClose = () => setMenuAnchor(null);
    window.addEventListener('click', handleClose);
    window.addEventListener('scroll', handleClose, true);
    window.addEventListener('resize', handleClose);
    return () => {
      window.removeEventListener('click', handleClose);
      window.removeEventListener('scroll', handleClose, true);
      window.removeEventListener('resize', handleClose);
    };
  }, []);

  const load = useCallback(async () => {
    if (!canManageUsers) {
      setLoading(false);
      return;
    }
    setLoading(true);
    setError('');
    try {
      setData(await api.getTeamOverview());
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Could not load users & roles');
    } finally {
      setLoading(false);
    }
  }, [canManageUsers]);

  useEffect(() => {
    load();
  }, [load]);

  const flash = (msg: string) => {
    setSavedMsg(msg);
    window.setTimeout(() => setSavedMsg(''), 4500);
  };

  const customRoles = useMemo(() => (data?.roles || []).filter((r) => !r.is_system), [data]);

  const canSelectAllProjects = Boolean(
    data?.me?.is_super_admin || data?.me?.effective_permissions?.projects === 'ALL'
  );

  const createInitialPermissions = (): TeamPermissions => {
    const base = emptyPermissions();
    if (!canSelectAllProjects && data) {
      const firstId = data.projects[0]?.id;
      return {
        ...base,
        projects: firstId ? [firstId] : [],
        project_permissions: firstId ? { [firstId]: { ...defaultProjectModuleConfig } } : {},
      };
    }
    return base;
  };

  const filteredUsers = useMemo(() => {
    const q = search.trim().toLowerCase();
    return (data?.users || []).filter((u) => {
      if (statusFilter !== 'ALL' && u.status !== statusFilter) return false;
      if (!q) return true;
      return (
        u.name.toLowerCase().includes(q) ||
        u.email.toLowerCase().includes(q) ||
        (u.phone || '').includes(q)
      );
    });
  }, [data, search, statusFilter]);

  // When a role is selected in Add Sub Admin modal, pre-seed custom permissions
  const handleSelectRoleInAddUser = (roleId: string) => {
    setNewUser((prev) => ({ ...prev, client_role_id: roleId }));
    const selected = customRoles.find((r) => r.id === roleId);
    if (selected) {
      setNewUserCustomPerms(JSON.parse(JSON.stringify(selected.permissions)));
    }
  };

  // ── Role actions ──
  const openNewRole = () => {
    if (!data) return;
    setModalError('');
    setRoleModal({});
    setRoleName('');
    setRoleDesc('');
    setRolePerms(createInitialPermissions());
  };

  const openEditRole = (role: TeamRole) => {
    setModalError('');
    setRoleModal({ editing: role });
    setRoleName(role.name);
    setRoleDesc(role.description || '');
    setRolePerms(JSON.parse(JSON.stringify(role.permissions)));
    setMenuAnchor(null);
  };

  const saveRole = async () => {
    if (!roleName.trim()) {
      setModalError('Role name is required');
      return;
    }
    setSaving(true);
    setModalError('');
    try {
      if (roleModal?.editing) {
        await api.updateTeamRole(roleModal.editing.id, {
          name: roleName.trim(),
          description: roleDesc,
          permissions: rolePerms,
        });
        flash(`Role "${roleName.trim()}" updated successfully.`);
      } else {
        await api.createTeamRole({
          name: roleName.trim(),
          description: roleDesc,
          permissions: rolePerms,
        });
        flash(`Role "${roleName.trim()}" created successfully. You can now assign it to users.`);
      }
      setRoleModal(null);
      await load();
    } catch (e) {
      setModalError(e instanceof Error ? e.message : 'Could not save role');
    } finally {
      setSaving(false);
    }
  };

  const removeRole = async (role: TeamRole) => {
    setMenuAnchor(null);
    if (!window.confirm(`Are you sure you want to delete role "${role.name}"?`)) return;
    try {
      await api.deleteTeamRole(role.id);
      flash(`Role "${role.name}" deleted.`);
      await load();
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Could not delete role');
    }
  };

  // ── User actions ──
  const openAddUser = () => {
    setModalError('');
    setTempPassword(null);
    const initialRoleId = customRoles[0]?.id || '';
    setNewUser({
      name: '',
      email: '',
      phone: DEFAULT_INDIAN_PHONE_PREFIX,
      password: '',
      client_role_id: initialRoleId,
    });
    setIsCustomizingPermissions(false);
    if (customRoles[0]) {
      setNewUserCustomPerms(JSON.parse(JSON.stringify(customRoles[0].permissions)));
    } else {
      setNewUserCustomPerms(createInitialPermissions());
    }
    setUserModal(true);
  };

  const createUser = async () => {
    if (!newUser.name.trim() || !newUser.email.trim()) {
      setModalError('Name and email are required');
      return;
    }
    const cleanPhone = stripBarePhonePrefix(newUser.phone);
    const phoneErr = cleanPhone ? validatePhoneField(cleanPhone, false) : null;
    const emailErr = validateEmailField(newUser.email, true);
    if (phoneErr || emailErr) {
      setModalError(phoneErr || emailErr || 'Please fix invalid fields.');
      return;
    }
    if (!newUser.client_role_id) {
      setModalError('Please select a role. If none exists, create a role first.');
      return;
    }
    setSaving(true);
    setModalError('');
    try {
      const res = await api.createTeamUser({
        name: newUser.name.trim(),
        email: newUser.email.trim(),
        phone: cleanPhone,
        password: newUser.password.trim() || undefined,
        client_role_id: newUser.client_role_id,
        permissions: isCustomizingPermissions ? newUserCustomPerms : undefined,
      });
      const createdEmail = newUser.email.trim();
      setTempPassword(res.temp_password || null);
      setCreatedUserEmail(createdEmail);
      setEmailSentStatus(res.email_sent ?? false);
      flash(res.message);
      setUserModal(false);
      setNewUser({
        name: '',
        email: '',
        phone: DEFAULT_INDIAN_PHONE_PREFIX,
        password: '',
        client_role_id: '',
      });
      setIsCustomizingPermissions(false);
      await load();
      setTab('users');
    } catch (e) {
      setModalError(e instanceof Error ? e.message : 'Could not create sub-admin');
    } finally {
      setSaving(false);
    }
  };

  const changeUserRoleQuick = async (user: TeamUser, roleId: string) => {
    try {
      await api.updateTeamUser(user.id, { client_role_id: roleId });
      flash(`${user.name}'s role updated.`);
      await load();
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Could not change role');
    }
  };

  const toggleUserStatus = async (user: TeamUser) => {
    setMenuAnchor(null);
    try {
      if (user.status === 'ACTIVE') {
        await api.deactivateTeamUser(user.id);
        flash(`${user.name} deactivated.`);
      } else {
        await api.updateTeamUser(user.id, { status: 'ACTIVE' });
        flash(`${user.name} activated.`);
      }
      await load();
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Could not update user status');
    }
  };

  // Open Edit Permissions modal for specific user
  const openEditPermissions = (user: TeamUser) => {
    setMenuAnchor(null);
    setModalError('');
    setEditPermsUser(user);
    setEditPermsValue(JSON.parse(JSON.stringify(user.effective_permissions)));
  };

  const saveUserPermissions = async () => {
    if (!editPermsUser) return;
    setSaving(true);
    setModalError('');
    try {
      await api.updateTeamUser(editPermsUser.id, {
        permissions: editPermsValue,
      });
      flash(`Custom permissions updated for ${editPermsUser.name} only.`);
      setEditPermsUser(null);
      await load();
    } catch (e) {
      setModalError(e instanceof Error ? e.message : 'Could not save permissions');
    } finally {
      setSaving(false);
    }
  };

  const clearUserOverrides = async () => {
    if (!editPermsUser) return;
    setSaving(true);
    setModalError('');
    try {
      await api.updateTeamUser(editPermsUser.id, { clear_permission_overrides: true });
      flash(`${editPermsUser.name}'s permissions reset to base role defaults.`);
      setEditPermsUser(null);
      await load();
    } catch (e) {
      setModalError(e instanceof Error ? e.message : 'Could not reset permissions');
    } finally {
      setSaving(false);
    }
  };

  // Open Edit User Details modal
  const openEditDetails = (user: TeamUser) => {
    setMenuAnchor(null);
    setModalError('');
    setEditDetailsUser(user);
    setEditDetailsBasics({
      name: capitalizeFirst(user.name),
      phone: formatPhoneWithDefaultPrefix(user.phone),
      client_role_id: user.client_role_id || '',
    });
  };

  const saveUserDetails = async () => {
    if (!editDetailsUser) return;
    const cleanPhone = stripBarePhonePrefix(editDetailsBasics.phone);
    const phoneErr = cleanPhone ? validatePhoneField(cleanPhone, false) : null;
    if (phoneErr) {
      setModalError(phoneErr);
      return;
    }
    setSaving(true);
    setModalError('');
    try {
      await api.updateTeamUser(editDetailsUser.id, {
        name: editDetailsBasics.name.trim(),
        phone: cleanPhone,
        client_role_id: editDetailsBasics.client_role_id || undefined,
      });
      flash(`User details updated for ${editDetailsBasics.name}.`);
      setEditDetailsUser(null);
      await load();
    } catch (e) {
      setModalError(e instanceof Error ? e.message : 'Could not update user');
    } finally {
      setSaving(false);
    }
  };

  const copyPasswordToClipboard = (pw: string) => {
    navigator.clipboard.writeText(pw);
    setCopiedTempPass(true);
    window.setTimeout(() => setCopiedTempPass(false), 2000);
  };

  if (!canManageUsers) {
    return (
      <div className="py-20 text-center space-y-4 max-w-md mx-auto">
        <div className="w-12 h-12 rounded-2xl bg-rose-50 text-rose-600 flex items-center justify-center mx-auto border border-rose-200">
          <Lock size={22} />
        </div>
        <h2 className="text-base font-bold text-zinc-950">Access Restricted</h2>
        <p className="text-xs text-zinc-500 leading-relaxed">
          {!platformAllowsSubUsers
            ? 'Sub-user management is not enabled for your account. Please contact your administrator.'
            : (
              <>
                Only the client Super Admin or users with <b>Manage Users & Roles</b> permission can access this
                section.
              </>
            )}
        </p>
      </div>
    );
  }

  if (loading) {
    return (
      <div className="py-24 text-center text-zinc-500 text-sm flex items-center justify-center gap-2">
        <Loader2 size={16} className="animate-spin text-zinc-900" />
        Loading users & roles…
      </div>
    );
  }

  return (
    <div className="max-w-7xl mx-auto space-y-5">
      {/* Top Banner Alert / Temporary Password / Status */}
      {error && (
        <div className="flex items-center justify-between px-4 py-3 rounded-xl bg-rose-50 border border-rose-200 text-rose-700 text-xs sm:text-sm animate-in fade-in">
          <div className="flex items-center gap-2">
            <AlertCircle size={15} className="shrink-0" />
            <span>{error}</span>
          </div>
          <button onClick={() => setError('')} className="p-1 hover:text-rose-900">
            <X size={14} />
          </button>
        </div>
      )}

      {savedMsg && (
        <div className="flex items-center justify-between px-4 py-3 rounded-xl bg-emerald-50 border border-emerald-200 text-emerald-800 text-xs sm:text-sm animate-in fade-in">
          <div className="flex items-center gap-2">
            <CheckCircle2 size={15} className="shrink-0 text-emerald-600" />
            <span>{savedMsg}</span>
          </div>
          <button onClick={() => setSavedMsg('')} className="p-1 hover:text-emerald-950">
            <X size={14} />
          </button>
        </div>
      )}

      {tempPassword && (
        <div
          className={`flex flex-wrap items-center justify-between gap-3 px-4 py-3.5 rounded-xl border text-xs sm:text-sm shadow-xs ${
            emailSentStatus
              ? 'bg-emerald-50/90 border-emerald-200 text-emerald-950'
              : 'bg-amber-50/90 border-amber-200 text-amber-900'
          }`}
        >
          <div className="flex items-center gap-2.5">
            <div
              className={`w-7 h-7 rounded-lg flex items-center justify-center shrink-0 ${
                emailSentStatus
                  ? 'bg-emerald-100 text-emerald-800'
                  : 'bg-amber-100 text-amber-800'
              }`}
            >
              {emailSentStatus ? <Mail size={15} /> : <KeyRound size={15} />}
            </div>
            <div>
              <div className="font-bold flex items-center gap-1.5">
                <span>
                  {emailSentStatus
                    ? 'Login Credentials Dispatched via Email'
                    : 'Temporary Password Generated'}
                </span>
                {emailSentStatus && (
                  <span className="text-[10px] px-2 py-0.5 rounded-full bg-emerald-100 text-emerald-800 font-semibold border border-emerald-300">
                    SMTP Sent
                  </span>
                )}
              </div>
              <div
                className={`text-[11px] ${
                  emailSentStatus ? 'text-emerald-800' : 'text-amber-800'
                }`}
              >
                {emailSentStatus && createdUserEmail
                  ? `An email with sign-in credentials and security instructions was sent to ${createdUserEmail}.`
                  : 'Share this with the sub-admin. They will set a new password upon first sign-in.'}
              </div>
            </div>
          </div>
          <div className="flex items-center gap-2">
            <code
              className={`px-2.5 py-1 rounded bg-white border font-mono text-xs font-bold tracking-wider ${
                emailSentStatus
                  ? 'border-emerald-300 text-emerald-900'
                  : 'border-amber-300 text-zinc-900'
              }`}
            >
              {tempPassword}
            </code>
            <button
              onClick={() => copyPasswordToClipboard(tempPassword)}
              className="px-2.5 py-1 rounded-lg bg-zinc-900 hover:bg-zinc-800 text-white font-medium text-xs flex items-center gap-1.5 transition"
              title="Copy to clipboard"
            >
              {copiedTempPass ? <Check size={12} /> : <Copy size={12} />}
              {copiedTempPass ? 'Copied' : 'Copy'}
            </button>
            <button
              onClick={() => {
                setTempPassword(null);
                setCreatedUserEmail(null);
                setEmailSentStatus(null);
              }}
              className={`p-1 ml-1 ${
                emailSentStatus
                  ? 'text-emerald-700 hover:text-emerald-950'
                  : 'text-amber-600 hover:text-amber-900'
              }`}
            >
              <X size={14} />
            </button>
          </div>
        </div>
      )}

      {/* Tabs navigation: Manage Users / Manage Roles (CRM Theme) */}
      <div className="flex items-center gap-1.5 p-1 bg-zinc-100 rounded-xl w-fit border border-zinc-200/60">
        <button
          onClick={() => setTab('users')}
          className={`flex items-center gap-2 px-4 py-1.5 rounded-lg text-xs font-bold transition ${
            tab === 'users'
              ? 'bg-zinc-900 text-white shadow-xs'
              : 'text-zinc-600 hover:text-zinc-950'
          }`}
        >
          <Users size={14} />
          <span>Manage Users</span>
          <span
            className={`text-[10px] font-mono px-1.5 py-0.2 rounded-full ${
              tab === 'users' ? 'bg-zinc-800 text-zinc-300' : 'bg-zinc-200 text-zinc-600'
            }`}
          >
            {data?.users.length || 0}
          </span>
        </button>

        <button
          onClick={() => setTab('roles')}
          className={`flex items-center gap-2 px-4 py-1.5 rounded-lg text-xs font-bold transition ${
            tab === 'roles'
              ? 'bg-zinc-900 text-white shadow-xs'
              : 'text-zinc-600 hover:text-zinc-950'
          }`}
        >
          <Shield size={14} />
          <span>Manage Roles</span>
          <span
            className={`text-[10px] font-mono px-1.5 py-0.2 rounded-full ${
              tab === 'roles' ? 'bg-zinc-800 text-zinc-300' : 'bg-zinc-200 text-zinc-600'
            }`}
          >
            {data?.roles.length || 0}
          </span>
        </button>
      </div>

      {/* ─────────────────────────────────────────────────────────────
          TAB 1: MANAGE USERS VIEW (CRM Theme)
      ───────────────────────────────────────────────────────────── */}
      {tab === 'users' && (
        <div className="space-y-4">
          {/* Header Card */}
          <div className="flex flex-wrap items-center justify-between gap-4 shadow-xs">
            <div className="flex items-center gap-3">
              <div className="w-9 h-9 rounded-xl bg-zinc-100 border border-zinc-200 flex items-center justify-center text-zinc-800 shrink-0">
                <Users size={18} />
              </div>
              <div>
                <h1 className="text-lg font-bold text-zinc-950 tracking-tight">Manage Users</h1>
                <p className="text-xs text-zinc-500 mt-0.5">
                  Add sub admins (HR / Accounts / Managers) and configure their roles and permissions.
                </p>
              </div>
            </div>

            <button
              onClick={openAddUser}
              className="flex items-center gap-1.5 px-3.5 py-2 rounded-xl bg-zinc-900 hover:bg-zinc-800 text-white text-xs font-bold shadow-xs transition"
            >
              <Plus size={15} /> Add Sub Admin
            </button>
          </div>

          {/* Search & Filter Bar */}
          <div className="flex flex-wrap items-center gap-2.5">
            <div className="relative flex-1 min-w-[220px] max-w-sm">
              <Search size={14} className="absolute left-3 top-2.5 text-zinc-400" />
              <input
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                placeholder="Search by name, email, or mobile..."
                className="w-full pl-8 pr-3 py-2 rounded-xl bg-white border border-zinc-200 text-xs text-zinc-900 placeholder:text-zinc-400 outline-none focus:border-zinc-900 transition"
              />
            </div>

            <div className="relative">
              <select
                value={statusFilter}
                onChange={(e) => setStatusFilter(e.target.value)}
                className="appearance-none pl-7 pr-7 py-2 rounded-xl bg-white border border-zinc-200 text-xs text-zinc-700 outline-none cursor-pointer focus:border-zinc-900 font-medium"
              >
                <option value="ALL">Filter by Status</option>
                <option value="ACTIVE">Active</option>
                <option value="INACTIVE">Inactive</option>
              </select>
              <Filter size={12} className="absolute left-2.5 top-2.5 text-zinc-400 pointer-events-none" />
              <ChevronDown size={13} className="absolute right-2 top-2.5 text-zinc-400 pointer-events-none" />
            </div>
          </div>

          {/* Users Table */}
          <div className="bg-white rounded-2xl border border-zinc-200/80 shadow-xs overflow-hidden">
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="bg-zinc-50 border-b border-zinc-200 text-zinc-500 uppercase tracking-wider text-[10px]">
                  <tr>
                    <th className="px-5 py-3 font-bold">USER NAME</th>
                    <th className="px-5 py-3 font-bold">EMAIL</th>
                    <th className="px-5 py-3 font-bold">ROLE / TYPE</th>
                    <th className="px-5 py-3 font-bold">REGISTERED</th>
                    <th className="px-5 py-3 font-bold">STATUS</th>
                    <th className="px-5 py-3 font-bold text-right">ACTIONS</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-zinc-100">
                  {filteredUsers.map((u) => {
                    const isSuper = u.is_super_admin;
                    const hasOverrides = Boolean(u.permission_overrides);
                    const isMenuOpen = menuAnchor?.id === u.id;

                    return (
                      <tr key={u.id} className="hover:bg-zinc-50/70 transition">
                        {/* USER NAME */}
                        <td className="px-5 py-3.5">
                          <div className="flex items-center gap-2.5">
                            <div
                              className={`w-7 h-7 rounded-full border flex items-center justify-center text-[11px] font-bold shrink-0 ${avatarColor(
                                u.name
                              )}`}
                            >
                              {initials(u.name)}
                            </div>
                            <div className="min-w-0">
                              <div className="font-bold text-zinc-900 flex items-center gap-1.5">
                                <span className="truncate">{u.name}</span>
                                {isSuper && (
                                  <span className="px-1.5 py-0.2 rounded bg-rose-50 text-rose-700 border border-rose-200 text-[9px] font-bold shrink-0">
                                    SUPER ADMIN
                                  </span>
                                )}
                              </div>
                              {u.phone && <div className="text-[11px] text-zinc-400">{u.phone}</div>}
                            </div>
                          </div>
                        </td>

                        {/* EMAIL */}
                        <td className="px-5 py-3.5 text-zinc-600 font-medium">{u.email}</td>

                        {/* ROLE / TYPE */}
                        <td className="px-5 py-3.5">
                          {isSuper ? (
                            <div className="inline-flex items-center gap-1 px-2.5 py-1 rounded-md bg-zinc-100 text-zinc-600 text-xs font-semibold">
                              <Lock size={11} /> Super Admin
                            </div>
                          ) : (
                            <div className="flex items-center gap-1.5">
                              <select
                                value={u.client_role_id || ''}
                                onChange={(e) => changeUserRoleQuick(u, e.target.value)}
                                className="px-2 py-1 rounded-lg bg-zinc-50 hover:bg-white border border-zinc-200 text-xs font-semibold text-zinc-800 outline-none cursor-pointer focus:border-zinc-900 transition"
                              >
                                {customRoles.map((r) => (
                                  <option key={r.id} value={r.id}>
                                    {r.name}
                                  </option>
                                ))}
                              </select>
                              {hasOverrides && (
                                <span
                                  className="px-1.5 py-0.2 rounded bg-emerald-50 text-emerald-800 border border-emerald-200 text-[10px] font-semibold"
                                  title="This user has custom permission overrides"
                                >
                                  Customized
                                </span>
                              )}
                            </div>
                          )}
                        </td>

                        {/* REGISTERED */}
                        <td className="px-5 py-3.5 text-zinc-500 font-medium">
                          {u.created_at
                            ? new Date(u.created_at).toLocaleDateString('en-IN', {
                                month: 'short',
                                day: 'numeric',
                                year: 'numeric',
                              })
                            : '—'}
                        </td>

                        {/* STATUS */}
                        <td className="px-5 py-3.5">
                          <span
                            className={`inline-flex items-center gap-1.5 px-2 py-0.5 rounded-md text-xs font-semibold ${
                              u.status === 'ACTIVE'
                                ? 'bg-emerald-50 text-emerald-700 border border-emerald-200'
                                : 'bg-zinc-100 text-zinc-500 border border-zinc-200'
                            }`}
                          >
                            <span
                              className={`w-1.5 h-1.5 rounded-full ${
                                u.status === 'ACTIVE' ? 'bg-emerald-500' : 'bg-zinc-400'
                              }`}
                            />
                            {u.status === 'ACTIVE' ? 'Active' : 'Inactive'}
                          </span>
                        </td>

                        {/* ACTIONS (3-Dots Menu) */}
                        <td className="px-5 py-3.5 text-right">
                          {!isSuper && (
                            <button
                              onClick={(e) => {
                                e.stopPropagation();
                                if (menuAnchor?.id === u.id) {
                                  setMenuAnchor(null);
                                  return;
                                }
                                const rect = e.currentTarget.getBoundingClientRect();
                                const spaceBelow = window.innerHeight - rect.bottom;
                                const openUpwards = spaceBelow < 220;
                                setMenuAnchor({
                                  id: u.id,
                                  type: 'user',
                                  user: u,
                                  top: openUpwards ? rect.top : rect.bottom + 4,
                                  right: window.innerWidth - rect.right,
                                  openUpwards,
                                });
                              }}
                              className={`p-1.5 rounded-lg transition ${
                                menuAnchor?.id === u.id
                                  ? 'bg-zinc-100 text-zinc-900 shadow-2xs'
                                  : 'text-zinc-400 hover:text-zinc-700 hover:bg-zinc-100'
                              }`}
                              title="Actions"
                            >
                              <MoreVertical size={16} />
                            </button>
                          )}
                        </td>
                      </tr>
                    );
                  })}

                  {filteredUsers.length === 0 && (
                    <tr>
                      <td colSpan={6} className="px-5 py-10 text-center text-zinc-400">
                        No users match your filter. Click <b>+ Add Sub Admin</b> to create one.
                      </td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>
          </div>
        </div>
      )}

      {/* ─────────────────────────────────────────────────────────────
          TAB 2: MANAGE ROLES VIEW (CRM Theme)
      ───────────────────────────────────────────────────────────── */}
      {tab === 'roles' && (
        <div className="space-y-4">
          {/* Header Card */}
          <div className="flex flex-wrap items-center justify-between gap-4 shadow-xs">
            <div className="flex items-center gap-3">
              <div className="w-9 h-9 rounded-xl bg-zinc-100 border border-zinc-200 flex items-center justify-center text-zinc-800 shrink-0">
                <ShieldCheck size={19} />
              </div>
              <div>
                <h1 className="text-lg font-bold text-zinc-950 tracking-tight flex items-center gap-2">
                  Manage Roles
                </h1>
                <p className="text-xs text-zinc-500 mt-0.5">
                  Define roles and their permissions. System roles are locked.
                </p>
              </div>
            </div>

            <button
              onClick={openNewRole}
              className="flex items-center gap-1.5 px-3.5 py-2 rounded-xl bg-zinc-900 hover:bg-zinc-800 text-white text-xs font-bold shadow-xs transition"
            >
              <Plus size={15} /> New Role
            </button>
          </div>

          {/* Roles Table */}
          <div className="bg-white rounded-2xl border border-zinc-200/80 shadow-xs overflow-hidden">
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="bg-zinc-50 border-b border-zinc-200 text-zinc-500 uppercase tracking-wider text-[10px]">
                  <tr>
                    <th className="px-5 py-3 font-bold">ROLE</th>
                    <th className="px-5 py-3 font-bold">DESCRIPTION</th>
                    <th className="px-5 py-3 font-bold">PERMISSIONS</th>
                    <th className="px-5 py-3 font-bold">TYPE</th>
                    <th className="px-5 py-3 font-bold text-right">ACTIONS</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-zinc-100">
                  {(data?.roles || []).map((r) => {
                    const isMenuOpen = menuAnchor?.id === r.id;

                    return (
                      <tr key={r.id} className="hover:bg-zinc-50/70 transition">
                        {/* ROLE badge */}
                        <td className="px-5 py-3.5">
                          <span
                            className={`inline-block px-2.5 py-0.5 rounded-md text-xs font-bold ${roleBadgeClass(
                              r.name,
                              r.is_system
                            )}`}
                          >
                            {r.name}
                          </span>
                        </td>

                        {/* DESCRIPTION */}
                        <td className="px-5 py-3.5 text-zinc-600 max-w-sm">
                          {r.description || '—'}
                        </td>

                        {/* PERMISSIONS (Pill showing count) */}
                        <td className="px-5 py-3.5">
                          <span className="inline-flex items-center justify-center px-2 py-0.5 rounded bg-zinc-100 text-zinc-800 text-[11px] font-bold font-mono border border-zinc-200">
                            {r.permission_count}
                          </span>
                        </td>

                        {/* TYPE: System (Locked) / Custom */}
                        <td className="px-5 py-3.5">
                          {r.is_system ? (
                            <span className="inline-flex items-center gap-1.5 text-xs text-zinc-600 font-medium">
                              <Lock size={12} className="text-zinc-500" /> System (Locked)
                            </span>
                          ) : (
                            <span className="text-xs text-zinc-600 font-medium">Custom</span>
                          )}
                        </td>

                        {/* ACTIONS: 3-dots menu */}
                        <td className="px-5 py-3.5 text-right">
                          <button
                            onClick={(e) => {
                              e.stopPropagation();
                              if (menuAnchor?.id === r.id) {
                                setMenuAnchor(null);
                                return;
                              }
                              const rect = e.currentTarget.getBoundingClientRect();
                              const spaceBelow = window.innerHeight - rect.bottom;
                              const openUpwards = spaceBelow < 150;
                              setMenuAnchor({
                                id: r.id,
                                type: 'role',
                                role: r,
                                top: openUpwards ? rect.top : rect.bottom + 4,
                                right: window.innerWidth - rect.right,
                                openUpwards,
                              });
                            }}
                            className={`p-1.5 rounded-lg transition ${
                              menuAnchor?.id === r.id
                                ? 'bg-zinc-100 text-zinc-900 shadow-2xs'
                                : 'text-zinc-400 hover:text-zinc-700 hover:bg-zinc-100'
                            }`}
                            title="Actions"
                          >
                            <MoreVertical size={16} />
                          </button>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </div>
        </div>
      )}

      {/* ─────────────────────────────────────────────────────────────
          FLOATING 3-DOTS ACTION MENU (Position Fixed — Zero Card Clipping)
      ───────────────────────────────────────────────────────────── */}
      {menuAnchor && (
        <div
          style={{
            position: 'fixed',
            ...(menuAnchor.openUpwards
              ? { bottom: `${window.innerHeight - menuAnchor.top + 6}px` }
              : { top: `${menuAnchor.top}px` }),
            right: `${menuAnchor.right}px`,
            zIndex: 9999,
          }}
          className={`${
            menuAnchor.type === 'user' ? 'w-52' : 'w-40'
          } bg-white rounded-xl shadow-2xl border border-zinc-200/90 py-1.5 text-left animate-in fade-in zoom-in-95`}
          onClick={(e) => e.stopPropagation()}
        >
          {menuAnchor.type === 'user' && menuAnchor.user && (() => {
            const u = menuAnchor.user;
            const hasOverrides = Boolean(
              u.permission_overrides &&
                ((u.permission_overrides.pages &&
                  Object.keys(u.permission_overrides.pages).length > 0) ||
                  u.permission_overrides.projects !== undefined ||
                  (u.permission_overrides.project_permissions &&
                    Object.keys(u.permission_overrides.project_permissions).length > 0))
            );

            return (
              <>
                <button
                  onClick={() => {
                    setMenuAnchor(null);
                    openEditPermissions(u);
                  }}
                  className="w-full flex items-center gap-2.5 px-3.5 py-2 text-xs font-semibold text-zinc-700 hover:bg-zinc-50 hover:text-zinc-950 transition"
                >
                  <Shield size={14} className="text-zinc-600" />
                  <span>Edit Permissions</span>
                </button>

                <button
                  onClick={() => {
                    setMenuAnchor(null);
                    openEditDetails(u);
                  }}
                  className="w-full flex items-center gap-2.5 px-3.5 py-2 text-xs font-semibold text-zinc-700 hover:bg-zinc-50 hover:text-zinc-950 transition"
                >
                  <Pencil size={14} className="text-zinc-500" />
                  <span>Edit Details</span>
                </button>

                {hasOverrides && (
                  <button
                    onClick={() => {
                      setMenuAnchor(null);
                      openEditPermissions(u);
                    }}
                    className="w-full flex items-center gap-2.5 px-3.5 py-2 text-xs font-semibold text-amber-700 hover:bg-amber-50 transition"
                  >
                    <RotateCcw size={14} />
                    <span>Reset to Role Perms</span>
                  </button>
                )}

                <div className="my-1 border-t border-zinc-100" />

                <button
                  onClick={() => {
                    setMenuAnchor(null);
                    toggleUserStatus(u);
                  }}
                  className={`w-full flex items-center gap-2.5 px-3.5 py-2 text-xs font-semibold transition ${
                    u.status === 'ACTIVE'
                      ? 'text-rose-600 hover:bg-rose-50'
                      : 'text-emerald-700 hover:bg-emerald-50'
                  }`}
                >
                  <UserCheck size={14} />
                  <span>{u.status === 'ACTIVE' ? 'Deactivate User' : 'Activate User'}</span>
                </button>
              </>
            );
          })()}

          {menuAnchor.type === 'role' && menuAnchor.role && (() => {
            const r = menuAnchor.role;
            if (r.is_system) {
              return (
                <div className="px-3.5 py-2 text-xs text-zinc-400 italic">
                  System role locked
                </div>
              );
            }

            return (
              <>
                <button
                  onClick={() => {
                    setMenuAnchor(null);
                    openEditRole(r);
                  }}
                  className="w-full flex items-center gap-2.5 px-3.5 py-2 text-xs font-semibold text-zinc-700 hover:bg-zinc-50 hover:text-zinc-950 transition"
                >
                  <Pencil size={14} className="text-zinc-500" />
                  <span>Edit Role</span>
                </button>

                <button
                  onClick={() => {
                    setMenuAnchor(null);
                    removeRole(r);
                  }}
                  className="w-full flex items-center gap-2.5 px-3.5 py-2 text-xs font-semibold text-rose-600 hover:bg-rose-50 transition"
                >
                  <Trash2 size={14} />
                  <span>Delete Role</span>
                </button>
              </>
            );
          })()}
        </div>
      )}

      {/* ─────────────────────────────────────────────────────────────
          MODAL: ADD SUB ADMIN (With 'Edit permissions for this user only')
      ───────────────────────────────────────────────────────────── */}
      {userModal && (
        <Modal
          title="Add Sub Admin"
          subtitle="Create a sub-admin account and assign or customize permissions for this user."
          error={modalError}
          onClearError={() => setModalError('')}
          onClose={() => {
            setModalError('');
            setUserModal(false);
          }}
          maxWidth="max-w-3xl"
        >
          <div className="space-y-3.5">
            {/* Name */}
            <div>
              <label className="block text-xs font-bold text-zinc-700 mb-1">
                Name <span className="text-rose-500">*</span>
              </label>
              <input
                autoCapitalize="words"
                value={newUser.name}
                onChange={(e) => setNewUser({ ...newUser, name: capitalizeFirst(e.target.value) })}
                placeholder="Full name (e.g. Harsha Vardhan)"
                className={inputCls}
              />
            </div>

            {/* Mobile & Email */}
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              {(() => {
                const cleanPhone = stripBarePhonePrefix(newUser.phone);
                const phoneErr = cleanPhone ? validatePhoneField(cleanPhone, false) : null;
                const emailErr = newUser.email.trim()
                  ? validateEmailField(newUser.email, true)
                  : null;
                return (
                  <>
                    <div>
                      <label className="block text-xs font-bold text-zinc-700 mb-1">
                        Mobile number
                      </label>
                      <input
                        type="tel"
                        value={newUser.phone}
                        onKeyDown={protectPhonePrefixKeyDown}
                        onChange={(e) =>
                          setNewUser({
                            ...newUser,
                            phone: enforceIndianPhonePrefix(e.target.value, newUser.phone),
                          })
                        }
                        placeholder="+919876543210"
                        className={phoneErr ? inputErrorCls : inputCls}
                      />
                      {phoneErr && (
                        <p className="text-[11px] text-rose-600 mt-1">{phoneErr}</p>
                      )}
                    </div>
                    <div>
                      <label className="block text-xs font-bold text-zinc-700 mb-1">
                        Email <span className="text-rose-500">*</span>
                      </label>
                      <input
                        type="email"
                        value={newUser.email}
                        onChange={(e) => setNewUser({ ...newUser, email: e.target.value })}
                        placeholder="name@company.com"
                        className={emailErr ? inputErrorCls : inputCls}
                      />
                      {emailErr && (
                        <p className="text-[11px] text-rose-600 mt-1">{emailErr}</p>
                      )}
                    </div>
                  </>
                );
              })()}
            </div>

            {/* Password (Optional) */}
            <div>
              <label className="block text-xs font-bold text-zinc-700 mb-1">
                Password{' '}
                <span className="font-normal text-zinc-400">
                  (optional — auto-generated if left empty)
                </span>
              </label>
              <input
                value={newUser.password}
                onChange={(e) => setNewUser({ ...newUser, password: e.target.value })}
                placeholder="Min 8 characters (leave blank for auto-generated password)"
                className={inputCls}
              />
            </div>

            {/* Role Selection */}
            <div>
              <label className="block text-xs font-bold text-zinc-700 mb-1">
                Role <span className="text-rose-500">*</span>
              </label>
              <select
                value={newUser.client_role_id}
                onChange={(e) => handleSelectRoleInAddUser(e.target.value)}
                className={inputCls}
              >
                <option value="">Select a role…</option>
                {customRoles.map((r) => (
                  <option key={r.id} value={r.id}>
                    {r.name} — {r.permission_count} permissions
                  </option>
                ))}
              </select>

              {customRoles.length === 0 && (
                <div className="mt-2 p-3 rounded-xl bg-amber-50 border border-amber-200 text-amber-800 text-xs flex items-center justify-between">
                  <span>No custom roles created yet. Please create a role first.</span>
                  <button
                    onClick={() => {
                      setUserModal(false);
                      openNewRole();
                    }}
                    className="font-bold underline ml-2 text-amber-900"
                  >
                    + Create Role
                  </button>
                </div>
              )}
            </div>

            {/* Role Permissions summary & 'Edit permissions' option */}
            {newUser.client_role_id && (() => {
              const selected = customRoles.find((r) => r.id === newUser.client_role_id);
              if (!selected || !data) return null;

              return (
                <div className="rounded-xl border border-zinc-200 bg-zinc-50/70 p-3.5 space-y-3">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div>
                      <div className="text-xs font-bold text-zinc-900 flex items-center gap-1.5">
                        <span>Role:</span>
                        <span className={roleBadgeClass(selected.name, false) + ' px-2 py-0.2 rounded text-[11px]'}>
                          {selected.name}
                        </span>
                        <span className="text-[11px] font-normal text-zinc-500">
                          ({selected.permission_count} permissions)
                        </span>
                      </div>
                      <div className="text-[11px] text-zinc-500 mt-0.5">
                        {selected.description || 'Base role permissions apply by default.'}
                      </div>
                    </div>

                    {/* Edit permissions toggle */}
                    <button
                      type="button"
                      onClick={() => setIsCustomizingPermissions(!isCustomizingPermissions)}
                      className={`px-3 py-1.5 rounded-lg text-xs font-bold border flex items-center gap-1.5 transition ${
                        isCustomizingPermissions
                          ? 'bg-zinc-900 text-white border-zinc-900 shadow-2xs'
                          : 'bg-white text-zinc-700 border-zinc-300 hover:bg-zinc-50'
                      }`}
                    >
                      <Pencil size={12} />
                      {isCustomizingPermissions
                        ? 'Customizing Permissions (Active)'
                        : 'Edit Permissions for this User Only'}
                    </button>
                  </div>

                  {/* Inline custom permissions editor */}
                  {isCustomizingPermissions && (
                    <div className="mt-2.5 pt-2.5 border-t border-zinc-200 space-y-3 animate-in fade-in">
                      <div className="flex items-center justify-between bg-zinc-100 border border-zinc-200 rounded-xl p-2.5 text-xs text-zinc-800">
                        <div className="flex items-center gap-2">
                          <Shield size={14} className="text-zinc-700 shrink-0" />
                          <span>
                            Editing permissions for <b>this user only</b>. The base role{' '}
                            <b>"{selected.name}"</b> remains unchanged.
                          </span>
                        </div>
                        <button
                          type="button"
                          onClick={() =>
                            setNewUserCustomPerms(JSON.parse(JSON.stringify(selected.permissions)))
                          }
                          className="text-[11px] font-bold text-zinc-900 hover:underline shrink-0 ml-2"
                        >
                          Reset to Role Defaults
                        </button>
                      </div>

                      <PermissionsCheckboxes
                        value={newUserCustomPerms}
                        onChange={setNewUserCustomPerms}
                        projects={data.projects}
                        isUserOverride={true}
                        canSelectAllProjects={canSelectAllProjects}
                      />
                    </div>
                  )}
                </div>
              );
            })()}

            {/* Footer Buttons */}
            <div className="flex justify-end gap-2 pt-3 border-t border-zinc-100">
              <button
                type="button"
                onClick={() => setUserModal(false)}
                className="px-4 py-2 rounded-xl border border-zinc-200 text-xs sm:text-sm font-semibold text-zinc-600 hover:bg-zinc-50 transition"
              >
                Cancel
              </button>
              <button
                type="button"
                onClick={createUser}
                disabled={saving}
                className="px-4 py-2 rounded-xl bg-zinc-900 hover:bg-zinc-800 disabled:opacity-50 text-white text-xs sm:text-sm font-bold shadow-xs transition flex items-center gap-1.5"
              >
                {saving && <Loader2 size={13} className="animate-spin" />}
                {saving ? 'Creating…' : 'Add Sub Admin'}
              </button>
            </div>
          </div>
        </Modal>
      )}

      {/* ─────────────────────────────────────────────────────────────
          MODAL: NEW / EDIT ROLE (CRM Theme)
      ───────────────────────────────────────────────────────────── */}
      {roleModal && data && (
        <Modal
          title={roleModal.editing ? `Edit Role — ${roleModal.editing.name}` : 'New Role'}
          subtitle="Configure role details and grant access to sidebar features and projects."
          error={modalError}
          onClearError={() => setModalError('')}
          onClose={() => {
            setModalError('');
            setRoleModal(null);
          }}
          maxWidth="max-w-3xl"
        >
          <div className="space-y-3.5">
            {/* Name */}
            <div>
              <label className="block text-xs font-bold text-zinc-700 mb-1">
                Name <span className="text-rose-500">*</span>
              </label>
              <input
                autoCapitalize="words"
                value={roleName}
                onChange={(e) => setRoleName(capitalizeFirst(e.target.value))}
                placeholder="E.g. Accounts Manager"
                className={inputCls}
              />
            </div>

            {/* Description */}
            <div>
              <div className="flex items-center justify-between mb-1">
                <label className="block text-xs font-bold text-zinc-700">Description</label>
                <span className="text-[10px] font-mono text-zinc-400">
                  {roleDesc.length}/{MAX_DESCRIPTION_LENGTH}
                </span>
              </div>
              <textarea
                autoCapitalize="sentences"
                value={roleDesc}
                onChange={(e) => setRoleDesc(clampDescription(capitalizeFirst(e.target.value)))}
                maxLength={MAX_DESCRIPTION_LENGTH}
                rows={2}
                placeholder="Describe The Responsibilities Of This Role..."
                className={`${inputCls} resize-y`}
              />
            </div>

            {/* Permissions Checkboxes (Step 1, Step 2, Step 3 with Copy as first) */}
            <PermissionsCheckboxes
              value={rolePerms}
              onChange={setRolePerms}
              projects={data.projects}
              canSelectAllProjects={canSelectAllProjects}
            />

            {/* Footer Buttons */}
            <div className="flex justify-end gap-2 pt-3 border-t border-zinc-100">
              <button
                type="button"
                onClick={() => setRoleModal(null)}
                className="px-4 py-2 rounded-xl border border-zinc-200 text-xs sm:text-sm font-semibold text-zinc-600 hover:bg-zinc-50 transition"
              >
                Cancel
              </button>
              <button
                type="button"
                onClick={saveRole}
                disabled={saving}
                className="px-4 py-2 rounded-xl bg-zinc-900 hover:bg-zinc-800 disabled:opacity-50 text-white text-xs sm:text-sm font-bold shadow-xs transition flex items-center gap-1.5"
              >
                {saving && <Loader2 size={13} className="animate-spin" />}
                {saving ? 'Saving…' : 'Save'}
              </button>
            </div>
          </div>
        </Modal>
      )}

      {/* ─────────────────────────────────────────────────────────────
          MODAL: EDIT PERMISSIONS (For Existing User Only)
      ───────────────────────────────────────────────────────────── */}
      {editPermsUser && data && (
        <Modal
          title={`Edit Permissions — ${editPermsUser.name}`}
          subtitle={`Customizing permissions for ${editPermsUser.email}. The base role remains unchanged.`}
          error={modalError}
          onClearError={() => setModalError('')}
          onClose={() => {
            setModalError('');
            setEditPermsUser(null);
          }}
          maxWidth="max-w-3xl"
        >
          <div className="space-y-3.5">
            <div className="p-3 rounded-xl bg-zinc-100 border border-zinc-200 text-xs text-zinc-800 flex items-center justify-between">
              <div>
                Base Role:{' '}
                <b className="text-zinc-950">{editPermsUser.client_role_name || 'Custom'}</b>.
                Changes made here override the role for <b>{editPermsUser.name}</b> only.
              </div>
              <button
                type="button"
                onClick={clearUserOverrides}
                disabled={saving}
                className="text-xs font-bold text-zinc-900 hover:underline shrink-0 ml-3"
              >
                Reset to Base Role
              </button>
            </div>

            <PermissionsCheckboxes
              value={editPermsValue}
              onChange={setEditPermsValue}
              projects={data.projects}
              isUserOverride={true}
              canSelectAllProjects={canSelectAllProjects}
            />

            <div className="flex justify-end gap-2 pt-3 border-t border-zinc-100">
              <button
                type="button"
                onClick={() => setEditPermsUser(null)}
                className="px-4 py-2 rounded-xl border border-zinc-200 text-xs sm:text-sm font-semibold text-zinc-600 hover:bg-zinc-50 transition"
              >
                Cancel
              </button>
              <button
                type="button"
                onClick={saveUserPermissions}
                disabled={saving}
                className="px-4 py-2 rounded-xl bg-zinc-900 hover:bg-zinc-800 disabled:opacity-50 text-white text-xs sm:text-sm font-bold shadow-xs transition flex items-center gap-1.5"
              >
                {saving && <Loader2 size={13} className="animate-spin" />}
                {saving ? 'Saving…' : 'Save Permissions'}
              </button>
            </div>
          </div>
        </Modal>
      )}

      {/* ─────────────────────────────────────────────────────────────
          MODAL: EDIT USER DETAILS (Name, Phone, Role)
      ───────────────────────────────────────────────────────────── */}
      {editDetailsUser && (
        <Modal
          title={`Edit User — ${editDetailsUser.name}`}
          subtitle="Update user profile details and role assignment."
          error={modalError}
          onClearError={() => setModalError('')}
          onClose={() => {
            setModalError('');
            setEditDetailsUser(null);
          }}
          maxWidth="max-w-md"
        >
          <div className="space-y-3.5">
            <div>
              <label className="block text-xs font-bold text-zinc-700 mb-1">Name</label>
              <input
                autoCapitalize="words"
                value={editDetailsBasics.name}
                onChange={(e) =>
                  setEditDetailsBasics({ ...editDetailsBasics, name: capitalizeFirst(e.target.value) })
                }
                className={inputCls}
              />
            </div>

            {(() => {
              const cleanEditPhone = stripBarePhonePrefix(editDetailsBasics.phone);
              const editPhoneErr = cleanEditPhone ? validatePhoneField(cleanEditPhone, false) : null;
              return (
                <div>
                  <label className="block text-xs font-bold text-zinc-700 mb-1">Mobile number</label>
                  <input
                    type="tel"
                    value={editDetailsBasics.phone}
                    onKeyDown={protectPhonePrefixKeyDown}
                    onChange={(e) =>
                      setEditDetailsBasics({
                        ...editDetailsBasics,
                        phone: enforceIndianPhonePrefix(e.target.value, editDetailsBasics.phone),
                      })
                    }
                    placeholder="+919876543210"
                    className={editPhoneErr ? inputErrorCls : inputCls}
                  />
                  {editPhoneErr && (
                    <p className="text-[11px] text-rose-600 mt-1">{editPhoneErr}</p>
                  )}
                </div>
              );
            })()}

            <div>
              <label className="block text-xs font-bold text-zinc-700 mb-1">Role</label>
              <select
                value={editDetailsBasics.client_role_id}
                onChange={(e) =>
                  setEditDetailsBasics({ ...editDetailsBasics, client_role_id: e.target.value })
                }
                className={inputCls}
              >
                {customRoles.map((r) => (
                  <option key={r.id} value={r.id}>
                    {r.name}
                  </option>
                ))}
              </select>
            </div>

            <div className="flex justify-end gap-2 pt-3 border-t border-zinc-100">
              <button
                type="button"
                onClick={() => setEditDetailsUser(null)}
                className="px-4 py-2 rounded-xl border border-zinc-200 text-xs sm:text-sm font-semibold text-zinc-600 hover:bg-zinc-50 transition"
              >
                Cancel
              </button>
              <button
                type="button"
                onClick={saveUserDetails}
                disabled={saving}
                className="px-4 py-2 rounded-xl bg-zinc-900 hover:bg-zinc-800 disabled:opacity-50 text-white text-xs sm:text-sm font-bold shadow-xs transition flex items-center gap-1.5"
              >
                {saving && <Loader2 size={13} className="animate-spin" />}
                {saving ? 'Saving…' : 'Save'}
              </button>
            </div>
          </div>
        </Modal>
      )}
    </div>
  );
};

export default TeamPage;
