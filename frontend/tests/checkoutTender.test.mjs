import test from 'node:test';
import assert from 'node:assert/strict';
import { prefillTender, tenderBalance, minorToDecimal } from '../src/features/invoices/domain/invoice.ts';

const tender = (updates = {}) => ({ key: 1, currency: 'USD', paymentMethod: 'CASH', amountApplied: '100.00', ...updates });

test('prefills the exact remaining amount in the selected currency', () => {
  assert.equal(prefillTender('100.00'), '100.00');
  assert.equal(prefillTender('100.00', '50.000000', 2500n), '3750.00');
  assert.equal(prefillTender('100.00', '0.900000'), '90.00');
});

test('splits received surplus into returned change and tip', () => {
  const balance = tenderBalance(tender({ amountReceived: '120.00', tipAmount: '7.50' }));
  assert.equal(balance.error, null);
  assert.equal(balance.change, 1250n);
  assert.equal(tenderBalance(tender({ amountReceived: '120.00' })).change, 2000n);
});

test('received below due is a partial tender without a validation error', () => {
  const balance = tenderBalance(tender({ amountReceived: '40.00' }));
  assert.equal(balance.error, null);
  assert.equal(balance.remainder, -6000n);
  assert.equal(minorToDecimal(balance.received), '40.00');
});

test('rejects tips exceeding the available change', () => {
  assert.ok(tenderBalance(tender({ amountReceived: '105.00', tipAmount: '6.00' })).error);
});
