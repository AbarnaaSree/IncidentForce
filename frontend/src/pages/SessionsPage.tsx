/* IncidentForce — Sessions Page (agent session lifecycle) */
import { useEffect, useState } from 'react';
import type { FormEvent } from 'react';
import { useNavigate } from 'react-router-dom';
import { api } from '@/api/client';
import type { AgentSession, AgentType, Incident } from '@/types/index';
import {
  StatusChip,
  PageHeader,
  DataTable,
  EmptyState,
  LoadingSkeleton,
  RelativeTime,
  Button,
} from '@/components/common';

export default function SessionsPage() {
  const navigate = useNavigate();
  const [sessions, setSessions] = useState<AgentSession[]>([]);
  const [agentTypes, setAgentTypes] = useState<AgentType[]>([]);
  const [incidents, setIncidents] = useState<Incident[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [filterStatus, setFilterStatus] = useState<string>('');
  const [filterAgentType, setFilterAgentType] = useState<string>('');
  const [sortKey, setSortKey] = useState<string>('created_at');
  const [sortDir, setSortDir] = useState<'asc' | 'desc'>('desc');
  const [showCreate, setShowCreate] = useState(false);
  const [saving, setSaving] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);
  const [draft, setDraft] = useState({ agent_type: '', name: '', description: '', incident_id: '' });
  const [hasMore, setHasMore] = useState(false);
  const [loadingMore, setLoadingMore] = useState(false);

  useEffect(() => {
    loadData();
    loadAgentTypes();
    api.listIncidents({ limit: 100 }).then(setIncidents).catch(() => undefined);
  }, [filterStatus, filterAgentType]);

  async function loadData() {
    try {
      setLoading(true);
      const list = await api.listSessions({
        limit: 100,
        status: filterStatus || undefined,
        agent_type: filterAgentType || undefined,
      });
      setSessions(list);
      setHasMore(list.length === 100);
      setError(null);
    } catch (err: any) {
      setError(err.message || 'Failed to load sessions');
    } finally {
      setLoading(false);
    }
  }

  async function loadMore() {
    setLoadingMore(true);
    try {
      const next = await api.listSessions({ skip: sessions.length, limit: 100, status: filterStatus || undefined, agent_type: filterAgentType || undefined });
      setSessions((old) => [...old, ...next]); setHasMore(next.length === 100);
    } catch (err) { setError(err instanceof Error ? err.message : 'Could not load more sessions.'); }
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

  async function loadAgentTypes() {
    try {
      const types = await api.listAgentTypes();
      setAgentTypes(types);
      if (types.length && !draft.agent_type) setDraft((old) => ({ ...old, agent_type: types[0].type }));
    } catch {
      // Agent types discovery is best-effort; sessions still load without it
    }
  }

  async function createSession(event: FormEvent<HTMLFormElement>) {
    event.preventDefault(); setSaving(true); setFormError(null);
    try {
      const created = await api.createSession({ agent_type: draft.agent_type, name: draft.name, description: draft.description || undefined, incident_id: draft.incident_id || undefined });
      setShowCreate(false); navigate(`/sessions/${created.id}`);
    } catch (err) { setFormError(err instanceof Error ? err.message : 'Could not create session.'); }
    finally { setSaving(false); }
  }

  const statusOptions = ['created', 'running', 'paused', 'stopped', 'completed', 'failed'];

  const columns = [
    { key: 'id', label: 'ID', width: '150px', sortable: true },
    { key: 'agent_type', label: 'Agent Type', sortable: true },
    { key: 'name', label: 'Name', sortable: true },
    {
      key: 'status',
      label: 'Status',
      sortable: true,
      render: (_val: any, row: AgentSession) => <StatusChip status={row.status} />,
    },
    { key: 'incident_id', label: 'Incident', sortable: true, render: (val: any) => val || '—' },
    { key: 'created_at', label: 'Created', sortable: true, render: (val: any) => <RelativeTime timestamp={val} /> },
    {
      key: 'actions',
      label: 'Actions',
      render: (_val: any, row: AgentSession) => (
        <Button
          variant="default"
          onClick={() => navigate(`/sessions/${row.id}`)}
          className="px-2 py-1 text-xs"
        >
          View
        </Button>
      ),
    },
  ];

  if (loading) {
    return (
      <div className="page-stack">
        <PageHeader title="Sessions" subtitle="Agent session lifecycle across all agent types" />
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
      <PageHeader title="Sessions" subtitle="Agent session lifecycle across all agent types" />

      {error && (
        <div className="bg-[#1e293b] border border-[#dc2626] rounded p-4 mb-6">
          <h3 className="text-sm font-semibold text-[#dc2626] mb-2">Unable to load sessions</h3>
          <p className="text-xs text-[#94a3b8]">{error}</p>
          <Button onClick={loadData} className="mt-3">Retry</Button>
        </div>
      )}
      {hasMore && <div className="load-more"><Button variant="outline" disabled={loadingMore} onClick={() => void loadMore()}>{loadingMore ? 'Loading…' : 'Load more sessions'}</Button></div>}

      {/* Filters */}
      <div className="flex flex-wrap gap-4 mb-6 p-4 bg-[#1e293b] border border-[#334155] rounded">
        <div className="flex items-center gap-2">
          <span className="text-xs text-[#94a3b8]">Status:</span>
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
          </select>
        </div>
        <div className="flex items-center gap-2">
          <span className="text-xs text-[#94a3b8]">Agent type:</span>
          <select
            value={filterAgentType}
            onChange={(e) => setFilterAgentType(e.target.value)}
            className="bg-[#0f172a] border border-[#334155] rounded px-2 py-1 text-sm text-[#cbd5e1] focus:border-[#3b82f6] outline-none"
          >
            <option value="">All</option>
          {agentTypes.map((t) => (
              <option key={t.type} value={t.type}>
                {t.name}
              </option>
            ))}
          </select>
        </div>
        <Button variant="default" className="ml-auto" onClick={() => setShowCreate(true)}>Create session</Button>
      </div>

      {sessions.length === 0 ? (
        <EmptyState
          title="No sessions"
          description="There are no agent sessions matching your filters."
        />
      ) : (
        <DataTable columns={columns} data={sessions} onSort={handleSort} sortKey={sortKey} sortDir={sortDir} />
      )}
      {showCreate && <div className="modal-backdrop" role="presentation"><section className="modal-panel" role="dialog" aria-modal="true" aria-labelledby="session-form-title"><div className="modal-heading"><h2 id="session-form-title">Create agent session</h2><Button variant="ghost" onClick={() => setShowCreate(false)} aria-label="Close form">Close</Button></div>{agentTypes.length === 0 ? <p className="muted">Agent types are unavailable. Check the capability registry connection and retry.</p> : <form className="form-grid" onSubmit={(event) => void createSession(event)}><label>Agent type<select required value={draft.agent_type} onChange={(event) => setDraft({ ...draft, agent_type: event.target.value })}>{agentTypes.map((agent) => <option key={agent.type} value={agent.type}>{agent.name} ({agent.type})</option>)}</select></label><label>Session name<input required maxLength={255} value={draft.name} onChange={(event) => setDraft({ ...draft, name: event.target.value })} /></label><label>Description<input maxLength={4096} value={draft.description} onChange={(event) => setDraft({ ...draft, description: event.target.value })} /></label><label>Linked incident (optional)<select value={draft.incident_id} onChange={(event) => setDraft({ ...draft, incident_id: event.target.value })}><option value="">No linked incident</option>{incidents.map((incident) => <option value={incident.id} key={incident.id}>{incident.title}</option>)}</select></label>{formError && <p className="form-error" role="alert">{formError}</p>}<div className="modal-actions"><Button variant="ghost" onClick={() => setShowCreate(false)}>Cancel</Button><Button type="submit" disabled={saving || !draft.agent_type}>{saving ? 'Creating…' : 'Create session'}</Button></div></form>}</section></div>}
    </div>
  );
}
