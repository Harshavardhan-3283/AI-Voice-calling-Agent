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

export function canBulkCall(user: AuthUser | null = getAuthUser()): boolean {
  const p = getPlatformPermissions(user);
  if (!p) return false;
  return p.bulk_calling_enabled === true && Number(p.max_bulk_calling || 0) >= 1;
}

export function maxBulkCalling(user: AuthUser | null = getAuthUser()): number {
  if (!canBulkCall(user)) return 0;
  return Math.max(0, Number(getPlatformPermissions(user)?.max_bulk_calling) || 0);
}

export function canManageSubUsers(user: AuthUser | null = getAuthUser()): boolean {
  const p = getPlatformPermissions(user);
  if (!p) return false;
  if (p.sub_users_enabled === true) return Number(p.max_users || 0) >= 1;
  return false;
}

export function canUseWhatsApp(user: AuthUser | null = getAuthUser()): boolean {
  const p = getPlatformPermissions(user);
  return Boolean(p?.whatsapp_integration === true);
}

/** Website form API keys — Business subscription (or explicit admin override). */
export function canUseWebsiteIntegrations(user: AuthUser | null = getAuthUser()): boolean {
  const mode = String((user as any)?.billing_mode || '').toUpperCase();
  const isSubscription = mode === 'SUBSCRIPTION';
  const p = getPlatformPermissions(user);
  if (isSubscription) {
    return p?.website_integrations === true;
  }
  // PAYG / admin-created: allow unless explicitly disabled
  if (p && Object.prototype.hasOwnProperty.call(p, 'website_integrations')) {
    return p.website_integrations === true;
  }
  return true;
}

export function canAccessTrainingStep(
  step: TrainingStepKey,
  user: AuthUser | null = getAuthUser()
): boolean {
  const p = getPlatformPermissions(user);
  if (!p?.training_room_steps) return false;
  return p.training_room_steps[step] === true;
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
