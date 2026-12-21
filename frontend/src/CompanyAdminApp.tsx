import React, { useState, useEffect } from 'react';
import {
  LayoutDashboard,
  Users,
  UserPlus,
  FileSpreadsheet,
  Settings,
  ChevronLeft,
  ChevronDown,
  FolderOpen,
  LogOut,
  LayoutGrid,
} from 'lucide-react';
import { AdminDashboardOverviewPage } from './pages/admin/AdminDashboardOverviewPage';
import { AdminOverallDashboardPage } from './pages/admin/AdminOverallDashboardPage';
import { MasterClientsPage } from './pages/admin/MasterClientsPage';
import { MasterCreationsPage } from './pages/admin/MasterCreationsPage';
import { RevisionBillingPage } from './pages/admin/RevisionBillingPage';
import { AdminLoginPage } from './pages/admin/AdminLoginPage';
import { AdminProfilePage } from './pages/admin/AdminProfilePage';
import { CallDetailDrawer } from './components/calls/CallDetailDrawer';
import {
  clearAdminSession,
  getAdminUser,
  isAdminAuthenticated,
  persistAdminSession,
} from './services/adminAuth';
import { api } from './services/api';
import { useVisitEpoch } from './hooks/useVisitEpoch';

const VALID_ADMIN_PAGES = [
  'dashboard',
  'overall-dashboard',
  'master-clients',
  'master-creations',
  'revision-billing',
  'profile',
];

