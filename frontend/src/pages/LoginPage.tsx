import { useState } from 'react';
import type { FormEvent } from 'react';
import { api } from '@/api/client';

type Props = { onAuthenticated: () => void };

export default function LoginPage({ onAuthenticated }: Props) {
  const [register, setRegister] = useState(false);
  const [acceptInvite, setAcceptInvite] = useState(false);
  const [inviteToken, setInviteToken] = useState('');
  const [email, setEmail] = useState('');
  const [name, setName] = useState('');
  const [password, setPassword] = useState('');
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [busy, setBusy] = useState(false);

  async function submit(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError('');
    try {
      if (acceptInvite) {
        await api.acceptInvitation(inviteToken, name, password);
        setAcceptInvite(false); setRegister(false); setPassword(''); setInviteToken(''); setNotice('Invitation accepted. Sign in with your new account.'); return;
      }
      const result = register ? await api.register(email, name, password) : await api.login(email, password);
      sessionStorage.setItem('incidentforce_access_token', result.access_token);
      if (result.team_id) localStorage.setItem('incidentforce_team_id', result.team_id);
      onAuthenticated();
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'Unable to authenticate.');
    } finally {
      setBusy(false);
    }
  }

  return <main className="auth-page">
    <form className="auth-panel" onSubmit={submit}>
      <div className="auth-mark" aria-hidden="true">IF</div>
      <h1>IncidentForce</h1>
      <p>{register ? 'Create the initial workspace owner account.' : 'Sign in to your response workspace.'}</p>
      {(register || acceptInvite) && <label>Display name<input required maxLength={120} value={name} onChange={e => setName(e.target.value)} autoComplete="name" /></label>}
      {!acceptInvite && <label>Email<input required type="email" value={email} onChange={e => setEmail(e.target.value)} autoComplete="username" /></label>}
      {acceptInvite && <label>Invitation token<input required value={inviteToken} onChange={e => setInviteToken(e.target.value)} autoComplete="off" /></label>}
      <label>Password<input required type="password" minLength={register || acceptInvite ? 12 : 1} value={password} onChange={e => setPassword(e.target.value)} autoComplete={register || acceptInvite ? 'new-password' : 'current-password'} /></label>
      {error && <div className="auth-error" role="alert">{error}</div>}
      {notice && <div className="auth-notice" role="status">{notice}</div>}
      <button type="submit" disabled={busy}>{busy ? 'Connecting…' : acceptInvite ? 'Accept invitation' : register ? 'Create workspace' : 'Sign in'}</button>
      <button className="auth-switch" type="button" onClick={() => { setAcceptInvite(false); setRegister(!register); setError(''); setNotice(''); }}>{register || acceptInvite ? 'Already have an account? Sign in' : 'First setup? Create the owner account'}</button>
      {!register && <button className="auth-switch" type="button" onClick={() => { setAcceptInvite(!acceptInvite); setError(''); setNotice(''); }}>{acceptInvite ? 'Back to sign in' : 'Accept a team invitation'}</button>}
    </form>
  </main>;
}
