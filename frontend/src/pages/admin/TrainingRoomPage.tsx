import React, { useEffect, useMemo, useState } from 'react';
import {
  GraduationCap,
  Building2,
  Search,
  RefreshCw,
  Save,
  CheckCircle2,
  AlertCircle,
  Bot,
} from 'lucide-react';
import { api } from '../../services/api';
import { TrainingRoomCompany } from '../../types';

export const TrainingRoomPage: React.FC = () => {
  const [companies, setCompanies] = useState<TrainingRoomCompany[]>([]);
  const [loading, setLoading] = useState(true);
  const [search, setSearch] = useState('');
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [concept, setConcept] = useState('');
  const [savedConcept, setSavedConcept] = useState('');
  const [saving, setSaving] = useState(false);
  const [message, setMessage] = useState<{ type: 'ok' | 'err'; text: string } | null>(null);

  const load = async () => {
    setLoading(true);
    setMessage(null);
    try {
      const list = await api.getTrainingRoom();
      setCompanies(list || []);
      if (!selectedId && list?.length) {
        selectCompany(list[0]);
      } else if (selectedId) {
        const found = list?.find((c) => c.id === selectedId);
        if (found) {
          setConcept(found.concept || '');
          setSavedConcept(found.concept || '');
        }
      }
    } catch (err: any) {
      setMessage({ type: 'err', text: err?.message || 'Failed to load companies' });
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const selectCompany = (c: TrainingRoomCompany) => {
    setSelectedId(c.id);
    setConcept(c.concept || '');
    setSavedConcept(c.concept || '');
    setMessage(null);
  };

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    if (!q) return companies;
    return companies.filter(
      (c) =>
        c.business_name.toLowerCase().includes(q) ||
        (c.client_name || '').toLowerCase().includes(q) ||
        (c.client_id || '').toLowerCase().includes(q) ||
        (c.business_type || '').toLowerCase().includes(q)
    );
  }, [companies, search]);

  const selected = companies.find((c) => c.id === selectedId) || null;
  const dirty = concept !== savedConcept;

  const handleSave = async () => {
    if (!selectedId) return;
    setSaving(true);
    setMessage(null);
    try {
      const res = await api.saveTrainingConcept(selectedId, concept);
      setSavedConcept(res.concept || concept);
      setConcept(res.concept || concept);
      setCompanies((prev) =>
        prev.map((c) =>
          c.id === selectedId
            ? {
                ...c,
                concept: res.concept || concept,
                has_concept: res.has_concept ?? Boolean((res.concept || concept).trim()),
                updated_at: res.updated_at || c.updated_at,
              }
            : c
        )
      );
      setMessage({ type: 'ok', text: res.message || 'Concept saved.' });
    } catch (err: any) {
      setMessage({ type: 'err', text: err?.message || 'Save failed' });
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="space-y-4 max-w-6xl mx-auto">
      <div className="bg-white p-5 rounded-2xl border border-zinc-200/90 shadow-xs flex flex-col sm:flex-row sm:items-center justify-between gap-3">
        <div>
          <div className="flex items-center gap-2 mb-1">
            <span className="px-2.5 py-0.5 rounded-full text-[10px] font-semibold uppercase tracking-wider bg-violet-50 text-violet-800 border border-violet-200">
              Training Room
            </span>
            <span className="text-xs text-zinc-400 font-mono">
              {companies.length} onboarded compan{companies.length === 1 ? 'y' : 'ies'}
            </span>
          </div>
          <h1 className="text-xl font-bold tracking-tight text-zinc-900 flex items-center gap-2">
            <GraduationCap className="w-5 h-5 text-violet-600" />
            Company AI Speaking Concepts
          </h1>
          <p className="text-xs text-zinc-500 mt-0.5">
            Select an onboarded company and paste the concept the AI should speak on calls.
          </p>
        </div>
        <button
          type="button"
          onClick={load}
          disabled={loading}
          className="inline-flex items-center gap-1.5 px-3 py-2 rounded-xl bg-zinc-100 hover:bg-zinc-200 text-zinc-800 text-xs font-semibold transition disabled:opacity-50"
        >
          <RefreshCw className={`w-3.5 h-3.5 ${loading ? 'animate-spin' : ''}`} />
          Refresh
        </button>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4 min-h-[520px]">
        {/* Company list */}
        <div className="lg:col-span-4 bg-white rounded-2xl border border-zinc-200/90 shadow-xs flex flex-col overflow-hidden">
          <div className="p-3 border-b border-zinc-100">
            <div className="relative">
              <Search className="w-3.5 h-3.5 absolute left-3 top-1/2 -translate-y-1/2 text-zinc-400" />
              <input
                type="search"
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                placeholder="Search companies…"
                className="w-full pl-9 pr-3 py-2 text-xs bg-zinc-50 border border-zinc-200 rounded-xl focus:outline-none focus:ring-1 focus:ring-zinc-900"
              />
            </div>
          </div>
          <div className="flex-1 overflow-y-auto max-h-[560px]">
            {loading && companies.length === 0 ? (
              <p className="text-xs text-zinc-400 p-4 text-center">Loading…</p>
            ) : filtered.length === 0 ? (
              <p className="text-xs text-zinc-400 p-4 text-center">No onboarded companies found.</p>
            ) : (
              <ul className="divide-y divide-zinc-100">
                {filtered.map((c) => {
                  const active = c.id === selectedId;
                  return (
                    <li key={c.id}>
                      <button
                        type="button"
                        onClick={() => selectCompany(c)}
                        className={`w-full text-left px-3.5 py-3 transition ${
                          active ? 'bg-violet-50/80' : 'hover:bg-zinc-50'
                        }`}
                      >
                        <div className="flex items-start gap-2.5">
                          <div
                            className={`w-8 h-8 rounded-lg flex items-center justify-center shrink-0 ${
                              active ? 'bg-violet-600 text-white' : 'bg-zinc-100 text-zinc-500'
                            }`}
                          >
                            <Building2 className="w-4 h-4" />
                          </div>
                          <div className="min-w-0 flex-1">
                            <div className="flex items-center gap-1.5">
                              <span className="text-xs font-bold text-zinc-900 truncate">
                                {c.business_name}
                              </span>
                              {c.has_concept && (
                                <span className="shrink-0 w-1.5 h-1.5 rounded-full bg-emerald-500" title="Concept set" />
                              )}
                            </div>
                            <p className="text-[10px] text-zinc-500 truncate mt-0.5">
                              {c.client_id} · {c.business_type}
                            </p>
                            <p className="text-[10px] text-zinc-400 truncate">
                              {c.has_concept ? 'Concept saved' : 'No concept yet'}
                            </p>
                          </div>
                        </div>
                      </button>
                    </li>
                  );
                })}
              </ul>
            )}
          </div>
        </div>

        {/* Concept editor */}
        <div className="lg:col-span-8 bg-white rounded-2xl border border-zinc-200/90 shadow-xs flex flex-col overflow-hidden">
          {!selected ? (
            <div className="flex-1 flex flex-col items-center justify-center text-center p-8 text-zinc-400">
              <Bot className="w-10 h-10 mb-3 opacity-40" />
              <p className="text-sm font-medium text-zinc-600">Select a company</p>
              <p className="text-xs mt-1 max-w-sm">
                Choose an onboarded company from the left to paste or edit what the AI speaks.
              </p>
            </div>
          ) : (
            <>
              <div className="px-5 py-4 border-b border-zinc-100 flex flex-col sm:flex-row sm:items-center justify-between gap-3">
                <div className="min-w-0">
                  <h2 className="text-sm font-bold text-zinc-900 truncate">{selected.business_name}</h2>
                  <p className="text-[11px] text-zinc-500 mt-0.5">
                    {selected.client_id}
                    {selected.language ? ` · ${selected.language}` : ''}
                    {selected.agent_name ? ` · ${selected.agent_name}` : ''}
                  </p>
                </div>
                <button
                  type="button"
                  onClick={handleSave}
                  disabled={saving || !dirty}
                  className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl bg-zinc-900 hover:bg-zinc-800 text-white text-xs font-semibold transition disabled:opacity-40 shrink-0"
                >
                  <Save className={`w-3.5 h-3.5 ${saving ? 'animate-pulse' : ''}`} />
                  {saving ? 'Saving…' : dirty ? 'Save concept' : 'Saved'}
                </button>
              </div>

              {message && (
                <div
                  className={`mx-5 mt-3 px-3 py-2 rounded-xl text-[11px] flex items-center gap-2 border ${
                    message.type === 'ok'
                      ? 'bg-emerald-50 border-emerald-200 text-emerald-900'
                      : 'bg-red-50 border-red-200 text-red-800'
                  }`}
                >
                  {message.type === 'ok' ? (
                    <CheckCircle2 className="w-3.5 h-3.5 shrink-0" />
                  ) : (
                    <AlertCircle className="w-3.5 h-3.5 shrink-0" />
                  )}
                  {message.text}
                </div>
              )}

              <div className="p-5 flex-1 flex flex-col gap-2">
                <label className="text-[11px] font-semibold text-zinc-700 flex items-center gap-1.5">
                  <Bot className="w-3.5 h-3.5 text-violet-600" />
                  What the AI speaks (company concept)
                </label>
                <p className="text-[10px] text-zinc-400">
                  Paste scripts, product pitch, objection handling, language tone, appointment goals —
                  anything the voice agent should follow for this company.
                </p>
                <textarea
                  value={concept}
                  onChange={(e) => setConcept(e.target.value)}
                  placeholder={`Example:\nYou are the AI voice agent for ${selected.business_name}.\nSpeak in polite Telugu. Introduce the business, understand the lead's requirement and budget, answer FAQs, and book a site visit or consultation. Never invent offers that are not listed here…`}
                  className="w-full flex-1 min-h-[360px] px-3.5 py-3 text-xs leading-relaxed font-mono bg-zinc-50 border border-zinc-200 rounded-xl text-zinc-900 placeholder:text-zinc-400 focus:outline-none focus:ring-1 focus:ring-violet-600 resize-y"
                />
                <div className="flex justify-between text-[10px] text-zinc-400">
                  <span>{concept.length.toLocaleString()} characters</span>
                  {dirty && <span className="text-amber-600 font-medium">Unsaved changes</span>}
                </div>
              </div>
            </>
          )}
        </div>
      </div>
    </div>
  );
};
