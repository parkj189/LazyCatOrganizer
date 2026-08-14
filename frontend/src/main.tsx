import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import './index.css'
import './pages/window-pages.css'
import App from './App.tsx'
import ErrorBoundary from './ErrorBoundary.tsx'
import HistoryWindowPage from './pages/HistoryWindowPage.tsx'
import DuplicatesWindowPage from './pages/DuplicatesWindowPage.tsx'

// The panel, history window, and duplicates window are three separate
// pywebview windows all loading the same dev server URL - ui/app.py tells
// them apart by URL hash (#history / #duplicates / none) when creating each
// one, and this picks which page to mount accordingly.
function Root() {
  const hash = window.location.hash;
  if (hash === '#history') return <HistoryWindowPage />;
  if (hash === '#duplicates') return <DuplicatesWindowPage />;
  return <App />;
}

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <ErrorBoundary>
      <Root />
    </ErrorBoundary>
  </StrictMode>,
)
