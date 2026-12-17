import { useEffect, useState } from 'react';

/**
 * Tracks whether the user has entered something into a form control on the
 * current page that has not been submitted yet. While a form is dirty we must
 * not remount the page, otherwise returning to the browser tab would wipe
 * everything the user typed.
 */
let formDirty = false;

function isFormControl(target: EventTarget | null): boolean {
  if (!(target instanceof HTMLElement)) return false;
  if (target.isContentEditable) return true;

  const tag = target.tagName;
  if (tag === 'TEXTAREA' || tag === 'SELECT') return true;
  if (tag !== 'INPUT') return false;

  const input = target as HTMLInputElement;
  if (['button', 'submit', 'reset', 'hidden'].includes(input.type)) return false;

  // Search / filter boxes shouldn't hold back list refreshes.
  const hint = `${input.name} ${input.id} ${input.placeholder} ${
    input.getAttribute('aria-label') || ''
  }`.toLowerCase();
  if (input.type === 'search' || hint.includes('search') || hint.includes('filter')) {
    return false;
  }
  return true;
}

/** Clear the dirty flag (e.g. after a successful save or navigation). */
export function clearFormDirty(): void {
  formDirty = false;
}

/**
 * Bumps when the browser tab becomes visible again so page hosts remount
 * and refetch without a manual refresh — but never while the user has
 * unsaved form input on screen.
 */
export function useVisitEpoch(): number {
  const [epoch, setEpoch] = useState(0);

  useEffect(() => {
    const markDirty = (event: Event) => {
      if (!event.isTrusted) return;
      if (isFormControl(event.target)) {
        formDirty = true;
      }
    };
    const onVisibility = () => {
      if (document.visibilityState === 'visible' && !formDirty) {
        setEpoch((n) => n + 1);
      }
    };
    // Submitting a form or navigating to another page means the user is done
    // with the current input, so refreshes may resume.
    const onSubmit = () => {
      formDirty = false;
    };
    const onNavigate = () => {
      formDirty = false;
    };

    document.addEventListener('input', markDirty, true);
    document.addEventListener('change', markDirty, true);
    document.addEventListener('submit', onSubmit, true);
    document.addEventListener('visibilitychange', onVisibility);
    window.addEventListener('hashchange', onNavigate);
    window.addEventListener('popstate', onNavigate);
    return () => {
      document.removeEventListener('input', markDirty, true);
      document.removeEventListener('change', markDirty, true);
      document.removeEventListener('submit', onSubmit, true);
      document.removeEventListener('visibilitychange', onVisibility);
      window.removeEventListener('hashchange', onNavigate);
      window.removeEventListener('popstate', onNavigate);
    };
  }, []);

  return epoch;
}
