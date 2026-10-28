import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import './index.css';
import App from './App.tsx';
import CompanyAdminApp from './CompanyAdminApp.tsx';

// Dedicated view resolution:
// - /login, /client, ?view=client, or #/client always open Client Login / Client CRM.
// - /admin, ?view=admin, or default on port 3001 opens Company Admin Dashboard.
const pathname = window.location.pathname.toLowerCase();
const search = window.location.search.toLowerCase();
const hash = window.location.hash.toLowerCase();

const isClientExplicit =
  pathname.startsWith('/client') ||
  pathname === '/login' ||
  search.includes('view=client') ||
  hash.startsWith('#/client');

const isAdminExplicit =
  pathname.startsWith('/admin') ||
  search.includes('view=admin') ||
  hash.startsWith('#/admin');

const isCompanyAdmin = !isClientExplicit && (isAdminExplicit || window.location.port === '3001');

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    {isCompanyAdmin ? <CompanyAdminApp /> : <App />}
  </StrictMode>,
);
