/* IncidentForce — Session Detail Page */
import { useEffect, useState } from 'react';
import { useParams, useNavigate, Link } from 'react-router-dom';
import { api } from '@/api/client';
import type { AgentSession, AgentSessionLog, AgentSessionReport } from '@/types/index';
import {
  StatusChip,
  PageHeader,
  Button,
} from '@/components/common';
import { formatApiTime } from '@/utils/datetime';

export default function SessionDetailPage() {
  const { id } = useParams();
  const navigate = useNavigate();
  const [session, setSession] = useState<AgentSession | null>(null);
  const [logs, setLogs] = useState<AgentSessionLog[]>([]);
  const [report, setReport] = useState<AgentSessionReport | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [pendingAction, setPendingAction] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const formatDuration = (seconds: number) => `${seconds.toFixed(1)} seconds`;

  useEffect(() => {
    if (!id) return;
    loadData();
  }, [id]);

  async function loadData() {
    try {
      setError(null);
      setLoading(true);
      const [sess, logList, rep] = await Promise.all([
        api.getSession(id!),
        api.getSessionLogs(id!),
        api.getSessionReport(id!).catch(() => null),
      ]);
      setSession(sess);
      setLogs(logList);
      setReport(rep);
    } catch (err: any) {
      setError(err.message || 'Failed to load session');
    } finally {
      setLoading(false);
    }
  }

  async function transition(action: string) {
    if (!id || pendingAction) return;
    setPendingAction(action);
    setError(null); setNotice(null);
    try {
      let result: AgentSession | null = null;
      switch (action) {
        case 'start': result = await api.startSession(id!); break;
        case 'pause': result = await api.pauseSession(id!); break;
        case 'resume': result = await api.resumeSession(id!); break;
        case 'stop': result = await api.stopSession(id!); break;
        case 'complete': result = await api.completeSession(id!); break;
        case 'fail': result = await api.failSession(id!); break;
      }
      if (result) {
        setSession(result);
        setNotice(`Session ${action} request succeeded. Status is now ${result.status}.`);
        const [logList, rep] = await Promise.all([api.getSessionLogs(id), api.getSessionReport(id).catch(() => null)]);
        setLogs(logList); setReport(rep);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : `Failed to ${action} session`);
    } finally {
      setPendingAction(null);
    }
  }

  if (loading) {
    return (
      <div className="page-stack">
        <PageHeader title="Session" subtitle="Session detail, logs, and report" />
        <div className="space-y-4">
          {[1, 2, 3].map((i: number) => (
            <div key={i} className="h-8 bg-[#334155] rounded animate-pulse" />
          ))}
        </div>
      </div>
    );
  }

  if (error || !session) {
    return (
      <div className="page-stack">
        <PageHeader title="Session" subtitle="Session detail, logs, and report" />
        <div className="bg-[#1e293b] border border-[#dc2626] rounded p-6">
          <h3 className="text-lg font-semibold text-[#dc2626] mb-2">Unable to load session</h3>
          <p className="text-[#94a3b8] text-sm mb-4">{error || 'Session not found'}</p>
          <Button onClick={() => navigate('/sessions')}>Back to sessions</Button>
        </div>
      </div>
    );
  }

  const isTerminal = ['stopped', 'completed', 'failed'].includes(session.status);

  return (
    <div className="page-stack">
      <div className="flex items-center justify-between mb-6 detail-toolbar">
        <PageHeader title="Session details" subtitle={session.name} />
        <div className="flex gap-2 detail-actions">
          {!isTerminal && (
            <>
              <Button variant="outline" onClick={() => transition('start')} disabled={session.status !== 'created' || pendingAction === 'start'} loading={pendingAction === 'start'}>
                Start
              </Button>
              <Button variant="outline" onClick={() => transition('pause')} disabled={session.status !== 'running' || pendingAction === 'pause'} loading={pendingAction === 'pause'}>
                Pause
              </Button>
              <Button variant="outline" onClick={() => transition('resume')} disabled={session.status !== 'paused' || pendingAction === 'resume'} loading={pendingAction === 'resume'}>
                Resume
              </Button>
              <Button variant="outline" onClick={() => transition('stop')} disabled={!['running', 'paused'].includes(session.status) || pendingAction === 'stop'} loading={pendingAction === 'stop'}>
                Stop
              </Button>
              <Button variant="outline" onClick={() => transition('complete')} disabled={session.status !== 'running' || pendingAction === 'complete'} loading={pendingAction === 'complete'}>
                Complete
              </Button>
              <Button variant="danger" onClick={() => transition('fail')} disabled={!['running', 'paused'].includes(session.status) || pendingAction === 'fail'} loading={pendingAction === 'fail'}>
                Fail
              </Button>
            </>
          )}
          <Button variant="ghost" onClick={() => navigate('/sessions')}>
            Back
          </Button>
        </div>
      </div>
      {notice && <div className="notice notice-success" role="status">{notice}</div>}
      {error && <div className="notice notice-error" role="alert">{error}</div>}
      <div className="incident-reference"><span>Session ID</span><code>{session.id}</code><span>Agent type</span><strong>{session.agent_type}</strong>{session.incident_id && <><span>Incident</span><Link to={`/incidents/${session.incident_id}`}>{session.incident_id}</Link></>}</div>

      {/* Session info grid */}
      <div className="grid grid-cols-1 md:grid-cols-4 gap-4 mb-6">
        <div className="bg-[#1e293b] border border-[#334155] rounded p-4">
          <p className="text-xs text-[#94a3b8] mb-1">Agent type</p>
          <p className="text-sm text-[#cbd5e1]">{session.agent_type}</p>
        </div>
        <div className="bg-[#1e293b] border border-[#334155] rounded p-4">
          <p className="text-xs text-[#94a3b8] mb-1">Status</p>
          <StatusChip status={session.status} />
        </div>
        <div className="bg-[#1e293b] border border-[#334155] rounded p-4">
          <p className="text-xs text-[#94a3b8] mb-1">Incident</p>
          <p className="text-sm text-[#cbd5e1]">{session.incident_id || '—'}</p>
        </div>
        <div className="bg-[#1e293b] border border-[#334155] rounded p-4">
          <p className="text-xs text-[#94a3b8] mb-1">Logs</p>
          <p className="text-sm text-[#cbd5e1]">{report?.log_count ?? 0}</p>
        </div>
      </div>

      {/* Duration if available */}
      {report && report.total_duration_seconds !== null && (
        <div className="bg-[#1e293b] border border-[#334155] rounded p-4 mb-6">
          <p className="text-xs text-[#94a3b8] mb-1">Total duration</p>
          <p className="text-sm text-[#cbd5e1]">{formatDuration(report.total_duration_seconds)}</p>
        </div>
      )}

      {/* Error message if any */}
      {session.error_message && (
        <div className="bg-[#1e293b] border border-[#dc2626] rounded p-4 mb-6">
          <p className="text-xs text-[#94a3b8] font-medium mb-2">Error</p>
          <p className="text-sm text-[#cbd5e1]">{session.error_message}</p>
        </div>
      )}

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        {/* Logs */}
        <div className="lg:col-span-1 bg-[#1e293b] border border-[#334155] rounded flex flex-col h-full">
          <div className="p-4 border-b border-[#334155]">
            <h2 className="text-lg font-semibold text-[#f8fafc]">Session Logs</h2>
          </div>
          <div className="flex-1 overflow-y-auto p-4 space-y-3 session-log-list">
            {logs.length === 0 ? (
              <p className="text-xs text-[#94a3b8] text-center">No logs yet.</p>
            ) : (
              logs.map((log) => (
                <div key={log.id} className="flex gap-3 p-2 bg-[#0f172a] rounded border border-[#334155]/50 session-log-row">
                  <span className="text-xs text-[#64748b] w-20">{formatApiTime(log.timestamp)}</span>
                  <span className="text-xs text-[#cbd5e1] font-mono">{log.event_type}</span>
                  <span className="text-xs text-[#94a3b8] ml-2 log-message">{log.message}</span>
                </div>
              ))
            )}
          </div>
        </div>

        {/* Report */}
        <div className="lg:col-span-1 bg-[#1e293b] border border-[#334155] rounded flex flex-col h-full">
          <div className="p-4 border-b border-[#334155]">
            <h2 className="text-lg font-semibold text-[#f8fafc]">Session Report</h2>
          </div>
          <div className="flex-1 overflow-y-auto p-4">
            {!report ? (
              <p className="text-xs text-[#94a3b8] text-center">No report available.</p>
            ) : (
              <div className="space-y-4">
                <div>
                  <p className="text-xs text-[#94a3b8] font-medium">Status</p>
                  <p className="text-sm text-[#cbd5e1]">{report.status}</p>
                </div>
                <div>
                  <p className="text-xs text-[#94a3b8] font-medium">Log count</p>
                  <p className="text-sm text-[#cbd5e1]">{report.log_count}</p>
                </div>
                <div>
                  <p className="text-xs text-[#94a3b8] font-medium">Duration</p>
                  <p className="text-sm text-[#cbd5e1]">
                    {report.total_duration_seconds !== null ? formatDuration(report.total_duration_seconds) : 'Unavailable'}
                  </p>
                </div>
                {report.input_data && (
                  <div>
                    <p className="text-xs text-[#94a3b8] font-medium">Input data</p>
                    <pre className="text-xs text-[#94a3b8] bg-[#0f172a] p-2 rounded border border-[#334155] max-h-40 overflow-auto">
                      {JSON.stringify(report.input_data, null, 2)}
                    </pre>
                  </div>
                )}
                {report.result_data && (
                  <div>
                    <p className="text-xs text-[#94a3b8] font-medium">Result data</p>
                    <pre className="text-xs text-[#94a3b8] bg-[#0f172a] p-2 rounded border border-[#334155] max-h-40 overflow-auto">
                      {JSON.stringify(report.result_data, null, 2)}
                    </pre>
                  </div>
                )}
              </div>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
