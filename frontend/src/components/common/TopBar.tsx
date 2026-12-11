import { Activity } from 'lucide-react';
import { useEffect, useState } from 'react';
import { Link, useLocation } from 'react-router-dom';
import { api } from '@/api/client';

const titles: Record<string, string> = {
  '/': 'Overview', '/incidents': 'Incidents', '/sessions': 'Agent sessions',
  '/websites': 'Website monitoring', '/graph': 'Graph context', '/approvals': 'Approvals', '/reports': 'Reports', '/ai-assistant': 'AI Assistant',
};

export default function TopBar() {
  const { pathname } = useLocation();
  const [serviceState, setServiceState] = useState<'checking' | 'healthy' | 'degraded' | 'unavailable'>('checking');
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

  const stateLabel = { checking: 'Checking API', healthy: 'API healthy', degraded: 'API degraded', unavailable: 'API unavailable' }[serviceState];
  return (
    <header className="app-topbar">
      <Link to="/" className="brand-lockup" aria-label="IncidentForce overview">
        <span className="brand-icon"><Activity size={17} aria-hidden="true" /></span>
        <span>IncidentForce</span>
      </Link>
      <span className="topbar-context" aria-current="page">{title}</span>
      <span className="topbar-environment" data-state={serviceState} role="status" aria-label={`Backend status: ${stateLabel}`}><span className="service-state-dot" aria-hidden="true" />{stateLabel}</span>
    </header>
  );
}
