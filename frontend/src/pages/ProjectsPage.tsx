import React, { useEffect, useState } from 'react';
import {
  Briefcase,
  Plus,
  Layers,
  PhoneCall,
  Users,
  CalendarCheck,
  Clock,
  Star,
  Archive,
  Pause,
  Play,
  Pencil,
  Check,
  X,
  AlertCircle,
  RefreshCw,
  ArrowRight,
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

  const authUser = getAuthUser();
  const canManageProjects = canUserManageProjects(authUser);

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
    setSaving(true);
    try {
      await api.updateProject(id, {
        name: editForm.name.trim(),
        description: editForm.description,
        location: editForm.location,
        receiving_phone_number: editForm.receiving_phone_number,
        website_url: editForm.website_url,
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

  const patchStatus = async (p: ProjectItem, status: string) => {
    try {
      await api.updateProject(p.id, { status } as any);
      await load();
      notifyListChanged();
    } catch (err: any) {
      setError(err?.message || 'Failed to update status');
    }
  };

  const makeDefault = async (p: ProjectItem) => {
    try {
      await api.updateProject(p.id, { is_default: true } as any);
      await load();
      notifyListChanged();
    } catch (err: any) {
      setError(err?.message || 'Failed to set default');
    }
  };

  const archive = async (p: ProjectItem) => {
    if (!window.confirm(`Archive "${p.name}"? Its history stays under All Projects.`)) return;
    try {
      await api.archiveProject(p.id);
      if (selected === p.id) choose(ALL_PROJECTS_ID);
      await load();
      notifyListChanged();
    } catch (err: any) {
      setError(err?.message || 'Failed to archive project');
    }
  };

  const totals = projects.reduce(
    (a, p) => ({
      leads: a.leads + (p.stats?.leads ?? 0),
      calls: a.calls + (p.stats?.calls ?? 0),
      appointments: a.appointments + (p.stats?.appointments ?? 0),
    }),
    { leads: 0, calls: 0, appointments: 0 }
  );

  return (
    <div className="space-y-6 pb-12">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 bg-white p-5 rounded-2xl border border-zinc-200/80 shadow-sm">
        <div>
          <h2 className="text-xl font-bold text-zinc-950 tracking-tight flex items-center gap-2">
            <Briefcase className="w-5 h-5 text-emerald-600" /> Projects
          </h2>
          <p className="text-xs text-zinc-600 mt-0.5">
            One login, many projects. Each project has its own leads, calls, appointments, forms and AI agent —
            billing stays at client level. Select a project to work inside it, or All Projects for the roll-up.
          </p>
        </div>
        <div className="flex items-center gap-2 shrink-0">
          <button
            onClick={load}
            className="flex items-center gap-1.5 text-xs text-zinc-600 px-3 py-2 rounded-lg border border-zinc-200 hover:bg-zinc-50"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${loading ? 'animate-spin' : ''}`} /> Refresh
          </button>
          {canManageProjects && (
            <button
              onClick={() => setShowCreate((v) => !v)}
              className="flex items-center gap-1.5 text-xs font-semibold text-white bg-zinc-900 px-3.5 py-2 rounded-lg hover:bg-zinc-800"
            >
              <Plus className="w-3.5 h-3.5" /> New project
            </button>
          )}
        </div>
      </div>

      {error && (
        <div className="px-3 py-2 rounded-xl bg-rose-50 border border-rose-200 text-rose-700 text-xs flex items-center gap-2">
          <AlertCircle className="w-3.5 h-3.5" /> {error}
        </div>
      )}

      {showCreate && (
        <form onSubmit={handleCreate} className="bg-white border border-zinc-200 rounded-2xl p-5 shadow-sm space-y-3">
          <div className="text-sm font-semibold text-zinc-900">Create project</div>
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
            <label className="text-[11px] text-zinc-500 flex items-center gap-2">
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

      {/* All-projects roll-up card */}
      <button
        type="button"
        onClick={() => choose(ALL_PROJECTS_ID)}
        className={`w-full text-left bg-white border rounded-2xl p-5 shadow-sm transition ${
          selected === ALL_PROJECTS_ID ? 'border-zinc-900 ring-1 ring-zinc-900' : 'border-zinc-200 hover:border-zinc-300'
        }`}
      >
        <div className="flex items-center justify-between gap-3">
          <div className="flex items-center gap-3">
            <span className="w-9 h-9 rounded-xl bg-zinc-900 text-white flex items-center justify-center"><Layers className="w-4 h-4" /></span>
            <div>
              <div className="text-sm font-semibold text-zinc-900">All Projects</div>
              <div className="text-[11px] text-zinc-500">Org-wide roll-up — every project combined</div>
            </div>
          </div>
          <div className="flex gap-4 text-center text-[11px] text-zinc-500">
            <span><b className="block text-sm text-zinc-900">{totals.leads}</b>Leads</span>
            <span><b className="block text-sm text-zinc-900">{totals.calls}</b>Calls</span>
            <span><b className="block text-sm text-zinc-900">{totals.appointments}</b>Appts</span>
          </div>
        </div>
      </button>

      {loading ? (
        <div className="py-16 text-center text-xs text-zinc-400">Loading projects…</div>
      ) : projects.length === 0 ? (
        <div className="py-16 text-center text-xs text-zinc-400 bg-white border border-dashed border-zinc-200 rounded-2xl">
          No projects yet. Create your first project above — existing data moves to the Default project automatically.
        </div>
      ) : (
        <div className="grid md:grid-cols-2 gap-4">
          {projects.map((p) => {
            const isActive = selected === p.id;
            const archived = p.status === 'ARCHIVED';
            return (
              <div key={p.id} className={`bg-white border rounded-2xl p-5 shadow-sm ${isActive ? 'border-emerald-600 ring-1 ring-emerald-600' : 'border-zinc-200'} ${archived ? 'opacity-60' : ''}`}>
                {editingId === p.id ? (
                  <div className="space-y-2">
                    <input value={editForm.name} onChange={(e) => setEditForm({ ...editForm, name: e.target.value })} className="px-3 py-2 rounded-lg border border-zinc-200 text-xs w-full" placeholder="Project name" />
                    <input value={editForm.location} onChange={(e) => setEditForm({ ...editForm, location: e.target.value })} className="px-3 py-2 rounded-lg border border-zinc-200 text-xs w-full" placeholder="Location" />
                    <input value={editForm.receiving_phone_number} onChange={(e) => setEditForm({ ...editForm, receiving_phone_number: e.target.value })} className="px-3 py-2 rounded-lg border border-zinc-200 text-xs w-full" placeholder="Receiving number (DID)" />
                    <input value={editForm.website_url} onChange={(e) => setEditForm({ ...editForm, website_url: e.target.value })} className="px-3 py-2 rounded-lg border border-zinc-200 text-xs w-full" placeholder="Website URL" />
                    <textarea value={editForm.description} onChange={(e) => setEditForm({ ...editForm, description: e.target.value })} rows={2} className="px-3 py-2 rounded-lg border border-zinc-200 text-xs w-full" placeholder="Description" />
                    <div className="flex gap-2 justify-end">
                      <button onClick={() => setEditingId(null)} className="text-xs px-3 py-1.5 rounded-lg border border-zinc-200 flex items-center gap-1"><X className="w-3 h-3" /> Cancel</button>
                      <button onClick={() => saveEdit(p.id)} disabled={saving} className="text-xs px-3 py-1.5 rounded-lg bg-zinc-900 text-white flex items-center gap-1 disabled:opacity-50"><Check className="w-3 h-3" /> Save</button>
                    </div>
                  </div>
                ) : (
                  <>
                    <div className="flex items-start justify-between gap-3">
                      <div className="flex items-center gap-3 min-w-0">
                        <span className="w-9 h-9 rounded-xl flex items-center justify-center text-white shrink-0" style={{ background: p.color || '#059669' }}>
                          <Briefcase className="w-4 h-4" />
                        </span>
                        <div className="min-w-0">
                          <div className="text-sm font-semibold text-zinc-900 truncate flex items-center gap-1.5">
                            {p.name}
                            {p.is_default && <Star className="w-3.5 h-3.5 text-amber-500 fill-amber-400" />}
                          </div>
                          <div className="text-[11px] text-zinc-500 truncate">
                            {p.code} · {p.status}{p.location ? ` · ${p.location}` : ''}
                          </div>
                        </div>
                      </div>
                      {isActive && <span className="text-[10px] font-semibold px-2 py-0.5 rounded-full bg-emerald-50 text-emerald-700 border border-emerald-200 shrink-0">Workspace</span>}
                    </div>

                    {p.description && <p className="text-[11px] text-zinc-500 mt-2 line-clamp-2">{p.description}</p>}

                    <div className="grid grid-cols-4 gap-2 mt-4 text-center">
                      {[
                        { icon: Users, label: 'Leads', v: p.stats?.leads ?? 0 },
                        { icon: PhoneCall, label: 'Calls', v: p.stats?.calls ?? 0 },
                        { icon: CalendarCheck, label: 'Appts', v: p.stats?.appointments ?? 0 },
                        { icon: Clock, label: 'Minutes', v: p.stats?.minutes ?? 0 },
                      ].map((s) => (
                        <div key={s.label} className="rounded-lg bg-zinc-50 border border-zinc-100 py-2">
                          <s.icon className="w-3.5 h-3.5 mx-auto text-zinc-400" />
                          <div className="text-sm font-semibold text-zinc-900">{s.v}</div>
                          <div className="text-[10px] text-zinc-400">{s.label}</div>
                        </div>
                      ))}
                    </div>

                    <div className="flex flex-wrap gap-1.5 mt-4">
                      <button onClick={() => { choose(p.id); onEnterWorkspace?.(); }} className="flex items-center gap-1 text-[11px] font-semibold px-2.5 py-1.5 rounded-lg bg-zinc-900 text-white hover:bg-zinc-800">
                        Open <ArrowRight className="w-3 h-3" />
                      </button>
                      {canManageProjects && (
                        <>
                          <button onClick={() => startEdit(p)} className="flex items-center gap-1 text-[11px] px-2.5 py-1.5 rounded-lg border border-zinc-200 hover:bg-zinc-50"><Pencil className="w-3 h-3" /> Edit</button>
                          {!p.is_default && (
                            <button onClick={() => makeDefault(p)} className="flex items-center gap-1 text-[11px] px-2.5 py-1.5 rounded-lg border border-zinc-200 hover:bg-zinc-50"><Star className="w-3 h-3" /> Default</button>
                          )}
                          {p.status === 'ACTIVE' ? (
                            <button onClick={() => patchStatus(p, 'PAUSED')} className="flex items-center gap-1 text-[11px] px-2.5 py-1.5 rounded-lg border border-zinc-200 hover:bg-zinc-50"><Pause className="w-3 h-3" /> Pause</button>
                          ) : !archived ? (
                            <button onClick={() => patchStatus(p, 'ACTIVE')} className="flex items-center gap-1 text-[11px] px-2.5 py-1.5 rounded-lg border border-zinc-200 hover:bg-zinc-50"><Play className="w-3 h-3" /> Activate</button>
                          ) : null}
                          {!p.is_default && !archived && (
                            <button onClick={() => archive(p)} className="flex items-center gap-1 text-[11px] px-2.5 py-1.5 rounded-lg border border-rose-200 text-rose-600 hover:bg-rose-50"><Archive className="w-3 h-3" /> Archive</button>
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
    </div>
  );
};
