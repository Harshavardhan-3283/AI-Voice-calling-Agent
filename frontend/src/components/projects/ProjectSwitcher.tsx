import React, { useCallback, useEffect, useState } from 'react';
import { Briefcase, ChevronDown, Layers, Plus } from 'lucide-react';
import { api } from '../../services/api';
import { ProjectItem } from '../../types';
import {
  ALL_PROJECTS_ID,
  PROJECTS_LIST_CHANGED_EVENT,
  PROJECT_CHANGED_EVENT,
  getSelectedProjectId,
  setSelectedProjectId,
} from '../../services/clientContext';
import { getAuthUser, canUserManageProjects } from '../../services/authContext';

interface ProjectSwitcherProps {
  isCollapsed?: boolean;
  onManageProjects: () => void;
}

/**
 * Workspace switcher: one client (Organization) → many Projects.
 * 'ALL' = org-wide roll-up across every project.
 */
export const ProjectSwitcher: React.FC<ProjectSwitcherProps> = ({ isCollapsed, onManageProjects }) => {
  const [projects, setProjects] = useState<ProjectItem[]>([]);
  const [selected, setSelected] = useState<string>(() => getSelectedProjectId());
  const [loading, setLoading] = useState(false);
  const sessionUser = getAuthUser();
  const canManageProjects = canUserManageProjects(sessionUser);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const list = await api.getProjects();
      setProjects(Array.isArray(list) ? list : []);
      // If the stored selection no longer exists, fall back to All
      const current = getSelectedProjectId();
      if (current !== ALL_PROJECTS_ID && !list.some((p) => p.id === current)) {
        setSelectedProjectId(ALL_PROJECTS_ID);
        setSelected(ALL_PROJECTS_ID);
      }
    } catch {
      setProjects([]);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    load();
    const onList = () => load();
    const onSel = () => setSelected(getSelectedProjectId());
    window.addEventListener(PROJECTS_LIST_CHANGED_EVENT, onList);
    window.addEventListener(PROJECT_CHANGED_EVENT, onSel);
    return () => {
      window.removeEventListener(PROJECTS_LIST_CHANGED_EVENT, onList);
      window.removeEventListener(PROJECT_CHANGED_EVENT, onSel);
    };
  }, [load]);

  const active = projects.find((p) => p.id === selected);

  if (isCollapsed) {
    return (
      <div className="px-2 pb-2">
        <button
          type="button"
          onClick={onManageProjects}
          className="w-full flex justify-center p-2 rounded-lg bg-zinc-900 text-emerald-400 hover:bg-zinc-800 border border-zinc-800 transition"
          title={active ? `Project: ${active.name}` : 'All Projects'}
        >
          <Briefcase className="w-4 h-4" />
        </button>
      </div>
    );
  }

  return (
    <div className="px-3 pb-3">
      <div className="text-[10px] font-semibold uppercase tracking-wider text-zinc-400 px-1 pb-1.5 flex items-center gap-1">
        <Layers className="w-3 h-3 text-zinc-400" /> Project workspace
      </div>
      <div className="relative">
        <span
          className="absolute left-2.5 top-1/2 -translate-y-1/2 w-2 h-2 rounded-full shrink-0 shadow-xs"
          style={{ background: active?.color || '#10b981' }}
        />
        <select
          value={selected}
          disabled={loading}
          onChange={(e) => {
            setSelected(e.target.value);
            setSelectedProjectId(e.target.value);
          }}
          className="w-full appearance-none pl-7 pr-7 py-2 rounded-lg border border-zinc-800 bg-zinc-900 text-xs font-medium text-zinc-200 hover:border-zinc-700 focus:outline-none focus:ring-2 focus:ring-emerald-500/40 truncate cursor-pointer transition shadow-2xs"
          title="Switch project workspace"
        >
          <option value={ALL_PROJECTS_ID} className="bg-zinc-900 text-zinc-200">
            All Projects (roll-up)
          </option>
          {projects.map((p) => (
            <option key={p.id} value={p.id} className="bg-zinc-900 text-zinc-200">
              {p.name}{p.is_default ? ' · Default' : ''}{p.status !== 'ACTIVE' ? ` (${p.status})` : ''}
            </option>
          ))}
        </select>
        <ChevronDown className="w-3.5 h-3.5 text-zinc-400 absolute right-2.5 top-1/2 -translate-y-1/2 pointer-events-none" />
      </div>
      {canManageProjects && (
        <button
          type="button"
          onClick={onManageProjects}
          className="mt-1.5 w-full flex items-center justify-center gap-1 text-[11px] font-medium text-emerald-400 hover:text-emerald-300 hover:bg-emerald-950/40 bg-zinc-900/60 border border-emerald-500/20 rounded-md py-1.5 transition cursor-pointer"
        >
          <Plus className="w-3 h-3" /> Manage / add projects
        </button>
      )}
      {active && (
        <div className="px-1 pt-1 text-[10px] text-zinc-400 truncate">
          {active.code} · {active.stats?.calls ?? 0} calls · {active.stats?.leads ?? 0} leads
        </div>
      )}
    </div>
  );
};
