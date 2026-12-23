let reportingTimezone: string | undefined;

export function setReportingTimezone(timeZone: string): void {
  new Intl.DateTimeFormat('en-GB', { timeZone }).format();
  reportingTimezone = timeZone;
}

export function getReportingTimezone(): string {
  if (!reportingTimezone) throw new Error('Reporting timezone has not loaded.');
  return reportingTimezone;
}

function localParts(value: Date, timeZone: string) {
  return Object.fromEntries(new Intl.DateTimeFormat('en-CA', {
    timeZone, year: 'numeric', month: '2-digit', day: '2-digit',
    hour: '2-digit', minute: '2-digit', hourCycle: 'h23',
  }).formatToParts(value).map(({ type, value: part }) => [type, part]));
}

export function reportingDateKey(value: Date, timeZone = getReportingTimezone()): string {
  const parts = localParts(value, timeZone);
  return `${parts.year}-${parts.month}-${parts.day}`;
}

export function reportingDateTimeInput(value: Date, timeZone = getReportingTimezone()): string {
  const parts = localParts(value, timeZone);
  return `${parts.year}-${parts.month}-${parts.day}T${parts.hour}:${parts.minute}`;
}

export function reportingDateTimeToUtc(value: string, timeZone = getReportingTimezone()): Date {
  const wall = new Date(`${value}:00Z`).getTime();
  let instant = wall;
  for (let iteration = 0; iteration < 4; iteration += 1) {
    const local = reportingDateTimeInput(new Date(instant), timeZone);
    const represented = new Date(`${local}:00Z`).getTime();
    const next = instant + wall - represented;
    if (next === instant) break;
    instant = next;
  }
  return new Date(instant);
}

/** Inclusive UTC bounds for a day in the configured reporting timezone. */
export function reportingDateBoundary(day: string, end: boolean, timeZone = getReportingTimezone()): string | undefined {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(day)) return undefined;
  const date = new Date(`${day}T00:00:00Z`);
  if (Number.isNaN(date.getTime()) || date.toISOString().slice(0, 10) !== day) return undefined;
  if (end) date.setUTCDate(date.getUTCDate() + 1);
  const localDay = date.toISOString().slice(0, 10);
  const boundary = reportingDateTimeToUtc(`${localDay}T00:00`, timeZone);
  if (!end) return boundary.toISOString();
  return new Date(boundary.getTime() - 1).toISOString().replace('.999Z', '.999999Z');
}

export function formatOperationalDateTime(value: string | null | undefined, timeZone = getReportingTimezone()): string {
  return value ? new Intl.DateTimeFormat('en-GB', { dateStyle: 'medium', timeStyle: 'short', timeZone }).format(new Date(value)) : '—';
}

export function formatReportingDate(day: string, timeZone = getReportingTimezone()): string {
  const boundary = reportingDateBoundary(day, false, timeZone);
  return boundary ? new Intl.DateTimeFormat('en-GB', { dateStyle: 'medium', timeZone }).format(new Date(boundary)) : '—';
}
