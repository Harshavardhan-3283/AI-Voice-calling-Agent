import React, { useState, useEffect, useCallback } from 'react';
import { ShieldAlert } from 'lucide-react';
import { Sidebar } from './components/layout/Sidebar';
import { Header } from './components/layout/Header';
import { CallsPage } from './pages/CallsPage';
import { InstantDialerPage } from './pages/InstantDialerPage';
import { ApiKeyPage } from './pages/ApiKeyPage';
import { AIAnalyticsPage } from './pages/AIAnalyticsPage';
import { ProjectsPage } from './pages/ProjectsPage';
import { TrainingRoomPage } from './pages/TrainingRoomPage';
import { OverallDashboardPage } from './pages/OverallDashboardPage';
import { TeamPage } from './pages/TeamPage';
import { ProfilePage } from './pages/ProfilePage';
import { LoginPage } from './pages/LoginPage';
import { ChangePasswordPage } from './pages/ChangePasswordPage';
import { CallDetailDrawer } from './components/calls/CallDetailDrawer';
import { CallingSettingsProvider } from './context/CallingSettingsContext';
import { wsClient } from './services/websocket';
import { CallSession } from './types';
import {
  clearSession,
  getAuthUser,
  isAuthenticated,
  mustChangePassword,
  updateAuthUser,
  type AuthUser,
} from './services/authContext';
import {
  canManageSubUsers,
  canUseWebsiteIntegrations,
} from './services/platformAccess';
import { api } from './services/api';
import { useVisitEpoch } from './hooks/useVisitEpoch';

