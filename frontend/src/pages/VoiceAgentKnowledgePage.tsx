import React, { useEffect, useState, useRef, useCallback } from 'react';
import {
  Building2,
  Sparkles,
  CheckCircle2,
  AlertTriangle,
  History,
  RotateCcw,
  Eye,
  Plus,
  Trash2,
  Save,
  Check,
  X,
  Layers,
  HelpCircle,
  Clock,
  ShieldAlert,
} from 'lucide-react';
import { api } from '../services/api';
import { validateTeluguFacts, LineValidation } from '../utils/factsValidator';

interface UnitType {
  name: string;
  size?: string;
  price?: string;
}

interface Project {
  id?: string;
  crm_project_id?: string;
  project_name_en: string;
  project_name_te?: string;
  location_en?: string;
  nearby_places_en?: string;
  unit_types?: UnitType[];
  price_text_en?: string;
  approvals_text_en?: string;
  possession_text_en?: string;
  amenities_en?: string;
  loan_text_en?: string;
  booking_amount_text_en?: string;
  maintenance_text_en?: string;
  parking_and_power_text_en?: string;
  extra_facts_en?: string[];
  is_default: boolean;
  facts_te?: string;
  english_lines?: string[];
  order_index?: number;
}

interface BusinessProfileData {
  business_name_en: string;
  business_name_te: string;
  about_en: string;
  service_areas: string;
  agent_name: string;
  call_goal: 'site_visit' | 'callback' | 'both';
  visit_hours_text: string;
  free_pickup_text: string;
  qualifying_questions_en: string[];
  never_say_en: string[];
  share_contact: boolean;
  sales_contact_name: string;
  sales_contact_phone: string;
}

