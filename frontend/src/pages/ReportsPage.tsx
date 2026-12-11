/* IncidentForce — Reports Page (reuses existing session reports + incident data) */
/* Clearly identifies frontend-assembled summaries vs backend-generated reports. No fabricated report data. */
import { useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { api } from '@/api/client';
import type { Incident } from '@/types/index';
import {
  PageHeader,
  DataTable,
  EmptyState,
  RelativeTime,
  Button,
  StatusChip,
} from '@/components/common';

interface ReportItem {
  id: string;
  incident_id: string | null;
  incident_title: string;
  agent_type: string;
  status: string;
  created_at: string;
  report_available: boolean;
  log_count: number;
  total_duration_seconds: number | null;
}

export default function ReportsPage() {
  const navigate = useNavigate();
  const [reports, setReports] = useState<ReportItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
const [operations, setOperations] = useState<Record<string, any> | null>(null);
const [audit, setAudit] = useState<Array<Record<string, any>>>([]);

  useEffect(() => {
    loadData();
  }, []);

  async function loadData() {
    try {
      setLoading(true);
      // Fetch sessions with reports and incidents to assemble report list
      const [sessions, incidents, summary] = await Promise.all([
        api.listSessions({ limit: 100 }),
        api.listIncidents({ limit: 100 }),
        api.operationsReport(localStorage.getItem('incidentforce_team_id') || ''),
      ]);
      setOperations(summary);
      if (['owner', 'admin'].includes(localStorage.getItem('incidentforce_role') || '')) {
        setAudit(await api.auditEvents(localStorage.getItem('incidentforce_team_id') || ''));
      } else setAudit([]);

      const incidentMap = new Map(incidents.map((i: Incident) => [i.id, i.title]));

      const reportItems: ReportItem[] = sessions
        .map((s) => ({
          id: s.id,
          incident_id: s.incident_id,
          incident_title: s.incident_id ? (incidentMap.get(s.incident_id) || 'Unknown incident') : 'No incident',
          agent_type: s.agent_type,
          status: s.status,
          created_at: s.created_at,
          report_available: false,
          log_count: 0,
          total_duration_seconds: null,
        }));

      // Fetch reports for each session to enrich
      const enriched = await Promise.all(
        reportItems.map(async (r) => {
          try {
            const rep = await api.getSessionReport(r.id);
            return {
              ...r,
              report_available: true,
              log_count: rep.log_count,
              total_duration_seconds: rep.total_duration_seconds,
            };
          } catch {
            return r;
          }
        })
      );

      setReports(enriched);
    } catch (err: any) {
      setError(err.message || 'Failed to load reports');
    } finally {
      setLoading(false);
    }
  }

  const columns = [
    { key: 'id', label: 'Report ID', width: '100px' },
    { key: 'incident_title', label: 'Incident' },
    { key: 'agent_type', label: 'Agent Type' },
    {
      key: 'status',
      label: 'Status',
      render: (_val: any, row: ReportItem) => <StatusChip status={row.status} />,
    },
    { key: 'created_at', label: 'Created', render: (val: any) => <RelativeTime timestamp={val} /> },
    { key: 'log_count', label: 'Log entries', render: (val: any) => String(val) },
    {
      key: 'source',
      label: 'Source',
      render: (_val: any, row: ReportItem) => (
        <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded text-xs font-medium" style={{
          color: row.report_available ? '#0891b2' : '#d97706',
          backgroundColor: row.report_available ? '#0891b220' : '#d9770620',
          border: `1px solid ${row.report_available ? '#0891b240' : '#d9770640'}`,
        }}>
          <span className="inline-block w-2 h-2 rounded-full" style={{ backgroundColor: row.report_available ? '#0891b2' : '#d97706' }} aria-hidden="true" />
          {row.report_available ? 'Backend session report' : 'Report unavailable'}
        </span>
      ),
    },
    {
      key: 'actions',
      label: 'Actions',
      render: (_val: any, row: ReportItem) => (
        <Button
          variant="default"
          onClick={() => navigate(`/sessions/${row.id}`)}
          className="px-2 py-1 text-xs"
        >
          View session
        </Button>
      ),
    },
  ];

  if (loading) {
    return (
      <div className="page-stack">
        <PageHeader title="Session reports" subtitle="Backend session reports with incident context" />
        <div className="space-y-4">
          {[1, 2, 3].map((i: number) => (
            <div key={i} className="h-8 bg-[#334155] rounded animate-pulse" />
          ))}
        </div>
      </div>
    );
  }

  return (
    <div className="page-stack">
      <PageHeader title="Session reports" subtitle="Backend session reports with incident context" />

      {operations && <section className="operations-summary" aria-label="Team operational summary"><h2>Team operational summary</h2><p>Backend aggregation from records in the selected team and date range.</p><div>Incidents: <strong>{operations.incidents?.total ?? 0}</strong> · Sessions: <strong>{operations.sessions?.total ?? 0}</strong></div><pre>{JSON.stringify({ incident_status: operations.incidents?.by_status, incident_severity: operations.incidents?.by_severity, session_status: operations.sessions?.by_status }, null, 2)}</pre></section>}
      {audit.length > 0 && <section className="operations-summary" aria-label="Recent audit activity"><h2>Recent team audit activity</h2>{audit.slice(0, 20).map(item => <div className="audit-row" key={String(item.id)}><strong>{String(item.action)}</strong><span>{String(item.resource_type)} {item.resource_id ? `· ${String(item.resource_id)}` : ''}</span><time>{new Date(String(item.created_at)).toLocaleString()}</time></div>)}</section>}

      {error && (
        <div className="bg-[#1e293b] border border-[#dc2626] rounded p-4 mb-6">
          <h3 className="text-sm font-semibold text-[#dc2626] mb-2">Unable to load reports</h3>
          <p className="text-xs text-[#94a3b8]">{error}</p>
          <Button onClick={loadData} className="mt-3">Retry</Button>
        </div>
      )}

      <div className="mb-6 p-4 bg-[#1e293b] border border-navy-border rounded">
        <h3 className="text-sm font-semibold text-[#f8fafc] mb-2">Report sources</h3>
        <p className="text-xs text-[#94a3b8] mb-3">
          This list is assembled in the frontend from the first 100 sessions and incidents returned by the API.
          Available report details come from{' '}
          <code className="text-[#cbd5e1]">{'GET /api/v1/sessions/{id}/report'}</code>.
        </p>
        <div className="report-source-meta">
          <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded text-xs font-medium" style={{
            color: '#0891b2',
            backgroundColor: '#0891b220',
            border: `1px solid #0891b240`,
          }}>
            <span className="inline-block w-2 h-2 rounded-full" style={{ backgroundColor: '#0891b2' }} aria-hidden="true" />
            Backend session report
          </span>
            <span className="text-xs text-[#94a3b8]">
            List assembled in frontend · first 100 sessions
          </span>
        </div>
      </div>

      {reports.length === 0 ? error ? null : (
        <EmptyState
          title="No reports"
          description="No session records are available in the first page returned by the API."
        />
      ) : (
        <DataTable columns={columns} data={reports} onSort={() => {}} />
      )}
    </div>
  );
}
