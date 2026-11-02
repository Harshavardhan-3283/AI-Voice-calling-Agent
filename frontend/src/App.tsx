import React, { useState, useEffect, useCallback } from 'react';
import { ShieldAlert } from 'lucide-react';
import { Sidebar } from './components/layout/Sidebar';
import { Header } from './components/layout/Header';
import { SubscriptionAccessGate } from './components/subscription/SubscriptionAccessGate';
import { UpgradePlanModal } from './components/subscription/UpgradePlanModal';
import { CallsPage } from './pages/CallsPage';
import { FormsPage } from './pages/FormsPage';
import { DirectCallPage } from './pages/DirectCallPage';
import { InstantDialerPage } from './pages/InstantDialerPage';
import { AppointmentsPage } from './pages/AppointmentsPage';
import { ApiKeyPage } from './pages/ApiKeyPage';
import { AIAnalyticsPage } from './pages/AIAnalyticsPage';
import { ProjectsPage } from './pages/ProjectsPage';
import { TrainingRoomPage } from './pages/TrainingRoomPage';
import { OverallDashboardPage } from './pages/OverallDashboardPage';
import { TeamPage } from './pages/TeamPage';
import { SettingsPage } from './pages/SettingsPage';
import { ProfilePage } from './pages/ProfilePage';
import { VoiceAgentKnowledgePage } from './pages/VoiceAgentKnowledgePage';
import { LoginPage } from './pages/LoginPage';
import { ChangePasswordPage } from './pages/ChangePasswordPage';
import { CallDetailDrawer } from './components/calls/CallDetailDrawer';
import { LiveCallSimulatorModal } from './components/simulator/LiveCallSimulatorModal';
import { CallingSettingsProvider } from './context/CallingSettingsContext';
import { wsClient } from './services/websocket';
import { CallSession } from './types';
import {
  clearSession,
  getAuthUser,
  isAuthenticated,
  isPayAsYouGoClient,
  isSubscriptionClient,
  mustChangePassword,
  needsSubscriptionAccessGate,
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
  'projects',
  'training-room',
  'dashboard',
  'overall-dashboard',
  'calls',
  'calls-forms',
  'number-calls',
  'calls-number',
  'form-calls',
  'direct-call',
  'direct-called',
  'forms',
  'instant-call',
  'instant-call-auto',
  'instant-call-manual',
  'dialer',
  'appointments',
  'appointments-number',
  'appointments-instant',
  'api-key',
  'api-keys',
  'analytics',
  'manage-users',
  'settings',
  'profile',
  'knowledge',
  'agent-knowledge',
  'voice-agent-knowledge',
];

export function isPageAllowed(
  pageId: string,
  user: AuthUser | null,
  projectId: string = 'ALL'
): boolean {
  if (!user) return false;
  if (user.is_super_admin) return true;
  if (pageId === 'settings' || pageId === 'profile') return true;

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
    case 'api-keys':
      return canUseWebsiteIntegrations(user) && Boolean(currentPages['api-key'] !== false);

    case 'projects':
      return Boolean(basePages['projects']);

    case 'dashboard':
    case 'calls':
    case 'calls-forms':
    case 'form-calls':
    case 'forms':
    case 'applications':
      return Boolean(currentPages['dashboard']);

    case 'overall-dashboard':
      return Boolean(user.is_super_admin || currentPages['overall-dashboard']);

    case 'training-room':
      // Full Training Room access for every client account
      return Boolean(currentPages['training-room']);

    case 'number-calls':
    case 'calls-number':
    case 'direct-call':
    case 'direct-called':
      return Boolean(currentPages['number-calls']);

    case 'instant-call':
    case 'instant-call-auto':
    case 'leads':
      return Boolean(currentPages['instant-call'] || currentPages['instant-call-auto']);

    case 'instant-call-manual':
    case 'dialer':
      return Boolean(currentPages['instant-call'] || currentPages['instant-call-manual']);

    case 'appointments':
    case 'appointments-number':
      return Boolean(currentPages['appointments'] || currentPages['appointments-number']);

    case 'appointments-instant':
      return Boolean(currentPages['appointments'] || currentPages['appointments-instant']);

    case 'analytics':
      return Boolean(currentPages['analytics']);

    default:
      return true;
  }
}

