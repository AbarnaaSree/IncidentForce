import { BrowserRouter, Routes, Route } from 'react-router-dom';
import { useCallback, useEffect, useState } from 'react';
import OverviewPage from '@/pages/OverviewPage';
import IncidentsPage from '@/pages/IncidentsPage';
import IncidentDetailPage from '@/pages/IncidentDetailPage';
import SessionsPage from '@/pages/SessionsPage';
import SessionDetailPage from '@/pages/SessionDetailPage';
import WebsitesPage from '@/pages/WebsitesPage';
import GraphPage from '@/pages/GraphPage';
import ReportsPage from '@/pages/ReportsPage';
import AIAssistantPage from '@/pages/AIAssistantPage';
import Sidebar from '@/components/common/Sidebar';
import TopBar from '@/components/common/TopBar';
import LoginPage from '@/pages/LoginPage';
import { api } from '@/api/client';
import GovernancePage from '@/pages/GovernancePage';
import TeamPage from '@/pages/TeamPage';

export default function App() {
  const [authenticated, setAuthenticated] = useState(false);
  const [checkedAuth, setCheckedAuth] = useState(false);
  const verify = useCallback(() => {
    const token = sessionStorage.getItem('incidentforce_access_token');
    if (!token) { setAuthenticated(false); setCheckedAuth(true); return; }
    void api.currentUser().then(user => {
      const selected = localStorage.getItem('incidentforce_team_id');
      const active = (!selected ? undefined : user.teams.find(team => team.id === selected)) || user.teams[0];
      if (active) { localStorage.setItem('incidentforce_team_id', active.id); localStorage.setItem('incidentforce_role', active.role); }
      localStorage.setItem('incidentforce_user_id', user.id);
      setAuthenticated(true);
    }).catch(() => {
      sessionStorage.removeItem('incidentforce_access_token');
      setAuthenticated(false);
    }).finally(() => setCheckedAuth(true));
  }, []);
  useEffect(() => { verify(); }, [verify]);
  return (
    <BrowserRouter>
      {!checkedAuth ? <div className="auth-loading" role="status">Checking session…</div> : !authenticated ? <LoginPage onAuthenticated={() => verify()} /> :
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
              <Route path="/approvals" element={<GovernancePage />} />
              <Route path="/team" element={<TeamPage />} />
              <Route path="/reports" element={<ReportsPage />} />
              <Route path="/ai-assistant" element={<AIAssistantPage />} />
              <Route path="*" element={<OverviewPage />} />
            </Routes>
          </main>
        </div>
      </div>
      }
    </BrowserRouter>
  );
}
