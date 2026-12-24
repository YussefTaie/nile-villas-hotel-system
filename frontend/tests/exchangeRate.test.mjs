import test from 'node:test';
import assert from 'node:assert/strict';
import { quotePayments, buildCheckoutPayments } from '../src/features/invoices/domain/invoice.ts';

test('invoice overrides require a reason and retain the full rate', () => {
  const draft = { key: 1, currency: 'EGP', paymentMethod: 'CASH', amountApplied: '53.92',
    override: true, overrideRate: '53.91675', overrideReason: '' };
  assert.equal(quotePayments('1.00', [draft], {}).valid, false);
  draft.overrideReason = 'Agreed rate';
  assert.equal(quotePayments('1.00', [draft], {}).valid, true);
  const [payment] = buildCheckoutPayments([draft], {});
  assert.equal(payment.exchange_rate, '53.91675');
  assert.equal(payment.override_reason, 'Agreed rate');
  assert.equal(payment.rate_source, 'MANUAL');
});
