import React, { useState, useEffect } from 'react';
import {
  Bot,
  Save,
  Languages,
  Mic,
  PhoneForwarded,
  Clock,
  BookOpen,
  Plus,
  FileText,
  HelpCircle,
  Link2,
  ShieldCheck,
  CheckCircle2
} from 'lucide-react';
import { AgentConfig, KnowledgeDocument } from '../types';
import { api } from '../services/api';
import { SUPPORTED_LANGUAGES, findLanguage } from '../utils/languages';

export const AgentPage: React.FC = () => {
  const [config, setConfig] = useState<AgentConfig | null>(null);
  const [knowledgeDocs, setKnowledgeDocs] = useState<KnowledgeDocument[]>([]);
  const [activeTab, setActiveTab] = useState<'profile' | 'behavior' | 'compliance' | 'knowledge'>('profile');
  const [saving, setSaving] = useState(false);
  const [savedSuccess, setSavedSuccess] = useState(false);

  // New knowledge doc modal
  const [showDocModal, setShowDocModal] = useState(false);
  const [newDoc, setNewDoc] = useState({ title: '', doc_type: 'TEXT', content: '', source_url: '' });

  useEffect(() => {
    api.getAgentConfig().then((c) => setConfig(c)).catch((err) => console.error(err));
    api.getKnowledgeDocs().then((docs) => setKnowledgeDocs(docs)).catch((err) => console.error(err));
  }, []);

  const handleSaveConfig = () => {
    if (!config) return;
    setSaving(true);
    api.updateAgentConfig(config)
      .then((updated) => {
        setConfig(updated);
        setSavedSuccess(true);
        setTimeout(() => setSavedSuccess(false), 3000);
      })
      .catch((err) => console.error(err))
      .finally(() => setSaving(false));
  };

  const handleAddKnowledge = (e: React.FormEvent) => {
    e.preventDefault();
    if (!newDoc.title || !newDoc.content) return;
    api.addKnowledgeDoc(newDoc).then((created) => {
      setKnowledgeDocs([created, ...knowledgeDocs]);
      setShowDocModal(false);
      setNewDoc({ title: '', doc_type: 'TEXT', content: '', source_url: '' });
    });
  };

  if (!config) {
    return (
      <div className="p-12 text-center text-xs text-zinc-400">
        Loading agent configuration...
      </div>
    );
  }

  return (
    <div className="space-y-6 pb-12">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <h2 className="text-xl font-bold text-[#111113] tracking-tight flex items-center gap-2">
            <Bot className="w-5 h-5 text-emerald-600" />
            Telugu Agent Configuration & Knowledge Base
          </h2>
          <p className="text-xs text-[#716a65] mt-0.5">
            Configure prompt engineering, speech synthesis, calling schedules, and RAG knowledge sources
          </p>
        </div>

        <div className="flex items-center gap-2">
          {savedSuccess && (
            <span className="text-xs font-semibold text-emerald-800 flex items-center gap-1 animate-in fade-in">
              <CheckCircle2 className="w-3.5 h-3.5" /> Saved!
            </span>
          )}
          <button
            onClick={handleSaveConfig}
            disabled={saving}
            className="px-4 py-2 bg-zinc-900 hover:bg-zinc-800 text-white rounded-xl text-xs font-semibold flex items-center gap-2 transition shadow-sm disabled:opacity-50"
          >
            <Save className="w-3.5 h-3.5" />
            <span>{saving ? 'Saving...' : 'Save Configuration'}</span>
          </button>
        </div>
      </div>

      {/* Tabs */}
      <div className="flex items-center gap-2 border-b border-[#ede0d5] pb-2 text-xs font-medium">
        <button
          onClick={() => setActiveTab('profile')}
          className={`px-4 py-2 rounded-full text-xs font-semibold transition cursor-pointer ${
            activeTab === 'profile'
              ? 'bg-[#111113] text-white shadow-2xs'
              : 'bg-[#f4ebe3] text-[#716a65] hover:text-[#111113] hover:bg-[#ede0d5]'
          }`}
        >
          Prompt & Voice Profile
        </button>
        <button
          onClick={() => setActiveTab('behavior')}
          className={`px-4 py-2 rounded-full text-xs font-semibold transition cursor-pointer ${
            activeTab === 'behavior'
              ? 'bg-[#111113] text-white shadow-2xs'
              : 'bg-[#f4ebe3] text-[#716a65] hover:text-[#111113] hover:bg-[#ede0d5]'
          }`}
        >
          Calling & Automation Rules
        </button>
        <button
          onClick={() => setActiveTab('compliance')}
          className={`px-4 py-2 rounded-full text-xs font-semibold transition cursor-pointer ${
            activeTab === 'compliance'
              ? 'bg-[#111113] text-white shadow-2xs'
              : 'bg-[#f4ebe3] text-[#716a65] hover:text-[#111113] hover:bg-[#ede0d5]'
          }`}
        >
          Compliance & Recording
        </button>
        <button
          onClick={() => setActiveTab('knowledge')}
          className={`px-4 py-2 rounded-full text-xs font-semibold transition cursor-pointer ${
            activeTab === 'knowledge'
              ? 'bg-[#111113] text-white shadow-2xs'
              : 'bg-[#f4ebe3] text-[#716a65] hover:text-[#111113] hover:bg-[#ede0d5]'
          }`}
        >
          Knowledge Base (RAG)
        </button>
      </div>

      {/* Tab 1: Profile */}
      {activeTab === 'profile' && (
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
          <div className="lg:col-span-8 bg-[#fdfaf7] border border-[#e6d8ce] rounded-2xl md:rounded-3xl p-6 shadow-xs space-y-4">
            <h3 className="text-sm font-semibold text-[#111113] tracking-tight">
              Prompt Instructions & Greeting
            </h3>

            {/* Greeting */}
            <div>
              <label className="text-xs font-medium text-[#111113] block mb-1">
                Telugu Initial Greeting Message (నమస్కారం)
              </label>
              <textarea
                rows={3}
                value={config.greeting_text}
                onChange={(e) => setConfig({ ...config, greeting_text: e.target.value })}
                className="w-full text-xs p-3 bg-[#fdfaf7] border border-[#e6d8ce] rounded-xl focus:outline-none focus:border-[#111113] text-[#111113] font-normal leading-relaxed"
              />
            </div>

            {/* English Transliteration */}
            <div>
              <label className="text-xs font-medium text-[#111113] block mb-1">
                English Translation / Subtitle
              </label>
              <input
                type="text"
                value={config.greeting_text_en || ''}
                onChange={(e) => setConfig({ ...config, greeting_text_en: e.target.value })}
                className="w-full text-xs px-3 py-2 bg-[#fdfaf7] border border-[#e6d8ce] rounded-xl focus:outline-none focus:border-[#111113] text-[#111113]"
              />
            </div>

            {/* System Instructions */}
            <div>
              <label className="text-xs font-medium text-[#111113] block mb-1">
                System Instructions (System Prompt)
              </label>
              <textarea
                rows={8}
                value={config.system_instructions}
                onChange={(e) => setConfig({ ...config, system_instructions: e.target.value })}
                className="w-full text-xs p-3 bg-[#fdfaf7] border border-[#e6d8ce] rounded-xl focus:outline-none focus:border-[#111113] text-[#111113] font-mono text-zinc-800 leading-relaxed"
              />
            </div>
          </div>

          {/* Voice Engine Box */}
          <div className="lg:col-span-4 bg-[#fdfaf7] border border-[#e6d8ce] rounded-2xl md:rounded-3xl p-6 shadow-xs space-y-4">
            <h3 className="text-sm font-semibold text-[#111113] tracking-tight">
              Acoustic Voice Settings
            </h3>

            <div>
              <label className="text-xs font-medium text-[#111113] block mb-1">Agent Name</label>
              <input
                type="text"
                value={config.name}
                onChange={(e) => setConfig({ ...config, name: e.target.value })}
                className="w-full text-xs px-3 py-2 bg-[#fdfaf7] border border-[#e6d8ce] rounded-xl focus:outline-none focus:border-[#111113] text-[#111113]"
              />
            </div>

            <div>
              <div className="flex items-center justify-between mb-1">
                <label className="text-xs font-medium text-[#111113]">Agent Spoken Language</label>
                <span className="text-[10px] font-semibold text-emerald-700 bg-emerald-50 px-1.5 py-0.5 rounded border border-emerald-200">
                  Multilingual Auto-Switch
                </span>
              </div>
              <select
                value={config.language || 'Telugu (తెలుగు)'}
                onChange={(e) => {
                  const selectedLang = findLanguage(e.target.value);
                  setConfig({
                    ...config,
                    language: selectedLang.label,
                    voice_id: selectedLang.defaultVoice,
                  });
                }}
                className="w-full text-xs px-3 py-2 bg-[#fdfaf7] border border-[#e6d8ce] rounded-xl focus:outline-none focus:border-[#111113] text-[#111113] font-medium"
              >
                {SUPPORTED_LANGUAGES.map((lang) => (
                  <option key={lang.code} value={lang.label}>
                    {lang.label}
                  </option>
                ))}
              </select>
              <p className="text-[10px] text-[#716a65] mt-1">
                Primary greeting & conversation language. If caller switches to English, Hindi, Kannada, Telugu, etc. during the call, the agent seamlessly responds in their language.
              </p>
            </div>

            <div>
              <label className="text-xs font-medium text-[#111113] block mb-1">
                {findLanguage(config.language).name} Voice Model
              </label>
              <select
                value={config.voice_id}
                onChange={(e) => setConfig({ ...config, voice_id: e.target.value })}
                className="w-full text-xs px-3 py-2 bg-[#fdfaf7] border border-[#e6d8ce] rounded-xl focus:outline-none focus:border-[#111113] text-[#111113]"
              >
                {findLanguage(config.language).availableVoices.map((v) => (
                  <option key={v.id} value={v.id}>
                    {v.name}
                  </option>
                ))}
              </select>
            </div>
          </div>
        </div>
      )}

      {/* Tab 2: Behavior */}
      {activeTab === 'behavior' && (
        <div className="bg-[#fdfaf7] border border-[#e6d8ce] rounded-2xl md:rounded-3xl p-6 shadow-xs space-y-4 max-w-3xl">
          <h3 className="text-sm font-semibold text-[#111113] tracking-tight">
            Calling Schedule & Retry Rules
          </h3>

          <div className="grid grid-cols-2 gap-4 text-xs">
            <div>
              <label className="font-medium text-[#111113] block mb-1">Max Call Duration (Seconds)</label>
              <input
                type="number"
                value={config.max_call_duration_seconds}
                onChange={(e) => setConfig({ ...config, max_call_duration_seconds: parseInt(e.target.value) })}
                className="w-full px-3 py-2 bg-zinc-50 border border-zinc-200 rounded-lg font-mono"
              />
            </div>

            <div>
              <label className="font-medium text-[#111113] block mb-1">Max Retries on No-Answer</label>
              <input
                type="number"
                value={config.max_retries}
                onChange={(e) => setConfig({ ...config, max_retries: parseInt(e.target.value) })}
                className="w-full px-3 py-2 bg-zinc-50 border border-zinc-200 rounded-lg font-mono"
              />
            </div>

            <div>
              <label className="font-medium text-[#111113] block mb-1">Retry Interval (Minutes)</label>
              <input
                type="number"
                value={config.retry_interval_minutes}
                onChange={(e) => setConfig({ ...config, retry_interval_minutes: parseInt(e.target.value) })}
                className="w-full px-3 py-2 bg-zinc-50 border border-zinc-200 rounded-lg font-mono"
              />
            </div>

            <div>
              <label className="font-medium text-[#111113] block mb-1">Business Hours Only</label>
              <div className="flex items-center gap-2 mt-2">
                <input
                  type="checkbox"
                  checked={config.business_hours_only}
                  onChange={(e) => setConfig({ ...config, business_hours_only: e.target.checked })}
                  className="rounded border-zinc-300 text-[#111113] focus:ring-zinc-900"
                />
                <span className="text-[#716a65]">Restrict calling to active business hours</span>
              </div>
            </div>

            <div>
              <label className="font-medium text-[#111113] block mb-1">Allowed Start Time</label>
              <input
                type="time"
                value={config.allowed_start_time}
                onChange={(e) => setConfig({ ...config, allowed_start_time: e.target.value })}
                className="w-full px-3 py-2 bg-zinc-50 border border-zinc-200 rounded-lg font-mono"
              />
            </div>

            <div>
              <label className="font-medium text-[#111113] block mb-1">Allowed End Time</label>
              <input
                type="time"
                value={config.allowed_end_time}
                onChange={(e) => setConfig({ ...config, allowed_end_time: e.target.value })}
                className="w-full px-3 py-2 bg-zinc-50 border border-zinc-200 rounded-lg font-mono"
              />
            </div>
          </div>
        </div>
      )}

      {/* Tab 3: Compliance & Recording */}
      {activeTab === 'compliance' && (
        <div className="bg-[#fdfaf7] border border-[#e6d8ce] rounded-2xl md:rounded-3xl p-6 shadow-xs space-y-4 max-w-3xl">
          <h3 className="text-sm font-semibold text-[#111113] tracking-tight flex items-center gap-2">
            <ShieldCheck className="w-4 h-4 text-emerald-600" />
            Compliance, Audio Recording & Retention
          </h3>

          <div className="space-y-4 text-xs">
            <div className="flex items-center justify-between p-3 bg-zinc-50 rounded-lg border border-zinc-200">
              <div>
                <div className="font-semibold text-[#111113]">Dual-Channel Recording</div>
                <div className="text-[#716a65]">Record full AI and customer audio tracks with automated storage sync</div>
              </div>
              <input
                type="checkbox"
                checked={config.recording_enabled}
                onChange={(e) => setConfig({ ...config, recording_enabled: e.target.checked })}
                className="h-4 w-4 rounded border-zinc-300 text-[#111113] focus:ring-zinc-900"
              />
            </div>

            <div className="flex items-center justify-between p-3 bg-zinc-50 rounded-lg border border-zinc-200">
              <div>
                <div className="font-semibold text-[#111113]">Consent Announcement</div>
                <div className="text-[#716a65]">Play call recording consent disclaimer in Telugu at session start</div>
              </div>
              <input
                type="checkbox"
                checked={config.consent_announcement_enabled}
                onChange={(e) => setConfig({ ...config, consent_announcement_enabled: e.target.checked })}
                className="h-4 w-4 rounded border-zinc-300 text-[#111113] focus:ring-zinc-900"
              />
            </div>

            <div>
              <label className="font-medium text-[#111113] block mb-1">Recording Retention Period (Days)</label>
              <input
                type="number"
                value={config.retention_days}
                onChange={(e) => setConfig({ ...config, retention_days: parseInt(e.target.value) })}
                className="w-full px-3 py-2 bg-zinc-50 border border-zinc-200 rounded-lg font-mono text-xs"
              />
            </div>
          </div>
        </div>
      )}

      {/* Tab 4: Knowledge Base */}
      {activeTab === 'knowledge' && (
        <div className="space-y-4">
          <div className="flex items-center justify-between">
            <h3 className="text-sm font-semibold text-[#111113] tracking-tight">
              Knowledge Documents & FAQ Sources
            </h3>
            <button
              onClick={() => setShowDocModal(true)}
              className="px-3.5 py-1.5 bg-zinc-900 text-white rounded-lg text-xs font-semibold hover:bg-zinc-800 flex items-center gap-1.5"
            >
              <Plus className="w-3.5 h-3.5" />
              <span>Add Knowledge Document</span>
            </button>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            {knowledgeDocs.map((doc) => (
              <div key={doc.id} className="p-4 bg-white border border-zinc-200/80 rounded-xl shadow-card space-y-2">
                <div className="flex items-center justify-between">
                  <span className="text-xs font-mono font-semibold px-2 py-0.5 rounded bg-zinc-100 text-[#111113]">
                    {doc.doc_type}
                  </span>
                  <span className="text-[10px] font-semibold text-emerald-800 bg-emerald-50 px-2 py-0.5 rounded border border-emerald-200">
                    {doc.status}
                  </span>
                </div>
                <h4 className="text-xs font-bold text-[#111113]">{doc.title}</h4>
                <p className="text-xs text-[#716a65] line-clamp-3 leading-relaxed">{doc.content}</p>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Knowledge Modal */}
      {showDocModal && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 backdrop-blur-xs p-4 animate-in fade-in">
          <div className="bg-white rounded-2xl p-6 w-full max-w-md shadow-modal border border-zinc-200">
            <h3 className="text-base font-bold text-[#111113] mb-4">Add Knowledge Document</h3>
            <form onSubmit={handleAddKnowledge} className="space-y-3.5">
              <div>
                <label className="text-xs font-medium text-[#111113] block mb-1">Document Title *</label>
                <input
                  type="text"
                  required
                  value={newDoc.title}
                  onChange={(e) => setNewDoc({ ...newDoc, title: e.target.value })}
                  className="w-full text-xs px-3 py-2 border border-zinc-200 rounded-lg focus:outline-none focus:border-zinc-900"
                  placeholder="e.g. Commercial Pricing FAQ 2026"
                />
              </div>

              <div>
                <label className="text-xs font-medium text-[#111113] block mb-1">Type</label>
                <select
                  value={newDoc.doc_type}
                  onChange={(e) => setNewDoc({ ...newDoc, doc_type: e.target.value })}
                  className="w-full text-xs px-3 py-2 border border-zinc-200 rounded-lg focus:outline-none focus:border-zinc-900"
                >
                  <option value="TEXT">Text Information</option>
                  <option value="FAQ">FAQ Questions</option>
                  <option value="URL">Website URL</option>
                </select>
              </div>

              <div>
                <label className="text-xs font-medium text-[#111113] block mb-1">Content / Knowledge *</label>
                <textarea
                  rows={4}
                  required
                  value={newDoc.content}
                  onChange={(e) => setNewDoc({ ...newDoc, content: e.target.value })}
                  className="w-full text-xs p-3 border border-zinc-200 rounded-lg focus:outline-none focus:border-zinc-900"
                  placeholder="Provide facts, pricing, answers, or Telugu context..."
                />
              </div>

              <div className="flex items-center justify-end gap-2 pt-3 border-t border-zinc-100">
                <button
                  type="button"
                  onClick={() => setShowDocModal(false)}
                  className="px-3.5 py-1.5 rounded-lg border border-zinc-200 text-xs font-medium text-[#716a65] hover:bg-zinc-50"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  className="px-4 py-1.5 rounded-lg bg-zinc-900 text-white text-xs font-semibold hover:bg-zinc-800"
                >
                  Index Document
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
};
