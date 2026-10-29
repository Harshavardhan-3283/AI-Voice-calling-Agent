import React from 'react';

/**
 * Calling Settings UI removed — auto-retry is platform-fixed
 * (Busy / Not Answered / Failed / Connection Issue → retry after 1 hour).
 * Kept as a no-op export so any stale imports do not break the build.
 */
export const CallingSettingsSection: React.FC = () => null;

export default CallingSettingsSection;
