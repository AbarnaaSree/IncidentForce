import { Activity, CircleSlash2, Network } from 'lucide-react';
import { PageHeader } from '@/components/common';

export default function GraphPage() {
  return <div className="page-stack">
    <PageHeader eyebrow="Context" title="Graph explorer" subtitle="Inspect the persisted incident graph when a read API is available." />
    <section className="graph-workspace" aria-label="Graph explorer unavailable">
      <div className="graph-toolbar">
        <div className="graph-toolbar-title"><Network size={17} aria-hidden="true" /><strong>IncidentForce graph</strong><span className="graph-unavailable-tag"><CircleSlash2 size={13} aria-hidden="true" />Read API unavailable</span></div>
        <span className="graph-toolbar-hint">No graph data loaded</span>
      </div>
      <div className="graph-content">
        <div className="graph-canvas" role="status">
          <div className="graph-empty-mark"><Network size={28} strokeWidth={1.5} aria-hidden="true" /></div>
          <h2>Graph inspection is not exposed yet</h2>
          <p>The backend synchronizes incident records to Relate, but it does not provide a read-only graph query or export endpoint for this workspace.</p>
          <div className="graph-capability-list"><span><i />Incident node queries · unavailable</span><span><i />Relationship traversal · unavailable</span><span><i />Node properties · unavailable</span></div>
        </div>
        <aside className="graph-inspector" aria-label="Graph node inspector">
          <div className="graph-inspector-heading"><Activity size={16} aria-hidden="true" /><h2>Node inspector</h2></div>
          <div className="graph-inspector-empty"><span>Select a node</span><p>Node properties and relationships will appear here when the backend exposes graph reads.</p></div>
        </aside>
      </div>
      <div className="graph-footer"><span>Graph export capability</span><strong>Not available in current API</strong></div>
    </section>
  </div>;
}
