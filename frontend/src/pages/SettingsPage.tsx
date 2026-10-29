import React from 'react';
import { Building2, KeyRound } from 'lucide-react';
import { FollowUpSettingsSection } from '../components/settings/FollowUpSettingsSection';
import { getAuthUser } from '../services/authContext';
import { canUseWebsiteIntegrations } from '../services/platformAccess';

export const SettingsPage: React.FC = () => {
  const user = getAuthUser();
  const whatsappOn = Boolean(user?.platform_permissions?.whatsapp_integration);
  const websiteOn = canUseWebsiteIntegrations(user);

  return (
    <div className="space-y-4 pb-12 max-w-5xl">
      <div className="flex flex-col sm:flex-row sm:items-start sm:justify-between gap-3">
        <div>
          <h2 className="text-xl font-bold tracking-tight text-zinc-950">Follow-up Settings</h2>
          <p className="text-xs text-zinc-600 mt-0.5">
            Busy, not answered, failed, and connection-issue calls retry automatically after 1 hour
            {whatsappOn ? '. Configure WhatsApp post-call follow-ups below' : ''}
          </p>
        </div>
      </div>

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
