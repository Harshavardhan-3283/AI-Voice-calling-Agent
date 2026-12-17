import React, { useEffect, useState } from 'react';
import {
  Briefcase,
  Plus,
  PhoneCall,
  Star,
  ArchiveRestore,
  Pause,
  Play,
  Pencil,
  Check,
  X,
  AlertCircle,
  Archive,
  RefreshCw,
  ArrowRight,
  Search,
  ChevronDown,
} from 'lucide-react';
import { api } from '../services/api';
import { ProjectItem } from '../types';
import {
  ALL_PROJECTS_ID,
  PROJECTS_LIST_CHANGED_EVENT,
  getSelectedProjectId,
  setSelectedProjectId,
} from '../services/clientContext';
import { getAuthUser, canUserManageProjects } from '../services/authContext';
import {
  canCreateProjects,
  maxProjectsAllowed,
  DENIED_PROJECT_CREATE,
} from '../services/platformAccess';
import {
  PROJECT_AVATAR_OPTIONS,
  ProjectAvatar,
  ProjectAvatarId,
  resolveProjectAvatarId,
  suggestProjectAvatars,
} from '../components/projects/ProjectAvatar';
import { ProjectNumberModal } from '../components/projects/ProjectNumberModal';
import { capitalizeFirst, clampDescription, MAX_DESCRIPTION_LENGTH } from '../utils/validation';

interface ProjectsPageProps {
  onEnterWorkspace?: () => void;
}

const AUTO_DEFAULT_DESC =
  'Default project created automatically. Rename it or add more projects anytime.';

const sanitizeDescription = (desc?: string | null) =>
  desc && desc.trim() === AUTO_DEFAULT_DESC ? '' : desc || '';

const emptyForm = {
  name: '',
  description: '',
  location: '',
  website_url: '',
  color: '#059669',
  avatar: '',
};

