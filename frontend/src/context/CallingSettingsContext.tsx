import React, { createContext, useContext, useCallback } from 'react';
import type { CallingSettings } from '../types';

/**
 * Platform policy: auto-retry is always on (1 hour) for Busy / Not Answered /
 * Failed / Connection Issue. The Settings UI for this was removed.
 */
const PLATFORM_AUTO_CALLING = true;

interface CallingSettingsContextType {
  settings: CallingSettings | null;
  autoCallingEnabled: boolean;
  loading: boolean;
  error: string | null;
  refreshSettings: () => Promise<CallingSettings | null>;
  updateSettings: (payload: Partial<CallingSettings>) => Promise<CallingSettings>;
}

const CallingSettingsContext = createContext<CallingSettingsContextType | undefined>(undefined);

export const CALLING_SETTINGS_UPDATED_EVENT = 'calling_settings_updated';

export const CallingSettingsProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const refreshSettings = useCallback(async (): Promise<CallingSettings | null> => null, []);

  const updateSettings = useCallback(
    async (_payload: Partial<CallingSettings>): Promise<CallingSettings> => {
      throw new Error('Calling settings are platform-managed in Phase 1.');
    },
    []
  );

  return (
    <CallingSettingsContext.Provider
      value={{
        settings: null,
        autoCallingEnabled: PLATFORM_AUTO_CALLING,
        loading: false,
        error: null,
        refreshSettings,
        updateSettings,
      }}
    >
      {children}
    </CallingSettingsContext.Provider>
  );
};

/** Safe defaults when CallDetailDrawer mounts outside the client portal provider. */
const FALLBACK_CALLING_SETTINGS: CallingSettingsContextType = {
  settings: null,
  autoCallingEnabled: PLATFORM_AUTO_CALLING,
  loading: false,
  error: null,
  refreshSettings: async () => null,
  updateSettings: async () => {
    throw new Error('Calling settings are only available in the client portal');
  },
};

export function useCallingSettings(): CallingSettingsContextType {
  const context = useContext(CallingSettingsContext);
  return context ?? FALLBACK_CALLING_SETTINGS;
}
