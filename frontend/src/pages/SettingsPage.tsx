import React from 'react';
import { Building2, KeyRound, Sliders } from 'lucide-react';
import { FollowUpSettingsSection } from '../components/settings/FollowUpSettingsSection';
import { CallingSettingsSection } from '../components/settings/CallingSettingsSection';
import { getAuthUser } from '../services/authContext';
import { canUseWebsiteIntegrations } from '../services/platformAccess';

export const SettingsPage: React.FC = () => {
  const user = getAuthUser();
  const whatsappOn = Boolean(user?.platform_permissions?.whatsapp_integration);
  const websiteOn = canUseWebsiteIntegrations(user);

  return (
    <div className="space-y-4 pb-12 max-w-5xl">
      <div className="flex items-center justify-between bg-white px-4 py-3 rounded-xl border border-zinc-200/80 shadow-subtle">
        <div className="flex items-center gap-2.5">
          <div className="w-7 h-7 rounded-lg bg-emerald-50 text-emerald-700 flex items-center justify-center font-bold shadow-2xs">
            <Sliders className="w-3.5 h-3.5 text-emerald-600" />
          </div>
          <div>
            <h2 className="text-xs font-bold text-zinc-950 tracking-tight">
              Calling &amp; Follow-up Settings
            </h2>
            <p className="text-[11px] text-zinc-500">
              Configure automated retry schedules
              {whatsappOn ? ', and WhatsApp post-call follow-ups' : ''}
            </p>
          </div>
        </div>
      </div>

      <CallingSettingsSection />

      {/* Post-Call WhatsApp Follow-up */}
      {whatsappOn ? (
        <FollowUpSettingsSection />
      ) : (
        <div className="bg-zinc-50 border border-zinc-200 rounded-xl px-4 py-3 text-[11px] text-zinc-500">
          WhatsApp follow-up is disabled for this account. Ask your platform admin to enable it in
          Platform Permissions.
        </div>
      )}

      {/* Voice Agent Knowledge Pack */}
      <div className="bg-white rounded-2xl border border-zinc-200/80 shadow-subtle overflow-hidden">
        <div className="px-5 py-4 border-b border-zinc-100 flex items-center justify-between">
          <div>
            <h3 className="text-sm font-bold text-zinc-900 flex items-center gap-2">
              <Building2 className="w-4 h-4 text-emerald-600" />
              Voice Agent Knowledge (Telugu Real Estate Pack)
            </h3>
            <p className="text-[11px] text-zinc-500 mt-0.5">
              Manage builder profile, project facts, draft generation, and approved knowledge versions for live calls.
            </p>
          </div>
          <button
            onClick={() => {
              window.location.hash = '#knowledge';
            }}
            className="px-3.5 py-1.5 rounded-xl bg-zinc-900 hover:bg-zinc-800 text-white text-xs font-medium transition shadow-sm"
          >
            Open Knowledge Studio
          </button>
        </div>
      </div>

      {/* Website Integration & API Keys */}
      {websiteOn && (
        <div className="bg-white rounded-2xl border border-zinc-200/80 shadow-subtle overflow-hidden">
          <div className="px-5 py-4 border-b border-zinc-100 flex items-center justify-between">
            <div>
              <h3 className="text-sm font-bold text-zinc-900 flex items-center gap-2">
                <KeyRound className="w-4 h-4 text-emerald-600" />
                Website Integration & API Keys
              </h3>
              <p className="text-[11px] text-zinc-500 mt-0.5">
                Configure publishable/secret API keys, automated voice call outreach triggers, embed forms, and test submissions.
              </p>
            </div>
            <button
              onClick={() => {
                window.location.hash = '#api-key';
              }}
              className="px-3.5 py-1.5 rounded-xl bg-zinc-900 hover:bg-zinc-800 text-white text-xs font-medium transition shadow-sm"
            >
              Manage API Keys
            </button>
          </div>
        </div>
      )}

    </div>
  );
};

export default SettingsPage;
