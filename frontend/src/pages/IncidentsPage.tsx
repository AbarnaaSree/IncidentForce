/* IncidentForce — Incidents Page (operationally familiar table + detail) */
import { useEffect, useState } from 'react';
import type { FormEvent } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { api } from '@/api/client';
import type { AgentSession, Incident, IncidentEvent } from '@/types/index';
import {
  SeverityBadge,
  StatusChip,
  PageHeader,
  DataTable,
  EmptyState,
  LoadingSkeleton,
  RelativeTime,
  Button,
} from '@/components/common';
import { formatApiDateTime } from '@/utils/datetime';

export default function IncidentsPage() {
  const navigate = useNavigate();
  const [incidents, setIncidents] = useState<Incident[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [filterStatus, setFilterStatus] = useState<string>('');
  const [filterSeverity, setFilterSeverity] = useState<string>('');
  const [sortKey, setSortKey] = useState<string>('detected_at');
  const [sortDir, setSortDir] = useState<'asc' | 'desc'>('desc');
  const [search, setSearch] = useState('');
  const [showCreate, setShowCreate] = useState(false);
  const [saving, setSaving] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [hasMore, setHasMore] = useState(false);
  const [loadingMore, setLoadingMore] = useState(false);
  const [draft, setDraft] = useState({ title: '', source: 'manual', description: '', service_id: '', severity: 'medium' as Incident['severity'] });
  const [selectedIncident, setSelectedIncident] = useState<Incident | null>(null);
  const [selectedEvents, setSelectedEvents] = useState<IncidentEvent[]>([]);
  const [linkedSessions, setLinkedSessions] = useState<AgentSession[]>([]);
  const [detailLoading, setDetailLoading] = useState(false);
  const [detailError, setDetailError] = useState<string | null>(null);

  useEffect(() => {
    loadData();
  }, [filterStatus, filterSeverity]);

  async function loadData() {
    try {
      setLoading(true);
      const list = await api.listIncidents({
        limit: 100,
        status: filterStatus || undefined,
        severity: filterSeverity || undefined,
      });
      setIncidents(list);
      setSelectedIncident((current) => current && list.some((incident) => incident.id === current.id) ? current : (list[0] || null));
      setHasMore(list.length === 100);
      setError(null);
    } catch (err: any) {
      setError(err.message || 'Failed to load incidents');
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    if (!selectedIncident) { setSelectedEvents([]); setLinkedSessions([]); return; }
    let current = true;
    setDetailLoading(true);
    setDetailError(null);
    Promise.all([
      api.getIncidentEvents(selectedIncident.id),
      api.listSessions({ incident_id: selectedIncident.id, limit: 100 }),
    ]).then(([events, sessions]) => {
      if (!current) return;
      setSelectedEvents(events);
      setLinkedSessions(sessions);
    }).catch((err: unknown) => {
      if (current) setDetailError(err instanceof Error ? err.message : 'Could not load incident context.');
    }).finally(() => { if (current) setDetailLoading(false); });
    return () => { current = false; };
  }, [selectedIncident?.id]);

  async function loadMore() {
    setLoadingMore(true);
    try {
      const next = await api.listIncidents({ skip: incidents.length, limit: 100, status: filterStatus || undefined, severity: filterSeverity || undefined });
      setIncidents((old) => [...old, ...next]); setHasMore(next.length === 100);
    } catch (err) { setError(err instanceof Error ? err.message : 'Could not load more incidents.'); }
    finally { setLoadingMore(false); }
  }

  function handleSort(key: string) {
    if (sortKey === key) {
      setSortDir(sortDir === 'asc' ? 'desc' : 'asc');
    } else {
      setSortKey(key);
      setSortDir('asc');
    }
  }

  async function createIncident(event: FormEvent<HTMLFormElement>) {
    event.preventDefault(); setSaving(true); setFormError(null);
    try {
      const created = await api.createIncident({ ...draft, service_id: draft.service_id || undefined });
      setNotice('Incident created.'); setShowCreate(false);
      navigate(`/incidents/${created.id}`);
    } catch (err) { setFormError(err instanceof Error ? err.message : 'Could not create incident.'); }
    finally { setSaving(false); }
  }

  const columns = [
    { key: 'id', label: 'ID', width: '120px', sortable: true },
    { key: 'title', label: 'Title', sortable: true, render: (value: string, row: Incident) => <button type="button" className={`table-select${selectedIncident?.id === row.id ? ' is-selected' : ''}`} onClick={() => setSelectedIncident(row)}>{value}</button> },
    {
      key: 'severity',
      label: 'Severity',
      sortable: true,
      render: (_val: any, row: Incident) => <SeverityBadge severity={row.severity} />,
    },
    {
      key: 'status',
      label: 'Status',
      sortable: true,
      render: (_val: any, row: Incident) => <StatusChip status={row.status} />,
    },
    { key: 'service_id', label: 'Service', sortable: true, render: (val: any) => val || 'Unassigned' },
    { key: 'detected_at', label: 'Detected', sortable: true, render: (val: any) => <RelativeTime timestamp={val} /> },
  ];

  const statusOptions = [
    'detected',
    'acknowledged',
    'investigating',
    'identified',
    'awaiting_approval',
    'resolving',
    'resolved',
    'failed',
  ];
  const severityOptions: Incident['severity'][] = ['critical', 'high', 'medium', 'low'];
  const visibleIncidents = incidents.filter((incident) => `${incident.title} ${incident.id} ${incident.service_id || ''}`.toLowerCase().includes(search.toLowerCase()));

  if (loading) {
    return (
      <div className="page-stack">
        <PageHeader title="Incidents" subtitle="Active and resolved incidents with lifecycle status" />
        <div className="space-y-4">
          <LoadingSkeleton shape="wide" className="w-1/3" />
          <LoadingSkeleton shape="bar" className="h-8 w-3/4 mt-2" />
          <LoadingSkeleton shape="bar" className="h-4 w-1/2 mt-2" />
        </div>
      </div>
    );
  }

  return (
    <div className="page-stack">
      <PageHeader title="Incidents" subtitle="Active and resolved incidents with lifecycle status" />

      {error && (
        <div className="bg-[#1e293b] border border-[#dc2626] rounded p-4 mb-6">
          <h3 className="text-sm font-semibold text-[#dc2626] mb-2">Unable to load incidents</h3>
          <p className="text-xs text-[#94a3b8]">{error}</p>
          <Button onClick={loadData} className="mt-3">Retry</Button>
        </div>
      )}

      {/* Filters */}
      <div className="panel page-filters">
        <label>Status
          <select
            value={filterStatus}
            onChange={(e) => setFilterStatus(e.target.value)}
            className="bg-[#0f172a] border border-[#334155] rounded px-2 py-1 text-sm text-[#cbd5e1] focus:border-[#3b82f6] outline-none"
          >
            <option value="">All</option>
            {statusOptions.map((s) => (
              <option key={s} value={s}>
                {s.charAt(0).toUpperCase() + s.slice(1)}
              </option>
            ))}
          </select></label>
        <label>Severity
          <select
            value={filterSeverity}
            onChange={(e) => setFilterSeverity(e.target.value)}
            className="bg-[#0f172a] border border-[#334155] rounded px-2 py-1 text-sm text-[#cbd5e1] focus:border-[#3b82f6] outline-none"
          >
            <option value="">All</option>
            {severityOptions.map((s) => (
              <option key={s} value={s}>
                {s.charAt(0).toUpperCase() + s.slice(1)}
              </option>
            ))}
          </select></label>
        <label className="search-filter">Search loaded incidents<input type="search" placeholder="Title, ID, or service" value={search} onChange={(event) => setSearch(event.target.value)} /></label>
        <Button className="push-right" onClick={() => setShowCreate(true)}>Create incident</Button>
      </div>

      <div className="incident-workspace">
      <section className="incident-list-column" aria-label="Incident records">
      {visibleIncidents.length === 0 ? (
        <EmptyState
          title={incidents.length ? 'No matching incidents' : 'No incidents'}
          description={incidents.length ? 'Try another search or filter.' : 'No incident records are available yet.'}
        />
      ) : (
        <DataTable
          columns={columns}
          data={visibleIncidents}
          onSort={handleSort}
          sortKey={sortKey}
          sortDir={sortDir}
        />
      )}
      {hasMore && <div className="load-more"><Button variant="outline" disabled={loadingMore} onClick={() => void loadMore()}>{loadingMore ? 'Loading…' : 'Load more incidents'}</Button></div>}
      </section>
      <aside className="incident-inspector" aria-label="Selected incident details" aria-live="polite">
        {selectedIncident ? <>
          <div className="incident-inspector-heading"><div><span className="inspector-kicker">Incident</span><h2>{selectedIncident.title}</h2></div><Link to={`/incidents/${selectedIncident.id}`} className="inspector-link">Full details</Link></div>
          <div className="incident-inspector-badges"><SeverityBadge severity={selectedIncident.severity} /><StatusChip status={selectedIncident.status} /></div>
          <dl className="incident-quick-facts"><div><dt>Service reference</dt><dd>{selectedIncident.service_id || 'Not specified'}</dd></div><div><dt>Source</dt><dd>{selectedIncident.source}</dd></div><div><dt>Detected</dt><dd><RelativeTime timestamp={selectedIncident.detected_at} /></dd></div></dl>
          <div className="incident-inspector-section"><h3>Description</h3><p>{selectedIncident.description || 'No description recorded.'}</p></div>
          <div className="incident-inspector-section"><h3>Linked sessions <span>{linkedSessions.length}</span></h3>{detailLoading ? <p className="muted">Loading session links…</p> : linkedSessions.length ? <ul className="linked-session-list">{linkedSessions.map((session) => <li key={session.id}><Link to={`/sessions/${session.id}`}><strong>{session.name}</strong><small>{session.agent_type}</small></Link><StatusChip status={session.status} /></li>)}</ul> : <p className="muted">No agent sessions are linked to this incident.</p>}</div>
          <div className="incident-inspector-section"><h3>Timeline <span>{selectedEvents.length}</span></h3>{detailError && <p className="form-error" role="alert">{detailError}</p>}{detailLoading ? <p className="muted">Loading incident timeline…</p> : selectedEvents.length ? <ol className="inspector-timeline">{selectedEvents.slice(-6).reverse().map((event) => <li key={event.id}><span className="timeline-dot" /><div><strong>{event.event_type.replaceAll('_', ' ')}</strong><small>{event.actor} · {formatApiDateTime(event.timestamp)}</small></div></li>)}</ol> : !detailError && <p className="muted">No timeline events recorded.</p>}</div>
        </> : <EmptyState title="Select an incident" description="Choose an incident row to inspect its description, linked sessions, and timeline." />}
      </aside>
      </div>
      {notice && <div className="notice notice-success" role="status">{notice}</div>}
      {showCreate && <div className="modal-backdrop" role="presentation"><section className="modal-panel" role="dialog" aria-modal="true" aria-labelledby="incident-form-title"><div className="modal-heading"><h2 id="incident-form-title">Create incident</h2><Button variant="ghost" onClick={() => setShowCreate(false)} aria-label="Close form">Close</Button></div><form className="form-grid" onSubmit={(event) => void createIncident(event)}><label>Title<input required maxLength={255} value={draft.title} onChange={(event) => setDraft({ ...draft, title: event.target.value })} /></label><label>Source<input required maxLength={100} value={draft.source} onChange={(event) => setDraft({ ...draft, source: event.target.value })} /></label><label>Service ID (optional)<input value={draft.service_id} onChange={(event) => setDraft({ ...draft, service_id: event.target.value })} /></label><label>Severity<select value={draft.severity} onChange={(event) => setDraft({ ...draft, severity: event.target.value as Incident['severity'] })}>{severityOptions.map((severity) => <option key={severity}>{severity}</option>)}</select></label><label>Description<input maxLength={4096} value={draft.description} onChange={(event) => setDraft({ ...draft, description: event.target.value })} /></label>{formError && <p className="form-error" role="alert">{formError}</p>}<div className="modal-actions"><Button variant="ghost" onClick={() => setShowCreate(false)}>Cancel</Button><Button type="submit" disabled={saving}>{saving ? 'Creating…' : 'Create incident'}</Button></div></form></section></div>}
    </div>
  );
}
