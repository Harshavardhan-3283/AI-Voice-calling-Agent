import React, { useEffect, useState } from 'react';
import { PhoneCall, LogOut, RefreshCw, AlertCircle, ShieldAlert } from 'lucide-react';
import { api } from '../services/api';
import { AuthUser, canUserManageProjects } from '../services/authContext';
import { ProjectItem } from '../types';
import { VobizNumberPicker } from '../components/projects/VobizNumberPicker';

interface FirstNumberOnboardingPageProps {
  authUser: AuthUser | null;
  onCompleted: () => Promise<void> | void;
  onLogout: () => void;
}

export const FirstNumberOnboardingPage: React.FC<FirstNumberOnboardingPageProps> = ({
  authUser,
  onCompleted,
  onLogout,
}) => {
  const [projects, setProjects] = useState<ProjectItem[]>([]);
  const [selectedProjectId, setSelectedProjectId] = useState<string>('');
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const canManage = canUserManageProjects(authUser);

  const loadProjects = async () => {
    setLoading(true);
    setError(null);
    try {
      const list = await api.getProjects(false);
      const active = Array.isArray(list) ? list : [];
      setProjects(active);

      if (active.some((p) => Boolean(p.receiving_phone_number?.trim()))) {
        await onCompleted();
        return;
      }

      const preferred = active.find((p) => p.is_default) || active[0];
      if (preferred) {
        setSelectedProjectId((prev) =>
          prev && active.some((p) => p.id === prev) ? prev : preferred.id
        );
      }
    } catch (e: any) {
      setError(e?.message || 'Could not load workspace projects.');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadProjects();
  }, []);

  const targetProject =
    projects.find((p) => p.id === selectedProjectId) ||
    projects.find((p) => p.is_default) ||
    projects[0] ||
    null;

  return (
    <div className="min-h-screen bg-[#fbf7f4] text-[#111113] flex flex-col">
      <header className="border-b border-[#e6d8ce] bg-white/80 backdrop-blur px-6 py-3.5 flex items-center justify-between">
        <div className="flex items-center gap-2.5">
          <div className="w-9 h-9 rounded-xl bg-emerald-600 text-white flex items-center justify-center shadow-xs">
            <PhoneCall className="w-4 h-4" />
          </div>
          <div>
            <div className="text-sm font-bold text-[#111113]">
              {authUser?.organization_name || 'Workspace Setup'}
            </div>
            <div className="text-[11px] text-[#716a65]">
              First-time setup · Dedicated phone number required
            </div>
          </div>
        </div>
        <button
          type="button"
          onClick={onLogout}
          className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-zinc-200 text-xs font-medium text-[#716a65] hover:bg-zinc-50 hover:text-[#111113] cursor-pointer"
        >
          <LogOut className="w-3.5 h-3.5" /> Sign out
        </button>
      </header>

      <main className="flex-1 flex items-center justify-center p-4 sm:p-8">
        <div className="max-w-2xl w-full bg-white rounded-2xl border border-[#e6d8ce] shadow-xl p-6 space-y-5">
          <div className="space-y-1.5">
            <span className="inline-flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-wide px-2.5 py-0.5 rounded-full bg-emerald-50 text-emerald-700 border border-emerald-200">
              Step 1 of 1 · Phone Number Setup
            </span>
            <h1 className="text-xl font-bold text-[#111113]">
              Buy Your First AI Calling Number
            </h1>
            <p className="text-xs text-[#716a65] leading-relaxed">
              Before entering your CRM, purchase a dedicated phone number for your workspace.
              Later, every additional project you create can also have its own separate number.
            </p>
          </div>

          {error && (
            <div className="rounded-xl bg-rose-50 border border-rose-200 px-3.5 py-2.5 text-xs text-rose-700 flex items-center justify-between gap-3">
              <div className="flex items-center gap-2">
                <AlertCircle className="w-4 h-4 shrink-0" />
                <span>{error}</span>
              </div>
              <button
                type="button"
                onClick={loadProjects}
                className="px-2.5 py-1 rounded-md bg-white border border-rose-200 text-rose-700 font-semibold text-[11px] cursor-pointer"
              >
                Retry
              </button>
            </div>
          )}

          {loading ? (
            <div className="py-12 text-center text-xs text-[#716a65] flex items-center justify-center gap-2">
              <RefreshCw className="w-4 h-4 animate-spin" /> Loading your workspace project…
            </div>
          ) : !canManage ? (
            <div className="rounded-xl bg-amber-50 border border-amber-200 p-5 text-xs space-y-3">
              <div className="flex items-center gap-2 font-semibold text-amber-950">
                <ShieldAlert className="w-4 h-4 text-amber-600" />
                Waiting for Workspace Admin
              </div>
              <p className="text-amber-900 leading-relaxed">
                Your workspace does not have a phone number yet. Please ask your Client Super Admin
                to sign in and purchase your first Vobiz phone number.
              </p>
              <div className="flex items-center gap-2 pt-1">
                <button
                  type="button"
                  onClick={loadProjects}
                  className="px-3.5 py-2 rounded-lg bg-zinc-900 text-white font-semibold text-xs hover:bg-zinc-800 flex items-center gap-1.5 cursor-pointer"
                >
                  <RefreshCw className="w-3.5 h-3.5" /> Check Again
                </button>
              </div>
            </div>
          ) : !targetProject ? (
            <div className="rounded-xl bg-zinc-50 border border-zinc-200 p-5 text-xs text-[#716a65]">
              No active workspace project found. Please contact support or click Retry.
            </div>
          ) : (
            <div className="space-y-4">
              <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
                <span className="text-[#716a65] font-medium">Assigning first number to project:</span>
                {projects.length > 1 ? (
                  <select
                    value={targetProject.id}
                    onChange={(e) => setSelectedProjectId(e.target.value)}
                    className="rounded-lg border border-zinc-200 px-3 py-1.5 text-xs font-semibold text-[#111113] bg-white"
                  >
                    {projects.map((p) => (
                      <option key={p.id} value={p.id}>
                        {p.name} ({p.code})
                      </option>
                    ))}
                  </select>
                ) : (
                  <span className="font-semibold text-[#111113] bg-zinc-100 px-2.5 py-1 rounded-lg">
                    {targetProject.name} ({targetProject.code})
                  </span>
                )}
              </div>

              <VobizNumberPicker
                project={targetProject}
                allowUnassign={false}
                allowManualAssign={false}
                maxListHeightClass="max-h-[300px]"
                onUpdated={async () => {
                  await onCompleted();
                }}
              />
            </div>
          )}
        </div>
      </main>
    </div>
  );
};
