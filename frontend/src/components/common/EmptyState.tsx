export function EmptyState({
  title,
  description,
  icon,
  variant = 'empty',
}: {
  title: string;
  description?: string;
  icon?: React.ReactNode;
  variant?: 'empty' | 'unavailable';
}) {
  return <div className={`empty-state${variant === 'unavailable' ? ' is-unavailable' : ''}`}>
    {icon && <div className="empty-state-icon" aria-hidden="true">{icon}</div>}
    <h2>{title}</h2>
    {description && <p>{description}</p>}
  </div>;
}