const VALID_CLIENT_PAGES = [
  'dashboard',
  'projects',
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

export function isPageAllowed(
  pageId: string,
  user: AuthUser | null,
  projectId: string = 'ALL'
): boolean {
  if (!user || !VALID_CLIENT_PAGES.includes(pageId)) return false;
  if (user.is_super_admin) return true;
  if (pageId === 'profile') return true;

  const perms = user.permissions;
  if (!perms) return true;

  const basePages = perms.pages || {};
  let currentPages = { ...basePages };

  if (
    projectId !== 'ALL' &&
    perms.project_permissions &&
    perms.project_permissions[projectId]
  ) {
    currentPages = { ...currentPages, ...perms.project_permissions[projectId] };
  }

  switch (pageId) {
    case 'manage-users':
      // Platform plan gate wins over role pages / super-admin
      return canManageSubUsers(user) && Boolean(user.is_super_admin || basePages['manage-users']);

    case 'api-key':
      return canUseWebsiteIntegrations(user) && Boolean(currentPages['api-key']);

    case 'projects':
      return Boolean(basePages['projects']);

    case 'dashboard':
      return Boolean(currentPages['dashboard']);

    case 'overall-dashboard':
      return Boolean(user.is_super_admin || currentPages['overall-dashboard']);

    case 'training-room':
      // Full Training Room access for every client account
      return Boolean(currentPages['training-room']);

    case 'instant-call':
    case 'instant-call-auto':
    case 'instant-call-form':
      return Boolean(currentPages['instant-call'] || currentPages['instant-call-auto']);

    case 'instant-call-manual':
      return Boolean(currentPages['instant-call'] || currentPages['instant-call-manual']);

    case 'analytics':
      return Boolean(currentPages['analytics']);

    default:
      return false;
  }
}

export function getFirstAllowedPage(user: AuthUser | null, projectId: string = 'ALL'): string {
  if (!user || user.is_super_admin) return 'dashboard';

  const candidatePages = [
    'dashboard',
    'projects',
    'training-room',
    'overall-dashboard',
    'instant-call',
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

export function App() {
  const visitEpoch = useVisitEpoch();
  const getInitialClientPage = (): string => {
    try {
      const user = getAuthUser();
      const projId = localStorage.getItem('client_project_id') || 'ALL';
      const hash = window.location.hash.replace('#', '');
      if (hash && VALID_CLIENT_PAGES.includes(hash) && (!user || isPageAllowed(hash, user, projId))) {
        return hash;
      }
      const saved = localStorage.getItem('client_current_page');
      if (saved && VALID_CLIENT_PAGES.includes(saved) && (!user || isPageAllowed(saved, user, projId))) {
        return saved;
      }
      if (user) {
        return getFirstAllowedPage(user, projId);
      }
    } catch (e) {
      console.error(e);
    }
    return 'dashboard';
  };

  const [authReady, setAuthReady] = useState(false);
  const [loggedIn, setLoggedIn] = useState(false);
  const [sessionUser, setSessionUser] = useState<AuthUser | null>(() => getAuthUser());
  const [needsPasswordChange, setNeedsPasswordChange] = useState(false);
  const [currentPage, setCurrentPageState] = useState<string>(getInitialClientPage);
  const [isSidebarCollapsed, setIsSidebarCollapsed] = useState<boolean>(false);
  const [selectedCallId, setSelectedCallId] = useState<string | null>(null);
  const [selectedCallData, setSelectedCallData] = useState<CallSession | null>(null);
  const [liveCallActive, setLiveCallActive] = useState<boolean>(false);
  // Remount workspace pages when the selected project changes so they refetch scoped data
  const [projectWorkspaceKey, setProjectWorkspaceKey] = useState<string>(() => {
    try {
      return localStorage.getItem('client_project_id') || 'ALL';
    } catch {
      return 'ALL';
    }
  });

  const [globalCallingStats, setGlobalCallingStats] = useState<{
    totalSeconds: number;
    totalCalls: number;
  }>({ totalSeconds: 0, totalCalls: 0 });

  const loadGlobalCallingStats = useCallback(async () => {
    try {
      const pid = localStorage.getItem('client_project_id') || 'ALL';
      const data = await api.getOverallDashboard(pid);
      if (data?.statistics) {
        setGlobalCallingStats({
          totalSeconds: Number(data.statistics.total_duration_seconds) || 0,
          totalCalls: Number(data.statistics.all_calls) || 0,
        });
      }
    } catch {
      /* fallback to default */
    }
  }, []);

  useEffect(() => {
    const onProjectChanged = () => {
      try {
        const nextProjId = localStorage.getItem('client_project_id') || 'ALL';
        setProjectWorkspaceKey(nextProjId);
        loadGlobalCallingStats();
        const currentUser = getAuthUser();
        if (currentUser && !isPageAllowed(currentPage, currentUser, nextProjId)) {
          const fallback = getFirstAllowedPage(currentUser, nextProjId);
          setCurrentPage(fallback);
        }
      } catch {
        setProjectWorkspaceKey('ALL');
      }
    };
    window.addEventListener('client_project_changed', onProjectChanged);
    return () => window.removeEventListener('client_project_changed', onProjectChanged);
  }, [currentPage, loadGlobalCallingStats]);

  useEffect(() => {
    const pathname = window.location.pathname.toLowerCase();
    const hash = window.location.hash.toLowerCase();
    const searchParams = new URLSearchParams(window.location.search);
    const isLoginPath =
      pathname.includes('/login') ||
      hash.includes('login') ||
      searchParams.get('mode') === 'login';

    // Explicit /login must always ask for credentials — never resume a prior session
    if (isLoginPath) {
      void clearSession();
      setLoggedIn(false);
      setSessionUser(null);
      setNeedsPasswordChange(false);
      setAuthReady(true);
      return;
    }

    const ok = isAuthenticated();

    setLoggedIn(ok);
    setNeedsPasswordChange(ok && mustChangePassword());
    setAuthReady(true);
  }, []);

  // Guard against browser bfcache + back/forward re-entering the portal after logout
  useEffect(() => {
    const enforceSignedOut = () => {
      if (isAuthenticated()) return false;
      setLoggedIn(false);
      setSessionUser(null);
      setNeedsPasswordChange(false);
      setCurrentPageState('dashboard');
      try {
        const path = window.location.pathname.toLowerCase();
        if (!path.includes('/login')) {
          window.history.replaceState(null, '', '/login');
        }
      } catch {
        /* ignore */
      }
      return true;
    };

    const handlePageShow = (event: PageTransitionEvent) => {
      // Always re-check — bfcache can restore a logged-in React tree after logout
      if (enforceSignedOut()) return;
      if (event.persisted) {
        setLoggedIn(true);
        setSessionUser(getAuthUser());
        setNeedsPasswordChange(mustChangePassword());
        api.getMe().catch(() => {
          void clearSession();
          enforceSignedOut();
        });
      }
    };

    const handlePopState = () => {
      enforceSignedOut();
    };

    const handleFocus = () => {
      enforceSignedOut();
    };

    window.addEventListener('pageshow', handlePageShow);
    window.addEventListener('popstate', handlePopState);
    window.addEventListener('focus', handleFocus);
    return () => {
      window.removeEventListener('pageshow', handlePageShow);
      window.removeEventListener('popstate', handlePopState);
      window.removeEventListener('focus', handleFocus);
    };
  }, []);

  // Refresh the session user so role/permission changes apply without re-login
  useEffect(() => {
    if (!loggedIn) return;
    api
      .getMe()
      .then((u) => {
        updateAuthUser(u);
        setSessionUser(u);
        const projId = localStorage.getItem('client_project_id') || 'ALL';
        if (!isPageAllowed(currentPage, u, projId)) {
          const fallback = getFirstAllowedPage(u, projId);
          setCurrentPage(fallback);
        }
      })
      .catch(() => {});
  }, [loggedIn, currentPage]);

  const handleLogout = async () => {
    try {
      await clearSession();
    } catch (e) {
      console.error('Logout error:', e);
    }
    setLoggedIn(false);
    setSessionUser(null);
    setNeedsPasswordChange(false);
    setCurrentPageState('dashboard');

    try {
      localStorage.removeItem('client_current_page');
      sessionStorage.removeItem('client_current_page');
      window.location.hash = '';
      // Replace current history entry so Back cannot reopen a cached portal page
      window.history.replaceState(null, '', '/login');
    } catch (e) {
      console.error(e);
    }

    const landingUrl = import.meta.env.VITE_LANDING_URL as string | undefined;
    if (landingUrl && landingUrl !== 'http://localhost:5000') {
      window.location.replace(landingUrl);
    }
  };

  const setCurrentPage = (page: string) => {
    setCurrentPageState(page);
    try {
      localStorage.setItem('client_current_page', page);
      window.location.hash = page;
    } catch (e) {
      console.error(e);
    }
  };

  // Sync with browser hash changes with permission validation
  useEffect(() => {
    const handleHashChange = () => {
      const hash = window.location.hash.replace('#', '');
      if (hash) {
        const user = sessionUser || getAuthUser();
        const projId = localStorage.getItem('client_project_id') || 'ALL';
        if (VALID_CLIENT_PAGES.includes(hash) && isPageAllowed(hash, user, projId)) {
          setCurrentPageState(hash);
          localStorage.setItem('client_current_page', hash);
        } else {
          const fallback = user ? getFirstAllowedPage(user, projId) : 'dashboard';
          setCurrentPageState(fallback);
          localStorage.setItem('client_current_page', fallback);
          window.location.hash = fallback;
        }
      }
    };
    window.addEventListener('hashchange', handleHashChange);
    return () => window.removeEventListener('hashchange', handleHashChange);
  }, [sessionUser]);

  // Initialize WebSocket connection on mount
  useEffect(() => {
    wsClient.connect();

    const unsubscribe = wsClient.subscribe((event) => {
      if (event.type === 'CALL_STARTED') {
        setLiveCallActive(true);
      } else if (event.type === 'CALL_ENDED' || event.type === 'CALL_COMPLETED_SUCCESS') {
        setLiveCallActive(false);
        loadGlobalCallingStats();
      }
    });

    return () => {
      unsubscribe();
    };
  }, [loadGlobalCallingStats]);

  // Load global calling statistics on login and workspace switch
  useEffect(() => {
    if (loggedIn) {
      loadGlobalCallingStats();
    }
  }, [loggedIn, projectWorkspaceKey, loadGlobalCallingStats]);

  const handleSelectCall = (call: CallSession) => {
    setSelectedCallId(call.id);
    setSelectedCallData(call);
  };

  const renderPage = () => {
    if (sessionUser && !isPageAllowed(currentPage, sessionUser, projectWorkspaceKey)) {
      const fallback = getFirstAllowedPage(sessionUser, projectWorkspaceKey);
      setTimeout(() => setCurrentPage(fallback), 0);
      return (
        <div className="min-h-[50vh] flex flex-col items-center justify-center p-8 text-center space-y-3">
          <div className="w-12 h-12 rounded-2xl bg-amber-50 text-amber-700 flex items-center justify-center border border-amber-200">
            <ShieldAlert size={22} />
          </div>
          <h2 className="text-sm font-bold text-zinc-900">Access Restricted</h2>
          <p className="text-xs text-zinc-500 max-w-sm">
            You do not have permission to view this section. Redirecting to your assigned workspace...
          </p>
        </div>
      );
    }

    switch (currentPage) {
      case 'projects':
        return <ProjectsPage onEnterWorkspace={() => setCurrentPage('dashboard')} />;
      case 'training-room':
        return <TrainingRoomPage />;
      case 'overall-dashboard':
        return <OverallDashboardPage />;
      case 'dashboard':
        return (
          <CallsPage
            onSelectCall={handleSelectCall}
          />
        );
      case 'instant-call':
      case 'instant-call-auto':
      case 'instant-call-form':
        return (
          <InstantDialerPage
            onSelectCall={handleSelectCall}
            initialOption="auto"
            activePage={currentPage}
            onOptionChange={(opt) => setCurrentPage(opt === 'auto' ? 'instant-call-auto' : 'instant-call-manual')}
            onAutoSubModeChange={(mode) =>
              setCurrentPage(mode === 'form' ? 'instant-call-form' : 'instant-call-auto')
            }
          />
        );
      case 'instant-call-manual':
        return (
          <InstantDialerPage
            onSelectCall={handleSelectCall}
            initialOption="manual"
            activePage={currentPage}
            onOptionChange={(opt) => setCurrentPage(opt === 'auto' ? 'instant-call-auto' : 'instant-call-manual')}
            onAutoSubModeChange={(mode) =>
              setCurrentPage(mode === 'form' ? 'instant-call-form' : 'instant-call-auto')
            }
          />
        );
      case 'api-key':
        return <ApiKeyPage />;
      case 'analytics':
        return <AIAnalyticsPage />;
      case 'manage-users':
        return <TeamPage />;
      case 'profile':
        return <ProfilePage />;
      default:
        return (
          <CallsPage
            onSelectCall={handleSelectCall}
          />
        );
    }
  };

  if (!authReady) {
    return (
      <div className="min-h-screen bg-zinc-50 flex flex-col items-center justify-center gap-3 text-zinc-500">
        <div className="w-9 h-9 border-2 border-zinc-300 border-t-emerald-500 rounded-full animate-spin" />
        <p className="text-sm font-medium">Checking access…</p>
      </div>
    );
  }

  if (!loggedIn || !isAuthenticated()) {
    return (
      <LoginPage
        onLoggedIn={(mustChange) => {
          setLoggedIn(true);
          const u = getAuthUser();
          setSessionUser(u);
          setNeedsPasswordChange(mustChange);
          const projId = localStorage.getItem('client_project_id') || 'ALL';
          const target = isPageAllowed(currentPage, u, projId)
            ? currentPage
            : getFirstAllowedPage(u, projId);
          // Leave /login so a refresh does not wipe the new session
          try {
            window.history.replaceState(null, '', `/#${target}`);
          } catch {
            /* ignore */
          }
          setCurrentPage(target);
        }}
      />
    );
  }

  if (needsPasswordChange) {
    return (
      <ChangePasswordPage
        onPasswordChanged={() => setNeedsPasswordChange(false)}
        onCancelLogout={handleLogout}
      />
    );
  }

  const authUser = sessionUser ?? getAuthUser();

  return (
    <CallingSettingsProvider>
      <div className="min-h-screen bg-[#fbf7f4] flex text-zinc-900 font-sans antialiased">
        <Sidebar
          currentPage={currentPage}
          onSelectPage={(page) => setCurrentPage(page)}
          isCollapsed={isSidebarCollapsed}
          onToggleCollapse={() => setIsSidebarCollapsed(!isSidebarCollapsed)}
          liveCallActive={liveCallActive}
          onLogout={handleLogout}
        />

        <div
          className={`flex-1 flex flex-col transition-all duration-200 ${
            isSidebarCollapsed ? 'ml-20' : 'ml-72'
          }`}
        >
          <Header
            currentPage={currentPage}
            onSelectPage={(page) => setCurrentPage(page)}
            liveCallActive={liveCallActive}
            userName={authUser?.name}
            userEmail={authUser?.email}
            userRole={authUser?.client_role_name || (authUser?.is_super_admin ? 'Super Admin' : 'Admin')}
            organizationName={authUser?.organization_name || 'Client Portal'}
            onLogout={handleLogout}
            globalCallingSeconds={globalCallingStats.totalSeconds}
            globalCallsCount={globalCallingStats.totalCalls}
          />

          <main
            key={`${projectWorkspaceKey}-${currentPage.startsWith('instant-call') ? 'instant-call' : currentPage}-${visitEpoch}`}
            className="flex-1 p-4 sm:p-6 md:p-8 w-full mx-auto relative max-w-7xl"
          >
            {renderPage()}
          </main>
        </div>

        <CallDetailDrawer
          callId={selectedCallId}
          callData={selectedCallData}
          onClose={() => {
            setSelectedCallId(null);
            setSelectedCallData(null);
          }}
        />
      </div>
    </CallingSettingsProvider>
  );
}

export default App;
