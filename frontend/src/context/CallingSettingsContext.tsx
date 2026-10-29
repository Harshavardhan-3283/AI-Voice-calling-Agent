import React, { createContext, useContext, useEffect, useState, useCallback } from 'react';
import { api } from '../services/api';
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

export const CALLING_SETTINGS_UPDATED_EVENT = 'devdoes_calling_settings_updated';

export const CallingSettingsProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const [settings, setSettings] = useState<CallingSettings | null>(null);
  const [loading, setLoading] = useState<boolean>(true);
  const [error, setError] = useState<string | null>(null);

  const refreshSettings = useCallback(async (): Promise<CallingSettings | null> => {
    try {
      setError(null);
      const data = await api.getCallingSettings();
      setSettings(data);
      return data;
    } catch (err: any) {
      console.warn('[CallingSettingsContext] Failed to load settings:', err);
      setError(err?.message || 'Failed to load calling settings');
      return null;
    } finally {
      setLoading(false);
    }
  }, []);

  const updateSettings = useCallback(
    async (_payload: Partial<CallingSettings>): Promise<CallingSettings> => {
      // Client overrides are ignored — policy is platform-fixed.
      const current = await refreshSettings();
      if (!current) {
        throw new Error('Calling settings unavailable');
      }
      return current;
    },
    [refreshSettings]
  );

  useEffect(() => {
    refreshSettings();

    const handleExternalUpdate = (evt: Event) => {
      const custom = evt as CustomEvent<CallingSettings>;
      if (custom.detail) {
        setSettings(custom.detail);
      } else {
        refreshSettings();
      }
    };

    window.addEventListener(CALLING_SETTINGS_UPDATED_EVENT, handleExternalUpdate);
    return () => {
      window.removeEventListener(CALLING_SETTINGS_UPDATED_EVENT, handleExternalUpdate);
    };
  }, [refreshSettings]);

  return (
    <CallingSettingsContext.Provider
      value={{
        settings,
        autoCallingEnabled: PLATFORM_AUTO_CALLING,
        loading,
        error,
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
