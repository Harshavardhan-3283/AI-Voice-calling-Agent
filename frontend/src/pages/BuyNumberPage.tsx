import React, { useCallback, useEffect, useState } from 'react';
import {
  PhoneCall,
  AlertCircle,
  RefreshCw,
  FolderKanban,
  ArrowRight,
  CheckCircle2,
} from 'lucide-react';
import { api } from '../services/api';
import { ProjectItem } from '../types';
import {
  getSelectedProjectId,
  PROJECTS_LIST_CHANGED_EVENT,
  setSelectedProjectId,
} from '../services/clientContext';
import { ProjectAvatar } from '../components/projects/ProjectAvatar';
import { VobizNumberPicker } from '../components/projects/VobizNumberPicker';

interface BuyNumberPageProps {
  onNavigateToProjects?: () => void;
}

export const BuyNumberPage: React.FC<BuyNumberPageProps> = ({ onNavigateToProjects }) => {
  const [projects, setProjects] = useState<ProjectItem[]>([]);
  const [selectedId, setSelectedId] = useState<string>('');
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const loadProjects = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const list = await api.getProjects(false);
      const active = Array.isArray(list) ? list : [];
      setProjects(active);

      setSelectedId((prev) => {
        if (prev && active.some((p) => p.id === prev)) return prev;
        const workspaceId = getSelectedProjectId();
        if (workspaceId !== 'ALL' && active.some((p) => p.id === workspaceId)) {
          return workspaceId;
        }
        const missingNumber = active.find((p) => !p.receiving_phone_number?.trim());
        return (missingNumber || active[0])?.id || '';
      });
    } catch (e: any) {
      setError(e?.message || 'Failed to load projects.');
      setProjects([]);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadProjects();
    const handler = () => loadProjects();
    window.addEventListener(PROJECTS_LIST_CHANGED_EVENT, handler);
    return () => window.removeEventListener(PROJECTS_LIST_CHANGED_EVENT, handler);
  }, [loadProjects]);

  const activeProject = projects.find((p) => p.id === selectedId) || projects[0] || null;

  const handleUpdated = async () => {
    await loadProjects();
    window.dispatchEvent(new Event(PROJECTS_LIST_CHANGED_EVENT));
  };

  const handleSelectProject = (projectId: string) => {
    setSelectedId(projectId);
    setSelectedProjectId(projectId);
  };

  return (
    <div className="space-y-6 pb-12">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <h2 className="text-xl font-bold text-[#111113] tracking-tight flex items-center gap-2">
            <PhoneCall className="w-5 h-5 text-emerald-600" /> Buy Number
          </h2>
          <p className="text-xs text-[#716a65] mt-0.5">
            Purchase new Vobiz phone numbers or assign existing owned numbers to your projects.
          </p>
        </div>
        <button
          type="button"
          onClick={loadProjects}
          disabled={loading}
          className="inline-flex items-center gap-1.5 text-xs font-medium px-3 py-2 rounded-xl border border-[#e6d8ce] bg-white hover:bg-[#fdfaf7] cursor-pointer disabled:opacity-50 self-start sm:self-auto"
        >
          <RefreshCw className={`w-3.5 h-3.5 ${loading ? 'animate-spin' : ''}`} />
          Refresh
        </button>
      </div>

      {error && (
        <div className="px-3.5 py-2.5 rounded-xl bg-rose-50 border border-rose-200 text-rose-700 text-xs flex items-center gap-2">
          <AlertCircle className="w-4 h-4 shrink-0" />
          <span>{error}</span>
        </div>
      )}

      {loading && projects.length === 0 ? (
        <div className="bg-[#fdfaf7] border border-[#e6d8ce] rounded-3xl p-12 text-center text-xs text-[#716a65] flex items-center justify-center gap-2">
          <RefreshCw className="w-4 h-4 animate-spin" /> Loading projects…
        </div>
      ) : projects.length === 0 ? (
        <div className="bg-[#fdfaf7] border border-[#e6d8ce] rounded-3xl p-10 text-center space-y-3">
          <div className="w-11 h-11 rounded-2xl bg-emerald-50 text-emerald-700 border border-emerald-200 flex items-center justify-center mx-auto">
            <FolderKanban className="w-5 h-5" />
          </div>
          <div className="text-sm font-semibold text-[#111113]">No active projects found</div>
          <p className="text-xs text-[#716a65] max-w-md mx-auto">
            Create a project first to purchase or assign a dedicated Vobiz calling number.
          </p>
          {onNavigateToProjects && (
            <button
              type="button"
              onClick={onNavigateToProjects}
              className="inline-flex items-center gap-1.5 text-xs font-semibold px-4 py-2 rounded-xl bg-zinc-900 text-white hover:bg-zinc-800 cursor-pointer"
            >
              Go to Projects <ArrowRight className="w-3.5 h-3.5" />
            </button>
          )}
        </div>
      ) : (
        <>
          <div className="bg-[#fdfaf7] border border-[#e6d8ce] rounded-3xl p-4 space-y-3">
            <div className="flex items-center justify-between gap-2">
              <span className="text-xs font-semibold text-[#111113]">
                Select project to configure number
              </span>
              <span className="text-[11px] text-[#716a65]">
                {projects.filter((p) => Boolean(p.receiving_phone_number?.trim())).length} of{' '}
                {projects.length} with a number
              </span>
            </div>

            <div className="grid sm:grid-cols-2 lg:grid-cols-3 gap-2.5">
              {projects.map((p) => {
                const isSelected = activeProject?.id === p.id;
                const hasNumber = Boolean(p.receiving_phone_number?.trim());
                return (
                  <button
                    key={p.id}
                    type="button"
                    onClick={() => handleSelectProject(p.id)}
                    className={`flex items-center gap-3 p-3 rounded-2xl border text-left transition cursor-pointer ${
                      isSelected
                        ? 'border-emerald-600 ring-2 ring-emerald-600/20 bg-white shadow-xs'
                        : 'border-[#e6d8ce] bg-white/70 hover:bg-white'
                    }`}
                  >
                    <ProjectAvatar
                      avatar={p.avatar}
                      name={p.name}
                      color={p.color}
                      size="sm"
                    />
                    <div className="min-w-0 flex-1">
                      <div className="text-xs font-semibold text-[#111113] truncate">
                        {p.name}
                      </div>
                      {hasNumber ? (
                        <div className="text-[11px] font-mono text-emerald-700 flex items-center gap-1 mt-0.5 truncate">
                          <CheckCircle2 className="w-3 h-3 shrink-0" />
                          <span>{p.receiving_phone_number}</span>
                        </div>
                      ) : (
                        <div className="text-[11px] text-amber-700 font-medium mt-0.5">
                          No number assigned
                        </div>
                      )}
                    </div>
                  </button>
                );
              })}
            </div>
          </div>

          {activeProject && (
            <div className="bg-white border border-[#e6d8ce] rounded-3xl p-6 shadow-xs space-y-4">
              <div className="flex flex-wrap items-center justify-between gap-3 border-b border-zinc-100 pb-4">
                <div className="flex items-center gap-3">
                  <ProjectAvatar
                    avatar={activeProject.avatar}
                    name={activeProject.name}
                    color={activeProject.color}
                    size="md"
                  />
                  <div>
                    <h3 className="text-sm font-bold text-[#111113]">
                      {activeProject.name}
                    </h3>
                    <p className="text-[11px] text-[#716a65]">
                      Buy a new Vobiz number or assign an already-owned number to this project.
                    </p>
                  </div>
                </div>
              </div>

              <VobizNumberPicker
                project={activeProject}
                onUpdated={handleUpdated}
                maxListHeightClass="max-h-[420px]"
              />
            </div>
          )}
        </>
      )}
    </div>
  );
};
