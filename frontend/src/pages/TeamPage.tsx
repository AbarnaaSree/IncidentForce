import { useEffect, useState } from 'react';
import type { FormEvent } from 'react';
import { api } from '@/api/client';
import { PageHeader, EmptyState } from '@/components/common';

type Member = { user_id: string; email: string; display_name: string; role: string };

export default function TeamPage() {
  const teamId = localStorage.getItem('incidentforce_team_id') || '';
  const role = localStorage.getItem('incidentforce_role') || 'viewer';
  const canManage = role === 'owner' || role === 'admin';
  const [members, setMembers] = useState<Member[]>([]);
  const [email, setEmail] = useState('');
  const [memberRole, setMemberRole] = useState('operator');
  const [invite, setInvite] = useState('');
  const [notice, setNotice] = useState('');
  const [teamName, setTeamName] = useState('');
  const [error, setError] = useState('');
  const load = async () => { try { setMembers(await api.teamMembers(teamId)); } catch (reason) { setError(reason instanceof Error ? reason.message : 'Unable to load team members.'); } };
  useEffect(() => { if (teamId) void load(); }, [teamId]);
  async function submit(event: FormEvent) {
    event.preventDefault(); setError(''); setInvite(''); setNotice('');
    try { await api.addTeamMember(teamId, email, memberRole); setNotice('Existing account added to the team.'); setEmail(''); await load(); }
    catch (reason) {
      if ((reason as { status?: number })?.status !== 404) { setError(reason instanceof Error ? reason.message : 'Unable to add team member.'); return; }
      try { const result = await api.inviteTeamMember(teamId, email, memberRole); setInvite(result.invitation_token); setEmail(''); }
      catch (inviteError) { setError(inviteError instanceof Error ? inviteError.message : 'Unable to create invitation.'); }
    }
  }
  async function changeRole(member: Member, nextRole: string) { try { await api.updateTeamMember(teamId, member.user_id, nextRole); await load(); } catch (reason) { setError(reason instanceof Error ? reason.message : 'Unable to update role.'); } }
  async function removeMember(member: Member) { try { await api.removeTeamMember(teamId, member.user_id); await load(); } catch (reason) { setError(reason instanceof Error ? reason.message : 'Unable to remove member.'); } }
  async function createTeam(event: FormEvent) { event.preventDefault(); setError(''); try { const team = await api.createTeam(teamName); localStorage.setItem('incidentforce_team_id', team.id); localStorage.setItem('incidentforce_role', team.role); window.location.reload(); } catch (reason) { setError(reason instanceof Error ? reason.message : 'Unable to create team.'); } }
  return <div className="page-stack">
    <PageHeader title="Team" subtitle="Workspace membership and role access." />
    {error && <div className="auth-error" role="alert">{error}</div>}
    <form className="team-create" onSubmit={createTeam}><label htmlFor="new-team-name">Create another team</label><input id="new-team-name" required maxLength={120} value={teamName} onChange={event => setTeamName(event.target.value)} placeholder="Workspace name" /><button type="submit">Create team</button></form>
    {canManage && <form className="team-invite" onSubmit={submit}>
      <h2>Invite a teammate</h2><p>Invitation delivery is manual; copy the token and send it through an approved channel. It expires after seven days.</p>
      <input type="email" required value={email} onChange={event => setEmail(event.target.value)} placeholder="teammate@example.com" aria-label="Teammate email" />
      <select value={memberRole} onChange={event => setMemberRole(event.target.value)} aria-label="Role"><option value="admin">Admin</option><option value="operator">Operator</option><option value="viewer">Viewer</option></select>
      <button type="submit">Create invitation</button>
      {invite && <output className="invite-token">Invitation token (copy once): <code>{invite}</code></output>}
    </form>}
    {notice && <div className="auth-notice" role="status">{notice}</div>}
    {members.length === 0 ? <EmptyState title="No team members" description="Membership information is unavailable." /> : <section className="governance-list" aria-label="Team members">{members.map(member => <article className="governance-item" key={member.user_id}><div><strong>{member.display_name}</strong><p>{member.email}</p></div>{canManage && member.role !== 'owner' ? <div className="member-actions"><label><span className="sr-only">Role for {member.email}</span><select value={member.role} onChange={event => void changeRole(member, event.target.value)}><option value="admin">Admin</option><option value="operator">Operator</option><option value="viewer">Viewer</option></select></label><button type="button" onClick={() => void removeMember(member)}>Remove</button></div> : <span className="role-pill">{member.role}</span>}</article>)}</section>}
  </div>;
}
