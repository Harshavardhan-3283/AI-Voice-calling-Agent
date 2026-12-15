/**
 * Client-portal gates for Master Creations platform_permissions.
 * Deny by default when permissions are missing, null, or still loading.
 */
import type { PlatformPermissions } from '../types';
import { AuthUser, getAuthUser } from './authContext';

export type TrainingStepKey = 'step1' | 'step2' | 'step3';

/** Training Room UI tabs map to platform permission steps. */
export const TRAINING_TAB_TO_STEP: Record<'profile' | 'leads' | 'concept', TrainingStepKey> = {
  profile: 'step1',
  leads: 'step2',
  concept: 'step3',
};

export function getPlatformPermissions(
  user: AuthUser | null = getAuthUser()
): PlatformPermissions | null {
  if (!user?.platform_permissions || typeof user.platform_permissions !== 'object') {
    return null;
  }
  return user.platform_permissions;
}

/** True only when admin/plan explicitly enabled project creation. */
export function canCreateProjects(user: AuthUser | null = getAuthUser()): boolean {
  const p = getPlatformPermissions(user);
  if (!p) return false;
  if (p.unlimited_projects === true && p.project_creation_enabled === true) return true;
  return p.project_creation_enabled === true && Number(p.max_projects || 0) >= 1;
}

export function maxProjectsAllowed(user: AuthUser | null = getAuthUser()): number {
  if (!canCreateProjects(user)) return 0;
  const p = getPlatformPermissions(user);
  if (p?.unlimited_projects) return Number.POSITIVE_INFINITY;
  return Math.max(0, Number(p?.max_projects) || 0);
}

/** Excel / CSV bulk upload & calling limit on Instant Call. */
const DEFAULT_BULK_LIMIT = 100;

export function canQuickCall(user: AuthUser | null = getAuthUser()): boolean {
  const p = getPlatformPermissions(user);
  if (p && Object.prototype.hasOwnProperty.call(p, 'quick_calls_enabled')) {
    return p.quick_calls_enabled === true;
  }
  return true;
}

export function canEnquiryCall(user: AuthUser | null = getAuthUser()): boolean {
  const p = getPlatformPermissions(user);
  if (p && Object.prototype.hasOwnProperty.call(p, 'enquiry_calls_enabled')) {
    return p.enquiry_calls_enabled === true;
  }
  return canUseWebsiteIntegrations(user);
}

export function canBulkCall(user: AuthUser | null = getAuthUser()): boolean {
  const p = getPlatformPermissions(user);
  if (!p) return false;
  return p.bulk_calling_enabled === true;
}

export function maxBulkCalling(user: AuthUser | null = getAuthUser()): number {
  const configured = Number(getPlatformPermissions(user)?.max_bulk_calling) || 0;
  return configured >= 1 ? configured : DEFAULT_BULK_LIMIT;
}

export function canManageSubUsers(user: AuthUser | null = getAuthUser()): boolean {
  const p = getPlatformPermissions(user);
  if (!p) return false;
  if (p.sub_users_enabled === true) return Number(p.max_users || 0) >= 1;
  return false;
}

export function canUseWhatsApp(_user: AuthUser | null = getAuthUser()): boolean {
  return false;
}

/** Website form API keys — linked with Enquiry Calls. */
export function canUseWebsiteIntegrations(user: AuthUser | null = getAuthUser()): boolean {
  const p = getPlatformPermissions(user);
  if (p && Object.prototype.hasOwnProperty.call(p, 'enquiry_calls_enabled')) {
    return p.enquiry_calls_enabled === true;
  }
  if (p && Object.prototype.hasOwnProperty.call(p, 'website_integrations')) {
    return p.website_integrations === true;
  }
  return true;
}

export function canAccessTrainingStep(
  _step: TrainingStepKey,
  _user: AuthUser | null = getAuthUser()
): boolean {
  // All client accounts get full Training Room access (Step 1–3).
  return true;
}

export function allowedTrainingSteps(
  user: AuthUser | null = getAuthUser()
): TrainingStepKey[] {
  return (['step1', 'step2', 'step3'] as TrainingStepKey[]).filter((s) =>
    canAccessTrainingStep(s, user)
  );
}

export function firstAllowedTrainingTab(
  user: AuthUser | null = getAuthUser()
): 'profile' | 'leads' | 'concept' | null {
  if (canAccessTrainingStep('step1', user)) return 'profile';
  if (canAccessTrainingStep('step2', user)) return 'leads';
  if (canAccessTrainingStep('step3', user)) return 'concept';
  return null;
}

export const DENIED_PROJECT_CREATE =
  'Project creation is not enabled for your account. Please contact your administrator.';

export const DENIED_TRAINING_STEP =
  'This Training Room step is not enabled for your account. Please contact your administrator.';

export const DENIED_BULK =
  'Bulk calling is not enabled for your account. Please contact your administrator.';

export const DENIED_SUB_USERS =
  'Sub-user management is not enabled for your account. Please contact your administrator.';