export function CompanyAdminApp() {
  const visitEpoch = useVisitEpoch();
  const getInitialAdminPage = (): string => {
    try {
      const hash = window.location.hash.replace('#', '');
      // Legacy #settings → profile only
      if (hash === 'settings') return 'profile';
      if (hash && VALID_ADMIN_PAGES.includes(hash)) {
        return hash;
      }
      const saved = localStorage.getItem('admin_current_page');
      if (saved === 'settings') return 'profile';
      if (saved && VALID_ADMIN_PAGES.includes(saved)) {
        return saved;
      }
    } catch (e) {
      console.error(e);
    }
    return 'dashboard';
  };

  const [authReady, setAuthReady] = useState(false);
  const [loggedIn, setLoggedIn] = useState(false);
  const [adminName, setAdminName] = useState<string | null>(null);
  const [currentPage, setCurrentPageState] = useState<string>(getInitialAdminPage);
  const [isMasterExpanded, setIsMasterExpanded] = useState<boolean>(true);
  const [isSidebarCollapsed, setIsSidebarCollapsed] = useState<boolean>(false);
  const [selectedCallId, setSelectedCallId] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    (async () => {
      if (!isAdminAuthenticated()) {
        try {
          const refreshed = await api.refreshAdminSession();
          if (!cancelled && refreshed?.access_token && refreshed?.admin) {
            persistAdminSession(refreshed.access_token, refreshed.admin);
            setLoggedIn(true);
            setAdminName(refreshed.admin.name || refreshed.admin.email);
            setAuthReady(true);
            return;
          }
        } catch {
          /* no active admin cookie session */
        }
        if (!cancelled) {
          setLoggedIn(false);
          setAuthReady(true);
        }
        return;
      }
      try {
        const me = await api.adminMe();
        if (!cancelled) {
          setLoggedIn(true);
          setAdminName(me.name || me.email);
        }
      } catch {
        clearAdminSession();
        if (!cancelled) setLoggedIn(false);
      } finally {
        if (!cancelled) setAuthReady(true);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, []);

  // Invalidate bfcache and block back/forward into admin after logout
  useEffect(() => {
    const enforceSignedOut = () => {
      if (isAdminAuthenticated()) return false;
      clearAdminSession();
      setLoggedIn(false);
      try {
        window.history.replaceState(null, '', '/');
      } catch {
        /* ignore */
      }
      return true;
    };

    const handlePageShow = (event: PageTransitionEvent) => {
      if (enforceSignedOut()) return;
      if (event.persisted) {
        setLoggedIn(true);
        api.adminMe().catch(() => {
          clearAdminSession();
          setLoggedIn(false);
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

  const handleAdminLogout = async () => {
    await api.logoutAdmin().catch(() => {});
    clearAdminSession();
    try {
      sessionStorage.clear();
      window.location.hash = '';
      window.history.replaceState(null, '', '/');
    } catch {
      /* ignore */
    }
    setLoggedIn(false);
  };

  const setCurrentPage = (page: string) => {
    setCurrentPageState(page);
    try {
      localStorage.setItem('admin_current_page', page);
      window.location.hash = page;
    } catch (e) {
      console.error(e);
    }
  };

  useEffect(() => {
    const handleHashChange = () => {
      const hash = window.location.hash.replace('#', '');
      if (hash && VALID_ADMIN_PAGES.includes(hash)) {
        setCurrentPageState(hash);
        localStorage.setItem('admin_current_page', hash);
      } else if (hash) {
        setCurrentPageState('dashboard');
        localStorage.setItem('admin_current_page', 'dashboard');
        window.location.hash = 'dashboard';
      }
    };
    window.addEventListener('hashchange', handleHashChange);
    return () => window.removeEventListener('hashchange', handleHashChange);
  }, []);

  const handleSwitchToClientWorkspace = (_orgId: string) => {
    // Open client dashboard
    window.location.href = '/login';
  };

  const renderPageContent = () => {
    switch (currentPage) {
      case 'dashboard':
        return (
          <AdminDashboardOverviewPage
            onInspectClient={(_clientId) => {
              setCurrentPage('master-clients');
            }}
            onNavigateToSection={(section) => setCurrentPage(section)}
          />
        );
      case 'overall-dashboard':
        return <AdminOverallDashboardPage />;
      case 'master-clients':
        return (
          <MasterClientsPage
            onNavigateToRevision={() => setCurrentPage('revision-billing')}
            onNavigateToBilling={() => setCurrentPage('revision-billing')}
            onSwitchToWorkspace={handleSwitchToClientWorkspace}
          />
        );
      case 'master-creations':
        return (
          <MasterCreationsPage
            onClientCreated={(_clientId) => {
              // Client created
            }}
            onNavigateToClients={() => setCurrentPage('master-clients')}
          />
        );
      case 'revision-billing':
        return <RevisionBillingPage />;
      case 'profile':
        return <AdminProfilePage />;
      default:
        return (
          <AdminDashboardOverviewPage
            onInspectClient={() => setCurrentPage('master-clients')}
            onNavigateToSection={(section) => setCurrentPage(section)}
          />
        );
    }
  };

  const getHeaderTitle = () => {
    switch (currentPage) {
      case 'dashboard':
        return 'Company Admin Overview';
      case 'overall-dashboard':
        return 'Overall Dashboard — Companies & Billing Overview';
      case 'master-clients':
        return 'Master → Clients Directory';
      case 'master-creations':
        return 'Master → Master Creations';
      case 'revision-billing':
        return 'Revision & Billing Engine';
      case 'profile':
        return 'Admin Profile';
      default:
        return 'Company Admin Dashboard';
    }
  };

  if (!authReady) {
    return (
      <div className="min-h-screen bg-zinc-950 flex items-center justify-center text-sm text-zinc-400">
        Loading admin…
      </div>
    );
  }

  if (!loggedIn || !isAdminAuthenticated()) {
    return (
      <AdminLoginPage
        onLoggedIn={() => {
          const u = getAdminUser();
          setAdminName(u?.name || u?.email || 'Admin');
          setAuthReady(true);
          setLoggedIn(true);
        }}
      />
    );
  }

  return (
    <div className="min-h-screen bg-[#fbf7f4] flex text-[#111113] font-sans antialiased w-full overflow-x-hidden">
      {/* COMPANY ADMIN SIDEBAR */}
      <aside
        className={`fixed top-3 left-3 bottom-3 z-30 flex flex-col transition-all duration-200 select-none bg-[#111113] rounded-3xl shadow-xl border border-neutral-800 text-white ${
          isSidebarCollapsed ? 'w-16' : 'w-64'
        }`}
      >
        {/* Branding Header */}
        <div className="h-16 flex items-center justify-between px-4 border-b border-neutral-800/60 shrink-0">
          {!isSidebarCollapsed ? (
            <>
              <div className="flex items-center gap-2.5 min-w-0">
                <div className="w-8 h-8 rounded-full bg-[#f7c2d2] text-[#111113] flex items-center justify-center font-black text-xs shrink-0 shadow-xs">
                  CA
                </div>
                <div className="min-w-0">
                  <div className="text-sm font-bold text-white truncate tracking-tight">
                    VoiceCRM Admin
                  </div>
                  <div className="text-[10px] text-neutral-400 truncate">Internal Platform Portal</div>
                </div>
              </div>

              <button
                type="button"
                onClick={() => setIsSidebarCollapsed(true)}
                className="p-1.5 rounded-full text-neutral-400 hover:text-white hover:bg-neutral-800 transition cursor-pointer"
                title="Collapse sidebar"
              >
                <ChevronLeft className="w-4 h-4" />
              </button>
            </>
          ) : (
            <button
              type="button"
              onClick={() => setIsSidebarCollapsed(false)}
              className="w-full h-full flex items-center justify-center text-neutral-400 hover:text-white transition cursor-pointer"
              title="Expand sidebar"
            >
              <div className="w-8 h-8 rounded-full bg-[#f7c2d2] text-[#111113] flex items-center justify-center font-black text-xs shrink-0 shadow-xs">
                CA
              </div>
            </button>
          )}
        </div>

        {/* SIDEBAR NAVIGATION ITEMS (PHASE 1 SCOPE) */}
        <div className="flex-1 py-4 px-3 space-y-1.5 overflow-y-auto">
          {/* 1. Dashboard */}
          <button
            onClick={() => setCurrentPage('dashboard')}
            className={`w-full flex items-center gap-3 px-3.5 py-2.5 rounded-2xl text-xs font-semibold transition group relative ${
              currentPage === 'dashboard'
                ? 'bg-neutral-800/90 text-white shadow-xs'
                : 'text-neutral-400 hover:text-white hover:bg-neutral-800/40'
            } ${isSidebarCollapsed ? 'justify-center px-0' : ''}`}
            title={isSidebarCollapsed ? 'Dashboard' : undefined}
          >
            <LayoutDashboard
              className={`w-4 h-4 shrink-0 transition-colors ${
                currentPage === 'dashboard' ? 'text-[#f7c2d2]' : 'text-zinc-400 group-hover:text-zinc-200'
              }`}
            />
            {!isSidebarCollapsed && <span className="truncate flex-1 text-left">Dashboard</span>}
            {currentPage === 'dashboard' && !isSidebarCollapsed && (
              <div className="w-1.5 h-1.5 rounded-full bg-[#f7c2d2] ml-auto shrink-0" />
            )}
          </button>

          {/* Overall Dashboard */}
          <button
            onClick={() => setCurrentPage('overall-dashboard')}
            className={`w-full flex items-center gap-3 px-3.5 py-2.5 rounded-2xl text-xs font-semibold transition group relative ${
              currentPage === 'overall-dashboard'
                ? 'bg-neutral-800/90 text-white shadow-xs'
                : 'text-neutral-400 hover:text-white hover:bg-neutral-800/40'
            } ${isSidebarCollapsed ? 'justify-center px-0' : ''}`}
            title={isSidebarCollapsed ? 'Overall Dashboard' : undefined}
          >
            <LayoutGrid
              className={`w-4 h-4 shrink-0 transition-colors ${
                currentPage === 'overall-dashboard' ? 'text-[#f7c2d2]' : 'text-zinc-400 group-hover:text-zinc-200'
              }`}
            />
            {!isSidebarCollapsed && <span className="truncate flex-1 text-left">Overall Dashboard</span>}
            {currentPage === 'overall-dashboard' && !isSidebarCollapsed && (
              <div className="w-1.5 h-1.5 rounded-full bg-[#f7c2d2] ml-auto shrink-0" />
            )}
          </button>

          {/* 2. Master Accordion (Clients, Master Creations) */}
          <div>
            <button
              onClick={() => {
                if (isSidebarCollapsed) {
                  setIsSidebarCollapsed(false);
                  setIsMasterExpanded(true);
                  setCurrentPage('master-clients');
                } else {
                  setIsMasterExpanded(!isMasterExpanded);
                }
              }}
              className={`w-full flex items-center gap-3 px-3.5 py-2.5 rounded-2xl text-xs font-semibold transition group relative ${
                currentPage.startsWith('master')
                  ? 'text-white'
                  : 'text-neutral-400 hover:text-white hover:bg-neutral-800/40'
              } ${isSidebarCollapsed ? 'justify-center px-0' : ''}`}
              title={isSidebarCollapsed ? 'Master' : undefined}
            >
              <FolderOpen
                className={`w-4 h-4 shrink-0 transition-colors ${
                  currentPage.startsWith('master') ? 'text-[#f7c2d2]' : 'text-zinc-400 group-hover:text-zinc-200'
                }`}
              />
              {!isSidebarCollapsed && (
                <>
                  <span className="truncate flex-1 text-left font-semibold">Master</span>
                  <ChevronDown
                    className={`w-3.5 h-3.5 text-zinc-500 transition-transform ${
                      isMasterExpanded ? 'rotate-180' : ''
                    }`}
                  />
                </>
              )}
            </button>

            {/* Master Nested Items */}
            {!isSidebarCollapsed && isMasterExpanded && (
              <div className="pl-6 pr-1 py-1 space-y-1">
                {/* Master -> Clients */}
                <button
                  onClick={() => setCurrentPage('master-clients')}
                  className={`w-full flex items-center gap-2.5 px-3 py-2 rounded-lg text-xs font-medium transition relative ${
                    currentPage === 'master-clients'
                      ? 'bg-zinc-800/80 text-white font-semibold'
                      : 'text-neutral-400 hover:text-white hover:bg-neutral-800/40/60'
                  }`}
                >
                  <Users className="w-3.5 h-3.5 text-zinc-400" />
                  <span className="truncate">Clients</span>
                  {currentPage === 'master-clients' && !isSidebarCollapsed && (
              <div className="w-1.5 h-1.5 rounded-full bg-[#f7c2d2] ml-auto shrink-0" />
            )}
                </button>

                {/* Master -> Master Creations */}
                <button
                  onClick={() => setCurrentPage('master-creations')}
                  className={`w-full flex items-center gap-2.5 px-3 py-2 rounded-lg text-xs font-medium transition relative ${
                    currentPage === 'master-creations'
                      ? 'bg-zinc-800/80 text-white font-semibold'
                      : 'text-neutral-400 hover:text-white hover:bg-neutral-800/40/60'
                  }`}
                >
                  <UserPlus className="w-3.5 h-3.5 text-zinc-400" />
                  <span className="truncate">Master Creations</span>
                  {currentPage === 'master-creations' && !isSidebarCollapsed && (
              <div className="w-1.5 h-1.5 rounded-full bg-[#f7c2d2] ml-auto shrink-0" />
            )}
                </button>
              </div>
            )}
          </div>

          {/* Revision & Billing (Combined) */}
          <button
            onClick={() => setCurrentPage('revision-billing')}
            className={`w-full flex items-center gap-3 px-3.5 py-2.5 rounded-2xl text-xs font-semibold transition group relative ${
              currentPage === 'revision-billing'
                ? 'bg-neutral-800/90 text-white shadow-xs'
                : 'text-neutral-400 hover:text-white hover:bg-neutral-800/40'
            } ${isSidebarCollapsed ? 'justify-center px-0' : ''}`}
            title={isSidebarCollapsed ? 'Revision & Billing' : undefined}
          >
            <FileSpreadsheet
              className={`w-4 h-4 shrink-0 transition-colors ${
                currentPage === 'revision-billing' ? 'text-[#f7c2d2]' : 'text-zinc-400 group-hover:text-zinc-200'
              }`}
            />
            {!isSidebarCollapsed && <span className="truncate flex-1 text-left">Revision & Billing</span>}
            {currentPage === 'revision-billing' && !isSidebarCollapsed && (
              <div className="w-1.5 h-1.5 rounded-full bg-[#f7c2d2] ml-auto shrink-0" />
            )}
          </button>

        </div>

        {/* Footer — profile gear opens profile only (no Settings nav item) */}
        <div className="border-t border-neutral-800/60 p-3 bg-[#0d0d0f] rounded-b-3xl">
          {!isSidebarCollapsed ? (
            <div className="flex items-center justify-between gap-1">
              <div className="flex items-center gap-2.5 min-w-0 flex-1">
                <div className="w-8 h-8 rounded-full bg-[#f7c2d2] text-[#111113] flex items-center justify-center text-xs font-bold shrink-0">
                  {(adminName || 'A').slice(0, 2).toUpperCase()}
                </div>
                <div className="min-w-0">
                  <div className="text-xs font-bold text-white truncate">{adminName || 'Admin'}</div>
                  <div className="text-[10px] text-neutral-400 truncate">Platform Admin</div>
                </div>
              </div>
              <button
                type="button"
                title="Admin Profile"
                onClick={() => setCurrentPage('profile')}
                className={`p-2 rounded-full transition ${
                  currentPage === 'profile'
                    ? 'text-[#f7c2d2] bg-neutral-800'
                    : 'text-neutral-400 hover:text-white hover:bg-neutral-800/60'
                }`}
              >
                <Settings className="w-4 h-4" />
              </button>
              <button
                type="button"
                title="Sign out"
                onClick={handleAdminLogout}
                className="p-2 rounded-full text-neutral-400 hover:text-rose-400 hover:bg-neutral-800/60 cursor-pointer transition"
              >
                <LogOut className="w-4 h-4" />
              </button>
            </div>
          ) : (
            <div className="flex flex-col items-center gap-2">
              <div className="w-8 h-8 rounded-full bg-[#f7c2d2] text-[#111113] flex items-center justify-center text-xs font-bold">
                {(adminName || 'A').slice(0, 1).toUpperCase()}
              </div>
              <button
                type="button"
                title="Sign out"
                onClick={handleAdminLogout}
                className="p-1.5 rounded-full text-neutral-400 hover:text-rose-400 hover:bg-neutral-800/60 transition cursor-pointer"
              >
                <LogOut className="w-4 h-4" />
              </button>
            </div>
          )}
        </div>
      </aside>

      {/* MAIN CONTENT WORKSPACE */}
      <div
        className={`min-w-0 flex-1 w-full flex flex-col transition-all duration-200 overflow-x-hidden ${
          isSidebarCollapsed ? 'ml-20' : 'ml-72'
        }`}
      >
        {/* Top Header */}
        <header className="h-16 bg-[#fbf7f4]/80 backdrop-blur-md border-b border-[#eadfd8] px-6 flex items-center justify-between sticky top-0 z-20 shrink-0">
          <h1 className="text-base font-bold text-[#111113] tracking-tight flex items-center gap-2">
            <span>{getHeaderTitle()}</span>
          </h1>
          <div className="flex items-center gap-2">
            <span className="text-xs font-semibold px-3 py-1 rounded-full bg-[#f4ebe3] text-[#111113] border border-[#e6d8ce]">
              Platform Admin
            </span>
          </div>
        </header>

        {/* Page Content Body — remount on nav / tab return so lists refetch */}
        <main
          key={`${currentPage}-${visitEpoch}`}
          className="flex-1 p-4 md:p-6 w-full max-w-full overflow-x-hidden box-border"
        >
          {renderPageContent()}
        </main>
      </div>

      {/* Call Detail Drawer — only mount when a call is open (avoids unused context hooks) */}
      {selectedCallId && (
        <CallDetailDrawer
          callId={selectedCallId}
          onClose={() => setSelectedCallId(null)}
        />
      )}
    </div>
  );
}

export default CompanyAdminApp;

