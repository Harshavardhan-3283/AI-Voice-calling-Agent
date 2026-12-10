import React, { useEffect, useState } from 'react';
import {
  Briefcase,
  Plus,
  PhoneCall,
  Users,
  CalendarCheck,
  Clock,
  Star,
  ArchiveRestore,
  Trash2,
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

interface ProjectsPageProps {
  onEnterWorkspace?: () => void;
}

const emptyForm = {
  name: '',
  description: '',
  location: '',
  receiving_phone_number: '',
  website_url: '',
  color: '#059669',
};

export const ProjectsPage: React.FC<ProjectsPageProps> = ({ onEnterWorkspace }) => {
  const [projects, setProjects] = useState<ProjectItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [selected, setSelected] = useState<string>(() => getSelectedProjectId());
  const [showCreate, setShowCreate] = useState(false);
  const [form, setForm] = useState(emptyForm);
  const [saving, setSaving] = useState(false);
  const [editingId, setEditingId] = useState<string | null>(null);
  const [editForm, setEditForm] = useState(emptyForm);

  const [pendingConfirm, setPendingConfirm] = useState<{
    type: 'DELETE' | 'SOFT_ARCHIVE' | 'UNARCHIVE' | 'PAUSE' | 'ACTIVATE' | 'DEFAULT';
    project: ProjectItem;
  } | null>(null);
  const [actionLoading, setActionLoading] = useState(false);
  const [statusFilter, setStatusFilter] = useState<'ALL' | 'ACTIVE' | 'PAUSED' | 'ARCHIVED'>('ACTIVE');
  const [searchQuery, setSearchQuery] = useState('');

  const authUser = getAuthUser();
  const canManageProjects = canUserManageProjects(authUser);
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
      const created = await api.createProject({
        name: form.name.trim(),
        description: form.description.trim() || undefined,
        location: form.location.trim() || undefined,
        receiving_phone_number: form.receiving_phone_number.trim() || undefined,
        website_url: form.website_url.trim() || undefined,
        color: form.color,
      });
      setForm(emptyForm);
      setShowCreate(false);
      await load();
      notifyListChanged();
      choose(created.id);
    } catch (err: any) {
      setError(err?.message || 'Failed to create project');
    } finally {
      setSaving(false);
    }
  };

  useEffect(() => {
    if (!canCreate && showCreate) setShowCreate(false);
  }, [canCreate, showCreate]);

  const startEdit = (p: ProjectItem) => {
    setEditingId(p.id);
    setEditForm({
      name: p.name || '',
      description: p.description || '',
      location: p.location || '',
      receiving_phone_number: p.receiving_phone_number || '',
      website_url: p.website_url || '',
      color: p.color || '#059669',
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
        receiving_phone_number: editForm.receiving_phone_number.trim() || undefined,
        website_url: editForm.website_url.trim() || undefined,
        color: editForm.color,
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
      if (type === 'DELETE') {
        await api.archiveProject(p.id);
        if (selected === p.id) choose(ALL_PROJECTS_ID);
      } else if (type === 'SOFT_ARCHIVE') {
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
      const matchDesc = (p.description || '').toLowerCase().includes(q);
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

      {canCreate && showCreate && (
        <form onSubmit={handleCreate} className="bg-[#fdfaf7] border border-[#e6d8ce] rounded-3xl p-6 shadow-xs space-y-4">
          <div className="text-sm font-semibold text-[#111113]">Create project</div>
          <div className="grid sm:grid-cols-2 gap-3">
            <input required value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })}
              placeholder="Project name * (e.g. Skyline Towers, Kokapet)" className="px-3 py-2 rounded-lg border border-zinc-200 text-xs w-full" />
            <input value={form.location} onChange={(e) => setForm({ ...form, location: e.target.value })}
              placeholder="Location (optional)" className="px-3 py-2 rounded-lg border border-zinc-200 text-xs w-full" />
            <input value={form.receiving_phone_number} onChange={(e) => setForm({ ...form, receiving_phone_number: e.target.value })}
              placeholder="Receiving number for this project (optional DID)" className="px-3 py-2 rounded-lg border border-zinc-200 text-xs w-full" />
            <input value={form.website_url} onChange={(e) => setForm({ ...form, website_url: e.target.value })}
              placeholder="Website URL (optional)" className="px-3 py-2 rounded-lg border border-zinc-200 text-xs w-full" />
          </div>
          <textarea value={form.description} onChange={(e) => setForm({ ...form, description: e.target.value })}
            placeholder="Description — what this project sells / who the AI should talk about" rows={2}
            className="px-3 py-2 rounded-lg border border-zinc-200 text-xs w-full" />
          <div className="flex items-center gap-3">
            <label className="text-[11px] text-[#716a65] flex items-center gap-2">
              Colour <input type="color" value={form.color} onChange={(e) => setForm({ ...form, color: e.target.value })} className="w-8 h-7 rounded border border-zinc-200" />
            </label>
            <div className="flex-1" />
            <button type="button" onClick={() => setShowCreate(false)} className="text-xs px-3 py-2 rounded-lg border border-zinc-200">Cancel</button>
            <button disabled={saving} className="text-xs font-semibold px-4 py-2 rounded-lg bg-emerald-600 text-white hover:bg-emerald-500 disabled:opacity-50">
              {saving ? 'Creating…' : 'Create & open project'}
            </button>
          </div>
        </form>
      )}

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
              ? 'No archived projects found. When you archive a project, you can review and unarchive it here anytime.'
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
                        value={editForm.name}
                        onChange={(e) => setEditForm({ ...editForm, name: e.target.value })}
                        className="px-3 py-2 rounded-lg border border-zinc-200 text-xs w-full"
                        placeholder="Project name"
                      />
                      <input
                        value={editForm.location}
                        onChange={(e) => setEditForm({ ...editForm, location: e.target.value })}
                        className="px-3 py-2 rounded-lg border border-zinc-200 text-xs w-full"
                        placeholder="Location"
                      />
                      <input
                        value={editForm.receiving_phone_number}
                        onChange={(e) => setEditForm({ ...editForm, receiving_phone_number: e.target.value })}
                        className="px-3 py-2 rounded-lg border border-zinc-200 text-xs w-full"
                        placeholder="Receiving number (DID)"
                      />
                      <input
                        value={editForm.website_url}
                        onChange={(e) => setEditForm({ ...editForm, website_url: e.target.value })}
                        className="px-3 py-2 rounded-lg border border-zinc-200 text-xs w-full"
                        placeholder="Website URL"
                      />
                      <textarea
                        value={editForm.description}
                        onChange={(e) => setEditForm({ ...editForm, description: e.target.value })}
                        rows={2}
                        className="px-3 py-2 rounded-lg border border-zinc-200 text-xs w-full"
                        placeholder="Description"
                      />
                      <div className="flex items-center gap-2">
                        <label className="text-[11px] text-[#716a65] flex items-center gap-2">
                          Colour <input type="color" value={editForm.color} onChange={(e) => setEditForm({ ...editForm, color: e.target.value })} className="w-7 h-6 rounded border border-zinc-200" />
                        </label>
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
                          <span
                            className="w-9 h-9 rounded-xl flex items-center justify-center text-white shrink-0"
                            style={{ background: p.color || '#059669' }}
                          >
                            <Briefcase className="w-4 h-4" />
                          </span>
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

                      {p.description && (
                        <p className="text-[11px] text-[#716a65] mt-2 line-clamp-2">{p.description}</p>
                      )}

                      <div className="grid grid-cols-4 gap-2 mt-4 text-center">
                        {[
                          { icon: Users, label: 'Leads', v: p.stats?.leads ?? 0 },
                          { icon: PhoneCall, label: 'Calls', v: p.stats?.calls ?? 0 },
                          { icon: CalendarCheck, label: 'Appts', v: p.stats?.appointments ?? 0 },
                          {
                            icon: Clock,
                            label: 'Calling',
                            v: p.stats?.duration_label || '0m 00s',
                          },
                        ].map((s) => (
                          <div key={s.label} className="rounded-lg bg-zinc-50 border border-zinc-100 py-2">
                            <s.icon className="w-3.5 h-3.5 mx-auto text-zinc-400" />
                            <div className="text-sm font-semibold text-[#111113]">{s.v}</div>
                            <div className="text-[10px] text-zinc-400">{s.label}</div>
                          </div>
                        ))}
                      </div>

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
                              <>
                                <button
                                  type="button"
                                  onClick={() => setPendingConfirm({ type: 'SOFT_ARCHIVE', project: p })}
                                  className="flex items-center gap-1 text-[11px] px-2.5 py-1.5 rounded-lg border border-zinc-200 text-[#716a65] hover:bg-zinc-50 transition cursor-pointer"
                                  title="Archive project (can be restored later)"
                                >
                                  <Archive className="w-3 h-3" /> Archive
                                </button>
                                <button
                                  type="button"
                                  onClick={() => setPendingConfirm({ type: 'DELETE', project: p })}
                                  className="flex items-center gap-1 text-[11px] px-2.5 py-1.5 rounded-lg border border-rose-200 text-rose-600 hover:bg-rose-50 transition cursor-pointer"
                                  title="Permanently delete project"
                                >
                                  <Trash2 className="w-3 h-3" /> Delete
                                </button>
                              </>
                            )}
                            {!p.is_default && archived && (
                              <button
                                type="button"
                                onClick={() => setPendingConfirm({ type: 'DELETE', project: p })}
                                className="flex items-center gap-1 text-[11px] px-2.5 py-1.5 rounded-lg border border-rose-200 text-rose-600 hover:bg-rose-50 transition cursor-pointer"
                                title="Permanently delete archived project"
                              >
                                <Trash2 className="w-3 h-3" /> Delete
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
                  pendingConfirm.type === 'DELETE'
                    ? 'bg-rose-50 text-rose-600 border border-rose-200'
                    : pendingConfirm.type === 'UNARCHIVE' || pendingConfirm.type === 'ACTIVATE'
                    ? 'bg-emerald-50 text-emerald-600 border border-emerald-200'
                    : pendingConfirm.type === 'PAUSE' || pendingConfirm.type === 'SOFT_ARCHIVE'
                    ? 'bg-amber-50 text-amber-600 border border-amber-200'
                    : 'bg-zinc-100 text-[#111113] border border-zinc-200'
                }`}
              >
                {pendingConfirm.type === 'DELETE' && <Trash2 className="w-5 h-5" />}
                {pendingConfirm.type === 'SOFT_ARCHIVE' && <Archive className="w-5 h-5" />}
                {pendingConfirm.type === 'UNARCHIVE' && <ArchiveRestore className="w-5 h-5" />}
                {pendingConfirm.type === 'PAUSE' && <Pause className="w-5 h-5" />}
                {pendingConfirm.type === 'ACTIVATE' && <Play className="w-5 h-5" />}
                {pendingConfirm.type === 'DEFAULT' && <Star className="w-5 h-5 text-amber-500 fill-amber-400" />}
              </div>

              <div className="min-w-0 flex-1">
                <h3 className="text-base font-bold text-[#111113]">
                  {pendingConfirm.type === 'DELETE' && 'Delete Project'}
                  {pendingConfirm.type === 'SOFT_ARCHIVE' && 'Archive Project'}
                  {pendingConfirm.type === 'UNARCHIVE' && 'Unarchive Project'}
                  {pendingConfirm.type === 'PAUSE' && 'Pause Project'}
                  {pendingConfirm.type === 'ACTIVATE' && 'Activate Project'}
                  {pendingConfirm.type === 'DEFAULT' && 'Set as Default Project'}
                </h3>
                <p className="text-xs text-[#716a65] mt-1">
                  Are you sure you want to{' '}
                  <span className="font-semibold text-[#111113]">
                    {pendingConfirm.type === 'DELETE' && 'permanently delete'}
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
              {pendingConfirm.type === 'DELETE' && (
                <p>
                  This permanently deletes the project and its calls, uploads, and Training Room config. This action cannot be undone.
                </p>
              )}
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
                  The Default project acts as the primary fallback workspace for unassigned inbound calls and website inquiries. Set another project as the default before deleting this one.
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
                  pendingConfirm.type === 'DELETE'
                    ? 'bg-rose-600 hover:bg-rose-700'
                    : pendingConfirm.type === 'UNARCHIVE' || pendingConfirm.type === 'ACTIVATE'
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
                    : pendingConfirm.type === 'DELETE'
                    ? 'Yes, Delete'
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
    </div>
  );
};
