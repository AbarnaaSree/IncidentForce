import { Activity, Bell } from 'lucide-react';
import { useEffect, useState } from 'react';
import { Link, useLocation } from 'react-router-dom';
import { api } from '@/api/client';

const titles: Record<string, string> = {
'/': 'Overview', '/incidents': 'Incidents', '/sessions': 'Agent sessions', '/team': 'Team',
  '/websites': 'Website monitoring', '/graph': 'Graph context', '/approvals': 'Approvals', '/reports': 'Reports', '/ai-assistant': 'AI Assistant',
};

export default function TopBar() {
  const { pathname } = useLocation();
  const [serviceState, setServiceState] = useState<'checking' | 'healthy' | 'degraded' | 'unavailable'>('checking');
  const [teams, setTeams] = useState<Array<{ id: string; role: string }>>([]);
  const [teamId, setTeamId] = useState(localStorage.getItem('incidentforce_team_id') || '');
  const [notificationsOpen, setNotificationsOpen] = useState(false);
  const [notifications, setNotifications] = useState<Array<{ id: string; title: string; body: string; is_read: boolean; created_at: string }>>([]);
  const title = titles[pathname] || (pathname.startsWith('/incidents/') ? 'Incident details' : pathname.startsWith('/sessions/') ? 'Session details' : 'Operations');

  useEffect(() => {
    let current = true;
    const check = async () => {
      try {
        const health = await api.health();
        if (current) setServiceState(health.status === 'healthy' && health.relate_sync === 'available' ? 'healthy' : 'degraded');
      } catch {
        if (current) setServiceState('unavailable');
      }
    };
    void check();
    const timer = window.setInterval(() => void check(), 30000);
    return () => { current = false; window.clearInterval(timer); };
  }, []);

  useEffect(() => { void api.currentUser().then(user => setTeams(user.teams)).catch(() => setTeams([])); }, []);

  async function toggleNotifications() {
    const open = !notificationsOpen;
    setNotificationsOpen(open);
    if (open) { try { setNotifications(await api.listNotifications()); } catch { setNotifications([]); } }
  }

  const stateLabel = { checking: 'Checking API', healthy: 'API healthy', degraded: 'API degraded', unavailable: 'API unavailable' }[serviceState];
  return (
    <header className="app-topbar">
      <Link to="/" className="brand-lockup" aria-label="IncidentForce overview">
        <span className="brand-icon"><Activity size={17} aria-hidden="true" /></span>
        <span>IncidentForce</span>
      </Link>
      <span className="topbar-context" aria-current="page">{title}</span>
      <span className="topbar-environment" data-state={serviceState} role="status" aria-label={`Backend status: ${stateLabel}`}><span className="service-state-dot" aria-hidden="true" />{stateLabel}</span>
      {teams.length > 1 && <label className="team-switcher"><span className="sr-only">Active team</span><select value={teamId} onChange={event => { const team = teams.find(item => item.id === event.target.value); setTeamId(event.target.value); localStorage.setItem('incidentforce_team_id', event.target.value); if (team) localStorage.setItem('incidentforce_role', team.role); window.location.reload(); }}>{teams.map(team => <option key={team.id} value={team.id}>{team.id.slice(0, 8)} · {team.role}</option>)}</select></label>}
      <div className="notification-control"><button className="notification-trigger" type="button" aria-expanded={notificationsOpen} onClick={() => void toggleNotifications()}><Bell size={16} aria-hidden="true" /> Notifications</button>{notificationsOpen && <section className="notification-popover" aria-label="Notifications">{notifications.length === 0 ? <p>No notifications.</p> : notifications.map(item => <button key={item.id} className={item.is_read ? 'notification-item is-read' : 'notification-item'} type="button" onClick={async () => { await api.markNotificationRead(item.id); setNotifications(prev => prev.map(row => row.id === item.id ? { ...row, is_read: true } : row)); }}><strong>{item.title}</strong><span>{item.body}</span><small>{new Date(item.created_at).toLocaleString()}</small></button>)}</section>}</div>
      <button className="topbar-logout" type="button" onClick={async () => { try { await api.logout(); } catch { /* the token still expires or can be cleared */ } sessionStorage.removeItem('incidentforce_access_token'); window.location.reload(); }}>Sign out</button>
    </header>
  );
}