export const VoiceAgentKnowledgePage: React.FC = () => {
  const [activeTab, setActiveTab] = useState<'business' | 'projects' | 'agent' | 'history'>('projects');
  const [loading, setLoading] = useState(true);
  const [canEdit, setCanEdit] = useState(true);

  // Profile and projects state
  const [profile, setProfile] = useState<BusinessProfileData>({
    business_name_en: '',
    business_name_te: '',
    about_en: '',
    service_areas: '',
    agent_name: 'మాయ',
    call_goal: 'both',
    visit_hours_text: '',
    free_pickup_text: '',
    qualifying_questions_en: [],
    never_say_en: [],
    share_contact: false,
    sales_contact_name: '',
    sales_contact_phone: '',
  });

  const [projects, setProjects] = useState<Project[]>([]);
  const [selectedProjectIndex, setSelectedProjectIndex] = useState(0);

  // Active published version info
  const [activeVersion, setActiveVersion] = useState<any>(null);
  const [historyList, setHistoryList] = useState<any[]>([]);

  // Generation & Publishing state
  const [generatingDraft, setGeneratingDraft] = useState(false);
  const [publishing, setPublishing] = useState(false);
  const [approvalConfirmed, setApprovalConfirmed] = useState(false);
  const [draftCost, setDraftCost] = useState<{ tokens: number; paise: number } | null>(null);
  const [statusMessage, setStatusMessage] = useState<{ type: 'ok' | 'err'; text: string } | null>(null);
  const [autosaveStatus, setAutosaveStatus] = useState<string>('Saved');

  // Preview modal
  const [showPreviewModal, setShowPreviewModal] = useState(false);
  const [previewFacts, setPreviewFacts] = useState<any>(null);

  const isDirtyRef = useRef(false);

  // Load profile and active version
  const loadProfile = async () => {
    try {
      setLoading(true);
      const res = await api.getBusinessProfile();
      if (res) {
        setCanEdit(res.can_edit !== false);
        if (res.profile) setProfile(res.profile);
        if (res.projects && res.projects.length > 0) {
          setProjects(res.projects);
        }
        if (res.active_version) {
          setActiveVersion(res.active_version);
        }
      }
      const hist = await api.getProfileVersionHistory();
      if (hist) setHistoryList(hist);
    } catch (err: any) {
      setStatusMessage({ type: 'err', text: err?.message || 'Failed to load profile' });
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadProfile();
  }, []);

  // Autosave working copy every 30 seconds
  const saveWorkingCopy = useCallback(async (quiet: boolean = true) => {
    if (!canEdit) return;
    try {
      if (!quiet) setAutosaveStatus('Saving...');
      await api.saveBusinessProfile({
        ...profile,
        projects,
      });
      setAutosaveStatus('All changes saved');
      isDirtyRef.current = false;
      if (!quiet) {
        setStatusMessage({ type: 'ok', text: 'Working copy saved successfully.' });
      }
    } catch (err: any) {
      setAutosaveStatus('Save failed');
      if (!quiet) {
        setStatusMessage({ type: 'err', text: err?.message || 'Save failed' });
      }
    }
  }, [canEdit, profile, projects]);

  useEffect(() => {
    const timer = setInterval(() => {
      if (isDirtyRef.current) {
        saveWorkingCopy(true);
      }
    }, 30000);
    return () => clearInterval(timer);
  }, [saveWorkingCopy]);

  const markDirty = () => {
    isDirtyRef.current = true;
    setAutosaveStatus('Unsaved changes');
  };

  // Selected project helpers
  const currentProject = projects[selectedProjectIndex] || projects[0];

  const updateCurrentProject = (patch: Partial<Project>) => {
    setProjects((prev) => {
      const next = [...prev];
      next[selectedProjectIndex] = { ...next[selectedProjectIndex], ...patch };
      return next;
    });
    markDirty();
  };

  const handleAddProject = () => {
    if (projects.length >= 20) return;
    const newProj: Project = {
      project_name_en: `New Project ${projects.length + 1}`,
      project_name_te: '',
      location_en: '',
      is_default: projects.length === 0,
      unit_types: [{ name: '2BHK', size: '', price: '' }],
      facts_te: '',
      english_lines: [],
    };
    setProjects((prev) => [...prev, newProj]);
    setSelectedProjectIndex(projects.length);
    markDirty();
  };

  const handleRemoveProject = (idx: number) => {
    if (projects.length <= 1) return;
    const next = projects.filter((_, i) => i !== idx);
    if (projects[idx].is_default && next.length > 0) {
      next[0].is_default = true;
    }
    setProjects(next);
    setSelectedProjectIndex(Math.max(0, idx - 1));
    markDirty();
  };

  const handleSetDefaultProject = (idx: number) => {
    setProjects((prev) =>
      prev.map((p, i) => ({
        ...p,
        is_default: i === idx,
      }))
    );
    markDirty();
  };

  // Validation
  const validationSummary = currentProject
    ? validateTeluguFacts(currentProject.facts_te || '', profile.share_contact)
    : { valid: false, lines: [], invalidLinesCount: 0, totalLines: 0, globalErrors: [] };

  const allProjectsValid =
    projects.length > 0 &&
    projects.every((p) => {
      const val = validateTeluguFacts(p.facts_te || '', profile.share_contact);
      return val.valid;
    });

  // Calculate English character count for current project
  const calculateEnglishCharCount = (p?: Project) => {
    if (!p) return 0;
    let total = (p.project_name_en || '').length + (p.location_en || '').length + (p.nearby_places_en || '').length;
    total += (p.price_text_en || '').length + (p.approvals_text_en || '').length + (p.possession_text_en || '').length;
    total += (p.amenities_en || '').length + (p.loan_text_en || '').length + (p.booking_amount_text_en || '').length;
    total += (p.maintenance_text_en || '').length + (p.parking_and_power_text_en || '').length;
    if (p.unit_types) {
      for (const u of p.unit_types) {
        total += (u.name || '').length + (u.size || '').length + (u.price || '').length;
      }
    }
    if (p.extra_facts_en) {
      for (const ef of p.extra_facts_en) {
        total += (ef || '').length;
      }
    }
    return total;
  };

  const englishCharCount = calculateEnglishCharCount(currentProject);

  // Actions
  const handleGenerateDraft = async () => {
    try {
      setGeneratingDraft(true);
      setStatusMessage(null);
      // Save current working copy first
      await api.saveBusinessProfile({ ...profile, projects });
      const res = await api.generateProfileDraft();
      if (res && res.projects) {
        setProjects((prev) =>
          prev.map((p) => {
            const match = res.projects.find((gp: any) => gp.crm_project_id === p.crm_project_id);
            if (match) {
              return {
                ...p,
                facts_te: match.facts_te,
                english_lines: match.english_lines,
                project_name_te: match.name_te || p.project_name_te,
              };
            }
            return p;
          })
        );
        if (res.company_name_te && !profile.business_name_te) {
          setProfile((pr) => ({ ...pr, business_name_te: res.company_name_te }));
        }
        if (res.cost) {
          setDraftCost({
            tokens: res.cost.total_tokens || 0,
            paise: res.cost.cost_paise || 0,
          });
        }
        setStatusMessage({ type: 'ok', text: 'Telugu knowledge draft generated successfully!' });
      }
    } catch (err: any) {
      setStatusMessage({ type: 'err', text: err?.message || 'Failed to generate draft' });
    } finally {
      setGeneratingDraft(false);
    }
  };

  const handlePublish = async () => {
    if (!approvalConfirmed) {
      setStatusMessage({ type: 'err', text: 'Please check the verification approval checkbox before publishing.' });
      return;
    }
    if (!allProjectsValid) {
      setStatusMessage({ type: 'err', text: 'All project facts must pass validation before publishing.' });
      return;
    }

    try {
      setPublishing(true);
      setStatusMessage(null);
      const res = await api.publishBusinessProfile(true);
      if (res && res.ok) {
        setActiveVersion({
          version: res.version,
          published_at: res.published_at,
          facts_hash: res.facts_hash,
          project_count: res.project_count,
        });
        setStatusMessage({
          type: 'ok',
          text: `Published version ${res.version} is now active for live AI calls!`,
        });
        setApprovalConfirmed(false);
        // Refresh history
        const hist = await api.getProfileVersionHistory();
        if (hist) setHistoryList(hist);
      }
    } catch (err: any) {
      setStatusMessage({ type: 'err', text: err?.message || 'Publishing failed. Please retry.' });
    } finally {
      setPublishing(false);
    }
  };

  const handleRollback = async (version: number) => {
    if (!window.confirm(`Are you sure you want to rollback to version ${version}? This will publish it as the newest version.`)) {
      return;
    }
    try {
      setPublishing(true);
      const res = await api.rollbackProfileVersion(version);
      if (res && res.ok) {
        setStatusMessage({ type: 'ok', text: `Rolled back successfully! Version ${res.new_version || res.version} is now active.` });
        await loadProfile();
      }
    } catch (err: any) {
      setStatusMessage({ type: 'err', text: err?.message || 'Rollback failed' });
    } finally {
      setPublishing(false);
    }
  };

  const handleOpenPreview = async () => {
    try {
      const res = await api.previewProfileKnowledge();
      setPreviewFacts(res);
      setShowPreviewModal(true);
    } catch (err: any) {
      setStatusMessage({ type: 'err', text: err?.message || 'Failed to load preview' });
    }
  };

  if (loading) {
    return (
      <div className="p-8 text-center text-zinc-400 text-xs flex flex-col items-center justify-center min-h-[400px] gap-2">
        <div className="w-6 h-6 border-2 border-zinc-900 border-t-transparent rounded-full animate-spin" />
        <span>Loading Voice Agent Knowledge & Profile...</span>
      </div>
    );
  }

  return (
    <div className="space-y-6 max-w-7xl mx-auto pb-12">
      {/* Top Banner & Header */}
      <div className="flex flex-col md:flex-row md:items-center justify-between gap-4">
        <div>
          <div className="flex items-center gap-2">
            <h1 className="text-xl font-bold text-[#111113] tracking-tight">Voice Agent Knowledge</h1>
            <span className="px-2 py-0.5 rounded-full bg-emerald-50 text-emerald-700 border border-emerald-200 text-[10px] font-semibold">
              Real Estate Telugu Pack
            </span>
          </div>
          <p className="text-xs text-[#716a65] mt-1">
            Configure your builder business and project facts. Approved knowledge is compiled into strict Telugu for Maya.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-3">
          <button
            onClick={handleOpenPreview}
            className="px-3.5 py-1.5 rounded-full border border-[#e6d8ce] bg-[#f4ebe3] hover:bg-[#ede0d5] text-[#111113] text-xs font-semibold transition flex items-center gap-1.5 shadow-2xs cursor-pointer"
            title="Preview prompt facts as spoken by AI"
          >
            <Eye className="w-3.5 h-3.5 text-[#716a65]" />
            <span>Preview Agent Facts</span>
          </button>

          {canEdit && (
            <button
              onClick={() => saveWorkingCopy(false)}
              className="px-3.5 py-1.5 rounded-xl bg-zinc-900 hover:bg-zinc-800 text-white text-xs font-medium transition flex items-center gap-1.5 shadow-sm"
              title="Save working copy"
            >
              <Save className="w-3.5 h-3.5 text-zinc-300" />
              <span>Save Changes</span>
            </button>
          )}
        </div>
      </div>

      {/* Active Version Status Bar */}
      <div className={`rounded-xl border p-4 flex flex-col sm:flex-row sm:items-center justify-between gap-3 text-xs ${
        activeVersion
          ? 'bg-emerald-50/60 border-emerald-200 text-emerald-950'
          : 'bg-amber-50/60 border-amber-200 text-amber-950'
      }`}>
        <div className="flex items-center gap-2.5">
          {activeVersion ? (
            <CheckCircle2 className="w-4 h-4 text-emerald-600 shrink-0" />
          ) : (
            <AlertTriangle className="w-4 h-4 text-amber-600 shrink-0" />
          )}
          <div>
            <span className="font-semibold">
              {activeVersion
                ? `Active Version: v${activeVersion.version}`
                : 'No Active Profile Version Published'}
            </span>
            {activeVersion && (
              <span className="text-[#716a65] ml-2">
                Published {new Date(activeVersion.published_at).toLocaleString('en-IN', { timeZone: 'Asia/Kolkata' })} IST
                {activeVersion.published_by ? ` by ${activeVersion.published_by}` : ''}
              </span>
            )}
            {!activeVersion && (
              <span className="text-amber-800 ml-1.5">
                (Outbound calls blocked until an approved profile is published)
              </span>
            )}
          </div>
        </div>

        <div className="flex items-center gap-3 text-[11px] text-[#716a65] font-mono">
          <span>Autosave: {autosaveStatus}</span>
          {activeVersion?.facts_hash && (
            <span title={`Facts SHA-256: ${activeVersion.facts_hash}`}>
              Hash: {activeVersion.facts_hash.slice(0, 8)}…
            </span>
          )}
        </div>
      </div>

      {/* Status Alert */}
      {statusMessage && (
        <div className={`p-3.5 rounded-xl text-xs flex items-center justify-between gap-2 border ${
          statusMessage.type === 'ok'
            ? 'bg-emerald-50 border-emerald-200 text-emerald-900'
            : 'bg-rose-50 border-rose-200 text-rose-900'
        }`}>
          <span>{statusMessage.text}</span>
          <button onClick={() => setStatusMessage(null)} className="p-1 hover:opacity-75">
            <X className="w-3.5 h-3.5" />
          </button>
        </div>
      )}

      {/* Navigation Tabs */}
      <div className="flex border-b border-[#e6d8ce] gap-1 overflow-x-auto text-xs font-medium">
        <button
          onClick={() => setActiveTab('projects')}
          className={`px-4 py-2.5 border-b-2 flex items-center gap-2 whitespace-nowrap transition ${
            activeTab === 'projects'
              ? 'border-zinc-900 text-[#111113] font-semibold'
              : 'border-transparent text-[#716a65] hover:text-zinc-800'
          }`}
        >
          <Layers className="w-3.5 h-3.5" />
          <span>Projects ({projects.length})</span>
        </button>

        <button
          onClick={() => setActiveTab('business')}
          className={`px-4 py-2.5 border-b-2 flex items-center gap-2 whitespace-nowrap transition ${
            activeTab === 'business'
              ? 'border-zinc-900 text-[#111113] font-semibold'
              : 'border-transparent text-[#716a65] hover:text-zinc-800'
          }`}
        >
          <Building2 className="w-3.5 h-3.5" />
          <span>Business Details</span>
        </button>

        <button
          onClick={() => setActiveTab('agent')}
          className={`px-4 py-2.5 border-b-2 flex items-center gap-2 whitespace-nowrap transition ${
            activeTab === 'agent'
              ? 'border-zinc-900 text-[#111113] font-semibold'
              : 'border-transparent text-[#716a65] hover:text-zinc-800'
          }`}
        >
          <Sparkles className="w-3.5 h-3.5" />
          <span>Agent Behavior</span>
        </button>

        <button
          onClick={() => setActiveTab('history')}
          className={`px-4 py-2.5 border-b-2 flex items-center gap-2 whitespace-nowrap transition ${
            activeTab === 'history'
              ? 'border-zinc-900 text-[#111113] font-semibold'
              : 'border-transparent text-[#716a65] hover:text-zinc-800'
          }`}
        >
          <History className="w-3.5 h-3.5" />
          <span>Version History ({historyList.length})</span>
        </button>
      </div>

      {/* TAB 1: PROJECTS */}
      {activeTab === 'projects' && (
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
          {/* Projects List Selector (Left) */}
          <div className="lg:col-span-3 space-y-3">
            <div className="flex items-center justify-between text-xs">
              <span className="font-semibold text-[#111113]">Project List</span>
              {canEdit && projects.length < 20 && (
                <button
                  onClick={handleAddProject}
                  className="px-2 py-1 rounded-lg bg-zinc-100 hover:bg-zinc-200 text-zinc-800 text-[11px] font-medium flex items-center gap-1 transition"
                >
                  <Plus className="w-3 h-3" />
                  <span>Add Project</span>
                </button>
              )}
            </div>

            <div className="space-y-1.5">
              {projects.map((proj, idx) => {
                const isSelected = idx === selectedProjectIndex;
                const projValidation = validateTeluguFacts(proj.facts_te || '', profile.share_contact);
                return (
                  <div
                    key={idx}
                    onClick={() => setSelectedProjectIndex(idx)}
                    className={`p-3 rounded-xl border text-xs cursor-pointer transition flex items-center justify-between ${
                      isSelected
                        ? 'bg-zinc-900 text-white border-zinc-900 shadow-sm'
                        : 'bg-white text-zinc-800 border-zinc-200 hover:border-zinc-300'
                    }`}
                  >
                    <div className="min-w-0 pr-2">
                      <div className="font-medium truncate flex items-center gap-1.5">
                        <span>{proj.project_name_en || 'Untitled Project'}</span>
                        {proj.is_default && (
                          <span className={`text-[9px] px-1.5 py-0.2 rounded font-semibold ${
                            isSelected ? 'bg-zinc-800 text-zinc-300' : 'bg-emerald-50 text-emerald-700 border border-emerald-200'
                          }`}>
                            Default
                          </span>
                        )}
                      </div>
                      <div className={`text-[10px] truncate ${isSelected ? 'text-zinc-400' : 'text-[#716a65]'}`}>
                        {proj.project_name_te || proj.location_en || 'Telugu name pending'}
                      </div>
                    </div>

                    <div className="shrink-0 flex items-center gap-1">
                      {projValidation.valid ? (
                        <span title="Valid facts pack">
                          <CheckCircle2 className="w-3.5 h-3.5 text-emerald-400" />
                        </span>
                      ) : (
                        <span title="Validation errors">
                          <AlertTriangle className="w-3.5 h-3.5 text-amber-400" />
                        </span>
                      )}
                    </div>
                  </div>
                );
              })}
            </div>
          </div>

          {/* Project Details & Telugu Pack Editor (Right) */}
          <div className="lg:col-span-9 space-y-6">
            {currentProject && (
              <div className="space-y-6">
                {/* Project Metadata Card */}
                <div className="bg-[#fdfaf7] rounded-3xl border border-[#e6d8ce] p-6 space-y-4 shadow-xs">
                  <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 border-b border-[#ede0d5] pb-3">
                    <div className="flex items-center gap-2">
                      <h3 className="text-sm font-bold text-[#111113]">
                        {currentProject.project_name_en || 'Project Details'}
                      </h3>
                      {currentProject.is_default ? (
                        <span className="px-2 py-0.5 rounded-full bg-emerald-50 text-emerald-700 border border-emerald-200 text-[10px] font-semibold">
                          Default Project
                        </span>
                      ) : (
                        canEdit && (
                          <button
                            onClick={() => handleSetDefaultProject(selectedProjectIndex)}
                            className="text-[11px] text-[#716a65] hover:text-zinc-800 underline"
                          >
                            Set as Default
                          </button>
                        )
                      )}
                    </div>

                    <div className="flex items-center gap-2 text-xs">
                      <span className={`font-mono text-[11px] ${englishCharCount > 6000 ? 'text-rose-600 font-bold' : 'text-zinc-400'}`}>
                        English Source: {englishCharCount} / 6000 chars
                      </span>
                      {canEdit && projects.length > 1 && (
                        <button
                          onClick={() => handleRemoveProject(selectedProjectIndex)}
                          className="p-1.5 text-zinc-400 hover:text-rose-600 transition rounded"
                          title="Delete this project"
                        >
                          <Trash2 className="w-3.5 h-3.5" />
                        </button>
                      )}
                    </div>
                  </div>

                  {/* Form fields grid */}
                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-4 text-xs">
                    <div>
                      <label className="block text-[11px] font-semibold text-[#111113] mb-1">
                        Project Name (English) *
                      </label>
                      <input
                        type="text"
                        disabled={!canEdit}
                        value={currentProject.project_name_en || ''}
                        onChange={(e) => updateCurrentProject({ project_name_en: e.target.value })}
                        className="w-full px-3 py-2 rounded-xl border border-zinc-200 focus:outline-none focus:ring-1 focus:ring-zinc-900"
                        placeholder="e.g. Vennela Heights"
                      />
                    </div>

                    <div>
                      <label className="block text-[11px] font-semibold text-[#111113] mb-1">
                        Project Name (Telugu Script)
                      </label>
                      <input
                        type="text"
                        disabled={!canEdit}
                        value={currentProject.project_name_te || ''}
                        onChange={(e) => updateCurrentProject({ project_name_te: e.target.value })}
                        className="w-full px-3 py-2 rounded-xl border border-zinc-200 focus:outline-none focus:ring-1 focus:ring-zinc-900"
                        placeholder="e.g. వెన్నెల హైట్స్"
                      />
                    </div>

                    <div>
                      <label className="block text-[11px] font-semibold text-[#111113] mb-1">
                        Location (English) *
                      </label>
                      <input
                        type="text"
                        disabled={!canEdit}
                        value={currentProject.location_en || ''}
                        onChange={(e) => updateCurrentProject({ location_en: e.target.value })}
                        className="w-full px-3 py-2 rounded-xl border border-zinc-200 focus:outline-none focus:ring-1 focus:ring-zinc-900"
                        placeholder="e.g. Tellapur - Usman Nagar Main Road"
                      />
                    </div>

                    <div>
                      <label className="block text-[11px] font-semibold text-[#111113] mb-1">
                        Nearby Places / Landmarks
                      </label>
                      <input
                        type="text"
                        disabled={!canEdit}
                        value={currentProject.nearby_places_en || ''}
                        onChange={(e) => updateCurrentProject({ nearby_places_en: e.target.value })}
                        className="w-full px-3 py-2 rounded-xl border border-zinc-200 focus:outline-none focus:ring-1 focus:ring-zinc-900"
                        placeholder="e.g. Oakridge School 4km, Financial District 20 mins"
                      />
                    </div>

                    <div>
                      <label className="block text-[11px] font-semibold text-[#111113] mb-1">
                        Price Range (English)
                      </label>
                      <input
                        type="text"
                        disabled={!canEdit}
                        value={currentProject.price_text_en || ''}
                        onChange={(e) => updateCurrentProject({ price_text_en: e.target.value })}
                        className="w-full px-3 py-2 rounded-xl border border-zinc-200 focus:outline-none focus:ring-1 focus:ring-zinc-900"
                        placeholder="e.g. ₹95 Lakhs to ₹1.55 Crores (or Price on Request)"
                      />
                    </div>

                    <div>
                      <label className="block text-[11px] font-semibold text-[#111113] mb-1">
                        Approvals & Registration
                      </label>
                      <input
                        type="text"
                        disabled={!canEdit}
                        value={currentProject.approvals_text_en || ''}
                        onChange={(e) => updateCurrentProject({ approvals_text_en: e.target.value })}
                        className="w-full px-3 py-2 rounded-xl border border-zinc-200 focus:outline-none focus:ring-1 focus:ring-zinc-900"
                        placeholder="e.g. HMDA Approved & Telangana RERA Registered"
                      />
                    </div>

                    <div>
                      <label className="block text-[11px] font-semibold text-[#111113] mb-1">
                        Possession Timeline
                      </label>
                      <input
                        type="text"
                        disabled={!canEdit}
                        value={currentProject.possession_text_en || ''}
                        onChange={(e) => updateCurrentProject({ possession_text_en: e.target.value })}
                        className="w-full px-3 py-2 rounded-xl border border-zinc-200 focus:outline-none focus:ring-1 focus:ring-zinc-900"
                        placeholder="e.g. December 2028 (Under Construction)"
                      />
                    </div>

                    <div>
                      <label className="block text-[11px] font-semibold text-[#111113] mb-1">
                        Booking Token & Payment Terms
                      </label>
                      <input
                        type="text"
                        disabled={!canEdit}
                        value={currentProject.booking_amount_text_en || ''}
                        onChange={(e) => updateCurrentProject({ booking_amount_text_en: e.target.value })}
                        className="w-full px-3 py-2 rounded-xl border border-zinc-200 focus:outline-none focus:ring-1 focus:ring-zinc-900"
                        placeholder="e.g. ₹5 Lakhs booking token, construction linked"
                      />
                    </div>

                    <div className="sm:col-span-2">
                      <label className="block text-[11px] font-semibold text-[#111113] mb-1">
                        Amenities & Clubhouse
                      </label>
                      <input
                        type="text"
                        disabled={!canEdit}
                        value={currentProject.amenities_en || ''}
                        onChange={(e) => updateCurrentProject({ amenities_en: e.target.value })}
                        className="w-full px-3 py-2 rounded-xl border border-zinc-200 focus:outline-none focus:ring-1 focus:ring-zinc-900"
                        placeholder="e.g. 40,000 sq.ft Clubhouse, Swimming Pool, Gym, Play Area"
                      />
                    </div>

                    <div className="sm:col-span-2">
                      <label className="block text-[11px] font-semibold text-[#111113] mb-1">
                        Bank Loans & Parking Info
                      </label>
                      <input
                        type="text"
                        disabled={!canEdit}
                        value={currentProject.loan_text_en || ''}
                        onChange={(e) => updateCurrentProject({ loan_text_en: e.target.value })}
                        className="w-full px-3 py-2 rounded-xl border border-zinc-200 focus:outline-none focus:ring-1 focus:ring-zinc-900"
                        placeholder="e.g. Approved by SBI, HDFC, ICICI (80% loan). 100% power backup."
                      />
                    </div>
                  </div>
                </div>

                {/* Telugu Knowledge Pack Draft Generator & Line-by-Line Review */}
                <div className="bg-[#fdfaf7] rounded-3xl border border-[#e6d8ce] p-6 space-y-4 shadow-xs">
                  <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 border-b border-[#ede0d5] pb-3">
                    <div>
                      <h3 className="text-sm font-bold text-[#111113] flex items-center gap-2">
                        <Sparkles className="w-4 h-4 text-emerald-600" />
                        Approved Telugu Facts Pack (Prompt Lines)
                      </h3>
                      <p className="text-[11px] text-[#716a65] mt-0.5">
                        These numbered lines form the exact reference data &lt;&lt;&lt;FACTS Maya uses during live calls.
                      </p>
                    </div>

                    <div className="flex items-center gap-3">
                      {draftCost && (
                        <span className="text-[10px] font-mono bg-zinc-50 border border-zinc-200 px-2 py-1 rounded text-[#716a65]">
                          Gen Cost: {draftCost.paise}p ({draftCost.tokens} tokens)
                        </span>
                      )}

                      {canEdit && (
                        <button
                          onClick={handleGenerateDraft}
                          disabled={generatingDraft}
                          className="px-3 py-1.5 rounded-xl bg-emerald-600 hover:bg-emerald-700 text-white text-xs font-medium transition flex items-center gap-1.5 shadow-sm disabled:opacity-50"
                        >
                          {generatingDraft ? (
                            <>
                              <div className="w-3 h-3 border-2 border-white border-t-transparent rounded-full animate-spin" />
                              <span>Generating Telugu Draft…</span>
                            </>
                          ) : (
                            <>
                              <Sparkles className="w-3.5 h-3.5 text-white" />
                              <span>Generate Telugu Draft</span>
                            </>
                          )}
                        </button>
                      )}
                    </div>
                  </div>

                  {/* Facts Textarea & Live Line-level Validation */}
                  <div className="space-y-3">
                    <div className="flex items-center justify-between text-xs">
                      <span className="font-semibold text-[#111113]">Telugu Facts Editor</span>
                      <span className={`text-[11px] font-mono ${validationSummary.valid ? 'text-emerald-700' : 'text-amber-700 font-semibold'}`}>
                        {validationSummary.lines.length} / 30 lines • {validationSummary.invalidLinesCount} invalid
                      </span>
                    </div>

                    <textarea
                      rows={10}
                      disabled={!canEdit}
                      value={currentProject.facts_te || ''}
                      onChange={(e) => updateCurrentProject({ facts_te: e.target.value })}
                      placeholder="1. వెన్నెల హైట్స్ తెల్లాపూర్ మెయిన్ రోడ్డులో ఉంది..."
                      className="w-full px-3.5 py-3 rounded-xl border border-zinc-200 font-sans text-xs focus:outline-none focus:ring-1 focus:ring-zinc-900 leading-relaxed"
                    />

                    {/* Line-by-Line Live Validation Inspector */}
                    {validationSummary.lines.length > 0 && (
                      <div className="border border-zinc-200 rounded-xl overflow-hidden bg-zinc-50/50">
                        <div className="px-3.5 py-2 bg-zinc-100 border-b border-[#e6d8ce] text-[11px] font-semibold text-[#111113] flex justify-between">
                          <span>Line-by-Line Verification Status</span>
                          <span>{validationSummary.valid ? 'All Lines Valid (Ready to Publish)' : 'Issues Found'}</span>
                        </div>
                        <div className="divide-y divide-zinc-200/60 max-h-60 overflow-y-auto text-xs">
                          {validationSummary.lines.map((lv: LineValidation, idx: number) => (
                            <div key={idx} className="p-2.5 flex items-start justify-between gap-3 bg-white">
                              <div className="min-w-0 space-y-0.5">
                                <div className="text-zinc-800 font-medium break-words leading-snug">
                                  {lv.text}
                                </div>
                                {lv.error && (
                                  <div className="text-[11px] text-rose-600 font-medium flex items-center gap-1">
                                    <AlertTriangle className="w-3 h-3 shrink-0" />
                                    <span>{lv.error}</span>
                                  </div>
                                )}
                              </div>
                              <div className="shrink-0 mt-0.5">
                                {lv.valid ? (
                                  <span className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded bg-emerald-50 text-emerald-800 border border-emerald-200 text-[10px] font-semibold">
                                    <Check className="w-3 h-3 text-emerald-600" />
                                    Valid
                                  </span>
                                ) : (
                                  <span className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded bg-rose-50 text-rose-800 border border-rose-200 text-[10px] font-semibold">
                                    <X className="w-3 h-3 text-rose-600" />
                                    Invalid
                                  </span>
                                )}
                              </div>
                            </div>
                          ))}
                        </div>
                      </div>
                    )}
                  </div>

                  {/* Publish & Approval Action Box */}
                  {canEdit && (
                    <div className="mt-4 pt-4 border-t border-zinc-100 flex flex-col sm:flex-row sm:items-center justify-between gap-4 bg-zinc-50/80 p-4 rounded-xl border border-zinc-200/80">
                      <label className="flex items-start gap-2.5 cursor-pointer text-xs text-[#111113] select-none">
                        <input
                          type="checkbox"
                          checked={approvalConfirmed}
                          onChange={(e) => setApprovalConfirmed(e.target.checked)}
                          className="mt-0.5 w-4 h-4 rounded text-[#111113] border-zinc-300 focus:ring-0"
                        />
                        <span>
                          I have verified the Telugu text and approve it for live calls.
                          <span className="block text-[11px] text-[#716a65]">
                            Publishing will update active version on the voice platform.
                          </span>
                        </span>
                      </label>

                      <button
                        onClick={handlePublish}
                        disabled={publishing || !approvalConfirmed || !allProjectsValid}
                        className="px-5 py-2.5 rounded-xl bg-zinc-900 hover:bg-zinc-800 text-white text-xs font-semibold transition shrink-0 disabled:opacity-40 disabled:cursor-not-allowed shadow-sm flex items-center gap-2"
                      >
                        {publishing ? (
                          <>
                            <div className="w-3 h-3 border-2 border-white border-t-transparent rounded-full animate-spin" />
                            <span>Publishing Version…</span>
                          </>
                        ) : (
                          <>
                            <CheckCircle2 className="w-4 h-4 text-emerald-400" />
                            <span>Approve & Publish Active Version</span>
                          </>
                        )}
                      </button>
                    </div>
                  )}
                </div>
              </div>
            )}
          </div>
        </div>
      )}

      {/* TAB 2: BUSINESS DETAILS */}
      {activeTab === 'business' && (
        <div className="bg-[#fdfaf7] rounded-3xl border border-[#e6d8ce] p-6 space-y-6 shadow-xs">
          <div className="border-b border-[#ede0d5] pb-3">
            <h3 className="text-sm font-bold text-[#111113]">Organization & Sales Contact</h3>
            <p className="text-[11px] text-[#716a65] mt-0.5">
              General details about the builder organization.
            </p>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4 text-xs">
            <div>
              <label className="block text-[11px] font-semibold text-[#111113] mb-1">
                Business Name (English) *
              </label>
              <input
                type="text"
                disabled={!canEdit}
                value={profile.business_name_en || ''}
                onChange={(e) => {
                  setProfile({ ...profile, business_name_en: e.target.value });
                  markDirty();
                }}
                className="w-full px-3 py-2 rounded-xl border border-zinc-200 focus:outline-none focus:ring-1 focus:ring-zinc-900"
                placeholder="e.g. Aarunya Developers"
              />
            </div>

            <div>
              <label className="block text-[11px] font-semibold text-[#111113] mb-1">
                Business Name (Telugu Script)
              </label>
              <input
                type="text"
                disabled={!canEdit}
                value={profile.business_name_te || ''}
                onChange={(e) => {
                  setProfile({ ...profile, business_name_te: e.target.value });
                  markDirty();
                }}
                className="w-full px-3 py-2 rounded-xl border border-zinc-200 focus:outline-none focus:ring-1 focus:ring-zinc-900"
                placeholder="e.g. ఆరుణ్య డెవలపర్స్"
              />
            </div>

            <div className="sm:col-span-2">
              <div className="flex justify-between items-center mb-1">
                <label className="text-[11px] font-semibold text-[#111113]">About the Builder</label>
                <span className="text-[10px] text-zinc-400 font-mono">{(profile.about_en || '').length} / 1000 chars</span>
              </div>
              <textarea
                rows={3}
                disabled={!canEdit}
                value={profile.about_en || ''}
                onChange={(e) => {
                  setProfile({ ...profile, about_en: e.target.value });
                  markDirty();
                }}
                className="w-full px-3 py-2 rounded-xl border border-zinc-200 focus:outline-none focus:ring-1 focus:ring-zinc-900"
                placeholder="Brief summary of the developer's track record and quality standards..."
              />
            </div>

            <div>
              <label className="block text-[11px] font-semibold text-[#111113] mb-1">
                Service Areas / Cities
              </label>
              <input
                type="text"
                disabled={!canEdit}
                value={profile.service_areas || ''}
                onChange={(e) => {
                  setProfile({ ...profile, service_areas: e.target.value });
                  markDirty();
                }}
                className="w-full px-3 py-2 rounded-xl border border-zinc-200 focus:outline-none focus:ring-1 focus:ring-zinc-900"
                placeholder="e.g. Hyderabad, Gachibowli, Tellapur"
              />
            </div>

            <div>
              <label className="block text-[11px] font-semibold text-[#111113] mb-1">
                Site Visit Hours Text
              </label>
              <input
                type="text"
                disabled={!canEdit}
                value={profile.visit_hours_text || ''}
                onChange={(e) => {
                  setProfile({ ...profile, visit_hours_text: e.target.value });
                  markDirty();
                }}
                className="w-full px-3 py-2 rounded-xl border border-zinc-200 focus:outline-none focus:ring-1 focus:ring-zinc-900"
                placeholder="e.g. ప్రతిరోజూ ఉదయం 10 నుంచి సాయంత్రం 6 వరకు"
              />
            </div>

            <div>
              <label className="block text-[11px] font-semibold text-[#111113] mb-1">
                Free Pickup Slogan / Text
              </label>
              <input
                type="text"
                disabled={!canEdit}
                value={profile.free_pickup_text || ''}
                onChange={(e) => {
                  setProfile({ ...profile, free_pickup_text: e.target.value });
                  markDirty();
                }}
                className="w-full px-3 py-2 rounded-xl border border-zinc-200 focus:outline-none focus:ring-1 focus:ring-zinc-900"
                placeholder="e.g. 10 కి.మీ వరకు ఉచిత పికప్ సదుపాయం ఉంది"
              />
            </div>

            <div className="sm:col-span-2 pt-2 border-t border-zinc-100">
              <label className="flex items-center gap-2 cursor-pointer text-xs font-semibold text-zinc-800 mb-3 select-none">
                <input
                  type="checkbox"
                  disabled={!canEdit}
                  checked={profile.share_contact}
                  onChange={(e) => {
                    setProfile({ ...profile, share_contact: e.target.checked });
                    markDirty();
                  }}
                  className="rounded text-[#111113]"
                />
                <span>Allow Maya to share direct sales team contact over the phone</span>
              </label>

              {profile.share_contact && (
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-4 bg-zinc-50 p-4 rounded-xl border border-zinc-200">
                  <div>
                    <label className="block text-[11px] font-semibold text-[#111113] mb-1">
                      Sales Contact Person Name
                    </label>
                    <input
                      type="text"
                      disabled={!canEdit}
                      value={profile.sales_contact_name || ''}
                      onChange={(e) => {
                        setProfile({ ...profile, sales_contact_name: e.target.value });
                        markDirty();
                      }}
                      className="w-full px-3 py-2 rounded-xl border border-zinc-200 bg-white"
                      placeholder="e.g. రాజు గారు (సేల్స్ మేనేజర్)"
                    />
                  </div>

                  <div>
                    <label className="block text-[11px] font-semibold text-[#111113] mb-1">
                      Sales Contact Phone Number
                    </label>
                    <input
                      type="text"
                      disabled={!canEdit}
                      value={profile.sales_contact_phone || ''}
                      onChange={(e) => {
                        setProfile({ ...profile, sales_contact_phone: e.target.value });
                        markDirty();
                      }}
                      className="w-full px-3 py-2 rounded-xl border border-zinc-200 bg-white"
                      placeholder="e.g. +91 98765 43210"
                    />
                  </div>
                </div>
              )}
            </div>
          </div>
        </div>
      )}

      {/* TAB 3: AGENT BEHAVIOR */}
      {activeTab === 'agent' && (
        <div className="bg-[#fdfaf7] rounded-3xl border border-[#e6d8ce] p-6 space-y-6 shadow-xs">
          <div className="border-b border-[#ede0d5] pb-3">
            <h3 className="text-sm font-bold text-[#111113]">Agent Persona & Conversation Goals</h3>
            <p className="text-[11px] text-[#716a65] mt-0.5">
              Fine-tune Maya's conversation steering and guardrails.
            </p>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4 text-xs">
            <div>
              <label className="block text-[11px] font-semibold text-[#111113] mb-1">
                AI Agent Name
              </label>
              <input
                type="text"
                disabled={!canEdit}
                value={profile.agent_name || 'మాయ'}
                onChange={(e) => {
                  setProfile({ ...profile, agent_name: e.target.value });
                  markDirty();
                }}
                className="w-full px-3 py-2 rounded-xl border border-zinc-200 focus:outline-none focus:ring-1 focus:ring-zinc-900"
                placeholder="మాయ"
              />
            </div>

            <div>
              <label className="block text-[11px] font-semibold text-[#111113] mb-1">
                Primary Call Goal
              </label>
              <select
                disabled={!canEdit}
                value={profile.call_goal || 'both'}
                onChange={(e) => {
                  setProfile({ ...profile, call_goal: e.target.value as any });
                  markDirty();
                }}
                className="w-full px-3 py-2 rounded-xl border border-zinc-200 focus:outline-none focus:ring-1 focus:ring-zinc-900 bg-white"
              >
                <option value="both">Both (Site Visit & Sales Callback)</option>
                <option value="site_visit">Site Visit First (Invite directly to model flat)</option>
                <option value="callback">Callback First (Schedule phone consultation)</option>
              </select>
            </div>

            <div className="sm:col-span-2 space-y-2">
              <label className="block text-[11px] font-semibold text-[#111113]">
                Qualifying Questions (At most 5, Maya asks naturally one at a time)
              </label>
              <textarea
                rows={3}
                disabled={!canEdit}
                value={(profile.qualifying_questions_en || []).join('\n')}
                onChange={(e) => {
                  setProfile({
                    ...profile,
                    qualifying_questions_en: e.target.value.split('\n').filter((l) => l.trim().length > 0).slice(0, 5),
                  });
                  markDirty();
                }}
                placeholder="Are you looking for a 2BHK or 3BHK flat?&#10;What is your planned budget range?&#10;When are you planning to purchase?"
                className="w-full px-3 py-2 rounded-xl border border-zinc-200 font-mono text-xs focus:outline-none focus:ring-1 focus:ring-zinc-900"
              />
            </div>

            <div className="sm:col-span-2 space-y-2">
              <label className="block text-[11px] font-semibold text-[#111113] flex items-center gap-1.5">
                <ShieldAlert className="w-3.5 h-3.5 text-rose-600" />
                <span>Strictly Forbidden Topics / Never-Say Rules (At most 20)</span>
              </label>
              <textarea
                rows={3}
                disabled={!canEdit}
                value={(profile.never_say_en || []).join('\n')}
                onChange={(e) => {
                  setProfile({
                    ...profile,
                    never_say_en: e.target.value.split('\n').filter((l) => l.trim().length > 0).slice(0, 20),
                  });
                  markDirty();
                }}
                placeholder="Never promise custom structural modifications&#10;Never quote unofficial discount percentages&#10;Never negotiate prices directly over AI call"
                className="w-full px-3 py-2 rounded-xl border border-zinc-200 font-mono text-xs focus:outline-none focus:ring-1 focus:ring-zinc-900"
              />
            </div>
          </div>
        </div>
      )}

      {/* TAB 4: VERSION HISTORY */}
      {activeTab === 'history' && (
        <div className="bg-[#fdfaf7] rounded-3xl border border-[#e6d8ce] p-6 space-y-4 shadow-xs">
          <div className="border-b border-[#ede0d5] pb-3 flex items-center justify-between">
            <div>
              <h3 className="text-sm font-bold text-[#111113]">Published Version History</h3>
              <p className="text-[11px] text-[#716a65] mt-0.5">
                Each approved version is permanently preserved and frozen for ongoing calls.
              </p>
            </div>
          </div>

          {historyList.length === 0 ? (
            <p className="text-xs text-zinc-400 py-6 text-center">No version published yet.</p>
          ) : (
            <div className="border border-zinc-200 rounded-xl overflow-hidden text-xs">
              <table className="w-full text-left">
                <thead className="bg-zinc-50 border-b border-[#e6d8ce] text-[#716a65] font-semibold text-[11px]">
                  <tr>
                    <th className="py-2.5 px-3">Version</th>
                    <th className="py-2.5 px-3">Published At</th>
                    <th className="py-2.5 px-3">Approved By</th>
                    <th className="py-2.5 px-3">Projects</th>
                    <th className="py-2.5 px-3">Status</th>
                    {canEdit && <th className="py-2.5 px-3 text-right">Actions</th>}
                  </tr>
                </thead>
                <tbody className="divide-y divide-zinc-100">
                  {historyList.map((ver) => (
                    <tr key={ver.id || ver.version} className="hover:bg-zinc-50/50">
                      <td className="py-2.5 px-3 font-bold font-mono">v{ver.version}</td>
                      <td className="py-2.5 px-3 text-[#716a65]">
                        {new Date(ver.published_at).toLocaleString('en-IN', { timeZone: 'Asia/Kolkata' })} IST
                      </td>
                      <td className="py-2.5 px-3 text-[#716a65]">{ver.published_by || '—'}</td>
                      <td className="py-2.5 px-3 text-[#716a65]">{ver.project_count || 1} project(s)</td>
                      <td className="py-2.5 px-3">
                        <span className={`px-2 py-0.5 rounded text-[10px] font-semibold ${
                          ver.status === 'ACTIVE'
                            ? 'bg-emerald-50 text-emerald-800 border border-emerald-200'
                            : 'bg-zinc-100 text-[#716a65]'
                        }`}>
                          {ver.status}
                        </span>
                      </td>
                      {canEdit && (
                        <td className="py-2.5 px-3 text-right">
                          {ver.status !== 'ACTIVE' && (
                            <button
                              onClick={() => handleRollback(ver.version)}
                              disabled={publishing}
                              className="px-2.5 py-1 rounded bg-zinc-100 hover:bg-zinc-200 text-zinc-800 text-[11px] font-medium transition inline-flex items-center gap-1"
                            >
                              <RotateCcw className="w-3 h-3 text-[#716a65]" />
                              <span>Rollback</span>
                            </button>
                          )}
                        </td>
                      )}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      )}

      {/* PREVIEW MODAL (R4.7) */}
      {showPreviewModal && previewFacts && (
        <div className="fixed inset-0 z-50 bg-black/50 backdrop-blur-sm flex items-center justify-center p-4">
          <div className="bg-white rounded-2xl border border-zinc-200 shadow-xl max-w-2xl w-full max-h-[80vh] flex flex-col overflow-hidden animate-in fade-in duration-150">
            <div className="p-4 border-b border-[#ede0d5] flex items-center justify-between">
              <div>
                <h3 className="text-sm font-bold text-[#111113]">
                  Preview What Maya Knows ({previewFacts.company_name})
                </h3>
                <p className="text-[11px] text-[#716a65]">
                  Exact facts lines passed to Maya's system prompt during calls.
                </p>
              </div>
              <button
                onClick={() => setShowPreviewModal(false)}
                className="p-1 text-zinc-400 hover:text-[#111113] rounded-lg"
              >
                <X className="w-4 h-4" />
              </button>
            </div>

            <div className="p-5 overflow-y-auto space-y-4 text-xs font-sans">
              {(previewFacts.projects || []).map((proj: any, idx: number) => (
                <div key={idx} className="border border-zinc-200 rounded-xl p-4 bg-zinc-50/50 space-y-2">
                  <div className="font-semibold text-[#111113] flex items-center justify-between">
                    <span>{proj.project_name}</span>
                    {proj.is_default && (
                      <span className="text-[10px] px-1.5 py-0.5 rounded bg-emerald-100 text-emerald-800 font-medium">
                        Default
                      </span>
                    )}
                  </div>
                  <pre className="text-zinc-800 whitespace-pre-wrap font-sans text-xs leading-relaxed">
                    {proj.facts_te || 'No facts published yet.'}
                  </pre>
                </div>
              ))}
            </div>

            <div className="p-3 bg-zinc-50 border-t border-zinc-100 text-right">
              <button
                onClick={() => setShowPreviewModal(false)}
                className="px-4 py-1.5 rounded-xl bg-zinc-900 text-white text-xs font-medium"
              >
                Close Preview
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};

export default VoiceAgentKnowledgePage;
