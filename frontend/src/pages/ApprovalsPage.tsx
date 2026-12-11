/* IncidentForce — Approvals Page (displays awaiting_approval incidents only) */
/* No fake approve/reject actions. Changing incident status is not treated as approval unless backend explicitly records it. */
import { useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { api } from '@/api/client';
import type { Incident } from '@/types/index';
import {
  SeverityBadge,
  PageHeader,
  DataTable,
  EmptyState,
  RelativeTime,
  Button,
} from '@/components/common';

export default function ApprovalsPage() {
  const navigate = useNavigate();
  const [incidents, setIncidents] = useState<Incident[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    loadData();
  }, []);

  async function loadData() {
    try {
      setLoading(true);
      // Filter incidents that are in awaiting_approval status
      const list = await api.listIncidents({ limit: 100, status: 'awaiting_approval' });
      setIncidents(list);
    } catch (err: any) {
      setError(err.message || 'Failed to load approvals');
    } finally {
      setLoading(false);
    }
  }

  const columns = [
    { key: 'id', label: 'Incident ID', width: '120px' },
    { key: 'title', label: 'Title' },
    {
      key: 'severity',
      label: 'Severity',
      render: (_val: any, row: Incident) => <SeverityBadge severity={row.severity} />,
    },
    {
      key: 'status',
      label: 'Status',
      render: (_val: any) => (
        <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded text-xs font-medium" style={{
          color: '#d97706',
          backgroundColor: '#d9770620',
          border: `1px solid #d9770640`,
        }}>
          <span className="inline-block w-2 h-2 rounded-full" style={{ backgroundColor: '#d97706' }} aria-hidden="true" />
          Awaiting Approval
        </span>
      ),
    },
    { key: 'service_id', label: 'Service', render: (val: any) => val || 'Unassigned' },
    { key: 'detected_at', label: 'Detected', render: (val: any) => <RelativeTime timestamp={val} /> },
    {
      key: 'actions',
      label: 'Actions',
      render: (_val: any, row: Incident) => (
        <Button
          variant="default"
          onClick={() => navigate(`/incidents/${row.id}`)}
          className="px-2 py-1 text-xs"
        >
          View incident
        </Button>
      ),
    },
  ];

  if (loading) {
    return (
      <div className="page-stack">
        <PageHeader title="Human Approvals" subtitle="Incidents awaiting human approval for sensitive recovery actions" />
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
      <PageHeader title="Human Approvals" subtitle="Incidents awaiting human approval for sensitive recovery actions" />

      {error && (
        <div className="bg-[#1e293b] border border-[#dc2626] rounded p-4 mb-6">
          <h3 className="text-sm font-semibold text-[#dc2626] mb-2">Unable to load approvals</h3>
          <p className="text-xs text-[#94a3b8]">{error}</p>
          <Button onClick={loadData} className="mt-3">Retry</Button>
        </div>
      )}

      <div className="mb-6 p-4 bg-[#1e293b] border border-navy-border rounded">
        <h3 className="text-sm font-semibold text-[#f8fafc] mb-2">How approvals work</h3>
        <p className="text-xs text-[#94a3b8] mb-3">
          These records are incidents whose current status is <span className="text-[#d97706] font-medium">awaiting_approval</span>.
          Review each incident and use the established human approval process outside this dashboard.
        </p>
        <p className="text-xs text-[#94a3b8]">
          <strong className="text-[#f8fafc]">Limitation:</strong> The current backend does not expose a dedicated approval
          create/reject endpoint. This page displays incidents in <code className="text-[#cbd5e1]">awaiting_approval</code> status.
          Approve/reject actions are not implemented here — they require backend approval API support.
        </p>
      </div>

      {incidents.length === 0 ? (
        <EmptyState
          title="No pending approvals"
          description="There are no incidents awaiting human approval at this time."
        />
      ) : (
        <DataTable columns={columns} data={incidents} onSort={() => {}} />
      )}
    </div>
  );
}
