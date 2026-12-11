/* Shared accessible action button. */
export function Button({
  children,
  onClick,
  variant = 'default',
  disabled,
  type = 'button',
  className,
  loading,
}: {
  children: React.ReactNode;
  onClick?: () => void;
  variant?: 'default' | 'outline' | 'danger' | 'ghost';
  disabled?: boolean;
  type?: 'button' | 'reset' | 'submit';
  className?: string;
  loading?: boolean;
}) {
  const variantClass = {
    default: 'button-primary',
    outline: 'button-outline',
    danger: 'button-danger',
    ghost: 'button-quiet',
  }[variant];

  return (
    <button
      className={`button ${variantClass} ${className || ''}`}
      onClick={onClick}
      disabled={disabled || loading}
      type={type}
      aria-busy={loading || undefined}
    >
      {loading ? <span className="button-loading"><span className="button-spinner" aria-hidden="true" />Loading…</span> : children}
    </button>
  );
}
