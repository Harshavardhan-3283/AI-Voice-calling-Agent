import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import './index.css';
import App from './App.tsx';
import CompanyAdminApp from './CompanyAdminApp.tsx';

// Port 3001 is dedicated strictly to Company Admin Dashboard.
// Also supports /admin or #admin on any port for convenience.
const isCompanyAdmin =
  window.location.port === '3001' ||
  window.location.pathname.startsWith('/admin') ||
  window.location.hash.startsWith('#admin') ||
  window.location.hash.startsWith('#/admin');

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    {isCompanyAdmin ? <CompanyAdminApp /> : <App />}
  </StrictMode>,
);
