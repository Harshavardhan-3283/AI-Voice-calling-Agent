import { useEffect, useState } from 'react';

/**
 * Bumps when the browser tab becomes visible again so page hosts remount
 * and refetch without a manual refresh.
 */
export function useVisitEpoch(): number {
  const [epoch, setEpoch] = useState(0);

  useEffect(() => {
    const onVisibility = () => {
      if (document.visibilityState === 'visible') {
        setEpoch((n) => n + 1);
      }
    };
    document.addEventListener('visibilitychange', onVisibility);
    return () => document.removeEventListener('visibilitychange', onVisibility);
  }, []);

  return epoch;
}
