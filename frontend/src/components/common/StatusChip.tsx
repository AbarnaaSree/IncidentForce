/* StatusChip: colored chip + explicit text label. Never color alone. */
export function StatusChip({ status }: { status: string }) {
  const info: Record<string, { label: string; color: string; bg: string }> = {
    detected: { label: 'Detected', color: '#0891b2', bg: '#0891b220' },
    acknowledged: { label: 'Acknowledged', color: '#0ea5e9', bg: '#0ea5e920' },
    investigating: { label: 'Investigating', color: '#3b82f6', bg: '#3b82f620' },
    identified: { label: 'Identified', color: '#8b5cf6', bg: '#8b5cf620' },
    awaiting_approval: { label: 'Awaiting Approval', color: '#d97706', bg: '#d9770620' },
    resolving: { label: 'Resolving', color: '#059669', bg: '#05966920' },
    resolved: { label: 'Resolved', color: '#16a34a', bg: '#16a34a20' },
    failed: { label: 'Failed', color: '#dc2626', bg: '#dc262620' },
    created: { label: 'Created', color: '#64748b', bg: '#64748b20' },
    running: { label: 'Running', color: '#16a34a', bg: '#16a34a20' },
    paused: { label: 'Paused', color: '#d97706', bg: '#d9770620' },
    stopped: { label: 'Stopped', color: '#64748b', bg: '#64748b20' },
    completed: { label: 'Completed', color: '#059669', bg: '#05966920' },
  };
  const i = info[status] || { label: status, color: '#64748b', bg: '#64748b20' };
  return (
    <span
      className="status-chip inline-flex items-center gap-1 px-2 py-0.5 rounded text-xs font-medium"
      style={{
        color: i.color,
        backgroundColor: i.bg,
        border: `1px solid ${i.color}40`,
      }}
      aria-label={`Status: ${i.label}`}
    >
      <span
        style={{
          display: 'inline-block',
          width: 8,
          height: 8,
          borderRadius: '50%',
          backgroundColor: i.color,
        }}
        aria-hidden="true"
      />
      {i.label}
    </span>
  );
}
