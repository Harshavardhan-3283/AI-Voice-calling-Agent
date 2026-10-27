import React from 'react';
import { Sliders } from 'lucide-react';
import { FollowUpSettingsSection } from '../components/settings/FollowUpSettingsSection';
import { CallingSettingsSection } from '../components/settings/CallingSettingsSection';

export const SettingsPage: React.FC = () => {
  return (
    <div className="space-y-4 pb-12 max-w-5xl">
      {/* Page Header */}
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
              Configure automated retry schedules, parameters, and WhatsApp post-call follow-ups
            </p>
          </div>
        </div>
      </div>

      {/* Calling Settings: Auto-Call & Retry */}
      <CallingSettingsSection />

      {/* Post-Call WhatsApp Follow-up */}
      <FollowUpSettingsSection />
    </div>
  );
};

export default SettingsPage;
