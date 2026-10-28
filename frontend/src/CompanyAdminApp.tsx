import React, { useState, useEffect } from 'react';
import {
  LayoutDashboard,
  Users,
  UserPlus,
  FileSpreadsheet,
  Globe,
  Plug,
  Settings,
  ShieldCheck,
  ChevronLeft,
  ChevronRight,
  ChevronDown,
  FolderOpen,
  GraduationCap,
  LogIn,
  LogOut,
  LayoutGrid,
  Inbox,
} from 'lucide-react';
import { AdminDashboardOverviewPage } from './pages/admin/AdminDashboardOverviewPage';
import { AdminOverallDashboardPage } from './pages/admin/AdminOverallDashboardPage';
import { MasterClientsPage } from './pages/admin/MasterClientsPage';
import { MasterCreationsPage } from './pages/admin/MasterCreationsPage';
import { AdminEnquiriesPage } from './pages/admin/AdminEnquiriesPage';
import {
  AdminBusinessEnquiriesPage,
  type BusinessEnquiryRow,
} from './pages/admin/AdminBusinessEnquiriesPage';
import { RevisionBillingPage } from './pages/admin/RevisionBillingPage';
import { IntegrationsPage } from './pages/admin/IntegrationsPage';
import { AdminClientFormsPage } from './pages/admin/AdminClientFormsPage';
import { AdminLoginPage } from './pages/admin/AdminLoginPage';
import { AdminProfilePage } from './pages/admin/AdminProfilePage';
import { CallDetailDrawer } from './components/calls/CallDetailDrawer';
import {
  clearAdminSession,
  getAdminUser,
  isAdminAuthenticated,
} from './services/adminAuth';
import { api } from './services/api';

const VALID_ADMIN_PAGES = [
  'dashboard',
  'overall-dashboard',
  'master-clients',
  'master-creations',
  'enquiries',
  'revision-billing',
  'forms',
  'client-forms',
  'integrations',
  'profile',
];

