import test from 'node:test';
import assert from 'node:assert/strict';
import { formatReportingDate, reportingDateBoundary, reportingDateKey, reportingDateTimeToUtc, setReportingTimezone } from '../src/shared/date/reportingDate.ts';

test('configured timezone controls calendar dates and request bounds', () => {
  setReportingTimezone('America/New_York');
  assert.equal(reportingDateKey(new Date('2026-03-08T02:00:00Z')), '2026-03-07');
  assert.equal(reportingDateBoundary('2026-03-08', false), '2026-03-08T05:00:00.000Z');
  assert.equal(reportingDateBoundary('2026-03-08', true), '2026-03-09T03:59:59.999999Z');
  assert.equal(reportingDateTimeToUtc('2026-03-08T12:00').toISOString(), '2026-03-08T16:00:00.000Z');
  assert.equal(formatReportingDate('2026-03-08'), '8 Mar 2026');
  setReportingTimezone('UTC');
  assert.equal(reportingDateKey(new Date('2026-03-08T02:00:00Z')), '2026-03-08');
  assert.equal(reportingDateBoundary('2026-03-08', false), '2026-03-08T00:00:00.000Z');
  assert.equal(reportingDateBoundary('2026-02-30', false), undefined);
});
