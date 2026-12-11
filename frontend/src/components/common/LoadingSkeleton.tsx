export function LoadingSkeleton({ className, shape }: { className?: string; shape?: 'bar' | 'circle' | 'wide' }) {
  return <div aria-hidden="true" className={`skeleton skeleton-${shape ?? 'bar'} ${className || ''}`} />;
}
