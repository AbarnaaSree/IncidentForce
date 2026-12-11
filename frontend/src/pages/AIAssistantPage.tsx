import { useEffect, useState } from 'react';
import type { FormEvent } from 'react';
import { Bot, LoaderCircle, Send, ShieldAlert, Sparkles, Trash2 } from 'lucide-react';
import { api } from '@/api/client';
import type {
  AIChatResponse,
  AIConversationMessage,
  AIInvestigationResponse,
  Incident,
} from '@/types/index';
import { Button, EmptyState, PageHeader, RelativeTime, SeverityBadge, StatusChip } from '@/components/common';

interface AssistantTurn extends AIConversationMessage {
  model?: string;
  contextSummary?: string;
}

function EvidenceRefs({ ids }: { ids: string[] }) {
  return <div className="ai-evidence-refs" aria-label="Supporting record IDs">{ids.map((id) => <code key={id} title={id}>{id}</code>)}</div>;
}

function RecommendationList({ title, rows }: { title: string; rows: AIInvestigationResponse['recommended_investigation_steps'] }) {
  return <section className="ai-findings-section">
    <h3>{title}</h3>
    {rows.length ? <ol className="ai-recommendation-list">{rows.map((row, index) => <li key={`${index}-${row.recommendation}`}>
      <strong>{row.recommendation}</strong><p>{row.rationale}</p><EvidenceRefs ids={row.evidence_refs} />
    </li>)}</ol> : <p className="ai-muted">No evidence-grounded recommendations were returned.</p>}
  </section>;
}

function InvestigationPanel({ result }: { result: AIInvestigationResponse }) {
  return <article className="ai-investigation-result" aria-live="polite">
    <div className="ai-result-heading"><div><span className="ai-kicker">Incident investigation</span><h2>Findings</h2></div><span className="ai-confidence">Confidence {Math.round(result.confidence * 100)}%</span></div>
    <p className="ai-summary">{result.summary}</p>
    <section className="ai-findings-section"><h3>Confirmed facts</h3>
      {result.confirmed_facts.length ? <ul className="ai-fact-list">{result.confirmed_facts.map((fact, index) => <li key={`${index}-${fact.fact}`}><p>{fact.fact}</p><EvidenceRefs ids={fact.evidence_refs} /></li>)}</ul> : <p className="ai-muted">No confirmed facts were established from the retrieved records.</p>}
    </section>
    <section className="ai-findings-section"><h3>Root cause hypotheses</h3>
      {result.root_cause_hypotheses.length ? <ul className="ai-hypothesis-list">{result.root_cause_hypotheses.map((hypothesis, index) => <li key={`${index}-${hypothesis.hypothesis}`}>
        <div className="ai-hypothesis-title"><strong>{hypothesis.hypothesis}</strong><span>{Math.round(hypothesis.confidence * 100)}% confidence</span></div><p>{hypothesis.rationale}</p><EvidenceRefs ids={hypothesis.evidence_refs} />
      </li>)}</ul> : <p className="ai-muted">No supported root cause hypotheses were returned.</p>}
    </section>
    {result.supporting_evidence.length > 0 && <section className="ai-findings-section"><h3>Supporting evidence</h3><ul className="ai-source-list">{result.supporting_evidence.map((item) => <li key={item.reference_id}><code>{item.reference_id}</code><div><strong>{item.source}</strong><p>{item.detail}</p></div></li>)}</ul></section>}
    <RecommendationList title="Recommended investigation steps" rows={result.recommended_investigation_steps} />
    <RecommendationList title="Recovery recommendations · human review required" rows={result.recommended_recovery_actions} />
    <section className="ai-findings-section"><h3>Limitations</h3>{result.limitations.length ? <ul className="ai-limitations">{result.limitations.map((item, index) => <li key={`${index}-${item}`}>{item}</li>)}</ul> : <p className="ai-muted">No additional limitations were reported.</p>}</section>
    <div className="ai-advisory-note"><ShieldAlert size={16} aria-hidden="true" /><span>Advisory findings only. No incident or recovery action was executed.</span></div>
  </article>;
}

