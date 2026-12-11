import { Copy } from 'lucide-react';
import { useState } from 'react';

export interface DataTableColumn<T> {
  key: string;
  label: string;
  render?: (value: any, row: T) => React.ReactNode;
  sortable?: boolean;
  width?: string;
}

export function DataTable<T extends Record<string, any>>({
  columns,
  data,
  onSort,
  sortKey,
  sortDir,
  emptyMessage = 'No items found.',
}: {
  columns: DataTableColumn<T>[];
  data: T[];
  onSort?: (key: string) => void;
  sortKey?: string;
  sortDir?: 'asc' | 'desc';
  emptyMessage?: string;
}) {
  const [copied, setCopied] = useState<string | null>(null);
  const sortable = columns.filter((column) => column.sortable);
  const sortedData = sortKey && sortDir && sortable.some((column) => column.key === sortKey)
    ? [...data].sort((a, b) => {
        const left = typeof a[sortKey] === 'string' ? a[sortKey].toLocaleLowerCase() : a[sortKey];
        const right = typeof b[sortKey] === 'string' ? b[sortKey].toLocaleLowerCase() : b[sortKey];
        if (left < right) return sortDir === 'asc' ? -1 : 1;
        if (left > right) return sortDir === 'asc' ? 1 : -1;
        return 0;
      })
    : data;

  if (sortedData.length === 0) return <div className="table-empty">{emptyMessage}</div>;

  return (
    <div className="table-shell">
      <div className="table-scroll">
        <table className="data-table">
          <thead><tr>{columns.map((column) => {
            const active = sortKey === column.key;
            return <th key={column.key} aria-sort={active ? (sortDir === 'asc' ? 'ascending' : 'descending') : undefined} style={{ width: column.width }}>
              {column.sortable ? <button className="table-sort" type="button" onClick={() => onSort?.(column.key)} aria-label={`Sort by ${column.label}${active ? `, currently ${sortDir}` : ''}`}>
                {column.label}<span aria-hidden="true">{active ? (sortDir === 'asc' ? '↑' : '↓') : '↕'}</span>
              </button> : column.label}
            </th>;
          })}</tr></thead>
          <tbody>{sortedData.map((row) => <tr key={row.id}>{columns.map((column) => {
            const value = column.key === 'id' ? row.id : row[column.key];
            const idValue = typeof value === 'string' && (column.key === 'id' || column.key.endsWith('_id')) ? value : null;
            return <td key={column.key}>
              {column.render ? column.render(value, row) : idValue ? <span className="table-id" title={idValue}>
                <code>{idValue}</code><button type="button" className="copy-id" aria-label={`Copy full ${column.label.toLowerCase()}`} title={copied === idValue ? 'Copied' : 'Copy full ID'} onClick={() => void navigator.clipboard?.writeText(idValue).then(() => setCopied(idValue)).catch(() => undefined)}><Copy size={13} aria-hidden="true" />{copied === idValue && <span className="sr-only">Copied</span>}</button>
              </span> : value ?? '—'}
            </td>;
          })}</tr>)}</tbody>
        </table>
      </div>
    </div>
  );
}
