/* IncidentForce — Incident Detail Page */
import { useEffect, useState } from 'react';
import { useParams, useNavigate } from 'react-router-dom';
import { api } from '@/api/client';
import type { Incident, IncidentEvent } from '@/types/index';
import {
  SeverityBadge,
  StatusChip,
  PageHeader,
  Button,
} from '@/components/common';
import { formatApiDateTime } from '@/utils/datetime';

export default function IncidentDetailPage() {
  const { id } = useParams();
  const navigate = useNavigate();
  const [incident, setIncident] = useState<Incident | null>(null);
  const [events, setEvents] = useState<IncidentEvent[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [pending, setPending] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);

  useEffect(() => {
    if (!id) return;
    loadData();
  }, [id]);

  async function loadData() {
    try {
      setError(null);
      setLoading(true);
      const [inc, evts] = await Promise.all([
        api.getIncident(id!),
        api.getIncidentEvents(id!),
      ]);
      setIncident(inc);
      setEvents(evts);
    } catch (err: any) {
      setError(err.message || 'Failed to load incident');
    } finally {
      setLoading(false);
    }
  }

  async function handleStatusChange(newStatus: Incident['status']) {
    if (!incident || pending) return;
    setPending(true); setError(null); setNotice(null);
    try {
      const updated = await api.updateIncidentStatus(id!, { status: newStatus });
      setIncident(updated);
      setNotice(`Incident status updated to ${updated.status.replace('_', ' ')}.`);
      setEvents(await api.getIncidentEvents(id!));
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to update status');
    } finally {
      setPending(false);
    }
  }

  if (loading) {
    return (
      <div className="page-stack">
        <PageHeader title="Incident" subtitle="Incident detail, timeline, and agent sessions" />
        <div className="space-y-4">
          {[1, 2, 3].map((i: number) => (
            <div key={i} className="h-8 bg-[#334155] rounded animate-pulse" />
          ))}
        </div>
      </div>
    );
  }

  if (error || !incident) {
    return (
      <div className="page-stack">
        <PageHeader title="Incident" subtitle="Incident detail, timeline, and agent sessions" />
        <div className="bg-[#1e293b] border border-[#dc2626] rounded p-6">
          <h3 className="text-lg font-semibold text-[#dc2626] mb-2">Unable to load incident</h3>
          <p className="text-[#94a3b8] text-sm mb-4">{error || 'Incident not found'}</p>
          <Button onClick={() => navigate('/incidents')}>Back to incidents</Button>
        </div>
      </div>
    );
  }

  const currentStatus = incident.status;
  const validTransitions: Record<string, string[]> = {
    detected: ['acknowledged', 'investigating', 'failed'],
    acknowledged: ['investigating', 'failed'],
    investigating: ['identified', 'failed'],
    identified: ['awaiting_approval', 'failed'],
    awaiting_approval: ['resolving', 'investigating'],
    resolving: ['resolved', 'failed'],
    resolved: [],
    failed: ['detected'],
  };
  const allowed = validTransitions[currentStatus] || [];

  return (
    <div className="page-stack">
      <div className="flex items-center justify-between mb-6 detail-toolbar">
        <div>
          <PageHeader title="Incident details" subtitle={incident.title} />
        </div>
        <div className="flex gap-2 detail-actions">
          {allowed.length > 0 && (
            <select
              value={currentStatus}
              onChange={(e) => handleStatusChange(e.target.value as Incident['status'])}
              disabled={pending}
              aria-label="Change incident status"
              className="bg-[#0f172a] border border-[#334155] rounded px-2 py-1 text-sm text-[#cbd5e1] focus:border-[#3b82f6] outline-none"
            >
              <option value={currentStatus} disabled>{currentStatus.replace('_', ' ')} (current)</option>
              {allowed.map((s) => (
                <option key={s} value={s}>
                  {s.charAt(0).toUpperCase() + s.slice(1).replace('_', ' ')}
                </option>
              ))}
            </select>
          )}
          <Button variant="ghost" onClick={() => navigate('/incidents')}>
            Back
          </Button>
        </div>
      </div>

      <div className="incident-reference"><span>Incident ID</span><code>{incident.id}</code><span>Source</span><strong>{incident.source}</strong><span>Detected</span><strong>{formatApiDateTime(incident.detected_at)}</strong>{incident.resolved_at && <><span>Resolved</span><strong>{formatApiDateTime(incident.resolved_at)}</strong></>}</div>
      {notice && <div className="notice notice-success" role="status">{notice}</div>}
      {error && <div className="notice notice-error" role="alert">{error}</div>}

      {/* Header row */}
      <div className="grid grid-cols-1 md:grid-cols-3 gap-6 mb-6">
        <div className="bg-[#1e293b] border border-[#334155] rounded p-4">
          <p className="text-xs text-[#94a3b8] mb-1">Severity</p>
          <SeverityBadge severity={incident.severity} />
        </div>
        <div className="bg-[#1e293b] border border-[#334155] rounded p-4">
          <p className="text-xs text-[#94a3b8] mb-1">Status</p>
          <StatusChip status={incident.status} />
        </div>
        <div className="bg-[#1e293b] border border-[#334155] rounded p-4">
          <p className="text-xs text-[#94a3b8] mb-1">Service</p>
          <p className="text-sm text-[#cbd5e1]">{incident.service_id || 'Unassigned'}</p>
        </div>
      </div>

      {/* Description */}
      {incident.description && (
        <div className="mb-6 bg-[#1e293b] border border-[#334155] rounded p-4">
          <p className="text-xs text-[#94a3b8] mb-2">Description</p>
          <p className="text-sm text-[#cbd5e1]">{incident.description}</p>
        </div>
      )}

      {/* Event timeline */}
      <div className="bg-[#1e293b] border border-[#334155] rounded">
        <div className="p-4 border-b border-[#334155]">
          <h2 className="text-lg font-semibold text-[#f8fafc]">Event Timeline</h2>
        </div>
        <div className="divide-y divide-[#334155]">
          {events.length === 0 ? (
            <div className="p-4 text-center">
              <p className="text-xs text-[#94a3b8]">No events recorded yet.</p>
            </div>
          ) : (
            events.map((evt) => (
              <div key={evt.id} className="p-4 flex gap-3">
                <div className="w-8 h-8 rounded-full bg-[#334155] flex items-center justify-center text-xs text-[#cbd5e1] shrink-0">
                  {evt.actor.charAt(0).toUpperCase()}
                </div>
                <div className="flex-1">
                  <p className="text-sm text-[#cbd5e1]">{evt.event_type}</p>
                  <p className="text-xs text-[#94a3b8]">{formatApiDateTime(evt.timestamp)}</p>
                </div>
                {evt.payload && (
                <pre className="text-xs text-[#94a3b8] bg-[#0f172a] p-2 rounded border border-[#334155] max-h-32 overflow-auto">
                    {JSON.stringify(evt.payload, null, 2)}
                  </pre>
                )}
              </div>
            ))
          )}
        </div>
      </div>
    </div>
  );
}
