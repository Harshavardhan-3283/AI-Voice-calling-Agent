import React, { useState, useEffect } from 'react';
import { Sidebar } from './components/layout/Sidebar';
import { Header } from './components/layout/Header';
import { CallsPage } from './pages/CallsPage';
import { FormsPage } from './pages/FormsPage';
import { DirectCallPage } from './pages/DirectCallPage';
import { InstantDialerPage } from './pages/InstantDialerPage';
import { AppointmentsPage } from './pages/AppointmentsPage';
import { ApiKeyPage } from './pages/ApiKeyPage';
import { AIAnalyticsPage } from './pages/AIAnalyticsPage';
import { SettingsPage } from './pages/SettingsPage';
import { LoginPage } from './pages/LoginPage';
import { ChangePasswordPage } from './pages/ChangePasswordPage';
import { CallDetailDrawer } from './components/calls/CallDetailDrawer';
import { LiveCallSimulatorModal } from './components/simulator/LiveCallSimulatorModal';
import { wsClient } from './services/websocket';
import { CallSession } from './types';
import {
  clearSession,
  getAuthUser,
  isAuthenticated,
  mustChangePassword,
} from './services/authContext';

const VALID_CLIENT_PAGES = [
  'dashboard',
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
  'settings'
];

export function App() {
  const getInitialClientPage = (): string => {
    try {
      const hash = window.location.hash.replace('#', '');
      if (hash && VALID_CLIENT_PAGES.includes(hash)) {
        return hash;
      }
      const saved = localStorage.getItem('client_current_page');
      if (saved && VALID_CLIENT_PAGES.includes(saved)) {
        return saved;
      }
    } catch (e) {
      console.error(e);
    }
    return 'dashboard';
  };

  const [authReady, setAuthReady] = useState(false);
  const [loggedIn, setLoggedIn] = useState(false);
  const [needsPasswordChange, setNeedsPasswordChange] = useState(false);
  const [currentPage, setCurrentPageState] = useState<string>(getInitialClientPage);
  const [isSidebarCollapsed, setIsSidebarCollapsed] = useState<boolean>(false);
  const [selectedCallId, setSelectedCallId] = useState<string | null>(null);
  const [selectedCallData, setSelectedCallData] = useState<CallSession | null>(null);
  const [isSimulatorOpen, setIsSimulatorOpen] = useState<boolean>(false);
  const [liveCallActive, setLiveCallActive] = useState<boolean>(false);

  useEffect(() => {
    const ok = isAuthenticated();
    setLoggedIn(ok);
    setNeedsPasswordChange(ok && mustChangePassword());
    setAuthReady(true);
  }, []);

  const handleLogout = () => {
    clearSession();
    setLoggedIn(false);
    setNeedsPasswordChange(false);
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

  // Sync with browser hash changes
  useEffect(() => {
    const handleHashChange = () => {
      const hash = window.location.hash.replace('#', '');
      if (hash && VALID_CLIENT_PAGES.includes(hash)) {
        setCurrentPageState(hash);
        localStorage.setItem('client_current_page', hash);
      }
    };
    window.addEventListener('hashchange', handleHashChange);
    return () => window.removeEventListener('hashchange', handleHashChange);
  }, []);

  // Initialize WebSocket connection on mount
  useEffect(() => {
    wsClient.connect();

    const unsubscribe = wsClient.subscribe((event) => {
      if (event.type === 'CALL_STARTED') {
        setLiveCallActive(true);
      } else if (event.type === 'CALL_ENDED' || event.type === 'CALL_COMPLETED_SUCCESS') {
        setLiveCallActive(false);
      }
    });

    return () => {
      unsubscribe();
    };
  }, []);

  const handleSelectCall = (call: CallSession) => {
    setSelectedCallId(call.id);
    setSelectedCallData(call);
  };

  const renderPage = () => {
    switch (currentPage) {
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
      case 'settings':
        return <SettingsPage />;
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
      <div className="min-h-screen bg-zinc-50 flex items-center justify-center text-sm text-zinc-500">
        Loading…
      </div>
    );
  }

  if (!loggedIn) {
    return (
      <LoginPage
        onLoggedIn={(mustChange) => {
          setLoggedIn(true);
          setNeedsPasswordChange(mustChange);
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

  const authUser = getAuthUser();

  return (
    <div className="min-h-screen bg-zinc-50 flex text-zinc-900 font-sans antialiased">
      {/* Sidebar: 6 Focused Sections */}
      <Sidebar
        currentPage={currentPage}
        onSelectPage={(page) => setCurrentPage(page)}
        isCollapsed={isSidebarCollapsed}
        onToggleCollapse={() => setIsSidebarCollapsed(!isSidebarCollapsed)}
        onOpenSimulator={() => setIsSimulatorOpen(true)}
        liveCallActive={liveCallActive}
      />

      {/* Main Content Area */}
      <div
        className={`flex-1 flex flex-col transition-all duration-200 ${
          isSidebarCollapsed ? 'ml-16' : 'ml-64'
        }`}
      >
        {/* Top Header */}
        <Header
          currentPage={currentPage}
          onOpenSimulator={() => setIsSimulatorOpen(true)}
          liveCallActive={liveCallActive}
          userName={authUser?.name}
          userEmail={authUser?.email}
          onLogout={handleLogout}
        />

        {/* Page View Body */}
        <main className="flex-1 p-6 md:p-8 max-w-7xl w-full mx-auto">
          {renderPage()}
        </main>
      </div>

      {/* Call Detail Drawer */}
      <CallDetailDrawer
        callId={selectedCallId}
        callData={selectedCallData}
        onClose={() => {
          setSelectedCallId(null);
          setSelectedCallData(null);
        }}
      />

      {/* Live Call Simulator Modal */}
      <LiveCallSimulatorModal
        isOpen={isSimulatorOpen}
        onClose={() => setIsSimulatorOpen(false)}
        onCallFinished={() => {
          // Refresh calls if needed
        }}
      />
    </div>
  );
}

export default App;
