/* SeverityBadge: colored badge + explicit text label. Never color alone. */
export function SeverityBadge({ severity }: { severity: string }) {
  const info: Record<string, { label: string; color: string; bg: string }> = {
    critical: { label: 'Critical', color: '#dc2626', bg: '#dc262620' },
    high: { label: 'High', color: '#ea580c', bg: '#ea580c20' },
    medium: { label: 'Medium', color: '#d97706', bg: '#d9770620' },
    low: { label: 'Low', color: '#0891b2', bg: '#0891b220' },
  };
  const i = info[severity] || info.medium;
  return (
    <span
      className="severity-chip inline-flex items-center gap-1 px-2 py-0.5 rounded text-xs font-medium"
      style={{
        color: i.color,
        backgroundColor: i.bg,
        border: `1px solid ${i.color}40`,
      }}
      aria-label={`Severity: ${i.label}`}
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
