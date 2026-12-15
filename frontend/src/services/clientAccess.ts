import {
  canUserManageProjects,
  type AuthUser,
} from './authContext';
import {
  canBulkCall,
  canEnquiryCall,
  canManageSubUsers,
  canQuickCall,
  canUseWebsiteIntegrations,
} from './platformAccess';

export const VALID_CLIENT_PAGES = [
  'dashboard',
  'projects',
  'buy-number',
  'training-room',
  'overall-dashboard',
  'instant-call',
  'instant-call-auto',
  'instant-call-form',
  'instant-call-manual',
  'api-key',
  'analytics',
  'manage-users',
  'profile',
];

function getMergedPages(
  user: AuthUser,
  projectId: string
): { basePages: Record<string, boolean>; currentPages: Record<string, boolean> } {
  const perms = user.permissions;
  const basePages = perms?.pages || {};
  let currentPages = { ...basePages };
  if (
    projectId !== 'ALL' &&
    perms?.project_permissions &&
    perms.project_permissions[projectId]
  ) {
    currentPages = { ...currentPages, ...perms.project_permissions[projectId] };
  }
  return { basePages, currentPages };
}

export function isPageAllowed(
  pageId: string,
  user: AuthUser | null,
  projectId: string = 'ALL'
): boolean {
  if (!user || !VALID_CLIENT_PAGES.includes(pageId)) return false;
  if (pageId === 'profile') return true;

  // Platform-level plan permissions apply to every account in the client portal,
  // including the primary client Super Admin account.
  if (pageId === 'manage-users' && !canManageSubUsers(user)) return false;
  if (pageId === 'instant-call-auto' && !canQuickCall(user)) return false;
  if (pageId === 'instant-call-form' && !canEnquiryCall(user)) return false;
  if (pageId === 'instant-call-manual' && !canBulkCall(user)) return false;
  if (pageId === 'api-key' && (!canEnquiryCall(user) || !canUseWebsiteIntegrations(user))) {
    return false;
  }
  if (pageId === 'instant-call') {
    return (
      isPageAllowed('instant-call-auto', user, projectId) ||
      isPageAllowed('instant-call-form', user, projectId) ||
      isPageAllowed('instant-call-manual', user, projectId)
    );
  }

  if (user.is_super_admin) return true;
  if (!user.permissions) return true;

  const { basePages, currentPages } = getMergedPages(user, projectId);

  switch (pageId) {
    case 'manage-users':
      return canManageSubUsers(user) && Boolean(user.is_super_admin || basePages['manage-users']);

    case 'buy-number':
      return canUserManageProjects(user) || Boolean(basePages['buy-number']);

    case 'overall-dashboard':
      return Boolean(user.is_super_admin || basePages['overall-dashboard']);

    case 'projects':
      return Boolean(currentPages['projects']);

    case 'dashboard':
      return Boolean(currentPages['dashboard']);

    case 'training-room':
      return Boolean(currentPages['training-room']);

    case 'analytics':
      return Boolean(currentPages['analytics']);

    case 'instant-call-auto':
      return typeof currentPages['instant-call-auto'] === 'boolean'
        ? currentPages['instant-call-auto']
        : Boolean(currentPages['instant-call']);

    case 'instant-call-form':
      if (typeof currentPages['instant-call-form'] === 'boolean') {
        return currentPages['instant-call-form'];
      }
      if (typeof currentPages['instant-call-auto'] === 'boolean') {
        return currentPages['instant-call-auto'];
      }
      return Boolean(currentPages['instant-call']);

    case 'instant-call-manual':
      return typeof currentPages['instant-call-manual'] === 'boolean'
        ? currentPages['instant-call-manual']
        : Boolean(currentPages['instant-call']);

    case 'instant-call':
      return (
        isPageAllowed('instant-call-auto', user, projectId) ||
        isPageAllowed('instant-call-form', user, projectId) ||
        isPageAllowed('instant-call-manual', user, projectId)
      );

    case 'api-key':
      return Boolean(
        typeof currentPages['instant-call-form'] === 'boolean'
          ? currentPages['instant-call-form']
          : currentPages['api-key']
      );

    default:
      return false;
  }
}

export function getFirstAllowedInstantCallPage(
  user: AuthUser | null,
  projectId: string = 'ALL'
): 'instant-call-auto' | 'instant-call-form' | 'instant-call-manual' {
  const candidates: Array<'instant-call-auto' | 'instant-call-form' | 'instant-call-manual'> = [
    'instant-call-auto',
    'instant-call-form',
    'instant-call-manual',
  ];
  for (const page of candidates) {
    if (isPageAllowed(page, user, projectId)) return page;
  }
  return 'instant-call-auto';
}

export function getFirstAllowedPage(user: AuthUser | null, projectId: string = 'ALL'): string {
  if (!user || user.is_super_admin) return 'dashboard';

  const candidatePages = [
    'dashboard',
    'projects',
    'buy-number',
    'training-room',
    'overall-dashboard',
    'instant-call-auto',
    'instant-call-form',
    'instant-call-manual',
    'api-key',
    'analytics',
    'manage-users',
  ];

  for (const page of candidatePages) {
    if (isPageAllowed(page, user, projectId)) {
      return page;
    }
  }

  return 'profile';
}
