import React, { useCallback, useEffect, useState } from 'react';
import { Briefcase, ChevronDown, Layers } from 'lucide-react';
import { api } from '../../services/api';
import { ProjectItem } from '../../types';
import { ProjectAvatar } from './ProjectAvatar';
import {
  ALL_PROJECTS_ID,
  PROJECTS_LIST_CHANGED_EVENT,
  PROJECT_CHANGED_EVENT,
  getSelectedProjectId,
  setSelectedProjectId,
} from '../../services/clientContext';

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

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const list = await api.getProjects();
      const projectsList = Array.isArray(list) ? list : [];
      setProjects(projectsList);
      const current = getSelectedProjectId();
      const hasValidCurrent =
        current && current !== ALL_PROJECTS_ID && projectsList.some((p) => p.id === current);
      if (!hasValidCurrent && projectsList.length > 0) {
        const fallback =
          projectsList.find((p) => p.is_default && p.status === 'ACTIVE') ||
          projectsList.find((p) => p.is_default) ||
          projectsList.find((p) => p.status === 'ACTIVE') ||
          projectsList[0];
        setSelectedProjectId(fallback.id);
        setSelected(fallback.id);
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
          className="w-full flex justify-center p-2 rounded-lg bg-zinc-900 text-emerald-400 hover:bg-zinc-800 border border-zinc-800 transition cursor-pointer"
          title={active ? `Project: ${active.name}` : 'All Projects'}
        >
          {active ? (
            <ProjectAvatar avatar={active.avatar} name={active.name} color={active.color} size="sm" />
          ) : (
            <Briefcase className="w-4 h-4" />
          )}
        </button>
      </div>
    );
  }

  return (
    <div className="px-3 pb-3">
      <div className="text-[10px] font-semibold uppercase tracking-wider text-neutral-500 px-1 pb-1.5 flex items-center gap-1">
        <Layers className="w-3 h-3 text-pink-400" /> Project workspace
      </div>
      <div className="relative">
        <span className="absolute left-2.5 top-1/2 -translate-y-1/2 pointer-events-none flex items-center">
          {active ? (
            <ProjectAvatar avatar={active.avatar} name={active.name} color={active.color} size="xs" />
          ) : (
            <span className="w-5 h-5 rounded-md bg-neutral-800 border border-neutral-700 inline-flex items-center justify-center">
              <Layers className="w-3 h-3 text-pink-400" />
            </span>
          )}
        </span>
        <select
          value={active ? selected : projects[0]?.id || ''}
          disabled={loading || projects.length === 0}
          onChange={(e) => {
            setSelected(e.target.value);
            setSelectedProjectId(e.target.value);
          }}
          className="w-full appearance-none pl-9 pr-7 py-2 rounded-xl border border-neutral-800 bg-neutral-900/90 text-xs font-semibold text-neutral-200 hover:border-neutral-700 focus:outline-none focus:ring-1 focus:ring-pink-400 truncate cursor-pointer transition shadow-xs"
          title="Switch project workspace"
        >
          {projects.length === 0 ? (
            <option value="" className="bg-neutral-900 text-neutral-400">
              No projects
            </option>
          ) : (
            projects.map((p) => (
              <option key={p.id} value={p.id} className="bg-neutral-900 text-neutral-200">
                {p.name}{p.is_default ? ' · Default' : ''}{p.status !== 'ACTIVE' ? ` (${p.status})` : ''}
              </option>
            ))
          )}
        </select>
        <ChevronDown className="w-3.5 h-3.5 text-neutral-400 absolute right-2.5 top-1/2 -translate-y-1/2 pointer-events-none" />
      </div>
    </div>
  );
};
