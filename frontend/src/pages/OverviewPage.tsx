import { useCallback, useEffect, useMemo, useState } from 'react';
import { Activity, ArrowRight, ArrowUpRight, RefreshCw, Server, X } from 'lucide-react';
import { Link } from 'react-router-dom';
import { api } from '@/api/client';
import type { AgentSession, Incident } from '@/types/index';
import { Button, EmptyState, PageHeader, RelativeTime, SeverityBadge, StatusChip } from '@/components/common';

const activeStatuses = new Set(['detected', 'acknowledged', 'investigating', 'identified', 'awaiting_approval', 'resolving']);
const severities = ['critical', 'high', 'medium', 'low'] as const;
const severityColor: Record<string, string> = {
  critical: 'var(--color-severity-critical)', high: 'var(--color-severity-high)',
  medium: 'var(--color-severity-medium)', low: 'var(--color-severity-low)',
};

type InspectorNode = {
  kind: 'service' | 'incident' | 'agent' | 'session';
  id: string;
  title: string;
  detail: string;
  status?: string;
  severity?: string;
  href?: string;
  meta?: string;
};

export default function OverviewPage() {
  const [incidents, setIncidents] = useState<Incident[]>([]);
  const [sessions, setSessions] = useState<AgentSession[]>([]);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [updatedAt, setUpdatedAt] = useState<Date | null>(null);
  const [selected, setSelected] = useState<InspectorNode | null>(null);

  const loadData = useCallback(async (initial = false) => {
    if (initial) setLoading(true);
    else setRefreshing(true);
    try {
      const [incidentRows, sessionRows] = await Promise.all([
        api.listIncidents({ limit: 100 }), api.listSessions({ limit: 100 }),
      ]);
      setIncidents(incidentRows);
      setSessions(sessionRows);
      setUpdatedAt(new Date());
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not load current operations.');
    } finally {
      setLoading(false);
      setRefreshing(false);
    }
  }, []);

  useEffect(() => {
    void loadData(true);
    const timer = window.setInterval(() => void loadData(), 30000);
    return () => window.clearInterval(timer);
  }, [loadData]);

  const activeIncidents = useMemo(() => incidents.filter((incident) => activeStatuses.has(incident.status)), [incidents]);
  const severityCounts = useMemo(() => activeIncidents.reduce<Record<string, number>>((counts, incident) => {
    counts[incident.severity] = (counts[incident.severity] || 0) + 1;
    return counts;
  }, {}), [activeIncidents]);
  const activeSessions = sessions.filter((session) => ['created', 'running', 'paused'].includes(session.status));
  const incidentIds = useMemo(() => new Set(incidents.map((incident) => incident.id)), [incidents]);
  const unlinkedSessions = sessions.filter((session) => !session.incident_id || !incidentIds.has(session.incident_id));

  function inspectIncident(incident: Incident) {
    setSelected({ kind: 'incident', id: incident.id, title: incident.title, detail: incident.description || 'No description recorded.', status: incident.status, severity: incident.severity, href: `/incidents/${incident.id}`, meta: `Source: ${incident.source}` });
  }
  function inspectService(serviceId: string, incident: Incident) {
    setSelected({ kind: 'service', id: serviceId, title: serviceId, detail: 'Service ID referenced by an incident record. The API does not expose service health or a service catalog.', href: `/incidents/${incident.id}`, meta: `Referenced by: ${incident.title}` });
  }
  function inspectAgent(session: AgentSession) {
    setSelected({ kind: 'agent', id: session.agent_type, title: session.agent_type, detail: 'Agent type recorded on this session. This API exposes session metadata, not an agent execution trace.', status: session.status, href: `/sessions/${session.id}`, meta: `Session: ${session.name}` });
  }
  function inspectSession(session: AgentSession) {
    setSelected({ kind: 'session', id: session.id, title: session.name, detail: session.description || 'No description recorded.', status: session.status, href: `/sessions/${session.id}`, meta: `Agent type: ${session.agent_type}` });
  }

  if (loading) return <div className="page-stack"><PageHeader title="Operations overview" subtitle="Incident and agent activity from the live backend" /><div className="panel p-6" role="status">Loading current operations…</div></div>;

  return <div className="page-stack">
    <PageHeader eyebrow="Operations" title="Response workspace" subtitle="Follow recorded service references, incidents, and agent sessions." />
    <section className="overview-toolbar" aria-label="Dashboard refresh status">
      <div className="polling-status"><span className="live-indicator" aria-hidden="true" />Polling every 30 seconds{updatedAt && <span className="muted"> · Updated {updatedAt.toLocaleTimeString()}</span>}</div>
      <Button variant="outline" onClick={() => void loadData()} disabled={refreshing} aria-label="Refresh dashboard"><RefreshCw size={15} className={refreshing ? 'spin' : ''} aria-hidden="true" />{refreshing ? 'Refreshing' : 'Refresh'}</Button>
    </section>
    {error && <div className="notice notice-error" role="alert"><span>{error}</span><Button variant="outline" onClick={() => void loadData()}>Retry</Button></div>}

    {(!error || updatedAt) && <>
      <section className="severity-strip" aria-label="Active incident count by severity">
        <div className="severity-total"><strong>{activeIncidents.length}</strong><span>Active incidents</span></div>
        {severities.map((severity) => <div className="severity-count" key={severity}><span className="severity-mark" style={{ backgroundColor: severityColor[severity] }} aria-hidden="true" /><span className="severity-name">{severity}</span><strong>{severityCounts[severity] || 0}</strong></div>)}
        <div className="severity-total session-total"><strong>{activeSessions.length}</strong><span>Open sessions</span></div>
      </section>

      <div className="relationship-layout">
        <section className="panel relationship-panel" aria-labelledby="relationship-title">
          <div className="panel-heading relationship-heading">
            <div><h2 id="relationship-title">Incident relationship map</h2><p>Relationships assembled from backend incident and session records.</p></div>
            <span className="map-count"><Activity size={14} aria-hidden="true" />{incidents.length} incident{incidents.length === 1 ? '' : 's'} · {sessions.length} session{sessions.length === 1 ? '' : 's'}</span>
          </div>
          <div className="map-legend"><span><i className="legend-service" />Service reference</span><span><i className="legend-incident" />Incident</span><span><i className="legend-agent" />Agent type</span><span><i className="legend-session" />Session</span></div>
          <p className="flow-note">Service IDs appear only when recorded on an incident. Service health and dependency topology are not exposed by this API.</p>
          {incidents.length === 0 && unlinkedSessions.length === 0 ? <EmptyState title="No operational records yet" description="Incidents and agent sessions will appear here when created." /> : <div className="relationship-map">
            {incidents.map((incident) => {
              const related = sessions.filter((session) => session.incident_id === incident.id);
              return <div className="relationship-row" key={incident.id}>
                <div className="relationship-node-slot">
                  {incident.service_id ? <button className="map-node service-node" type="button" onClick={() => inspectService(incident.service_id!, incident)}><Server size={15} aria-hidden="true" /><span>{incident.service_id}</span></button> : <span className="map-node map-node-empty">No service reference</span>}
                </div>
                <ArrowRight className="map-arrow" size={15} aria-hidden="true" />
                <button className="map-node incident-node" type="button" onClick={() => inspectIncident(incident)}>
                  <span className="node-title"><span className="severity-mark" style={{ backgroundColor: severityColor[incident.severity] }} aria-hidden="true" />{incident.title}</span>
                  <span className="node-meta"><SeverityBadge severity={incident.severity} /><StatusChip status={incident.status} /></span>
                </button>
                <ArrowRight className="map-arrow session-arrow" size={15} aria-hidden="true" />
                <div className="relationship-sessions">
                  {related.length ? related.map((session) => <div className="session-chain" key={session.id}>
                    <button className="map-node agent-node" type="button" onClick={() => inspectAgent(session)}>{session.agent_type}</button><ArrowRight className="map-arrow small-arrow" size={13} aria-hidden="true" />
                    <button className="map-node session-node" type="button" onClick={() => inspectSession(session)}><span className="session-dot" data-status={session.status} aria-hidden="true" /><span>{session.name}</span><StatusChip status={session.status} /></button>
                  </div>) : <span className="map-no-session">No linked agent session</span>}
                </div>
              </div>;
            })}
            {unlinkedSessions.length > 0 && <section className="unlinked-session-section" aria-label="Sessions without a listed incident"><h3>Sessions without a listed incident</h3>{unlinkedSessions.map((session) => <div className="session-chain unlinked-chain" key={session.id}><span className="map-node map-node-empty">No incident link</span><ArrowRight className="map-arrow small-arrow" size={13} aria-hidden="true" /><button className="map-node agent-node" type="button" onClick={() => inspectAgent(session)}>{session.agent_type}</button><ArrowRight className="map-arrow small-arrow" size={13} aria-hidden="true" /><button className="map-node session-node" type="button" onClick={() => inspectSession(session)}><span className="session-dot" data-status={session.status} aria-hidden="true" /><span>{session.name}</span><StatusChip status={session.status} /></button></div>)}</section>}
          </div>}
        </section>

        <aside className={`workspace-inspector${selected ? ' is-open' : ''}`} aria-label="Selected record details" aria-live="polite">
          {selected ? <>
            <div className="inspector-heading"><div><span className="inspector-kicker">{selected.kind} record</span><h2>{selected.title}</h2></div><button className="inspector-close" type="button" aria-label="Close details" onClick={() => setSelected(null)}><X size={17} /></button></div>
            <p className="inspector-description">{selected.detail}</p>
            {selected.severity && <div className="inspector-field"><span>Severity</span><SeverityBadge severity={selected.severity} /></div>}
            {selected.status && <div className="inspector-field"><span>Status</span><StatusChip status={selected.status} /></div>}
            {selected.meta && <div className="inspector-field"><span>Context</span><strong>{selected.meta}</strong></div>}
            <div className="inspector-field"><span>Record ID</span><code title={selected.id}>{selected.id}</code></div>
            {selected.href && <Link className="inspector-link" to={selected.href}>Open record<ArrowUpRight size={14} aria-hidden="true" /></Link>}
          </> : <div className="inspector-prompt"><span className="inspector-prompt-icon"><Activity size={20} aria-hidden="true" /></span><h2>Record inspector</h2><p>Select a service reference, incident, agent type, or session in the map to inspect its recorded details.</p></div>}
        </aside>
      </div>

      {incidents.length > 0 && <section className="panel recent-incidents" aria-labelledby="recent-incidents-title">
        <div className="panel-heading"><div><h2 id="recent-incidents-title">Recent incident records</h2><p>Latest incidents returned by the backend.</p></div><Link className="text-link" to="/incidents">View all<ArrowUpRight size={14} aria-hidden="true" /></Link></div>
        <ul>{incidents.slice(0, 5).map((incident) => <li key={incident.id}><span className="recent-severity-mark" style={{ background: severityColor[incident.severity] }} aria-hidden="true" /><Link to={`/incidents/${incident.id}`}><strong>{incident.title}</strong><small>{incident.service_id || 'No service reference'}</small></Link><SeverityBadge severity={incident.severity} /><StatusChip status={incident.status} /><RelativeTime timestamp={incident.detected_at} /></li>)}</ul>
      </section>}

      <section className="overview-links" aria-label="Operational workspaces">
        <Link to="/incidents" className="overview-link"><span>Incident queue</span><strong>{incidents.length} record{incidents.length === 1 ? '' : 's'}<ArrowUpRight size={14} /></strong></Link>
        <Link to="/sessions" className="overview-link"><span>Agent sessions</span><strong>{sessions.length} record{sessions.length === 1 ? '' : 's'}<ArrowUpRight size={14} /></strong></Link>
        <Link to="/websites" className="overview-link"><span>Website monitors</span><strong>Monitoring workspace<ArrowUpRight size={14} /></strong></Link>
      </section>
    </>}
  </div>;
}
