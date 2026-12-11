/* RelativeTime — formats ISO timestamp as relative */
import React from 'react';
import { parseApiTimestamp } from '@/utils/datetime';

export function RelativeTime({ timestamp }: { timestamp: string }) {
  const [ago, setAgo] = React.useState<string>(() => formatRelative(timestamp));
  React.useEffect(() => {
    const id = setInterval(() => setAgo(formatRelative(timestamp)), 60000);
    return () => clearInterval(id);
  }, [timestamp]);
  return <time dateTime={parseApiTimestamp(timestamp).toISOString()} className="text-xs text-[#94a3b8]">{ago}</time>;
}

function formatRelative(iso: string): string {
  const d = parseApiTimestamp(iso);
  const now = new Date();
  const secs = Math.floor((now.getTime() - d.getTime()) / 1000);
  if (secs < 60) return 'just now';
  const mins = Math.floor(secs / 60);
  if (mins < 60) return `${mins} min${mins > 1 ? 's' : ''} ago`;
  const hours = Math.floor(mins / 60);
  if (hours < 24) return `${hours} hr${hours > 1 ? 's' : ''} ago`;
  const days = Math.floor(hours / 24);
  return `${days} day${days > 1 ? 's' : ''} ago`;
}
