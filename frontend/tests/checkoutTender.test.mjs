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

import { quotePayments, buildCheckoutPayments, stagePartialTender, editReceived, tipConversionError } from '../src/features/invoices/domain/invoice.ts';

test('a euro tender settles either side of the one-cent rounding boundary', () => {
  const rates = { EUR: { rateToUsd: '0.870000', source: 'MANUAL' } };
  for (const amountApplied of ['20.44', '20.45']) {
    const entries = [tender({ currency: 'EUR', amountApplied })];
    assert.equal(quotePayments('23.50', entries, rates).valid, true);
    assert.equal(buildCheckoutPayments(entries, rates, '23.50')[0].amount_usd_equivalent, '23.50');
  }
  for (const amountApplied of ['20.43', '20.46']) {
    assert.equal(quotePayments('23.50', [tender({ currency: 'EUR', amountApplied })], rates).valid, false);
  }
});

test('a tip follows the active tender when a partial is staged', () => {
  const entries = [tender({ amountApplied: '40.00', amountReceived: '50.00', tipAmount: '10.00' })];
  const staged = stagePartialTender(entries, '100.00', {}, 2);
  assert.equal(staged.length, 2);
  assert.equal(staged[0].amountApplied, '40.00');
  assert.equal(staged[1].amountApplied, '60.00');
  assert.equal(staged[1].amountReceived, '70.00');
  assert.equal(staged[1].tipAmount, '10.00');
});

test('editing received preserves the tip while typing and when covered', () => {
  const entry = tender({ amountReceived: '120.00', tipAmount: '7.50' });
  assert.equal(editReceived(entry, '1').tipAmount, '7.50');
  assert.equal(editReceived(entry, '125.00', true).tipAmount, '7.50');
  assert.equal(editReceived(entry, '105.00', true).tipAmount, undefined);
});

test('blocks a tip that rounds below one USD cent', () => {
  const entry = tender({ currency: 'EGP', amountReceived: '100.01', tipAmount: '0.01' });
  assert.match(tipConversionError(entry, '48.500000'), /at least \$0\.01 USD/);
  assert.equal(tipConversionError({ ...entry, tipAmount: '0.49' }, '48.500000'), null);
});
