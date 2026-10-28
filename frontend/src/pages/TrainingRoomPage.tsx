import React, { useCallback, useEffect, useMemo, useState } from 'react';
import {
  AlertCircle,
  Bot,
  Building2,
  Check,
  CheckCircle2,
  ChevronRight,
  ClipboardList,
  Copy,
  GraduationCap,
  Link2,
  ListChecks,
  Loader2,
  MapPin,
  Phone,
  Plus,
  Power,
  Save,
  Sparkles,
  Trash2,
  Wand2,
} from 'lucide-react';
import { api } from '../services/api';
import {
  PROJECTS_LIST_CHANGED_EVENT,
  getSelectedProjectId,
  setSelectedProjectId,
} from '../services/clientContext';
import { getAuthUser } from '../services/authContext';
import {
  TRAINING_TAB_TO_STEP,
  allowedTrainingSteps,
  canAccessTrainingStep,
  firstAllowedTrainingTab,
  DENIED_TRAINING_STEP,
} from '../services/platformAccess';
import type {
  LeadCollectField,
  ProjectItem,
  ProjectTrainingDetails,
  TrainingRoomCompany,
} from '../types';

const DEFAULT_FIELDS: LeadCollectField[] = [];

const slugify = (s: string) =>
  s.toLowerCase().replace(/[^a-z0-9]+/g, '_').replace(/^_+|_+$/g, '').slice(0, 40) || 'field';

const inputCls =
  'w-full px-3.5 py-2.5 rounded-xl bg-white border border-slate-200 text-[13px] text-slate-900 outline-none transition focus:border-emerald-500 focus:ring-2 focus:ring-emerald-500/10 placeholder:text-slate-400';

type TabKey = 'profile' | 'leads' | 'concept';