export function CompanyAdminApp() {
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
  const [pendingEnquiriesCount, setPendingEnquiriesCount] = useState<number>(0);
  const [enquiriesTab, setEnquiriesTab] = useState<'business' | 'subscription'>('business');

  useEffect(() => {
    if (!loggedIn) return;
    let isCancelled = false;
    const fetchPending = async () => {
      try {
        const [biz, sub] = await Promise.all([
          api.getAdminBusinessEnquiries({ status: 'PENDING', page_size: 1 }).catch(() => null),
          api.getAdminEnquiries({ status: 'PENDING', page_size: 1 }).catch(() => null),
        ]);
        if (isCancelled) return;
        const pending =
          (biz?.statistics?.pending || 0) + (sub?.statistics?.pending || 0);
        setPendingEnquiriesCount(pending);
      } catch {
        // silent fallback
      }
    };
    fetchPending();
    const interval = setInterval(fetchPending, 8000);
    return () => {
      isCancelled = true;
      clearInterval(interval);
    };
  }, [loggedIn]);

  useEffect(() => {
    let cancelled = false;
    (async () => {
      if (!isAdminAuthenticated()) {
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

  const handleAdminLogout = () => {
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

  const handleRollbackToOnboarding = (enquiry: BusinessEnquiryRow) => {
    try {
      sessionStorage.setItem(
        'master_creation_prefill',
        JSON.stringify({
          source_enquiry_id: enquiry.id,
          business_name: enquiry.company_name,
          address: enquiry.business_address,
          name: enquiry.contact_name,
          phone: enquiry.mobile_number,
          email: enquiry.email_address,
        })
      );
    } catch {
      // ignore storage errors
    }
    setCurrentPage('master-creations');
  };

  useEffect(() => {
    const handleHashChange = () => {
      const hash = window.location.hash.replace('#', '');
      if (hash && VALID_ADMIN_PAGES.includes(hash)) {
        setCurrentPageState(hash);
        localStorage.setItem('admin_current_page', hash);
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
      case 'enquiries':
        return (
          <div className="space-y-4">
            <div className="inline-flex rounded-xl border border-zinc-200 bg-white p-1 text-xs font-semibold">
              <button
                type="button"
                onClick={() => setEnquiriesTab('business')}
                className={`px-3.5 py-1.5 rounded-lg transition ${
                  enquiriesTab === 'business'
                    ? 'bg-zinc-900 text-white'
                    : 'text-zinc-600 hover:text-zinc-900'
                }`}
              >
                Business Enquiries
              </button>
              <button
                type="button"
                onClick={() => setEnquiriesTab('subscription')}
                className={`px-3.5 py-1.5 rounded-lg transition ${
                  enquiriesTab === 'subscription'
                    ? 'bg-zinc-900 text-white'
                    : 'text-zinc-600 hover:text-zinc-900'
                }`}
              >
                Subscription Access
              </button>
            </div>
            {enquiriesTab === 'business' ? (
              <AdminBusinessEnquiriesPage onRollbackToOnboarding={handleRollbackToOnboarding} />
            ) : (
              <AdminEnquiriesPage />
            )}
          </div>
        );
      case 'revision-billing':
        return <RevisionBillingPage />;
      case 'forms':
      case 'client-forms':
        return <AdminClientFormsPage />;
      case 'integrations':
        return <IntegrationsPage />;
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
      case 'enquiries':
        return 'Enquiries';
      case 'revision-billing':
        return 'Revision & Billing Engine';
      case 'forms':
      case 'client-forms':
        return 'Client Forms & API Keys Hub';
      case 'integrations':
        return 'API & Integrations Hub';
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
    <div className="min-h-screen bg-zinc-50 flex text-zinc-900 font-sans antialiased w-full overflow-x-hidden">
      {/* COMPANY ADMIN SIDEBAR */}
      <aside
        className={`fixed top-0 left-0 bottom-0 z-30 bg-zinc-950 border-r border-zinc-800 flex flex-col transition-all duration-200 select-none text-white overflow-y-auto overflow-x-hidden ${
          isSidebarCollapsed ? 'w-16' : 'w-56'
        }`}
      >
        {/* Branding Header */}
        <div className="h-16 flex items-center justify-between px-3 border-b border-zinc-800/80 shrink-0">
          {!isSidebarCollapsed ? (
            <>
              <div className="flex items-center gap-2.5 min-w-0">
                <div className="w-8 h-8 rounded-xl bg-emerald-500 text-zinc-950 flex items-center justify-center font-black text-xs shrink-0 shadow-sm">
                  CA
                </div>
                <div className="min-w-0">
                  <div className="text-sm font-bold text-white truncate tracking-tight flex items-center gap-1.5">
                    <span>Company Admin</span>
                  </div>
                  <div className="text-[10px] text-zinc-400 truncate">Internal Platform Portal</div>
                </div>
              </div>

              <button
                type="button"
                onClick={() => setIsSidebarCollapsed(true)}
                className="p-1.5 rounded-lg text-zinc-400 hover:text-white hover:bg-zinc-800 transition cursor-pointer"
                title="Collapse sidebar"
              >
                <ChevronLeft className="w-4 h-4" />
              </button>
            </>
          ) : (
            <button
              type="button"
              onClick={() => setIsSidebarCollapsed(false)}
              className="w-full h-full flex items-center justify-center gap-1 text-zinc-400 hover:text-white hover:bg-zinc-900/80 rounded-lg transition group cursor-pointer"
              title="Expand sidebar"
            >
              <div className="w-8 h-8 rounded-xl bg-emerald-500 text-zinc-950 flex items-center justify-center font-black text-xs shrink-0 shadow-sm">
                CA
              </div>
              <ChevronRight className="w-4 h-4 text-zinc-400 group-hover:text-emerald-400 group-hover:translate-x-0.5 transition-all" />
            </button>
          )}
        </div>

        {/* SIDEBAR NAVIGATION ITEMS (STRICTLY 6 SECTIONS) */}
        <div className="flex-1 py-4 px-2 space-y-1 overflow-y-auto">
          {/* 1. Dashboard */}
          <button
            onClick={() => setCurrentPage('dashboard')}
            className={`w-full flex items-center gap-3 px-3 py-2.5 rounded-xl text-xs font-medium transition group relative ${
              currentPage === 'dashboard'
                ? 'bg-zinc-800 text-white font-semibold'
                : 'text-zinc-400 hover:text-white hover:bg-zinc-900'
            } ${isSidebarCollapsed ? 'justify-center px-0' : ''}`}
            title={isSidebarCollapsed ? 'Dashboard' : undefined}
          >
            <LayoutDashboard
              className={`w-4 h-4 shrink-0 transition-colors ${
                currentPage === 'dashboard' ? 'text-emerald-400' : 'text-zinc-400 group-hover:text-zinc-200'
              }`}
            />
            {!isSidebarCollapsed && <span className="truncate flex-1 text-left">Dashboard</span>}
            {currentPage === 'dashboard' && (
              <div className="absolute left-0 top-2 bottom-2 w-1 bg-emerald-400 rounded-r" />
            )}
          </button>

          {/* Overall Dashboard */}
          <button
            onClick={() => setCurrentPage('overall-dashboard')}
            className={`w-full flex items-center gap-3 px-3 py-2.5 rounded-xl text-xs font-medium transition group relative ${
              currentPage === 'overall-dashboard'
                ? 'bg-zinc-800 text-white font-semibold'
                : 'text-zinc-400 hover:text-white hover:bg-zinc-900'
            } ${isSidebarCollapsed ? 'justify-center px-0' : ''}`}
            title={isSidebarCollapsed ? 'Overall Dashboard' : undefined}
          >
            <LayoutGrid
              className={`w-4 h-4 shrink-0 transition-colors ${
                currentPage === 'overall-dashboard' ? 'text-emerald-400' : 'text-zinc-400 group-hover:text-zinc-200'
              }`}
            />
            {!isSidebarCollapsed && <span className="truncate flex-1 text-left">Overall Dashboard</span>}
            {currentPage === 'overall-dashboard' && (
              <div className="absolute left-0 top-2 bottom-2 w-1 bg-emerald-400 rounded-r" />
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
              className={`w-full flex items-center gap-3 px-3 py-2.5 rounded-xl text-xs font-medium transition group relative ${
                currentPage.startsWith('master')
                  ? 'text-white'
                  : 'text-zinc-400 hover:text-white hover:bg-zinc-900'
              } ${isSidebarCollapsed ? 'justify-center px-0' : ''}`}
              title={isSidebarCollapsed ? 'Master' : undefined}
            >
              <FolderOpen
                className={`w-4 h-4 shrink-0 transition-colors ${
                  currentPage.startsWith('master') ? 'text-emerald-400' : 'text-zinc-400 group-hover:text-zinc-200'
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
                      : 'text-zinc-400 hover:text-white hover:bg-zinc-900/60'
                  }`}
                >
                  <Users className="w-3.5 h-3.5 text-zinc-400" />
                  <span className="truncate">Clients</span>
                  {currentPage === 'master-clients' && (
                    <div className="absolute left-0 top-1.5 bottom-1.5 w-1 bg-emerald-400 rounded-r" />
                  )}
                </button>

                {/* Master -> Master Creations */}
                <button
                  onClick={() => setCurrentPage('master-creations')}
                  className={`w-full flex items-center gap-2.5 px-3 py-2 rounded-lg text-xs font-medium transition relative ${
                    currentPage === 'master-creations'
                      ? 'bg-zinc-800/80 text-white font-semibold'
                      : 'text-zinc-400 hover:text-white hover:bg-zinc-900/60'
                  }`}
                >
                  <UserPlus className="w-3.5 h-3.5 text-zinc-400" />
                  <span className="truncate">Master Creations</span>
                  {currentPage === 'master-creations' && (
                    <div className="absolute left-0 top-1.5 bottom-1.5 w-1 bg-emerald-400 rounded-r" />
                  )}
                </button>
              </div>
            )}
          </div>

          {/* Enquiries / Subscription Access Requests */}
          <button
            onClick={() => setCurrentPage('enquiries')}
            className={`w-full flex items-center gap-3 px-3 py-2.5 rounded-xl text-xs font-medium transition group relative ${
              currentPage === 'enquiries'
                ? 'bg-zinc-800 text-white font-semibold'
                : 'text-zinc-400 hover:text-white hover:bg-zinc-900'
            } ${isSidebarCollapsed ? 'justify-center px-0' : ''}`}
            title={isSidebarCollapsed ? 'Enquiries' : undefined}
          >
            <div className="relative shrink-0 flex items-center justify-center">
              <Inbox
                className={`w-4 h-4 transition-colors ${
                  currentPage === 'enquiries' ? 'text-emerald-400' : 'text-zinc-400 group-hover:text-zinc-200'
                }`}
              />
              {isSidebarCollapsed && pendingEnquiriesCount > 0 && (
                <span className="absolute -top-1 -right-1 w-2 h-2 rounded-full bg-amber-400 ring-2 ring-zinc-950 animate-pulse" />
              )}
            </div>
            {!isSidebarCollapsed && (
              <div className="flex items-center justify-between flex-1 min-w-0">
                <span className="truncate">Enquiries</span>
                {pendingEnquiriesCount > 0 && (
                  <span className="px-1.5 py-0.5 text-[10px] font-bold rounded-full bg-amber-500/20 text-amber-300 border border-amber-500/30 shrink-0">
                    {pendingEnquiriesCount}
                  </span>
                )}
              </div>
            )}
            {currentPage === 'enquiries' && (
              <div className="absolute left-0 top-2 bottom-2 w-1 bg-emerald-400 rounded-r" />
            )}
          </button>

          {/* 4. Revision & Billing (Combined) */}
          <button
            onClick={() => setCurrentPage('revision-billing')}
            className={`w-full flex items-center gap-3 px-3 py-2.5 rounded-xl text-xs font-medium transition group relative ${
              currentPage === 'revision-billing'
                ? 'bg-zinc-800 text-white font-semibold'
                : 'text-zinc-400 hover:text-white hover:bg-zinc-900'
            } ${isSidebarCollapsed ? 'justify-center px-0' : ''}`}
            title={isSidebarCollapsed ? 'Revision & Billing' : undefined}
          >
            <FileSpreadsheet
              className={`w-4 h-4 shrink-0 transition-colors ${
                currentPage === 'revision-billing' ? 'text-emerald-400' : 'text-zinc-400 group-hover:text-zinc-200'
              }`}
            />
            {!isSidebarCollapsed && <span className="truncate flex-1 text-left">Revision & Billing</span>}
            {currentPage === 'revision-billing' && (
              <div className="absolute left-0 top-2 bottom-2 w-1 bg-emerald-400 rounded-r" />
            )}
          </button>

          {/* 4. Client Forms */}
          <button
            onClick={() => setCurrentPage('forms')}
            className={`w-full flex items-center gap-3 px-3 py-2.5 rounded-xl text-xs font-medium transition group relative ${
              currentPage === 'forms' || currentPage === 'client-forms'
                ? 'bg-zinc-800 text-white font-semibold'
                : 'text-zinc-400 hover:text-white hover:bg-zinc-900'
            } ${isSidebarCollapsed ? 'justify-center px-0' : ''}`}
            title={isSidebarCollapsed ? 'Client Forms' : undefined}
          >
            <Globe
              className={`w-4 h-4 shrink-0 transition-colors ${
                currentPage === 'forms' || currentPage === 'client-forms'
                  ? 'text-emerald-400'
                  : 'text-zinc-400 group-hover:text-zinc-200'
              }`}
            />
            {!isSidebarCollapsed && (
              <div className="flex items-center justify-between flex-1 truncate">
                <span className="truncate">Client Forms</span>
                <span className="text-[9px] font-mono px-1.5 py-0.5 rounded bg-zinc-800 text-emerald-400 border border-emerald-500/30">
                  API
                </span>
              </div>
            )}
            {(currentPage === 'forms' || currentPage === 'client-forms') && (
              <div className="absolute left-0 top-2 bottom-2 w-1 bg-emerald-400 rounded-r" />
            )}
          </button>

          {/* 6. API & Integrations */}
          <button
            onClick={() => setCurrentPage('integrations')}
            className={`w-full flex items-center gap-3 px-3 py-2.5 rounded-xl text-xs font-medium transition group relative ${
              currentPage === 'integrations'
                ? 'bg-zinc-800 text-white font-semibold'
                : 'text-zinc-400 hover:text-white hover:bg-zinc-900'
            } ${isSidebarCollapsed ? 'justify-center px-0' : ''}`}
            title={isSidebarCollapsed ? 'API & Integrations' : undefined}
          >
            <Plug
              className={`w-4 h-4 shrink-0 transition-colors ${
                currentPage === 'integrations' ? 'text-emerald-400' : 'text-zinc-400 group-hover:text-zinc-200'
              }`}
            />
            {!isSidebarCollapsed && <span className="truncate flex-1 text-left">API & Integrations</span>}
            {currentPage === 'integrations' && (
              <div className="absolute left-0 top-2 bottom-2 w-1 bg-emerald-400 rounded-r" />
            )}
          </button>

          {/* Quick link to Client Portal Login */}
          <a
            href="/login"
            className={`w-full flex items-center gap-3 px-3 py-2.5 rounded-xl text-xs font-medium text-emerald-400 hover:text-emerald-300 hover:bg-emerald-950/40 border border-emerald-500/20 transition mt-2 ${
              isSidebarCollapsed ? 'justify-center px-0' : ''
            }`}
            title="Open Client Portal Login"
          >
            <LogIn className="w-4 h-4 shrink-0" />
            {!isSidebarCollapsed && (
              <span className="truncate flex-1 text-left font-semibold">Client Portal Login ➔</span>
            )}
          </a>
        </div>

        {/* Footer — profile gear opens profile only (no Settings nav item) */}
        <div className="border-t border-zinc-800/80 p-3 bg-zinc-950">
          {!isSidebarCollapsed ? (
            <div className="flex items-center justify-between gap-1">
              <div className="flex items-center gap-2.5 min-w-0 flex-1">
                <div className="w-7 h-7 rounded-lg bg-emerald-600 text-white flex items-center justify-center text-xs font-bold shrink-0">
                  {(adminName || 'A').slice(0, 2).toUpperCase()}
                </div>
                <div className="min-w-0 flex-1">
                  <div className="text-xs font-semibold text-white truncate">{adminName || 'Admin'}</div>
                  <div className="text-[10px] text-zinc-400 truncate flex items-center gap-1">
                    <ShieldCheck className="w-3 h-3 text-emerald-400" /> Platform Admin
                  </div>
                </div>
              </div>
              <button
                type="button"
                title="Admin Profile"
                onClick={() => setCurrentPage('profile')}
                className={`p-1.5 rounded-lg transition ${
                  currentPage === 'profile'
                    ? 'text-emerald-400 bg-zinc-800'
                    : 'text-zinc-500 hover:text-white hover:bg-zinc-800'
                }`}
              >
                <Settings className="w-3.5 h-3.5" />
              </button>
              <button
                type="button"
                title="Sign out"
                onClick={handleAdminLogout}
                className="p-1.5 rounded-lg text-zinc-500 hover:text-white hover:bg-zinc-800 cursor-pointer"
              >
                <LogOut className="w-3.5 h-3.5" />
              </button>
            </div>
          ) : (
            <div className="flex flex-col items-center gap-2">
              <button
                type="button"
                title="Admin Profile"
                onClick={() => setCurrentPage('profile')}
                className="w-7 h-7 rounded-lg bg-emerald-600 text-white flex items-center justify-center text-xs font-bold"
              >
                {(adminName || 'A').slice(0, 1).toUpperCase()}
              </button>
              <button
                type="button"
                title="Admin Profile"
                onClick={() => setCurrentPage('profile')}
                className={`p-1 rounded-lg transition ${
                  currentPage === 'profile' ? 'text-emerald-400' : 'text-zinc-500 hover:text-white'
                }`}
              >
                <Settings className="w-3.5 h-3.5" />
              </button>
              <button
                type="button"
                title="Sign out"
                onClick={handleAdminLogout}
                className="p-1 rounded-lg text-zinc-500 hover:text-rose-400 hover:bg-zinc-800 transition cursor-pointer"
              >
                <LogOut className="w-3.5 h-3.5" />
              </button>
            </div>
          )}
        </div>
      </aside>

      {/* MAIN CONTENT WORKSPACE */}
      <div
        className={`min-w-0 flex-1 w-full flex flex-col transition-all duration-200 overflow-x-hidden ${
          isSidebarCollapsed ? 'ml-16' : 'ml-56'
        }`}
      >
        {/* Top Header */}
        <header className="h-16 bg-white border-b border-zinc-200 px-6 flex items-center sticky top-0 z-20 shadow-2xs shrink-0">
          <h1 className="text-base font-bold text-zinc-900 tracking-tight flex items-center gap-2">
            <span>{getHeaderTitle()}</span>
          </h1>
        </header>

        {/* Page Content Body */}
        <main className="flex-1 p-4 md:p-6 w-full max-w-full overflow-x-hidden box-border">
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

