import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import './index.css';
import App from './App.tsx';
import CompanyAdminApp from './CompanyAdminApp.tsx';

// Port 3001 is dedicated strictly to Company Admin Dashboard.
// Port 3000 (and all client ports) runs the Client CRM Dashboard.
const isCompanyAdmin = window.location.port === '3001' || window.location.pathname.startsWith('/admin');

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    {isCompanyAdmin ? <CompanyAdminApp /> : <App />}
  </StrictMode>,
);