export const ProjectsPage: React.FC<ProjectsPageProps> = ({ onEnterWorkspace }) => {
  const [projects, setProjects] = useState<ProjectItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [selected, setSelected] = useState<string>(() => getSelectedProjectId());
  const [showCreate, setShowCreate] = useState(false);
  const [form, setForm] = useState(emptyForm);
  const [createAvatarPicked, setCreateAvatarPicked] = useState(false);
  const [saving, setSaving] = useState(false);
  const [editingId, setEditingId] = useState<string | null>(null);
  const [editForm, setEditForm] = useState(emptyForm);

  const [pendingConfirm, setPendingConfirm] = useState<{
    type: 'SOFT_ARCHIVE' | 'UNARCHIVE' | 'PAUSE' | 'ACTIVATE' | 'DEFAULT';
    project: ProjectItem;
  } | null>(null);
  const [numberModalProject, setNumberModalProject] = useState<ProjectItem | null>(null);
  const [mandatoryNumberModal, setMandatoryNumberModal] = useState(false);
  const [cancelingCreateNumber, setCancelingCreateNumber] = useState(false);
  const [actionLoading, setActionLoading] = useState(false);
  const [statusFilter, setStatusFilter] = useState<'ALL' | 'ACTIVE' | 'PAUSED' | 'ARCHIVED'>('ACTIVE');
  const [searchQuery, setSearchQuery] = useState('');

  const authUser = getAuthUser();
  const canManageProjects = canUserManageProjects(authUser);
  const canManageNumbers =
    canManageProjects || Boolean(authUser?.permissions?.pages?.['buy-number']);
  const platformAllowsCreate = canCreateProjects(authUser);
  const maxAllowed = maxProjectsAllowed(authUser);
  const activeOrPausedCount = projects.filter((p) => (p.status || 'ACTIVE').toUpperCase() !== 'ARCHIVED').length;
  const underProjectQuota = !Number.isFinite(maxAllowed) || activeOrPausedCount < maxAllowed;
  const canCreate = canManageProjects && platformAllowsCreate && underProjectQuota;

  const notifyListChanged = () => window.dispatchEvent(new Event(PROJECTS_LIST_CHANGED_EVENT));

  const load = async () => {
    setLoading(true);
    setError(null);
    try {
      const list = await api.getProjects(true);
      setProjects(Array.isArray(list) ? list : []);
    } catch (e: any) {
      setError(e?.message || 'Failed to load projects');
      setProjects([]);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    load();
  }, []);

  const choose = (id: string) => {
    setSelected(id);
    setSelectedProjectId(id);
  };

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!canCreate) {
      setError(DENIED_PROJECT_CREATE);
      setShowCreate(false);
      return;
    }
    if (!form.name.trim()) return;
    setSaving(true);
    setError(null);
    try {
      const activeCreateAvatar = createAvatarPicked && form.avatar
        ? form.avatar
        : suggestProjectAvatars(form.name)[0].id;
      const created = await api.createProject({
        name: form.name.trim(),
        description: form.description.trim() || undefined,
        location: form.location.trim() || undefined,
        website_url: form.website_url.trim() || undefined,
        color: form.color,
        avatar: activeCreateAvatar,
      });
      setForm(emptyForm);
      setCreateAvatarPicked(false);
      setShowCreate(false);
      await load();
      notifyListChanged();
      choose(created.id);
      setMandatoryNumberModal(true);
      setNumberModalProject(created);
    } catch (err: any) {
      setError(err?.message || 'Failed to create project');
    } finally {
      setSaving(false);
    }
  };

  const handleCancelCreateNumberSetup = async (project: ProjectItem) => {
    setCancelingCreateNumber(true);
    setError(null);
    try {
      await api.archiveProject(project.id);
      setNumberModalProject(null);
      setMandatoryNumberModal(false);
      await load();
      notifyListChanged();
      if (selected === project.id) {
        const remaining = projects.filter((x) => x.id !== project.id && x.status !== 'ARCHIVED');
        choose((remaining.find((x) => x.is_default) || remaining[0])?.id || 'ALL');
      }
    } catch (err: any) {
      setError(err?.message || 'Failed to cancel project creation');
    } finally {
      setCancelingCreateNumber(false);
    }
  };

  useEffect(() => {
    if (!canCreate && showCreate) setShowCreate(false);
  }, [canCreate, showCreate]);

  const startEdit = (p: ProjectItem) => {
    setEditingId(p.id);
    setEditForm({
      name: p.name || '',
      description: sanitizeDescription(p.description),
      location: p.location || '',
      website_url: p.website_url || '',
      color: p.color || '#059669',
      avatar: resolveProjectAvatarId(p.avatar, p.name),
    });
  };

  const saveEdit = async (id: string) => {
    const cleanName = editForm.name.trim();
    if (!cleanName) {
      setError('Project name cannot be empty.');
      return;
    }
    setSaving(true);
    setError(null);
    try {
      await api.updateProject(id, {
        name: cleanName,
        description: editForm.description.trim() || undefined,
        location: editForm.location.trim() || undefined,
        website_url: editForm.website_url.trim() || undefined,
        color: editForm.color,
        avatar: editForm.avatar || resolveProjectAvatarId(undefined, cleanName),
      } as any);
      setEditingId(null);
      await load();
      notifyListChanged();
    } catch (err: any) {
      setError(err?.message || 'Failed to update project');
    } finally {
      setSaving(false);
    }
  };

  const executeAction = async () => {
    if (!pendingConfirm) return;
    const { type, project: p } = pendingConfirm;
    setActionLoading(true);
    setError(null);
    try {
      if (type === 'SOFT_ARCHIVE') {
        await api.softArchiveProject(p.id);
        if (selected === p.id) choose(ALL_PROJECTS_ID);
      } else if (type === 'UNARCHIVE') {
        await api.unarchiveProject(p.id);
      } else if (type === 'PAUSE') {
        await api.updateProject(p.id, { status: 'PAUSED' } as any);
      } else if (type === 'ACTIVATE') {
        await api.updateProject(p.id, { status: 'ACTIVE' } as any);
      } else if (type === 'DEFAULT') {
        await api.updateProject(p.id, { is_default: true } as any);
      }
      setPendingConfirm(null);
      await load();
      notifyListChanged();
    } catch (err: any) {
      setError(err?.message || `Failed to ${type.toLowerCase()} project`);
    } finally {
      setActionLoading(false);
    }
  };

  const counts = {
    ALL: projects.length,
    ACTIVE: projects.filter((p) => p.status === 'ACTIVE').length,
    PAUSED: projects.filter((p) => p.status === 'PAUSED').length,
    ARCHIVED: projects.filter((p) => p.status === 'ARCHIVED').length,
  };

  const filteredProjects = projects.filter((p) => {
    if (statusFilter !== 'ALL' && p.status !== statusFilter) {
      return false;
    }
    if (searchQuery.trim()) {
      const q = searchQuery.toLowerCase().trim();
      const matchName = (p.name || '').toLowerCase().includes(q);
      const matchCode = (p.code || '').toLowerCase().includes(q);
      const matchLoc = (p.location || '').toLowerCase().includes(q);
      const matchDesc = sanitizeDescription(p.description).toLowerCase().includes(q);
      const matchPhone = (p.receiving_phone_number || '').toLowerCase().includes(q);
      if (!matchName && !matchCode && !matchLoc && !matchDesc && !matchPhone) {
        return false;
      }
    }
    return true;
  });

  return (
    <div className="space-y-6 pb-12">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <h2 className="text-xl font-bold text-[#111113] tracking-tight flex items-center gap-2">
            <Briefcase className="w-5 h-5 text-emerald-600" /> Projects
          </h2>
          <p className="text-xs text-[#716a65] mt-0.5">
            One login, many projects. Each project has its own leads, calls, appointments, forms and AI agent —
            billing stays at client level. Select a project to work inside it, or All Projects for the roll-up.
          </p>
        </div>
        <div className="flex items-center gap-2 shrink-0">
          <button
            onClick={load}
            className="flex items-center gap-1.5 text-xs text-[#716a65] px-3 py-2 rounded-lg border border-zinc-200 hover:bg-zinc-50"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${loading ? 'animate-spin' : ''}`} /> Refresh
          </button>
          {canCreate && (
            <button
              onClick={() => setShowCreate((v) => !v)}
              className="flex items-center gap-1.5 text-xs font-semibold text-white bg-zinc-900 px-3.5 py-2 rounded-lg hover:bg-zinc-800"
            >
              <Plus className="w-3.5 h-3.5" /> New project
            </button>
          )}
        </div>
      </div>

      {canManageProjects && !platformAllowsCreate && (
        <div className="px-3 py-2 rounded-xl bg-zinc-50 border border-zinc-200 text-[#716a65] text-xs flex items-center gap-2">
          <AlertCircle className="w-3.5 h-3.5 shrink-0" /> {DENIED_PROJECT_CREATE}
        </div>
      )}
      {canManageProjects && platformAllowsCreate && !underProjectQuota && (
        <div className="px-3 py-2 rounded-xl bg-amber-50 border border-amber-200 text-amber-800 text-xs flex items-center gap-2">
          <AlertCircle className="w-3.5 h-3.5 shrink-0" /> Project limit reached ({activeOrPausedCount}/{maxAllowed} active projects). Archive or remove an unused project, or ask your platform admin to raise the limit.
        </div>
      )}

      {error && (
        <div className="px-3 py-2 rounded-xl bg-rose-50 border border-rose-200 text-rose-700 text-xs flex items-center gap-2">
          <AlertCircle className="w-3.5 h-3.5" /> {error}
        </div>
      )}

      {canCreate && showCreate && (() => {
        const createSuggestions = suggestProjectAvatars(form.name);
        const activeCreateAvatar = createAvatarPicked && form.avatar
          ? (form.avatar as ProjectAvatarId)
          : createSuggestions[0].id;
        return (
        <form onSubmit={handleCreate} className="bg-[#fdfaf7] border border-[#e6d8ce] rounded-3xl p-6 shadow-xs space-y-4">
          <div className="text-sm font-semibold text-[#111113]">Create project</div>
          <div className="grid sm:grid-cols-2 gap-3">
            <input required autoCapitalize="words" value={form.name} onChange={(e) => setForm({ ...form, name: capitalizeFirst(e.target.value) })}
              placeholder="Project name * (e.g. Skyline Towers, Kokapet)" className="px-3 py-2 rounded-lg border border-zinc-200 text-xs w-full bg-white" />
            <input autoCapitalize="words" value={form.location} onChange={(e) => setForm({ ...form, location: capitalizeFirst(e.target.value) })}
              placeholder="Location (optional)" className="px-3 py-2 rounded-lg border border-zinc-200 text-xs w-full bg-white" />
            <input value={form.website_url} onChange={(e) => setForm({ ...form, website_url: e.target.value })}
              placeholder="Website URL (optional)" className="px-3 py-2 rounded-lg border border-zinc-200 text-xs w-full bg-white sm:col-span-2" />
          </div>
          <div className="space-y-1">
            <textarea
              autoCapitalize="sentences"
              value={form.description}
              onChange={(e) => setForm({ ...form, description: clampDescription(capitalizeFirst(e.target.value)) })}
              maxLength={MAX_DESCRIPTION_LENGTH}
              placeholder="Description — what this project sells / who the AI should talk about"
              rows={2}
              className="px-3 py-2 rounded-lg border border-zinc-200 text-xs w-full bg-white"
            />
            <div className="text-right text-[10px] font-mono text-zinc-400">
              {form.description.length}/{MAX_DESCRIPTION_LENGTH}
            </div>
          </div>

          {/* Suggested 5 Project Avatars based on Project Name */}
          <div className="rounded-2xl border border-[#e6d8ce] bg-white p-3.5 space-y-2.5">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div>
                <div className="text-xs font-semibold text-[#111113]">Project logo</div>
                <div className="text-[11px] text-[#716a65]">
                  {form.name.trim()
                    ? `5 avatars suggested for "${form.name.trim()}"`
                    : 'Enter a project name to tailor 5 suggested avatars'}
                </div>
              </div>
              <label className="text-[11px] text-[#716a65] flex items-center gap-2">
                Colour <input type="color" value={form.color} onChange={(e) => setForm({ ...form, color: e.target.value })} className="w-8 h-7 rounded border border-zinc-200 cursor-pointer" />
              </label>
            </div>
            <div className="grid grid-cols-5 gap-2">
              {createSuggestions.map((opt) => {
                const isPicked = activeCreateAvatar === opt.id;
                return (
                  <button
                    key={opt.id}
                    type="button"
                    onClick={() => {
                      setCreateAvatarPicked(true);
                      setForm((prev) => ({ ...prev, avatar: opt.id }));
                    }}
                    className={`flex flex-col items-center gap-1.5 rounded-xl border p-2.5 transition cursor-pointer ${
                      isPicked
                        ? 'border-[#111113] bg-[#fdfaf7] ring-2 ring-[#111113]/15'
                        : 'border-zinc-200 hover:border-zinc-300 hover:bg-zinc-50'
                    }`}
                  >
                    <ProjectAvatar
                      avatar={opt.id}
                      name={form.name || 'Project'}
                      color={form.color}
                      size="md"
                    />
                    <span className={`text-[10px] font-medium truncate max-w-full ${isPicked ? 'text-[#111113] font-semibold' : 'text-[#716a65]'}`}>
                      {opt.label}
                    </span>
                  </button>
                );
              })}
            </div>
          </div>

          <div className="flex items-center gap-3">
            <div className="flex-1" />
            <button type="button" onClick={() => { setShowCreate(false); setCreateAvatarPicked(false); }} className="text-xs px-3 py-2 rounded-lg border border-zinc-200 cursor-pointer">Cancel</button>
            <button disabled={saving} className="text-xs font-semibold px-4 py-2 rounded-lg bg-emerald-600 text-white hover:bg-emerald-500 disabled:opacity-50 cursor-pointer">
              {saving ? 'Creating…' : 'Create & assign number'}
            </button>
          </div>
        </form>
        );
      })()}

      {/* Search & Status Filter Toolbar */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 pt-1">
        {/* Search Input */}
        <div className="relative flex-1 max-w-md">
          <Search className="w-4 h-4 text-zinc-400 absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none" />
          <input
            type="text"
            value={searchQuery}
            onChange={(e) => setSearchQuery(e.target.value)}
            placeholder="Search projects by name, code, or location…"
            className="w-full pl-9 pr-9 py-2 bg-white border border-zinc-200/90 rounded-full text-xs text-[#111113] placeholder:text-[#9c938c] focus:outline-none focus:border-[#111113] transition shadow-2xs"
          />
          {searchQuery && (
            <button
              type="button"
              onClick={() => setSearchQuery('')}
              className="absolute right-2.5 top-1/2 -translate-y-1/2 p-0.5 text-zinc-400 hover:text-[#716a65] rounded-md transition cursor-pointer"
              title="Clear search"
            >
              <X className="w-3.5 h-3.5" />
            </button>
          )}
        </div>

        {/* Dropdown Type Filter */}
        <div className="flex items-center gap-2">
          <div className="relative flex items-center">
            <select
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value as any)}
              className="pl-4 pr-8 py-2 bg-[#fdfaf7] border border-[#e6d8ce] rounded-full text-xs font-semibold text-[#111113] focus:outline-none focus:border-[#111113] transition cursor-pointer shadow-2xs appearance-none"
            >
              <option value="ACTIVE">Active ({counts.ACTIVE})</option>
              <option value="ALL">All Projects ({counts.ALL})</option>
              <option value="PAUSED">Paused ({counts.PAUSED})</option>
              <option value="ARCHIVED">Archived ({counts.ARCHIVED})</option>
            </select>
            <ChevronDown className="w-3.5 h-3.5 text-zinc-400 absolute right-2.5 pointer-events-none" />
          </div>
        </div>
      </div>

      {loading ? (
        <div className="py-16 text-center text-xs text-zinc-400">Loading projects…</div>
      ) : filteredProjects.length === 0 ? (
        <div className="py-16 text-center text-xs text-zinc-400 bg-white border border-dashed border-zinc-200 rounded-2xl p-8 space-y-2">
          <p className="font-semibold text-[#111113]">
            {searchQuery
              ? `No projects found matching "${searchQuery}"`
              : statusFilter === 'ARCHIVED'
              ? 'No archived projects found.'
              : statusFilter === 'PAUSED'
              ? 'No paused projects found.'
              : statusFilter === 'ACTIVE'
              ? 'No active projects found.'
              : 'No projects yet. Create your first project above — existing data moves to the Default project automatically.'}
          </p>
          {searchQuery && (
            <button
              type="button"
              onClick={() => setSearchQuery('')}
              className="text-xs text-emerald-600 hover:text-emerald-700 underline font-medium cursor-pointer"
            >
              Clear search filter
            </button>
          )}
        </div>
      ) : (
        <div className="grid md:grid-cols-2 gap-4">
          {filteredProjects.map((p) => {
              const isActive = selected === p.id;
              const archived = p.status === 'ARCHIVED';
              return (
                <div
                  key={p.id}
                  className={`border rounded-2xl p-5 shadow-sm transition ${
                    isActive
                      ? 'border-emerald-600 ring-2 ring-emerald-600/30 bg-[#fdfaf7]'
                      : archived
                      ? 'border-zinc-200 bg-zinc-50/70'
                      : 'border-[#e6d8ce] bg-[#fdfaf7]'
                  }`}
                >
                  {editingId === p.id ? (
                    <div className="space-y-2">
                      <input
                        autoCapitalize="words"
                        value={editForm.name}
                        onChange={(e) => setEditForm({ ...editForm, name: capitalizeFirst(e.target.value) })}
                        className="px-3 py-2 rounded-lg border border-zinc-200 text-xs w-full"
                        placeholder="Project name"
                      />
                      <input
                        autoCapitalize="words"
                        value={editForm.location}
                        onChange={(e) => setEditForm({ ...editForm, location: capitalizeFirst(e.target.value) })}
                        className="px-3 py-2 rounded-lg border border-zinc-200 text-xs w-full"
                        placeholder="Location"
                      />
                      <input
                        value={editForm.website_url}
                        onChange={(e) => setEditForm({ ...editForm, website_url: e.target.value })}
                        className="px-3 py-2 rounded-lg border border-zinc-200 text-xs w-full"
                        placeholder="Website URL"
                      />
                      <div className="space-y-1">
                        <textarea
                          autoCapitalize="sentences"
                          value={editForm.description}
                          onChange={(e) =>
                            setEditForm({ ...editForm, description: clampDescription(capitalizeFirst(e.target.value)) })
                          }
                          maxLength={MAX_DESCRIPTION_LENGTH}
                          rows={2}
                          className="px-3 py-2 rounded-lg border border-zinc-200 text-xs w-full"
                          placeholder="Description"
                        />
                        <div className="text-right text-[10px] font-mono text-zinc-400">
                          {editForm.description.length}/{MAX_DESCRIPTION_LENGTH}
                        </div>
                      </div>
                      <div className="flex items-center justify-between gap-2">
                        <label className="text-[11px] text-[#716a65] flex items-center gap-2">
                          Colour <input type="color" value={editForm.color} onChange={(e) => setEditForm({ ...editForm, color: e.target.value })} className="w-7 h-6 rounded border border-zinc-200 cursor-pointer" />
                        </label>
                        <span className="text-[10px] text-[#716a65]">Suggested logos</span>
                      </div>
                      <div className="grid grid-cols-5 gap-1.5">
                        {(() => {
                          const suggestions = suggestProjectAvatars(editForm.name);
                          const currentId = editForm.avatar as ProjectAvatarId;
                          const options =
                            currentId &&
                            currentId in PROJECT_AVATAR_OPTIONS &&
                            !suggestions.some((s) => s.id === currentId)
                              ? [PROJECT_AVATAR_OPTIONS[currentId], ...suggestions.slice(0, 4)]
                              : suggestions;
                          return options.map((opt) => {
                            const isPicked = editForm.avatar === opt.id;
                            return (
                              <button
                                key={opt.id}
                                type="button"
                                onClick={() => setEditForm((prev) => ({ ...prev, avatar: opt.id }))}
                                className={`flex flex-col items-center gap-1 rounded-lg border p-1.5 transition cursor-pointer ${
                                  isPicked
                                    ? 'border-[#111113] bg-white ring-1 ring-[#111113]/20'
                                    : 'border-zinc-200 bg-white/60 hover:border-zinc-300'
                                }`}
                              >
                                <ProjectAvatar
                                  avatar={opt.id}
                                  name={editForm.name || p.name}
                                  color={editForm.color}
                                  size="sm"
                                />
                                <span className="text-[9px] text-[#716a65] truncate max-w-full">{opt.label}</span>
                              </button>
                            );
                          });
                        })()}
                      </div>
                      <div className="flex gap-2 justify-end">
                        <button
                          type="button"
                          onClick={() => setEditingId(null)}
                          className="text-xs px-3 py-1.5 rounded-lg border border-zinc-200 flex items-center gap-1 cursor-pointer"
                        >
                          <X className="w-3 h-3" /> Cancel
                        </button>
                        <button
                          type="button"
                          onClick={() => saveEdit(p.id)}
                          disabled={saving}
                          className="text-xs px-3 py-1.5 rounded-lg bg-zinc-900 text-white flex items-center gap-1 disabled:opacity-50 cursor-pointer"
                        >
                          <Check className="w-3 h-3" /> Save
                        </button>
                      </div>
                    </div>
                  ) : (
                    <>
                      <div className="flex items-start justify-between gap-3">
                        <div className="flex items-center gap-3 min-w-0">
                          <ProjectAvatar avatar={p.avatar} name={p.name} color={p.color} size="md" />
                          <div className="min-w-0">
                            <div className="text-sm font-semibold text-[#111113] truncate flex items-center gap-1.5">
                              {p.name}
                              {p.is_default && <Star className="w-3.5 h-3.5 text-amber-500 fill-amber-400" />}
                            </div>
                            <div className="text-[11px] text-[#716a65] truncate flex items-center gap-1.5 mt-0.5">
                              <span className="font-mono">{p.code}</span>
                              <span>·</span>
                              <span
                                className={`px-1.5 py-0.2 rounded text-[10px] font-medium ${
                                  p.status === 'ACTIVE'
                                    ? 'bg-emerald-50 text-emerald-700 border border-emerald-200/60'
                                    : p.status === 'PAUSED'
                                    ? 'bg-amber-50 text-amber-700 border border-amber-200/60'
                                    : 'bg-zinc-100 text-[#716a65] border border-zinc-200'
                                }`}
                              >
                                {p.status}
                              </span>
                              {p.location ? `· ${p.location}` : ''}
                            </div>
                          </div>
                        </div>
                        <div className="flex items-center gap-1.5 shrink-0">
                          {archived && (
                            <span className="text-[10px] font-semibold px-2 py-0.5 rounded-full bg-zinc-100 text-[#716a65] border border-zinc-200">
                              Archived
                            </span>
                          )}
                          {isActive && (
                            <span className="text-[10px] font-semibold px-2 py-0.5 rounded-full bg-emerald-50 text-emerald-700 border border-emerald-200">
                              Workspace
                            </span>
                          )}
                        </div>
                      </div>

                      {sanitizeDescription(p.description) && (
                        <p className="text-[11px] text-[#716a65] mt-2 line-clamp-2">
                          {sanitizeDescription(p.description)}
                        </p>
                      )}

                      {p.receiving_phone_number && (
                        <div className="mt-2.5 flex items-center justify-between gap-2 text-[11px]">
                          <span className="inline-flex items-center gap-1.5 font-mono font-medium px-2 py-0.5 rounded-md bg-emerald-50 text-emerald-700 border border-emerald-200/70">
                            <PhoneCall className="w-3 h-3" />
                            {p.receiving_phone_number}
                          </span>
                        </div>
                      )}

                      <div className="flex flex-wrap gap-1.5 mt-4">
                        <button
                          type="button"
                          onClick={() => {
                            choose(p.id);
                            onEnterWorkspace?.();
                          }}
                          className="flex items-center gap-1 text-[11px] font-semibold px-2.5 py-1.5 rounded-lg bg-zinc-900 text-white hover:bg-zinc-800 transition cursor-pointer"
                        >
                          Open <ArrowRight className="w-3 h-3" />
                        </button>
                        {canManageProjects && (
                          <>
                            <button
                              type="button"
                              onClick={() => startEdit(p)}
                              className="flex items-center gap-1 text-[11px] px-2.5 py-1.5 rounded-lg border border-zinc-200 hover:bg-zinc-50 transition cursor-pointer"
                            >
                              <Pencil className="w-3 h-3" /> Edit
                            </button>
                          </>
                        )}
                        {canManageNumbers && !archived && (
                          <button
                            type="button"
                            onClick={() => {
                              setMandatoryNumberModal(false);
                              setNumberModalProject(p);
                            }}
                            className="flex items-center gap-1 text-[11px] px-2.5 py-1.5 rounded-lg border border-emerald-200 text-emerald-700 bg-emerald-50/50 hover:bg-emerald-50 transition cursor-pointer"
                            title="Buy or assign a Vobiz phone number for this project"
                          >
                            <PhoneCall className="w-3 h-3" /> {p.receiving_phone_number ? 'Number' : 'Buy Number'}
                          </button>
                        )}
                        {canManageProjects && (
                          <>
                            {!p.is_default && !archived && (
                              <button
                                type="button"
                                onClick={() => setPendingConfirm({ type: 'DEFAULT', project: p })}
                                className="flex items-center gap-1 text-[11px] px-2.5 py-1.5 rounded-lg border border-zinc-200 hover:bg-zinc-50 transition cursor-pointer"
                                title="Set as Default project"
                              >
                                <Star className="w-3 h-3 text-amber-500" /> Default
                              </button>
                            )}
                            {p.status === 'ACTIVE' ? (
                              <button
                                type="button"
                                onClick={() => setPendingConfirm({ type: 'PAUSE', project: p })}
                                className="flex items-center gap-1 text-[11px] px-2.5 py-1.5 rounded-lg border border-zinc-200 hover:bg-zinc-50 transition cursor-pointer"
                                title="Pause calling and automations"
                              >
                                <Pause className="w-3 h-3 text-amber-600" /> Pause
                              </button>
                            ) : !archived ? (
                              <button
                                type="button"
                                onClick={() => setPendingConfirm({ type: 'ACTIVATE', project: p })}
                                className="flex items-center gap-1 text-[11px] px-2.5 py-1.5 rounded-lg border border-emerald-200 text-emerald-700 hover:bg-emerald-50 transition cursor-pointer"
                                title="Activate project"
                              >
                                <Play className="w-3 h-3 text-emerald-600" /> Activate
                              </button>
                            ) : null}
                            {!p.is_default && !archived && (
                              <button
                                type="button"
                                onClick={() => setPendingConfirm({ type: 'SOFT_ARCHIVE', project: p })}
                                className="flex items-center gap-1 text-[11px] px-2.5 py-1.5 rounded-lg border border-zinc-200 text-[#716a65] hover:bg-zinc-50 transition cursor-pointer"
                                title="Archive project (can be restored later)"
                              >
                                <Archive className="w-3 h-3" /> Archive
                              </button>
                            )}
                            {archived && (
                              <button
                                type="button"
                                onClick={() => setPendingConfirm({ type: 'UNARCHIVE', project: p })}
                                className="flex items-center gap-1 text-[11px] font-medium px-2.5 py-1.5 rounded-lg border border-emerald-300 text-emerald-700 bg-emerald-50/70 hover:bg-emerald-100 transition cursor-pointer"
                                title="Restore project to Active"
                              >
                                <ArchiveRestore className="w-3.5 h-3.5" /> Unarchive
                              </button>
                            )}
                          </>
                        )}
                      </div>
                    </>
                  )}
                </div>
              );
            })}
        </div>
      )}

      {/* Confirmation Modal */}
      {pendingConfirm && (
        <div className="fixed inset-0 bg-black/60 backdrop-blur-xs z-50 flex items-center justify-center p-4">
          <div className="bg-[#fdfaf7] rounded-3xl max-w-md w-full p-6 shadow-2xl border border-[#e6d8ce] space-y-4 animate-in fade-in zoom-in-95 duration-150">
            <div className="flex items-start gap-3.5">
              <div
                className={`w-10 h-10 rounded-xl flex items-center justify-center shrink-0 ${
                  pendingConfirm.type === 'UNARCHIVE' || pendingConfirm.type === 'ACTIVATE'
                    ? 'bg-emerald-50 text-emerald-600 border border-emerald-200'
                    : pendingConfirm.type === 'PAUSE' || pendingConfirm.type === 'SOFT_ARCHIVE'
                    ? 'bg-amber-50 text-amber-600 border border-amber-200'
                    : 'bg-zinc-100 text-[#111113] border border-zinc-200'
                }`}
              >
                {pendingConfirm.type === 'SOFT_ARCHIVE' && <Archive className="w-5 h-5" />}
                {pendingConfirm.type === 'UNARCHIVE' && <ArchiveRestore className="w-5 h-5" />}
                {pendingConfirm.type === 'PAUSE' && <Pause className="w-5 h-5" />}
                {pendingConfirm.type === 'ACTIVATE' && <Play className="w-5 h-5" />}
                {pendingConfirm.type === 'DEFAULT' && <Star className="w-5 h-5 text-amber-500 fill-amber-400" />}
              </div>

              <div className="min-w-0 flex-1">
                <h3 className="text-base font-bold text-[#111113]">
                  {pendingConfirm.type === 'SOFT_ARCHIVE' && 'Archive Project'}
                  {pendingConfirm.type === 'UNARCHIVE' && 'Unarchive Project'}
                  {pendingConfirm.type === 'PAUSE' && 'Pause Project'}
                  {pendingConfirm.type === 'ACTIVATE' && 'Activate Project'}
                  {pendingConfirm.type === 'DEFAULT' && 'Set as Default Project'}
                </h3>
                <p className="text-xs text-[#716a65] mt-1">
                  Are you sure you want to{' '}
                  <span className="font-semibold text-[#111113]">
                    {pendingConfirm.type === 'SOFT_ARCHIVE' && 'archive'}
                    {pendingConfirm.type === 'UNARCHIVE' && 'unarchive'}
                    {pendingConfirm.type === 'PAUSE' && 'pause'}
                    {pendingConfirm.type === 'ACTIVATE' && 'activate'}
                    {pendingConfirm.type === 'DEFAULT' && 'set as default'}
                  </span>{' '}
                  <span className="font-bold text-[#111113]">"{pendingConfirm.project.name}"</span>?
                </p>
              </div>
            </div>

            <div className="bg-zinc-50 rounded-xl p-3 text-xs text-[#716a65] border border-zinc-200/80 leading-relaxed">
              {pendingConfirm.type === 'SOFT_ARCHIVE' && (
                <p>
                  This hides the project from active calling lists while preserving all its historical calls and training configuration. You can unarchive it later.
                </p>
              )}
              {pendingConfirm.type === 'UNARCHIVE' && (
                <p>
                  This project will be restored to <b>Active</b> status and will reappear in your active workspace selector, re-enabling live calling and lead workflows.
                </p>
              )}
              {pendingConfirm.type === 'PAUSE' && (
                <p>
                  Automated AI dialing, instant call form triggers, and scheduled retries for this project will be temporarily suspended until reactivated.
                </p>
              )}
              {pendingConfirm.type === 'ACTIVATE' && (
                <p>
                  This will resume live AI agent operations, inbound/outbound call capacity, and automated follow-ups for this project.
                </p>
              )}
              {pendingConfirm.type === 'DEFAULT' && (
                <p>
                  The Default project acts as the primary fallback workspace for unassigned inbound calls and website inquiries. You can switch the default project anytime.
                </p>
              )}
            </div>

            <div className="flex items-center justify-end gap-2.5 pt-1">
              <button
                type="button"
                onClick={() => setPendingConfirm(null)}
                disabled={actionLoading}
                className="px-3.5 py-2 rounded-xl text-xs font-medium border border-zinc-200 text-[#111113] hover:bg-zinc-50 transition cursor-pointer disabled:opacity-50"
              >
                Cancel
              </button>
              <button
                type="button"
                onClick={executeAction}
                disabled={actionLoading}
                className={`px-4 py-2 rounded-xl text-xs font-semibold text-white transition cursor-pointer disabled:opacity-50 flex items-center gap-1.5 shadow-xs ${
                  pendingConfirm.type === 'UNARCHIVE' || pendingConfirm.type === 'ACTIVATE'
                    ? 'bg-emerald-600 hover:bg-emerald-700'
                    : pendingConfirm.type === 'PAUSE' || pendingConfirm.type === 'SOFT_ARCHIVE'
                    ? 'bg-amber-600 hover:bg-amber-700'
                    : 'bg-zinc-900 hover:bg-zinc-800'
                }`}
              >
                {actionLoading && <RefreshCw className="w-3.5 h-3.5 animate-spin" />}
                <span>
                  {actionLoading
                    ? 'Processing…'
                    : pendingConfirm.type === 'SOFT_ARCHIVE'
                    ? 'Yes, Archive'
                    : pendingConfirm.type === 'UNARCHIVE'
                    ? 'Yes, Unarchive'
                    : pendingConfirm.type === 'PAUSE'
                    ? 'Yes, Pause'
                    : pendingConfirm.type === 'ACTIVATE'
                    ? 'Yes, Activate'
                    : 'Yes, Set Default'}
                </span>
              </button>
            </div>
          </div>
        </div>
      )}

      <ProjectNumberModal
        project={
          numberModalProject
            ? projects.find((x) => x.id === numberModalProject.id) || numberModalProject
            : null
        }
        mandatory={mandatoryNumberModal}
        cancelingCreate={cancelingCreateNumber}
        onCancelCreate={handleCancelCreateNumberSetup}
        onClose={() => {
          setNumberModalProject(null);
          setMandatoryNumberModal(false);
        }}
        onUpdated={async () => {
          await load();
          notifyListChanged();
        }}
      />
    </div>
  );
};