export function getFirstAllowedPage(user: AuthUser | null, projectId: string = 'ALL'): string {
  if (!user || user.is_super_admin) return 'dashboard';

  const candidatePages = [
    'dashboard',
    'projects',
    'training-room',
    'number-calls',
    'instant-call',
    'appointments',
    'api-key',
    'analytics',
    'manage-users',
    'settings',
  ];

  for (const page of candidatePages) {
    if (isPageAllowed(page, user, projectId)) {
      return page;
    }
  }

  return 'settings';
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
  const [isSimulatorOpen, setIsSimulatorOpen] = useState<boolean>(false);
  const [isUpgradePlanOpen, setIsUpgradePlanOpen] = useState<boolean>(false);
  const [accessGateEpoch, setAccessGateEpoch] = useState(0);
  const [liveCallActive, setLiveCallActive] = useState<boolean>(false);
  const [headerDuration, setHeaderDuration] = useState<{
    seconds: number;
    count?: number;
    label?: string;
  } | null>(null);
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
    try {
      const searchParams = new URLSearchParams(window.location.search);
      const plan = searchParams.get('plan');
      const price = searchParams.get('price');
      if (plan) {
        localStorage.setItem('selected_subscription_plan', plan.toLowerCase().trim());
      }
      if (price) {
        localStorage.setItem('selected_subscription_price', price);
      }
    } catch {
      /* ignore */
    }

    const pathname = window.location.pathname.toLowerCase();
    const hash = window.location.hash.toLowerCase();
    const searchParams = new URLSearchParams(window.location.search);
    const isLoginPath =
      pathname.includes('/login') ||
      hash.includes('login') ||
      searchParams.get('mode') === 'login';
    const isSignupPath =
      pathname.includes('/signup') ||
      hash.includes('signup') ||
      searchParams.get('mode') === 'signup' ||
      Boolean(searchParams.get('plan'));
    const isExplicitAuthPath =
      isLoginPath ||
      isSignupPath ||
      pathname.includes('/admin') ||
      hash.includes('admin');

    // Landing "Sign in" / signup must always ask for credentials — never resume a prior session
    if (isLoginPath || isSignupPath) {
      void clearSession();
      setLoggedIn(false);
      setSessionUser(null);
      setNeedsPasswordChange(false);
      setAuthReady(true);
      return;
    }

    const ok = isAuthenticated();

    // If unauthenticated user opens root http://localhost:3000/ directly without /login or /signup,
    // redirect them to the public Landing Website
    if (!ok && !isExplicitAuthPath) {
      const landingUrl =
        (import.meta.env.VITE_LANDING_URL as string | undefined) ||
        'http://localhost:5000';
      window.location.replace(landingUrl);
      return;
    }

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
        if (!path.includes('/login') && !path.includes('/signup')) {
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

  const refreshUser = useCallback(async () => {
    try {
      const u = await api.getMe();
      if (u) {
        updateAuthUser(u);
        setSessionUser(u);
      }
    } catch {
      /* ignore */
    }
  }, []);

  const [sidebarWarning, setSidebarWarning] = useState<string | null>(null);
  const [hasSubmittedEnquiry, setHasSubmittedEnquiry] = useState<boolean>(false);
  /** Completed PENDING/UNDER_REVIEW request — no further plan changes until admin acts */
  const [enquiryPendingLocked, setEnquiryPendingLocked] = useState<boolean>(false);

  useEffect(() => {
    if (!loggedIn) return;
    api
      .getMyEnquiryStatus()
      .then((res) => {
        const enq = res?.enquiry;
        const st = (enq?.status || '').toUpperCase();
        const complete = Boolean(enq?.mobile_number && enq.mobile_number.trim() !== '');
        const locked = complete && (st === 'PENDING' || st === 'UNDER_REVIEW');
        setEnquiryPendingLocked(locked);
        if (needsSubscriptionAccessGate(sessionUser) && complete) {
          setHasSubmittedEnquiry(true);
        }
      })
      .catch(() => {});
  }, [loggedIn, sessionUser, accessGateEpoch]);

  useEffect(() => {
    if (!needsSubscriptionAccessGate(sessionUser)) return;
    const interval = setInterval(() => {
      refreshUser();
    }, 3000);
    return () => clearInterval(interval);
  }, [sessionUser, refreshUser]);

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

    const landingUrl =
      (import.meta.env.VITE_LANDING_URL as string | undefined) ||
      'http://localhost:5000';
    // Full navigation away — prevents bfcache restore of authenticated UI
    window.location.replace(landingUrl);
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
      if (hash && VALID_CLIENT_PAGES.includes(hash)) {
        const user = sessionUser || getAuthUser();
        const projId = localStorage.getItem('client_project_id') || 'ALL';
        if (isPageAllowed(hash, user, projId)) {
          setCurrentPageState(hash);
          localStorage.setItem('client_current_page', hash);
        } else if (user) {
          const fallback = getFirstAllowedPage(user, projId);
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
      case 'calls':
      case 'calls-forms':
        return (
          <CallsPage
            onSelectCall={handleSelectCall}
            onOpenSimulator={() => setIsSimulatorOpen(true)}
            onNavigateTab={(tab) => setCurrentPage(tab === 'number' ? 'number-calls' : 'dashboard')}
            activeTab="forms"
          />
        );
      case 'number-calls':
      case 'calls-number':
      case 'direct-call':
      case 'direct-called':
        return (
          <DirectCallPage
            onSelectCall={handleSelectCall}
            onNavigateToCalls={() => setCurrentPage('dashboard')}
            onNavigateTab={(tab) => setCurrentPage(tab === 'forms' ? 'dashboard' : 'number-calls')}
            activeTab="number"
          />
        );
      case 'form-calls':
      case 'forms':
      case 'applications':
        return (
          <FormsPage
            onSelectCall={handleSelectCall}
            onNavigateToCalls={() => setCurrentPage('dashboard')}
          />
        );
      case 'instant-call':
      case 'instant-call-auto':
      case 'leads':
        return (
          <InstantDialerPage
            onSelectCall={handleSelectCall}
            initialOption="auto"
            activePage={currentPage}
            onOptionChange={(opt) => setCurrentPage(opt === 'auto' ? 'instant-call-auto' : 'instant-call-manual')}
          />
        );
      case 'instant-call-manual':
        return (
          <InstantDialerPage
            onSelectCall={handleSelectCall}
            initialOption="manual"
            activePage={currentPage}
            onOptionChange={(opt) => setCurrentPage(opt === 'auto' ? 'instant-call-auto' : 'instant-call-manual')}
          />
        );
      case 'appointments':
      case 'appointments-number':
      case 'appointments-instant':
        return (
          <AppointmentsPage
            activeTab={currentPage === 'appointments-instant' ? 'instant' : 'number'}
            onTabChange={(tab) => setCurrentPage(tab === 'instant' ? 'appointments-instant' : 'appointments-number')}
            onDurationChange={(secs, count) => {
              setHeaderDuration({
                seconds: secs,
                count,
                label: 'Appointments Duration',
              });
            }}
            onSelectCall={(callOrId: any) => {
              if (typeof callOrId === 'string') {
                setSelectedCallId(callOrId);
              } else if (callOrId && typeof callOrId === 'object') {
                handleSelectCall(callOrId);
              }
            }}
          />
        );
      case 'api-key':
      case 'api-keys':
        return <ApiKeyPage />;
      case 'analytics':
        return <AIAnalyticsPage />;
      case 'manage-users':
        return <TeamPage />;
      case 'profile':
        return <ProfilePage />;
      case 'settings':
        return <SettingsPage />;
      case 'knowledge':
      case 'agent-knowledge':
      case 'voice-agent-knowledge':
        return <VoiceAgentKnowledgePage />;
      default:
        return (
          <CallsPage
            onSelectCall={handleSelectCall}
            onOpenSimulator={() => setIsSimulatorOpen(true)}
            onNavigateTab={(tab) => setCurrentPage(tab === 'number' ? 'number-calls' : 'dashboard')}
            activeTab="forms"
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
  const accessGated = needsSubscriptionAccessGate(authUser);

  return (
    <CallingSettingsProvider>
      <div className="min-h-screen bg-zinc-50 flex text-zinc-900 font-sans antialiased">
        {/* Sidebar stays visible while pending — content area is gated */}
        <Sidebar
          currentPage={currentPage}
          onSelectPage={(page) => setCurrentPage(page)}
          isCollapsed={isSidebarCollapsed}
          onToggleCollapse={() => setIsSidebarCollapsed(!isSidebarCollapsed)}
          onOpenSimulator={() => {
            if (accessGated) return;
            setIsSimulatorOpen(true);
          }}
          liveCallActive={liveCallActive}
          onUpgradePlan={() => setIsUpgradePlanOpen(true)}
          canUpgradePlan={Boolean(sessionUser && !sessionUser.is_super_admin)}
          upgradePlanPending={enquiryPendingLocked}
          isAccessApproved={!accessGated}
          hasSubmittedEnquiry={hasSubmittedEnquiry}
          showAllNavWhilePending={accessGated}
        />

        <UpgradePlanModal
          open={isUpgradePlanOpen}
          onClose={() => setIsUpgradePlanOpen(false)}
          onUpdated={async (_plan, meta) => {
            const latest = getAuthUser();
            setSessionUser(latest);
            if (meta?.submitted) {
              setHasSubmittedEnquiry(true);
              setEnquiryPendingLocked(true);
            }
            try {
              const res = await api.getMyEnquiryStatus();
              const enq = res?.enquiry;
              const st = (enq?.status || '').toUpperCase();
              const complete = Boolean(enq?.mobile_number && enq.mobile_number.trim() !== '');
              const locked = complete && (st === 'PENDING' || st === 'UNDER_REVIEW');
              setEnquiryPendingLocked(locked);
            } catch {}
            setAccessGateEpoch((n) => n + 1);
            await refreshUser();
          }}
        />

        <div
          className={`flex-1 flex flex-col transition-all duration-200 ${
            isSidebarCollapsed ? 'ml-16' : 'ml-64'
          }`}
        >
          <Header
            currentPage={currentPage}
            onSelectPage={(page) => setCurrentPage(page)}
            onOpenSimulator={() => {
              if (accessGated) return;
              setIsSimulatorOpen(true);
            }}
            liveCallActive={liveCallActive}
            userName={authUser?.name}
            userEmail={authUser?.email}
            userRole={authUser?.client_role_name || (authUser?.is_super_admin ? 'Super Admin' : 'Admin')}
            organizationName={authUser?.organization_name || 'Client Portal'}
            onLogout={handleLogout}
            globalCallingSeconds={accessGated ? 0 : globalCallingStats.totalSeconds}
            globalCallsCount={accessGated ? 0 : globalCallingStats.totalCalls}
          />

          {accessGated && (
            <div className="relative z-10 bg-amber-500 text-zinc-950 px-4 py-2 text-xs font-semibold border-b border-amber-600">
              {hasSubmittedEnquiry
                ? 'Access request submitted — awaiting administrator approval. Features unlock after activation.'
                : 'Subscription access required — complete the form below to request activation. Browse the sidebar to preview available sections.'}
            </div>
          )}

          <main
            key={
              accessGated
                ? 'subscription-access-gate'
                : `${projectWorkspaceKey}-${currentPage}-${visitEpoch}`
            }
            className={`flex-1 p-4 sm:p-6 md:p-8 w-full mx-auto relative ${
              accessGated ? 'max-w-2xl' : 'max-w-7xl'
            }`}
          >
            {accessGated ? (
              <SubscriptionAccessGate
                key={`access-gate-${accessGateEpoch}`}
                user={authUser}
                pageLabel={currentPage}
                onApproved={async () => {
                  setSidebarWarning(null);
                  await refreshUser();
                }}
                onSubmissionStateChange={(submitted) => setHasSubmittedEnquiry(submitted)}
                warningAlert={sidebarWarning}
                onClearWarning={() => setSidebarWarning(null)}
              />
            ) : (
              renderPage()
            )}
          </main>
        </div>

        {!accessGated && (
          <>
            <CallDetailDrawer
              callId={selectedCallId}
              callData={selectedCallData}
              onClose={() => {
                setSelectedCallId(null);
                setSelectedCallData(null);
              }}
            />
            <LiveCallSimulatorModal
              isOpen={isSimulatorOpen}
              onClose={() => setIsSimulatorOpen(false)}
              onCallFinished={() => {
                loadGlobalCallingStats();
              }}
            />
          </>
        )}
      </div>
    </CallingSettingsProvider>
  );
}

export default App;
