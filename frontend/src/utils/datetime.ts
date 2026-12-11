const HAS_TIMEZONE = /(?:Z|[+-]\d{2}:?\d{2})$/i;

/** Backend SQLite datetimes are UTC but serialized without a timezone suffix. */
export function parseApiTimestamp(value: string): Date {
  const normalized = value.includes(' ') ? value.replace(' ', 'T') : value;
  return new Date(HAS_TIMEZONE.test(normalized) ? normalized : `${normalized}Z`);
}

export function formatApiDateTime(value: string): string {
  return parseApiTimestamp(value).toLocaleString();
}

export function formatApiTime(value: string): string {
  return parseApiTimestamp(value).toLocaleTimeString();
}
