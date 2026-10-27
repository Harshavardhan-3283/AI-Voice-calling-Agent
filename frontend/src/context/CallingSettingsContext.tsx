import React, { createContext, useContext, useEffect, useState, useCallback } from 'react';
import { api } from '../services/api';
import type { CallingSettings } from '../types';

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
  const [autoCallingEnabled, setAutoCallingEnabled] = useState<boolean>(false);
  const [loading, setLoading] = useState<boolean>(true);
  const [error, setError] = useState<string | null>(null);

  const refreshSettings = useCallback(async (): Promise<CallingSettings | null> => {
    try {
      setError(null);
      const data = await api.getCallingSettings();
      setSettings(data);
      setAutoCallingEnabled(Boolean(data?.auto_call_failed_attempts));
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
    async (payload: Partial<CallingSettings>): Promise<CallingSettings> => {
      // Optimistic update
      if (typeof payload.auto_call_failed_attempts === 'boolean') {
        setAutoCallingEnabled(payload.auto_call_failed_attempts);
      }
      try {
        const updated = await api.updateCallingSettings(payload);
        setSettings(updated);
        setAutoCallingEnabled(Boolean(updated.auto_call_failed_attempts));
        window.dispatchEvent(
          new CustomEvent(CALLING_SETTINGS_UPDATED_EVENT, { detail: updated })
        );
        return updated;
      } catch (err: any) {
        // Rollback
        await refreshSettings();
        throw err;
      }
    },
    [refreshSettings]
  );

  useEffect(() => {
    refreshSettings();

    const handleExternalUpdate = (evt: Event) => {
      const custom = evt as CustomEvent<CallingSettings>;
      if (custom.detail) {
        setSettings(custom.detail);
        setAutoCallingEnabled(Boolean(custom.detail.auto_call_failed_attempts));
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
        autoCallingEnabled,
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

/** Safe defaults when CallDetailDrawer (or similar) mounts outside the client portal provider — e.g. Company Admin. */
const FALLBACK_CALLING_SETTINGS: CallingSettingsContextType = {
  settings: null,
  autoCallingEnabled: false,
  loading: false,
  error: null,
  refreshSettings: async () => null,
  updateSettings: async () => {
    throw new Error('Calling settings are only available in the client portal');
  },
};

export function useCallingSettings(): CallingSettingsContextType {
  const context = useContext(CallingSettingsContext);
  // Do not throw — missing provider used to blank the entire admin portal after login
  // because CompanyAdminApp always mounts CallDetailDrawer without CallingSettingsProvider.
  return context ?? FALLBACK_CALLING_SETTINGS;
}