export default function AIAssistantPage() {
  const [incidents, setIncidents] = useState<Incident[]>([]);
  const [incidentLoadError, setIncidentLoadError] = useState<string | null>(null);
  const [incidentId, setIncidentId] = useState('');
  const [messages, setMessages] = useState<AssistantTurn[]>([]);
  const [message, setMessage] = useState('');
  const [chatLoading, setChatLoading] = useState(false);
  const [investigationLoading, setInvestigationLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [investigation, setInvestigation] = useState<AIInvestigationResponse | null>(null);

  useEffect(() => {
    let current = true;
    api.listIncidents({ limit: 100 })
      .then((rows) => { if (current) { setIncidents(rows); setIncidentLoadError(null); } })
      .catch((err: unknown) => { if (current) setIncidentLoadError(err instanceof Error ? err.message : 'Could not load incidents.'); });
    return () => { current = false; };
  }, []);

  async function sendMessage(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const content = message.trim();
    if (!content || chatLoading) return;
    setChatLoading(true); setError(null);
    try {
      const history = messages.slice(-12).map(({ role, content: body }) => ({ role, content: body }));
      const result: AIChatResponse = await api.aiChat({
        message: content,
        conversation_history: history,
        incident_id: incidentId || undefined,
      });
      setMessages((current) => [
        ...current,
        { role: 'user', content },
        { role: 'assistant', content: result.response, model: result.model, contextSummary: result.context_summary },
      ]);
      setMessage('');
    } catch (err) {
      setError(err instanceof Error ? err.message : 'The assistant could not answer. Please try again.');
    } finally { setChatLoading(false); }
  }

  async function investigate() {
    if (!incidentId || investigationLoading) return;
    setInvestigationLoading(true); setError(null); setInvestigation(null);
    try { setInvestigation(await api.investigateIncident(incidentId)); }
    catch (err) { setError(err instanceof Error ? err.message : 'Incident investigation failed.'); }
    finally { setInvestigationLoading(false); }
  }

  const selectedIncident = incidents.find((incident) => incident.id === incidentId);

  return <div className="page-stack ai-page">
    <PageHeader title="AI Assistant" subtitle="Evidence-grounded incident guidance and investigation" />
    <div className="ai-advisory-banner"><ShieldAlert size={17} aria-hidden="true" /><p>Advisory only: the assistant can explain evidence and recommend steps. It cannot change incident or session state, modify monitoring, or execute recovery.</p></div>
    {error && <div className="notice notice-error" role="alert">{error}</div>}
    <section className="ai-context-bar" aria-label="Incident context">
      <label htmlFor="ai-incident">Incident context</label>
      <select id="ai-incident" value={incidentId} onChange={(event) => { setIncidentId(event.target.value); setInvestigation(null); }}>
        <option value="">General incident-response question</option>
        {incidents.map((incident) => <option key={incident.id} value={incident.id}>{incident.title} · {incident.severity} · {incident.status}</option>)}
      </select>
      <div className="ai-context-selection">{incidentLoadError ? <span role="alert">Incident list unavailable: {incidentLoadError}</span> : selectedIncident ? <>
        <SeverityBadge severity={selectedIncident.severity} /><StatusChip status={selectedIncident.status} /><span>Detected <RelativeTime timestamp={selectedIncident.detected_at} /></span>
      </> : <span>Choose an incident to include its related records.</span>}</div>
      <Button variant="outline" disabled={!incidentId || investigationLoading} loading={investigationLoading} onClick={() => void investigate()}>
        <Sparkles size={15} aria-hidden="true" /> Investigate incident
      </Button>
    </section>

    <div className="ai-workspace">
      <section className="ai-chat-panel" aria-label="Assistant conversation">
        <div className="ai-panel-heading"><div><Bot size={18} aria-hidden="true" /><h2>Conversation</h2></div><Button variant="ghost" disabled={messages.length === 0 || chatLoading} onClick={() => { setMessages([]); setError(null); }}><Trash2 size={14} aria-hidden="true" /> New conversation</Button></div>
        <div className="ai-message-list" aria-live="polite" aria-relevant="additions text">
          {messages.length === 0 ? <EmptyState title="Ask an incident-response question" description={incidentId ? 'The selected incident records will be included as untrusted evidence.' : 'Choose an incident for contextual help, or ask a general response question.'} /> : messages.map((turn, index) => <article className={`ai-message ai-message-${turn.role}`} key={`${index}-${turn.role}`}>
            <div className="ai-message-label">{turn.role === 'user' ? 'You' : <><Bot size={14} aria-hidden="true" /> IncidentForce assistant</>}</div>
            <p>{turn.content}</p>
            {turn.role === 'assistant' && <div className="ai-message-meta">{turn.model && <span>Model: {turn.model}</span>}{turn.contextSummary && <span>{turn.contextSummary}</span>}</div>}
          </article>)}
          {chatLoading && <div className="ai-loading" role="status"><LoaderCircle size={16} className="ai-spinner" /> Preparing an evidence-grounded response…</div>}
        </div>
        <form className="ai-composer" onSubmit={(event) => void sendMessage(event)}>
          <label className="sr-only" htmlFor="ai-message">Your question</label>
          <textarea id="ai-message" rows={3} maxLength={4000} value={message} onChange={(event) => setMessage(event.target.value)} placeholder="Ask about an incident, evidence, or response steps…" disabled={chatLoading} />
          <div className="ai-composer-footer"><span>{message.length}/4000 · conversation history keeps the latest 12 messages</span><Button type="submit" disabled={!message.trim() || chatLoading} loading={chatLoading}><Send size={15} aria-hidden="true" /> Send</Button></div>
        </form>
      </section>

      <aside className="ai-investigation-column" aria-label="Structured incident findings">
        {investigation ? <InvestigationPanel result={investigation} /> : <EmptyState title="Investigation findings" description={incidentId ? 'Run an investigation to retrieve bounded incident evidence and request structured findings.' : 'Select an incident, then run an investigation to view facts, hypotheses, evidence, and recommendations.'} />}
      </aside>
    </div>
  </div>;
}
