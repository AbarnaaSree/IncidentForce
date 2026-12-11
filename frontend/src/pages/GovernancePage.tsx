import { useEffect, useState } from 'react';
import type { FormEvent } from 'react';
import { api } from '@/api/client';
import { PageHeader, EmptyState } from '@/components/common';

type Approval = { id: string; requester_id: string; action: string; resource_type: string; resource_id: string; reason: string; status: string; created_at: string };

export default function GovernancePage() {
  const teamId = localStorage.getItem('incidentforce_team_id') || '';
  const canReview = ['owner', 'admin'].includes(localStorage.getItem('incidentforce_role') || '');
  const canRequest = ['owner', 'admin', 'operator'].includes(localStorage.getItem('incidentforce_role') || '');
  const [items, setItems] = useState<Approval[]>([]);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState('');
  const [action, setAction] = useState('');
  const [resourceType, setResourceType] = useState('incident');
  const [resourceId, setResourceId] = useState('');
  const [reason, setReason] = useState('');
  const load = async () => {
    if (!teamId) return;
    try { setError(''); setItems(await api.listApprovals(teamId) as Approval[]); }
    catch (reason) { setError(reason instanceof Error ? reason.message : 'Unable to load approval requests.'); }
  };
  useEffect(() => { void load(); }, [teamId]);
  async function decide(id: string, decision: 'approved' | 'rejected') {
    setBusy(id);
    try { await api.decideApproval(teamId, id, decision); await load(); }
    catch (reason) { setError(reason instanceof Error ? reason.message : 'The decision was not saved.'); }
    finally { setBusy(''); }
  }
  async function requestApproval(event: FormEvent) {
    event.preventDefault(); setBusy('request'); setError('');
    try { await api.createApproval(teamId, { action, resource_type: resourceType, resource_id: resourceId, reason }); setAction(''); setResourceId(''); setReason(''); await load(); }
    catch (reasonValue) { setError(reasonValue instanceof Error ? reasonValue.message : 'Request was not saved.'); }
    finally { setBusy(''); }
  }
  return <div className="page-stack">
    <PageHeader title="Approval inbox" subtitle="Human review for requested sensitive operations. Approval does not execute the action." />
    {error && <div className="auth-error" role="alert">{error}</div>}
    {canRequest && <form className="team-invite approval-request" onSubmit={requestApproval}><h2>Request approval</h2><input required maxLength={120} value={action} onChange={event => setAction(event.target.value)} placeholder="Requested action" aria-label="Requested action" /><select value={resourceType} onChange={event => setResourceType(event.target.value)} aria-label="Target resource type"><option value="incident">Incident</option><option value="session">Agent session</option><option value="website">Website</option><option value="service">Service</option></select><input required maxLength={128} value={resourceId} onChange={event => setResourceId(event.target.value)} placeholder="Target resource ID" aria-label="Target resource ID" /><textarea required maxLength={2000} value={reason} onChange={event => setReason(event.target.value)} placeholder="Reason for review" aria-label="Reason for review" /><button type="submit" disabled={!!busy}>{busy === 'request' ? 'Sending…' : 'Submit for review'}</button></form>}
    {items.length === 0 ? <EmptyState title="No pending requests" description="Approval requests for this team will appear here." /> : <section className="governance-list" aria-label="Pending approval requests">
      {items.map(item => <article className="governance-item" key={item.id}>
        <div><strong>{item.action}</strong><p>{item.reason}</p><small>{item.resource_type} · {item.resource_id} · {new Date(item.created_at).toLocaleString()}</small></div>
        {canReview && item.requester_id !== localStorage.getItem('incidentforce_user_id') && <div className="governance-actions"><button disabled={!!busy} onClick={() => void decide(item.id, 'approved')}>{busy === item.id ? 'Saving…' : 'Approve'}</button><button disabled={!!busy} onClick={() => void decide(item.id, 'rejected')}>Reject</button></div>}
        {item.requester_id === localStorage.getItem('incidentforce_user_id') && <small>You cannot review your own request.</small>}
      </article>)}
    </section>}
    <p className="governance-note">A recorded approval is a decision only. It does not run a recovery command or change an incident or session.</p>
  </div>;
}
