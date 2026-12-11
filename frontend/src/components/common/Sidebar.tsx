import { Activity, AlertTriangle, Bot, FileText, Globe2, LayoutDashboard, Network, ShieldCheck, Users } from 'lucide-react';
import { NavLink } from 'react-router-dom';

const navItems = [
  { href: '/', label: 'Overview', Icon: LayoutDashboard },
  { href: '/incidents', label: 'Incidents', Icon: AlertTriangle },
  { href: '/sessions', label: 'Agent Sessions', Icon: Activity },
  { href: '/websites', label: 'Websites', Icon: Globe2 },
  { href: '/graph', label: 'Graph', Icon: Network },
  { href: '/approvals', label: 'Approvals', Icon: ShieldCheck },
  { href: '/reports', label: 'Reports', Icon: FileText },
  { href: '/ai-assistant', label: 'AI Assistant', Icon: Bot },
{ href: '/team', label: 'Team', Icon: Users },
];

export default function Sidebar() {
  return (
    <aside className="app-sidebar" aria-label="Primary navigation">
      <nav className="sidebar-nav" aria-label="Workspace">
        {navItems.map(({ href, label, Icon }) => (
          <NavLink
            key={href}
            to={href}
            end={href === '/'}
            className={({ isActive }) => `sidebar-link${isActive ? ' is-active' : ''}`}
          >
            <Icon size={18} aria-hidden="true" />
            <span>{label}</span>
          </NavLink>
        ))}
      </nav>
      <div className="sidebar-footnote">Incident response operations</div>
    </aside>
  );
}
