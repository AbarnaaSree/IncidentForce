import { BrowserRouter, Routes, Route } from 'react-router-dom';
import OverviewPage from '@/pages/OverviewPage';
import IncidentsPage from '@/pages/IncidentsPage';
import IncidentDetailPage from '@/pages/IncidentDetailPage';
import SessionsPage from '@/pages/SessionsPage';
import SessionDetailPage from '@/pages/SessionDetailPage';
import WebsitesPage from '@/pages/WebsitesPage';
import GraphPage from '@/pages/GraphPage';
import ApprovalsPage from '@/pages/ApprovalsPage';
import ReportsPage from '@/pages/ReportsPage';
import AIAssistantPage from '@/pages/AIAssistantPage';
import Sidebar from '@/components/common/Sidebar';
import TopBar from '@/components/common/TopBar';

export default function App() {
  return (
    <BrowserRouter>
      <div className="app-shell">
        <a href="#main-content" className="skip-link">
          Skip to main content
        </a>
        <TopBar />
        <div className="app-body">
          <Sidebar />
          <main id="main-content" className="app-main" tabIndex={-1}>
            <Routes>
              <Route path="/" element={<OverviewPage />} />
              <Route path="/incidents" element={<IncidentsPage />} />
              <Route path="/incidents/:id" element={<IncidentDetailPage />} />
              <Route path="/sessions" element={<SessionsPage />} />
              <Route path="/sessions/:id" element={<SessionDetailPage />} />
              <Route path="/websites" element={<WebsitesPage />} />
              <Route path="/graph" element={<GraphPage />} />
              <Route path="/approvals" element={<ApprovalsPage />} />
              <Route path="/reports" element={<ReportsPage />} />
              <Route path="/ai-assistant" element={<AIAssistantPage />} />
              <Route path="*" element={<OverviewPage />} />
            </Routes>
          </main>
        </div>
      </div>
    </BrowserRouter>
  );
}
