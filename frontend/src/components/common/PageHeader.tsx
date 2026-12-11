export function PageHeader({ title, subtitle, eyebrow }: { title: string; subtitle?: string; eyebrow?: string }) {
  return <div className="page-heading">
    {eyebrow && <span className="page-eyebrow">{eyebrow}</span>}
    <h1>{title}</h1>
    {subtitle && <p>{subtitle}</p>}
  </div>;
}
