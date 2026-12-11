import { useCallback, useEffect, useState } from 'react';
import type { FormEvent } from 'react';
import { api } from '@/api/client';
import type { Website, WebsiteCheck, WebsiteCreate } from '@/types/index';
import { Button, EmptyState, PageHeader, RelativeTime } from '@/components/common';

const blankForm: WebsiteCreate = { name: '', url: '', description: '', enabled: true, interval_seconds: 60, timeout_seconds: 10 };

export default function WebsitesPage() {
  const [websites, setWebsites] = useState<Website[]>([]);
  const [checks, setChecks] = useState<Record<string, WebsiteCheck[]>>({});
  const [selected, setSelected] = useState<string | null>(null);
  const [form, setForm] = useState<WebsiteCreate>(blankForm);
  const [editing, setEditing] = useState<string | null>(null);
  const [showForm, setShowForm] = useState(false);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [checkLoading, setCheckLoading] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const loadData = useCallback(async () => {
    try { setWebsites(await api.listWebsites({ limit: 100 })); setError(null); }
    catch (err) { setError(err instanceof Error ? err.message : 'Could not load website monitors.'); }
    finally { setLoading(false); }
  }, []);
  useEffect(() => { void loadData(); }, [loadData]);

  async function openHistory(id: string) {
    setSelected(selected === id ? null : id);
    if (checks[id]) return;
    try { const rows = await api.getWebsiteChecks(id, { limit: 20 }); setChecks((old) => ({ ...old, [id]: rows })); }
    catch (err) { setError(err instanceof Error ? err.message : 'Could not load monitoring history.'); }
  }

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault(); setSaving(true); setError(null); setNotice(null);
    try {
      if (editing) await api.updateWebsite(editing, form);
      else await api.createWebsite(form);
      setNotice(editing ? 'Website monitor updated.' : 'Website monitor created.');
      setShowForm(false); setEditing(null); setForm(blankForm); await loadData();
    } catch (err) { setError(err instanceof Error ? err.message : 'Could not save website monitor.'); }
    finally { setSaving(false); }
  }

  async function runCheck(website: Website) {
    setCheckLoading(website.id); setError(null); setNotice(null);
    try {
      const result = await api.runWebsiteCheck(website.id);
      setNotice(`${website.name}: ${result.available ? 'available' : 'unavailable'}${result.status_code ? ` · HTTP ${result.status_code}` : ''}${result.response_time_ms != null ? ` · ${result.response_time_ms} ms` : ''}`);
      await loadData();
      const history = await api.getWebsiteChecks(website.id, { limit: 20 });
      setChecks((old) => ({ ...old, [website.id]: history }));
    } catch (err) { setError(err instanceof Error ? err.message : 'Website check failed.'); }
    finally { setCheckLoading(null); }
  }

  async function toggleEnabled(website: Website) {
    setError(null); setNotice(null);
    try { await api.updateWebsite(website.id, { enabled: !website.enabled }); setNotice(`${website.name} monitoring ${website.enabled ? 'paused' : 'enabled'}.`); await loadData(); }
    catch (err) { setError(err instanceof Error ? err.message : 'Could not update monitoring.'); }
  }

  function editWebsite(website: Website) {
    setEditing(website.id);
    setForm({ name: website.name, url: website.url, description: website.description || '', enabled: website.enabled, interval_seconds: website.interval_seconds, timeout_seconds: website.timeout_seconds, expected_status_codes: website.expected_status_codes || undefined, expected_content: website.expected_content || undefined });
    setShowForm(true);
  }

  return (
    <div className="page-stack">
      <PageHeader title="Website monitoring" subtitle="Registered targets, check status, and monitoring history" />
      <div className="page-actions"><span className="muted">Checks run through the protected backend monitor.</span><Button onClick={() => { setEditing(null); setForm(blankForm); setShowForm(true); }}>Add website</Button></div>
      {error && <div className="notice notice-error" role="alert"><span>{error}</span><Button variant="outline" onClick={() => void loadData()}>Retry</Button></div>}
      {notice && <div className="notice notice-success" role="status">{notice}</div>}
      {loading ? <div className="panel p-6" role="status">Loading website monitors…</div> : websites.length === 0 ? <EmptyState title="No websites registered" description="Add a monitored URL to begin collecting availability checks." /> : (
        <div className="website-list">
          {websites.map((website) => {
            const isAvailable = website.status === 'available' || website.status === 'healthy';
            return <article className="panel website-card" key={website.id}>
              <div className="website-main">
                <div className="website-title-row"><div><h2>{website.name}</h2><span className="website-url">{website.url}</span></div><span className={`availability ${isAvailable ? 'is-up' : website.last_check_at ? 'is-down' : 'is-unknown'}`}>{website.last_check_at ? (isAvailable ? 'Available' : 'Unavailable') : 'Not checked'}</span></div>
                {website.description && <p className="website-description">{website.description}</p>}
                <div className="website-meta"><span>{website.enabled ? 'Monitoring enabled' : 'Monitoring paused'}</span><span>Every {website.interval_seconds}s</span><span>Timeout {website.timeout_seconds}s</span><span>Last check: {website.last_check_at ? <RelativeTime timestamp={website.last_check_at} /> : 'Never'}</span></div>
              </div>
              <div className="website-actions"><Button variant="outline" disabled={checkLoading === website.id} onClick={() => void runCheck(website)}>{checkLoading === website.id ? 'Checking…' : 'Check now'}</Button><Button variant="ghost" onClick={() => editWebsite(website)}>Edit</Button><Button variant="ghost" onClick={() => void toggleEnabled(website)}>{website.enabled ? 'Pause' : 'Enable'}</Button><Button variant="ghost" aria-expanded={selected === website.id} onClick={() => void openHistory(website.id)}>{selected === website.id ? 'Hide history' : 'History'}</Button></div>
              {selected === website.id && <div className="website-history"><h3>Recent checks</h3>{!checks[website.id] ? <p className="muted">Loading check history…</p> : checks[website.id].length === 0 ? <p className="muted">No check history is available yet.</p> : <ol>{checks[website.id].map((check) => <li key={check.id}><span className={`history-dot ${check.available ? 'is-up' : 'is-down'}`} aria-hidden="true" /><strong>{check.available ? 'Available' : 'Unavailable'}</strong>{check.status_code && <span>HTTP {check.status_code}</span>}{check.response_time_ms != null && <span>{check.response_time_ms} ms</span>}<RelativeTime timestamp={check.checked_at} />{check.error_message && <span className="history-error">{check.error_message}</span>}</li>)}</ol>}</div>}
            </article>;
          })}
        </div>
      )}
      {showForm && <div className="modal-backdrop" role="presentation" onMouseDown={(event) => { if (event.target === event.currentTarget) setShowForm(false); }}><section className="modal-panel" role="dialog" aria-modal="true" aria-labelledby="website-form-title"><div className="modal-heading"><h2 id="website-form-title">{editing ? 'Edit website monitor' : 'Add website monitor'}</h2><Button variant="ghost" onClick={() => setShowForm(false)} aria-label="Close form">Close</Button></div><form className="form-grid" onSubmit={(event) => void submit(event)}><label>Name<input required maxLength={255} value={form.name} onChange={(event) => setForm({ ...form, name: event.target.value })} /></label><label>URL<input required type="url" maxLength={2048} placeholder="https://status.example.com" value={form.url} onChange={(event) => setForm({ ...form, url: event.target.value })} /></label><label>Description<textarea maxLength={4096} rows={2} value={form.description || ''} onChange={(event) => setForm({ ...form, description: event.target.value })} /></label><div className="form-columns"><label>Check interval (seconds)<input required type="number" min={1} max={86400} value={form.interval_seconds} onChange={(event) => setForm({ ...form, interval_seconds: Number(event.target.value) })} /></label><label>Timeout (seconds)<input required type="number" min={1} max={300} value={form.timeout_seconds} onChange={(event) => setForm({ ...form, timeout_seconds: Number(event.target.value) })} /></label></div><label className="checkbox-label"><input type="checkbox" checked={form.enabled ?? true} onChange={(event) => setForm({ ...form, enabled: event.target.checked })} /> Enable scheduled monitoring</label>{error && <p className="form-error" role="alert">{error}</p>}<div className="modal-actions"><Button variant="ghost" onClick={() => setShowForm(false)}>Cancel</Button><Button type="submit" disabled={saving}>{saving ? 'Saving…' : editing ? 'Save changes' : 'Create monitor'}</Button></div></form></section></div>}
    </div>
  );
}