export const TrainingRoomPage = () => {
  const [info, setInfo] = useState<TrainingRoomCompany | null>(null);
  const [projects, setProjects] = useState<ProjectItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState('');
  const [savedMsg, setSavedMsg] = useState('');
  const [copied, setCopied] = useState(false);
  const authUser = getAuthUser();
  const allowedSteps = allowedTrainingSteps(authUser);
  const [activeTab, setActiveTab] = useState<TabKey>(
    () => firstAllowedTrainingTab(authUser) || 'profile'
  );

  // Form state — structured per project
  const [projectName, setProjectName] = useState('');
  const [location, setLocation] = useState('');
  const [website, setWebsite] = useState('');
  const [receiving, setReceiving] = useState('');
  const [description, setDescription] = useState('');
  const [details, setDetails] = useState<ProjectTrainingDetails>({
    category: '', price_range: '', highlights: '', site_address: '', brochure_url: '',
  });
  const [collectFields, setCollectFields] = useState<LeadCollectField[]>([]);
  const [concept, setConcept] = useState('');
  const [agentName, setAgentName] = useState('');
  const [customLabel, setCustomLabel] = useState('');
  const [snapshot, setSnapshot] = useState('');

  const load = useCallback(async () => {
    setLoading(true);
    setError('');
    try {
      const [training, projList] = await Promise.all([
        api.getMyTrainingConcept(),
        api.getProjects().catch(() => [] as ProjectItem[]),
      ]);
      setInfo(training);
      setProjects(projList || []);
      const p = training.project;
      setProjectName(p?.name || training.project_name || '');
      setLocation(p?.location || '');
      setWebsite(p?.website_url || '');
      setReceiving(p?.receiving_phone_number || '');
      setDescription(p?.description || '');
      setDetails({
        category: p?.details?.category || '',
        price_range: p?.details?.price_range || '',
        highlights: p?.details?.highlights || '',
        site_address: p?.details?.site_address || '',
        brochure_url: p?.details?.brochure_url || '',
      });
      setCollectFields(p?.collect_fields || []);
      setConcept(training.concept || '');
      setAgentName(training.agent_name || '');
      setSnapshot(JSON.stringify({
        n: p?.name || '', l: p?.location || '', w: p?.website_url || '',
        r: p?.receiving_phone_number || '', d: p?.description || '',
        det: p?.details || {}, col: p?.collect_fields || [], c: training.concept || '',
        a: training.agent_name || '',
      }));
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Could not load your Training Room');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => { load(); }, [load]);

  useEffect(() => {
    const step = TRAINING_TAB_TO_STEP[activeTab];
    if (!canAccessTrainingStep(step, authUser)) {
      const next = firstAllowedTrainingTab(authUser);
      if (next) setActiveTab(next);
    }
  }, [activeTab, authUser, allowedSteps.join(',')]);

  const currentSnapshot = useMemo(
    () => JSON.stringify({
      n: projectName, l: location, w: website, r: receiving, d: description,
      det: details, col: collectFields, c: concept, a: agentName,
    }),
    [projectName, location, website, receiving, description, details, collectFields, concept, agentName]
  );
  const dirty = snapshot !== '' && currentSnapshot !== snapshot;

  const activeProjectId = info?.project?.id || getSelectedProjectId();
  const enabledFields = collectFields.filter((f) => f.enabled);

  const completion = useMemo(() => {
    const checks = [
      { id: 'name', tab: 'profile' as TabKey, label: 'Project name', done: Boolean(projectName.trim()) },
      { id: 'desc', tab: 'profile' as TabKey, label: 'Project description (20+ chars)', done: description.trim().length >= 20 },
      { id: 'loc', tab: 'profile' as TabKey, label: 'Location or category', done: Boolean(location.trim() || details.category?.trim()) },
      { id: 'leads', tab: 'leads' as TabKey, label: enabledFields.length > 0 ? `Lead capture fields (${enabledFields.length} active)` : 'Lead capture fields', done: true },
      { id: 'agent', tab: 'concept' as TabKey, label: 'AI voice agent name', done: Boolean(agentName.trim()) },
      { id: 'concept', tab: 'concept' as TabKey, label: 'AI speaking concept (40+ chars)', done: concept.trim().length >= 40 },
    ];
    return { checks, pct: Math.round((checks.filter((c) => c.done).length / checks.length) * 100) };
  }, [projectName, agentName, description, location, details, enabledFields, concept]);

  const patchField = (key: string, patch: Partial<LeadCollectField>) =>
    setCollectFields((prev) => prev.map((f) => (f.key === key ? { ...f, ...patch } : f)));

  const enableAllFields = () => {
    setCollectFields((prev) => prev.map((f) => ({ ...f, enabled: true, required: true })));
  };

  const disableAllFields = () => {
    setCollectFields((prev) => prev.map((f) => ({ ...f, enabled: false, required: false })));
  };

  const clearAllFields = () => {
    setCollectFields([]);
  };

  const addCustomField = () => {
    const label = customLabel.trim();
    if (!label) return;
    let key = slugify(label);
    const existing = new Set(collectFields.map((f) => f.key));
    let n = 2;
    const base = key;
    while (existing.has(key)) key = `${base}_${n++}`;
    setCollectFields((prev) => [
      ...prev,
      { key, label, enabled: true, required: true, hint: '' },
    ]);
    setCustomLabel('');
  };

  const buildConcept = () => {
    const highlights = (details.highlights || '').split('\n').map((s) => s.trim()).filter(Boolean);
    const lines = [
      `You are ${agentName.trim() || 'the AI voice agent'} for ${info?.business_name || 'our company'}, calling about the project "${projectName}". Introduce yourself clearly by name at the start of the call.`,
      description.trim() ? `\nABOUT THIS PROJECT:\n${description.trim()}` : '',
      `\nPROJECT DETAILS:`,
      details.category ? `- Type: ${details.category}` : '',
      location.trim() ? `- Location: ${location.trim()}` : '',
      details.site_address?.trim() ? `- Site / Experience Center: ${details.site_address.trim()}` : '',
      details.price_range?.trim() ? `- Pricing: ${details.price_range.trim()}` : '',
      highlights.length ? `- Highlights: ${highlights.join('; ')}` : '',
      `\nHOW TO SPEAK: Be polite, natural, and helpful. Speak ${info?.language || "the lead's language"}, keep sentences concise, listen first, and never invent prices, offers, or availability that are not listed above. If the lead asks something you do not know, state that your team will confirm it with them.`,
      `\nCOLLECT FROM EVERY LEAD (conversationally — never like a rigid form):`,
      ...enabledFields.map((f, i) => `${i + 1}. ${f.label} (must collect)`),
      `\nCALL GOAL: Confirm interest, collect the required details above, and schedule a site visit, appointment, or callback at the lead's preferred time. Thank them warmly before concluding.`,
    ].filter(Boolean);
    setConcept(lines.join('\n'));
  };

  const handleSave = useCallback(async () => {
    if (allowedSteps.length === 0) {
      setError(DENIED_TRAINING_STEP);
      return;
    }
    if (canAccessTrainingStep('step1', authUser) && !projectName.trim()) {
      setError('Project name is required.');
      setActiveTab('profile');
      return;
    }
    // Only send fields for steps the admin granted
    const payload: Parameters<typeof api.saveMyTrainingConcept>[1] = {
      agent_name: canAccessTrainingStep('step3', authUser) ? agentName.trim() : undefined,
    };
    if (canAccessTrainingStep('step1', authUser)) {
      payload.project_name = projectName.trim();
      payload.project_description = description;
      payload.project_location = location;
      payload.project_website_url = website;
      payload.project_receiving_phone_number = receiving;
      payload.details = details;
    }
    if (canAccessTrainingStep('step2', authUser)) {
      payload.collect_fields = collectFields;
    }
    // Never fall back to `concept` when step3 is off — that triggers a 403 on save.
    const conceptToSave = canAccessTrainingStep('step3', authUser) ? concept : undefined;

    setSaving(true);
    setError('');
    setSavedMsg('');
    try {
      const res = await api.saveMyTrainingConcept(conceptToSave, payload);
      setInfo(res);
      setSnapshot(currentSnapshot);
      setSavedMsg(res.message || 'Training profile saved successfully.');
      window.dispatchEvent(new Event(PROJECTS_LIST_CHANGED_EVENT));
      window.setTimeout(() => setSavedMsg(''), 4000);
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Could not save training');
    } finally {
      setSaving(false);
    }
  }, [
    projectName, description, location, website, receiving, details, collectFields,
    concept, agentName, currentSnapshot, authUser, allowedSteps.length,
  ]);

  // Keyboard shortcut Ctrl+S / Cmd+S
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key === 's') {
        e.preventDefault();
        handleSave();
      }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [handleSave]);

  const copyConcept = () => {
    if (!concept) return;
    navigator.clipboard.writeText(concept);
    setCopied(true);
    setTimeout(() => setCopied(false), 2000);
  };

  if (loading) {
    return (
      <div className="p-16 text-center text-slate-500 text-sm flex flex-col items-center justify-center gap-3">
        <Loader2 size={24} className="animate-spin text-emerald-600" />
        <p className="font-semibold text-slate-700">Loading Training Room...</p>
      </div>
    );
  }

  return (
    <div className="max-w-6xl mx-auto px-4 sm:px-6 py-6 space-y-6">
      {/* Top Header & Sticky Save Action */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 pb-2 border-b border-slate-200/80">
        <div>
          <div className="flex items-center gap-2.5">
            <div className="w-9 h-9 rounded-xl bg-emerald-600 text-white flex items-center justify-center shadow-xs">
              <GraduationCap size={20} />
            </div>
            <div>
              <h1 className="text-xl sm:text-2xl font-bold text-slate-900 tracking-tight">
                {projectName ? `${projectName} Training Room` : 'Project Training Room'}
              </h1>
              <p className="text-xs text-slate-500">
                Configure your project knowledge, lead capture tags, and voice persona.
              </p>
            </div>
          </div>
        </div>

        <div className="flex items-center gap-2 self-end sm:self-center">
          {dirty && (
            <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full bg-amber-50 border border-amber-200 text-amber-700 text-xs font-semibold animate-pulse">
              <span className="w-1.5 h-1.5 rounded-full bg-amber-500" /> Unsaved changes
            </span>
          )}
          <button
            type="button"
            onClick={handleSave}
            disabled={saving}
            className="flex items-center gap-1.5 px-3.5 py-1.5 rounded-lg bg-emerald-600 hover:bg-emerald-700 disabled:opacity-50 text-white text-xs font-semibold shadow-xs transition"
          >
            {saving ? <Loader2 size={13} className="animate-spin" /> : <Save size={13} />}
            <span>Save</span>
            <span className="hidden sm:inline-block text-[10px] opacity-70 font-normal px-1 py-0.2 rounded bg-white/20">
              Ctrl+S
            </span>
          </button>
        </div>
      </div>

      {error && (
        <div className="flex items-center gap-2.5 px-4 py-3 rounded-xl bg-rose-50 border border-rose-200 text-rose-700 text-xs sm:text-sm font-medium">
          <AlertCircle size={16} className="shrink-0" />
          <span>{error}</span>
        </div>
      )}
      {savedMsg && (
        <div className="flex items-center gap-2.5 px-4 py-3 rounded-xl bg-emerald-50 border border-emerald-200 text-emerald-700 text-xs sm:text-sm font-medium">
          <CheckCircle2 size={16} className="shrink-0" />
          <span>{savedMsg}</span>
        </div>
      )}

      {allowedSteps.length === 0 ? (
        <div className="flex items-center gap-2.5 px-4 py-3 rounded-xl bg-zinc-50 border border-zinc-200 text-zinc-600 text-xs sm:text-sm font-medium">
          <AlertCircle size={16} className="shrink-0" />
          <span>{DENIED_TRAINING_STEP}</span>
        </div>
      ) : (
      <div className="flex border-b border-slate-200 gap-1 sm:gap-2">
        {canAccessTrainingStep('step1', authUser) && (
        <button
          type="button"
          onClick={() => setActiveTab('profile')}
          className={`flex items-center gap-2 px-3 sm:px-4 py-2.5 border-b-2 text-xs sm:text-sm font-bold transition ${
            activeTab === 'profile'
              ? 'border-emerald-600 text-emerald-700'
              : 'border-transparent text-slate-500 hover:text-slate-800'
          }`}
        >
          <Building2 size={16} />
          <span>Step 1 · Project Profile</span>
        </button>
        )}

        {canAccessTrainingStep('step2', authUser) && (
        <button
          type="button"
          onClick={() => setActiveTab('leads')}
          className={`flex items-center gap-2 px-3 sm:px-4 py-2.5 border-b-2 text-xs sm:text-sm font-bold transition ${
            activeTab === 'leads'
              ? 'border-emerald-600 text-emerald-700'
              : 'border-transparent text-slate-500 hover:text-slate-800'
          }`}
        >
          <ListChecks size={16} />
          <span>Step 2 · Lead Capture</span>
          <span className={`text-[10px] px-2 py-0.5 rounded-full font-bold ${
            activeTab === 'leads' ? 'bg-emerald-100 text-emerald-800' : 'bg-slate-100 text-slate-600'
          }`}>
            {enabledFields.length} active
          </span>
        </button>
        )}

        {canAccessTrainingStep('step3', authUser) && (
        <button
          type="button"
          onClick={() => setActiveTab('concept')}
          className={`flex items-center gap-2 px-3 sm:px-4 py-2.5 border-b-2 text-xs sm:text-sm font-bold transition ${
            activeTab === 'concept'
              ? 'border-emerald-600 text-emerald-700'
              : 'border-transparent text-slate-500 hover:text-slate-800'
          }`}
        >
          <Bot size={16} />
          <span>Step 3 · AI Concept & Persona</span>
        </button>
        )}
      </div>
      )}

      {/* Main Two-Column Layout */}
      <div className="grid lg:grid-cols-[1fr_310px] gap-6 items-start">
        {/* Left Column: Active Tab Content */}
        <div className="space-y-5 min-w-0">

          {/* TAB 1: PROJECT PROFILE (platform step1) */}
          {activeTab === 'profile' && canAccessTrainingStep('step1', authUser) && (
            <div className="space-y-5">
              {/* Card 1: Core Details */}
              <div className="bg-white rounded-2xl border border-slate-200/80 p-5 sm:p-6 shadow-2xs space-y-4">
                <div className="flex items-center justify-between pb-3 border-b border-slate-100">
                  <div>
                    <h2 className="text-sm font-bold text-slate-900 flex items-center gap-2">
                      <Building2 size={16} className="text-emerald-600" />
                      Core Project Identity
                    </h2>
                    <p className="text-xs text-slate-400 mt-0.5">
                      Basic identity details for {projectName || 'this project'}.
                    </p>
                  </div>
                </div>

                <div className="grid sm:grid-cols-2 gap-4">
                  <div className="sm:col-span-2">
                    <label className="block text-xs font-semibold text-slate-700 mb-1">
                      Project Name <span className="text-rose-500">*</span>
                    </label>
                    <input
                      value={projectName}
                      onChange={(e) => setProjectName(e.target.value)}
                      placeholder="e.g. Skyline Towers Luxury Villas"
                      className={inputCls}
                    />
                  </div>

                  <div>
                    <label className="block text-xs font-semibold text-slate-700 mb-1">
                      Category / Property Type
                    </label>
                    <input
                      value={details.category || ''}
                      onChange={(e) => setDetails({ ...details, category: e.target.value })}
                      placeholder="e.g. 3 & 4 BHK Luxury Villas"
                      className={inputCls}
                    />
                  </div>

                  <div>
                    <label className="block text-xs font-semibold text-slate-700 mb-1">
                      Location / Area
                    </label>
                    <div className="relative">
                      <MapPin size={15} className="absolute left-3 top-3 text-slate-400" />
                      <input
                        value={location}
                        onChange={(e) => setLocation(e.target.value)}
                        placeholder="e.g. Kokapet, Hyderabad"
                        className={`${inputCls} pl-9`}
                      />
                    </div>
                  </div>

                  <div>
                    <label className="block text-xs font-semibold text-slate-700 mb-1">
                      Receiving Phone Number (Incoming calls land here)
                    </label>
                    <div className="relative">
                      <Phone size={15} className="absolute left-3 top-3 text-slate-400" />
                      <input
                        value={receiving}
                        onChange={(e) => setReceiving(e.target.value)}
                        placeholder="+91 98765 43210"
                        className={`${inputCls} pl-9`}
                      />
                    </div>
                  </div>

                  <div>
                    <label className="block text-xs font-semibold text-slate-700 mb-1">
                      Official Website URL
                    </label>
                    <div className="relative">
                      <Link2 size={15} className="absolute left-3 top-3 text-slate-400" />
                      <input
                        value={website}
                        onChange={(e) => setWebsite(e.target.value)}
                        placeholder="https://example.com/project"
                        className={`${inputCls} pl-9`}
                      />
                    </div>
                  </div>
                </div>
              </div>

              {/* Card 2: Sales & Site Details */}
              <div className="bg-white rounded-2xl border border-slate-200/80 p-5 sm:p-6 shadow-2xs space-y-4">
                <div className="flex items-center justify-between pb-3 border-b border-slate-100">
                  <div>
                    <h2 className="text-sm font-bold text-slate-900 flex items-center gap-2">
                      <Sparkles size={16} className="text-emerald-600" />
                      Sales Pitch & Specifications
                    </h2>
                    <p className="text-xs text-slate-400 mt-0.5">
                      Key facts AI uses to answer customer inquiries accurately.
                    </p>
                  </div>
                </div>

                <div className="space-y-4">
                  <div>
                    <label className="block text-xs font-semibold text-slate-700 mb-1">
                      Project Description
                    </label>
                    <textarea
                      value={description}
                      onChange={(e) => setDescription(e.target.value)}
                      rows={4}
                      placeholder="e.g. Skyline Towers is a premium lakeside gated community featuring 3 & 4 BHK apartments with 50,000 sq.ft clubhouse, infinity pool, and December 2027 handover..."
                      className={`${inputCls} resize-y leading-relaxed`}
                    />
                  </div>

                  <div className="grid sm:grid-cols-2 gap-4">
                    <div>
                      <label className="block text-xs font-semibold text-slate-700 mb-1">
                        Starting Price / Budget Range
                      </label>
                      <input
                        value={details.price_range || ''}
                        onChange={(e) => setDetails({ ...details, price_range: e.target.value })}
                        placeholder="e.g. ₹1.8 Cr onwards · ₹11,500/sq.ft"
                        className={inputCls}
                      />
                    </div>

                    <div>
                      <label className="block text-xs font-semibold text-slate-700 mb-1">
                        Brochure / Shareable Link
                      </label>
                      <input
                        value={details.brochure_url || ''}
                        onChange={(e) => setDetails({ ...details, brochure_url: e.target.value })}
                        placeholder="https://example.com/brochure.pdf"
                        className={inputCls}
                      />
                    </div>

                    <div className="sm:col-span-2">
                      <label className="block text-xs font-semibold text-slate-700 mb-1">
                        Site / Experience Center Address
                      </label>
                      <input
                        value={details.site_address || ''}
                        onChange={(e) => setDetails({ ...details, site_address: e.target.value })}
                        placeholder="e.g. Survey No. 42, Kokapet Main Road, Near ORR Exit 1, Hyderabad"
                        className={inputCls}
                      />
                    </div>

                    <div className="sm:col-span-2">
                      <label className="block text-xs font-semibold text-slate-700 mb-1">
                        Key Highlights <span className="font-normal text-slate-400">(one per line)</span>
                      </label>
                      <textarea
                        value={details.highlights || ''}
                        onChange={(e) => setDetails({ ...details, highlights: e.target.value })}
                        rows={3}
                        placeholder={'60,000 sq.ft Clubhouse with rooftop infinity pool\nPossession scheduled Dec 2027\n2 minutes from Financial District'}
                        className={`${inputCls} resize-y leading-relaxed`}
                      />
                    </div>
                  </div>
                </div>

                <div className="pt-2 flex justify-end">
                  <button
                    type="button"
                    onClick={() => setActiveTab('leads')}
                    className="flex items-center gap-1.5 px-4 py-2 rounded-xl bg-slate-100 hover:bg-slate-200 text-slate-700 text-xs font-bold transition"
                  >
                    <span>Proceed to Lead Capture</span>
                    <ChevronRight size={14} />
                  </button>
                </div>
              </div>
            </div>
          )}

          {/* TAB 2: LEAD CAPTURE FIELDS */}
          {activeTab === 'leads' && canAccessTrainingStep('step2', authUser) && (
            <div className="bg-white rounded-2xl border border-slate-200/80 p-5 sm:p-6 shadow-2xs space-y-5">
              <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 pb-3 border-b border-slate-100">
                <div>
                  <h2 className="text-sm font-bold text-slate-900 flex items-center gap-2">
                    <ListChecks size={16} className="text-emerald-600" />
                    Lead Capture Details
                  </h2>
                  <p className="text-xs text-slate-400 mt-0.5">
                    Toggle details to collect from leads. Enabled fields are strictly required for the AI to ask.
                  </p>
                </div>

                {collectFields.length > 0 && (
                  <div className="flex items-center gap-2 self-start sm:self-auto flex-wrap">
                    <button
                      type="button"
                      onClick={enableAllFields}
                      className="flex items-center gap-1.5 px-3 py-1.5 rounded-xl border border-emerald-200 bg-emerald-50 hover:bg-emerald-100 text-emerald-700 text-xs font-semibold transition"
                      title="Enable all lead capture fields"
                    >
                      <Check size={13} strokeWidth={2.5} />
                      <span>Enable all</span>
                    </button>
                    <button
                      type="button"
                      onClick={disableAllFields}
                      className="flex items-center gap-1.5 px-3 py-1.5 rounded-xl border border-slate-200 bg-slate-50 hover:bg-slate-100 text-slate-600 text-xs font-semibold transition"
                      title="Disable all lead capture fields"
                    >
                      <Power size={13} />
                      <span>Disable all</span>
                    </button>
                    <button
                      type="button"
                      onClick={clearAllFields}
                      className="flex items-center gap-1.5 px-3 py-1.5 rounded-xl border border-rose-200 bg-rose-50 hover:bg-rose-100 text-rose-700 text-xs font-semibold transition"
                      title="Clear all fields (reset to zero)"
                    >
                      <Trash2 size={13} />
                      <span>Clear all (0)</span>
                    </button>
                  </div>
                )}
              </div>

              {/* Tag grid: 2 columns on desktop */}
              <div className="grid sm:grid-cols-2 gap-2.5">
                {collectFields.map((f) => {
                  const isEnabled = Boolean(f.enabled);
                  return (
                    <div
                      key={f.key}
                      className={`flex items-center justify-between p-3 rounded-xl border transition-all ${
                        isEnabled
                          ? 'bg-emerald-50/40 border-emerald-300 shadow-2xs'
                          : 'bg-slate-50/80 border-slate-200 opacity-80 hover:opacity-100'
                      }`}
                    >
                      <div className="flex items-center gap-2.5 min-w-0 pr-2">
                        <span
                          className={`text-[13px] font-semibold truncate ${
                            isEnabled ? 'text-slate-900 font-bold' : 'text-slate-600'
                          }`}
                          title={f.label}
                        >
                          {f.label}
                        </span>
                      </div>

                      <div className="flex items-center gap-2 shrink-0">
                        {/* Explicit Enable / Disable Button */}
                        <button
                          type="button"
                          role="switch"
                          aria-checked={isEnabled}
                          onClick={() =>
                            patchField(
                              f.key,
                              isEnabled
                                ? { enabled: false, required: false }
                                : { enabled: true, required: true }
                            )
                          }
                          className={`flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-semibold transition cursor-pointer ${
                            isEnabled
                              ? 'bg-emerald-600 hover:bg-emerald-700 text-white shadow-xs'
                              : 'bg-slate-200 hover:bg-slate-300 text-slate-700'
                          }`}
                          title={isEnabled ? 'Click to disable' : 'Click to enable'}
                        >
                          {isEnabled ? (
                            <>
                              <Check size={12} strokeWidth={3} />
                              <span>Enabled</span>
                            </>
                          ) : (
                            <>
                              <Power size={12} />
                              <span>Disabled</span>
                            </>
                          )}
                        </button>

                        {/* Delete Button */}
                        <button
                          type="button"
                          onClick={() => setCollectFields((prev) => prev.filter((x) => x.key !== f.key))}
                          className="w-7 h-7 rounded-lg flex items-center justify-center text-slate-400 hover:text-rose-600 hover:bg-rose-50 transition shrink-0"
                          title={`Delete "${f.label}" tag`}
                        >
                          <Trash2 size={13} />
                        </button>
                      </div>
                    </div>
                  );
                })}
              </div>

              {collectFields.length === 0 && (
                <div className="p-8 text-center rounded-xl border border-dashed border-slate-300 bg-slate-50/50 text-slate-500 text-xs space-y-1.5">
                  <p className="font-semibold text-slate-700">No lead capture fields configured (0 fields).</p>
                  <p className="text-slate-400">Add custom fields below to specify what details your voice agent should collect.</p>
                </div>
              )}

              {/* Add Custom Tag Bar */}
              <div className="pt-2 border-t border-slate-100">
                <span className="block text-xs font-semibold text-slate-700 mb-1.5">
                  Add Custom Field
                </span>
                <div className="flex gap-2">
                  <input
                    value={customLabel}
                    onChange={(e) => setCustomLabel(e.target.value)}
                    onKeyDown={(e) => {
                      if (e.key === 'Enter') {
                        e.preventDefault();
                        addCustomField();
                      }
                    }}
                    placeholder="e.g. Current residence city, Unit preference, Preferred floor..."
                    className={`${inputCls} flex-1`}
                  />
                  <button
                    type="button"
                    onClick={addCustomField}
                    disabled={!customLabel.trim()}
                    className="flex items-center gap-1.5 px-4 py-2 rounded-xl bg-slate-900 hover:bg-slate-800 disabled:opacity-40 text-white text-xs font-bold transition shrink-0"
                  >
                    <Plus size={14} />
                    <span>Add Tag</span>
                  </button>
                </div>
              </div>

              <div className="pt-3 flex justify-between items-center">
                <button
                  type="button"
                  onClick={() => setActiveTab('profile')}
                  className="text-xs text-slate-500 hover:text-slate-800 font-semibold"
                >
                  ← Back to Project Profile
                </button>
                <button
                  type="button"
                  onClick={() => setActiveTab('concept')}
                  className="flex items-center gap-1.5 px-4 py-2 rounded-xl bg-slate-100 hover:bg-slate-200 text-slate-700 text-xs font-bold transition"
                >
                  <span>Proceed to AI Persona & Concept</span>
                  <ChevronRight size={14} />
                </button>
              </div>
            </div>
          )}

          {/* TAB 3: AI CONCEPT & PERSONA */}
          {activeTab === 'concept' && canAccessTrainingStep('step3', authUser) && (
            <div className="space-y-5">
              {/* Card 1: AI Agent Identity */}
              <div className="bg-white rounded-2xl border border-slate-200/80 p-5 sm:p-6 shadow-2xs space-y-4">
                <div className="flex items-center justify-between pb-3 border-b border-slate-100">
                  <div>
                    <h2 className="text-sm font-bold text-slate-900 flex items-center gap-2">
                      <Bot size={16} className="text-emerald-600" />
                      AI Voice Agent Persona
                    </h2>
                    <p className="text-xs text-slate-400 mt-0.5">
                      Name and personality the AI adopts when dialing or receiving calls for this project.
                    </p>
                  </div>
                </div>

                <div className="grid sm:grid-cols-2 gap-4">
                  <div>
                    <label className="block text-xs font-semibold text-slate-700 mb-1">
                      AI Agent Name
                    </label>
                    <input
                      value={agentName}
                      onChange={(e) => setAgentName(e.target.value)}
                      placeholder="e.g. Priya"
                      className={inputCls}
                    />
                  </div>

                  <div>
                    <label className="block text-xs font-semibold text-slate-700 mb-1">
                      Spoken Language
                    </label>
                    <div className="px-3.5 py-2.5 rounded-xl bg-slate-50 border border-slate-200 text-slate-600 text-xs font-medium">
                      {info?.language || 'English (India)'}
                    </div>
                  </div>
                </div>

                <div className="p-3 rounded-xl bg-slate-50 border border-slate-200/80 text-xs text-slate-600">
                  <span className="font-semibold text-slate-800">Call Intro Preview: </span>
                  {agentName.trim() ? (
                    <>
                      “Hello! I am <b className="text-slate-900">{agentName.trim()}</b> from{' '}
                      <b className="text-slate-900">{info?.business_name || 'our company'}</b>, calling regarding{' '}
                      <b className="text-slate-900">{projectName || 'your inquiry'}</b>.”
                    </>
                  ) : (
                    'Enter an agent name above to preview the introductory greeting.'
                  )}
                </div>
              </div>

              {/* Card 2: AI Speaking Concept */}
              <div className="bg-white rounded-2xl border border-slate-200/80 p-5 sm:p-6 shadow-2xs space-y-4">
                <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 pb-3 border-b border-slate-100">
                  <div>
                    <h2 className="text-sm font-bold text-slate-900 flex items-center gap-2">
                      <Wand2 size={16} className="text-emerald-600" />
                      AI Speaking Concept & Instructions
                    </h2>
                    <p className="text-xs text-slate-400 mt-0.5">
                      The exact instructions and script guidelines the voice model executes on calls.
                    </p>
                  </div>

                  <div className="flex items-center gap-2">
                    <button
                      type="button"
                      onClick={buildConcept}
                      className="flex items-center gap-1.5 px-3 py-1.5 rounded-xl bg-violet-600 hover:bg-violet-700 text-white text-xs font-bold shadow-xs transition"
                      title="Regenerate concept from current project details and lead tags"
                    >
                      <Sparkles size={13} />
                      <span>Build from project details</span>
                    </button>
                    {concept && (
                      <button
                        type="button"
                        onClick={copyConcept}
                        className="p-1.5 rounded-xl border border-slate-200 hover:bg-slate-50 text-slate-500 hover:text-slate-800 transition"
                        title="Copy concept to clipboard"
                      >
                        {copied ? <Check size={14} className="text-emerald-600" /> : <Copy size={14} />}
                      </button>
                    )}
                  </div>
                </div>

                <div className="relative">
                  <textarea
                    value={concept}
                    onChange={(e) => setConcept(e.target.value)}
                    rows={12}
                    placeholder="Click 'Build from project details' to automatically construct the complete conversational prompt, or enter your custom speaking instructions here..."
                    className="w-full px-4 py-3 rounded-xl bg-slate-950 text-slate-100 border border-slate-800 text-xs font-mono leading-relaxed outline-none focus:border-emerald-500 focus:ring-1 focus:ring-emerald-500 resize-y"
                  />
                </div>

                <div className="flex items-center justify-between text-[11px] text-slate-400">
                  <span>{concept.length} characters</span>
                  <span>
                    {info?.updated_at
                      ? `Last saved ${new Date(info.updated_at).toLocaleDateString('en-IN', {
                          day: 'numeric',
                          month: 'short',
                          hour: '2-digit',
                          minute: '2-digit',
                        })}`
                      : 'Not saved yet'}
                  </span>
                </div>
              </div>
            </div>
          )}

        </div>

        {/* Right Column: Training Readiness & Call Summary */}
        <div className="space-y-4 lg:sticky lg:top-6">
          {/* Readiness Card */}
          <div className="bg-slate-900 text-white rounded-2xl p-5 shadow-xs">
            <div className="flex items-center justify-between">
              <span className="text-xs font-bold uppercase tracking-wider text-slate-400">
                Training Readiness
              </span>
              <span className="text-xs font-bold text-emerald-400">
                {completion.pct}%
              </span>
            </div>

            <div className="mt-2.5 h-2 rounded-full bg-white/10 overflow-hidden">
              <div
                className="h-full bg-emerald-500 rounded-full transition-all duration-500"
                style={{ width: `${completion.pct}%` }}
              />
            </div>

            <div className="mt-4 space-y-2">
              {completion.checks.map((c) => (
                <button
                  key={c.id}
                  type="button"
                  onClick={() => setActiveTab(c.tab)}
                  className="w-full flex items-center justify-between text-left text-xs py-1 group transition"
                >
                  <span className="flex items-center gap-2 truncate">
                    <CheckCircle2
                      size={14}
                      className={c.done ? 'text-emerald-400 shrink-0' : 'text-white/20 shrink-0'}
                    />
                    <span className={c.done ? 'text-slate-200' : 'text-slate-400 group-hover:text-white'}>
                      {c.label}
                    </span>
                  </span>
                  <ChevronRight size={12} className="text-white/30 group-hover:text-white shrink-0" />
                </button>
              ))}
            </div>
          </div>

          {/* Active Call Lead Summary Card */}
          <div className="bg-white rounded-2xl border border-slate-200/80 p-5 shadow-2xs space-y-3">
            <div className="flex items-center justify-between">
              <h3 className="text-xs font-bold uppercase tracking-wider text-slate-400 flex items-center gap-1.5">
                <ClipboardList size={14} className="text-emerald-600" />
                AI Will Collect
              </h3>
              <span className="text-[11px] font-semibold text-emerald-600">
                {enabledFields.length} tags
              </span>
            </div>

            {enabledFields.length === 0 ? (
              <p className="text-xs text-slate-400">
                No lead tags active. Switch to the <b>Lead Capture</b> tab to enable details.
              </p>
            ) : (
              <div className="flex flex-wrap gap-1.5">
                {enabledFields.map((f) => (
                  <span
                    key={f.key}
                    className="inline-flex items-center px-2.5 py-1 rounded-lg text-[11px] font-semibold bg-emerald-50 text-emerald-700 border border-emerald-200/80"
                  >
                    {f.label} *
                  </span>
                ))}
              </div>
            )}
            <p className="text-[10px] text-slate-400 pt-1 border-t border-slate-100">
              * Required to collect conversationally on every call.
            </p>
          </div>
        </div>
      </div>
    </div>
  );
};
