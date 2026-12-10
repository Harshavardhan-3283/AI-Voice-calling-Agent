import React from 'react';
import { KeyRound } from 'lucide-react';
import { getAuthUser } from '../services/authContext';
import { canUseWebsiteIntegrations } from '../services/platformAccess';

export const SettingsPage: React.FC = () => {
  const user = getAuthUser();
  const websiteOn = canUseWebsiteIntegrations(user);

  return (
    <div className="space-y-4 pb-12 max-w-5xl">
      <div className="flex flex-col sm:flex-row sm:items-start sm:justify-between gap-3">
        <div>
          <h2 className="text-xl font-bold tracking-tight text-[#111113]">Settings</h2>
          <p className="text-xs text-[#716a65] mt-0.5">
            Busy, not answered, failed, and connection-issue calls retry automatically after 1 hour.
          </p>
        </div>
      </div>


      {/* Website Integration & API Keys */}
      {websiteOn && (
        <div className="bg-[#fdfaf7] rounded-3xl border border-[#e6d8ce] shadow-xs overflow-hidden">
          <div className="px-5 py-4 border-b border-[#ede0d5] flex items-center justify-between">
            <div>
              <h3 className="text-sm font-bold text-[#111113] flex items-center gap-2">
                <KeyRound className="w-4 h-4 text-emerald-600" />
                Website Integration & API Keys
              </h3>
              <p className="text-xs text-[#716a65] mt-0.5">
                Configure publishable/secret API keys, automated voice call outreach triggers, embed forms, and test submissions.
              </p>
            </div>
            <button
              onClick={() => {
                window.location.hash = '#api-key';
              }}
              className="px-4 py-2 rounded-full bg-[#111113] hover:bg-black text-white text-xs font-semibold transition shadow-xs cursor-pointer"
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
