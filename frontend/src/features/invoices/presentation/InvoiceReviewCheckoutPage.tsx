import { useMemo, useState } from 'react';
import { useNavigate, useSearchParams } from 'react-router-dom';
import { EmptyState, ErrorState, LoadingState } from '../../../shared/ui/AsyncState';
import { Button } from '../../../shared/ui/Button';
import { Card } from '../../../shared/ui/Card';
import { Chip } from '../../../shared/ui/Chip';
import { Icon } from '../../../shared/ui/Icon';
import { PageContainer } from '../../../shared/ui/PageContainer';
import { PageHeading } from '../../../shared/ui/PageHeading';
import { formatOperationalDateTime, getReportingTimezone } from '../../../shared/date/reportingDate';
import { currencyAmountForUsd, decimalToMinor, formatMinor, formatUsd, minorToDecimal, tenderBalance, editReceived, tipConversionError } from '../domain/invoice';
import type { CheckoutCurrency, PaymentDraft, PaymentMethod } from '../domain/invoice';
import { useInvoiceCheckout } from './hooks/useInvoiceCheckout';
import './invoiceReviewCheckout.css';

const currencyInfo: Record<CheckoutCurrency, { name: string; sign: string }> = {
  USD: { name: 'US Dollar', sign: '$' }, EUR: { name: 'Euro', sign: '€' }, EGP: { name: 'Egyptian Pound', sign: 'EGP' },
};

export function InvoiceReviewCheckoutPage() {
  const [params] = useSearchParams();
  const navigate = useNavigate();
  const rawId = params.get('invoiceId');
  const parsed = rawId && /^[1-9]\d*$/.test(rawId) ? Number(rawId) : NaN;
  const invoiceId = Number.isSafeInteger(parsed) && parsed > 0 ? parsed : null;
  const checkout = useInvoiceCheckout(invoiceId);
  const currentRates = useMemo(() => new Map(checkout.rates.map((rate) => [rate.currency, rate])), [checkout.rates]);
  const invoiceCents = checkout.invoice ? decimalToMinor(checkout.invoice.totalAmountUsd, 2) ?? 0n : 0n;
  const hasCompleteQuote = !checkout.quote.equivalents.some((value) => value === null);
  const priorEquivalentCents = checkout.quote.equivalents.slice(0, -1).reduce<bigint>((sum, value) => sum + (value ?? 0n), 0n);
  const expectedLastEquivalent = invoiceCents - priorEquivalentCents;
  const lastEquivalent = checkout.quote.equivalents.at(-1);
  const rawRoundingAdjustment = hasCompleteQuote && typeof lastEquivalent === 'bigint'
    ? (lastEquivalent > expectedLastEquivalent ? lastEquivalent - expectedLastEquivalent : expectedLastEquivalent - lastEquivalent) : 0n;
  const roundingAdjustment = checkout.quote.valid ? rawRoundingAdjustment : 0n;
  const activeEntry = checkout.paymentEntries.at(-1)!;
  const balance = tenderBalance(activeEntry);
  const activeRate = activeEntry.currency === 'USD' ? '1' : activeEntry.override ? activeEntry.overrideRate : currentRates.get(activeEntry.currency)?.rateToUsd;
  const canPay = Boolean(checkout.invoice && checkout.invoice.status === 'OPEN' && checkout.invoice.items.length > 0 && checkout.quote.valid && !balance.error && !tipConversionError(activeEntry, activeRate) && balance.remainder !== null && balance.remainder >= 0n && (!checkout.needsStaleConfirmation || checkout.staleConfirmed) && !checkout.submitting && !checkout.loading);

  if (invoiceId === null) {
    return <PageContainer><PageHeading title="Invoice Review & Checkout" description="Review the saved invoice and record its payment." /><Card><ErrorState message="A valid invoiceId is required to review an invoice." action={<Button onClick={() => navigate('/invoices/new')}>Create Invoice</Button>} /></Card></PageContainer>;
  }

  if (checkout.loading) return <PageContainer><PageHeading title="Invoice Review & Checkout" /><Card><LoadingState label="Loading invoice details…" /></Card></PageContainer>;
  if (!checkout.invoice) return <PageContainer><PageHeading title="Invoice Review & Checkout" /><Card><ErrorState message={checkout.error ?? 'Unable to load this invoice.'} action={<Button onClick={() => void checkout.reload()}>Try Again</Button>} /></Card></PageContainer>;

  const invoice = checkout.invoice;
  const isPayable = invoice.status === 'OPEN';
  const partial = balance.due !== null && balance.received !== null && balance.due > 0n &&
    (balance.received < balance.due || checkout.quote.remainingCents > 1n) && !balance.error && !tipConversionError(activeEntry, activeRate);

  return (
    <PageContainer>
      <PageHeading
        title="Invoice Review & Checkout"
        description={invoice.invoiceNumber}
        actions={<Chip tone={invoice.status === 'PAID' ? 'success' : invoice.status === 'CANCELLED' ? 'error' : 'info'}>{invoice.status}</Chip>}
      />
      {checkout.notice && <p className="checkout-message checkout-message--success" role="status">{checkout.notice}</p>}
      {checkout.error && <p className="checkout-message checkout-message--error" role="alert">{checkout.error} {checkout.checkoutConfirmed && <Button variant="quiet" onClick={() => void checkout.reload()}>Reload details</Button>}</p>}

      <div className="checkout-layout">
        <section className="checkout-review-column" aria-label="Invoice review">
          <Card className="checkout-breakdown-card">
            <div className="checkout-section-heading">
              <div><Icon name="fact_check" /><h2>Invoice Breakdown</h2></div>
              <span>{invoice.items.length} {invoice.items.length === 1 ? 'line item' : 'line items'}</span>
            </div>
            {invoice.items.length === 0 ? <EmptyState>This invoice has no saved items and cannot be paid.</EmptyState> : (
              <div className="checkout-item-list">{invoice.items.map((item) => <div className="checkout-item" key={item.id}>
                <div><strong>{item.productNameSnapshot}</strong><span>{item.categoryNameSnapshot}</span></div>
                <div className="checkout-item-price"><strong>{formatUsd(item.lineTotalUsd)}</strong>
                  <span>{item.quantity} × {formatUsd(item.unitPriceUsd)}</span></div>
              </div>)}</div>
            )}
            <div className="checkout-breakdown-footer"><span>{invoice.items.reduce((sum, item) => sum + item.quantity, 0)} total units</span><span>Prices in USD</span></div>
          </Card>

          <Card className="checkout-subtotal-card">
            <div className="checkout-subtotal-total"><div><strong>Invoice total</strong><span>Base currency · USD</span></div><strong>{formatUsd(invoice.totalAmountUsd)} <small>USD</small></strong></div>
          </Card>

          {invoice.status === 'PAID' && checkout.payments.length > 0 && <Card className="checkout-recorded-card">
            <div className="checkout-section-heading"><h2>Recorded Payments</h2><span>Saved by the backend</span></div>
            <div className="checkout-recorded-list">{checkout.payments.map((payment) => <div className="checkout-recorded-row" key={payment.id}>
              <div><strong>{payment.currency} · {payment.paymentMethod}</strong><span>Rate {payment.exchangeRate} · {payment.rateProvider === 'OPEN_ER_API' ? <a href="https://www.exchangerate-api.com">Rates By Exchange Rate API</a> : payment.rateSource}</span></div>
              <div><strong>{currencyInfo[payment.currency].sign}{payment.amountApplied}</strong><span>{formatUsd(payment.amountUsdEquivalent)}</span></div>
            </div>)}</div>
          </Card>}
        </section>


        <aside className="checkout-payment-column" aria-label="Payment and settlement">
          {isPayable ? <Card className="checkout-workspace">
            <div className="checkout-workspace-header">
              <div className="checkout-eyebrow">CHECKOUT · TENDER {checkout.paymentEntries.length}</div>
              <h2>Record payment</h2>
              <p>Choose a currency and enter what the guest handed over.</p>
            </div>
            {checkout.paymentEntries.slice(0, -1).map((entry, index) => <div className="checkout-staged" key={entry.key}>
              <span>Payment {index + 1} · {entry.currency}</span><strong>{formatMinor(decimalToMinor(entry.amountApplied) ?? 0n, entry.currency)}</strong>
              <button type="button" onClick={() => checkout.removeEntry(entry.key)}>Remove</button>
            </div>)}
            <PaymentEditor key={activeEntry.key} entry={activeEntry} rate={activeEntry.currency === 'USD' ? undefined : currentRates.get(activeEntry.currency)}
              ratesLoading={checkout.ratesLoading} rates={checkout.rates} rateError={checkout.rateError}
              invoiceCents={invoiceCents} quoteError={checkout.quote.error}
              onCurrency={(currency) => checkout.changeCurrency(activeEntry.key, currency)}
              onUpdate={(update) => checkout.updateEntry(activeEntry.key, update)} />
            {partial && <div className="checkout-partial-note">
              <p>Record this partial payment and add the next tender.</p>
              <Button variant="secondary" fullWidth onClick={checkout.addEntry}>Add partial payment</Button>
            </div>}
            {roundingAdjustment > 0n && <p className="checkout-rounding-note">Final USD rounding adjustment {formatMinor(roundingAdjustment)}.</p>}
            <div className="checkout-workspace-actions">
              {checkout.needsStaleConfirmation && <label className="checkout-warning"><input type="checkbox" checked={checkout.staleConfirmed} onChange={(event) => checkout.setStaleConfirmed(event.target.checked)} /> Confirm use of the stale exchange rate.</label>}
              <Button variant="primary" fullWidth disabled={!canPay} onClick={() => void checkout.submitCheckout()}>
                <Icon name="receipt_long" />{checkout.submitting ? 'Completing payment…' : 'Complete invoice'}
              </Button>
              <p>CASH and VISA are recorded as payment methods.</p>
            </div>
          </Card> : <Card className="checkout-workspace">
            <div className="checkout-workspace-header"><div className="checkout-eyebrow">CHECKOUT</div><h2>{invoice.status === 'PAID' ? 'Payment complete' : 'Payment unavailable'}</h2></div>
            <p>{invoice.status === 'PAID' ? 'This invoice has already been paid.' : 'Cancelled invoices cannot be paid.'}</p>
            {checkout.tips.map((tip) => <div className="checkout-staged" key={tip.id}>
              <span>Recorded tip · {tip.currency}</span><strong>{formatUsd(tip.amountUsdEquivalent)}</strong>
            </div>)}
            {checkout.checkoutConfirmed && <Button variant="primary" fullWidth onClick={() => navigate('/invoices/' + invoice.id)}>View invoice details</Button>}
          </Card>}
        </aside>
      </div>
    </PageContainer>
  );
}

function PaymentEditor({ entry, rate, rates, ratesLoading, rateError, invoiceCents, quoteError, onCurrency, onUpdate }: {
  entry: PaymentDraft; rate?: import('../../exchange-rates/domain/exchangeRate').ExchangeRate;
  rates: import('../../exchange-rates/domain/exchangeRate').ExchangeRate[]; ratesLoading: boolean; rateError: string | null;
  invoiceCents: bigint; quoteError: string | null; onCurrency: (currency: CheckoutCurrency) => void; onUpdate: (update: Partial<Omit<PaymentDraft, 'key'>>) => void;
}) {
  const [changeText, setChangeText] = useState<string | null>(null);
  const balance = tenderBalance(entry);
  const selectedRate = entry.currency === 'USD' ? '1.000000' : entry.override ? entry.overrideRate : rate?.rateToUsd;
  const tip = balance.tip ?? 0n;
  const change = balance.change;
  const remainder = balance.remainder ?? 0n;
  const tipError = tipConversionError(entry, selectedRate);
  const splitError = balance.error || (tip > 0n && entry.currency !== 'USD' && !selectedRate ? 'A rate is required for the tip.' : null);
  return <div className="checkout-editor">
    <div className="checkout-label">Payment currency</div>
    <div className="checkout-currency-buttons" role="group" aria-label="Payment currency">
      {(['USD', 'EGP', 'EUR'] as const).map((currency) => <button key={currency} type="button" aria-pressed={entry.currency === currency}
        disabled={currency !== 'USD' && (ratesLoading || !rates.some((r) => r.currency === currency))}
        onClick={() => { setChangeText(null); onCurrency(currency); }}>{currency}</button>)}
    </div>
    <div className="checkout-converted">
      <span>Invoice total in {entry.currency}</span>
      <strong>{selectedRate ? formatMinor(decimalToMinor(currencyAmountForUsd(invoiceCents, selectedRate)) ?? 0n, entry.currency) : '—'}</strong>
    </div>
    <div className="checkout-rate-line">
      <small>{selectedRate ? '1 USD = ' + selectedRate + ' ' + entry.currency : 'Rate unavailable'}</small>
      {rate?.stale && <span className="checkout-warning">Stale rate</span>}
    </div>
    {rateError && <p className="checkout-warning">Rates unavailable. USD remains available.</p>}
    {rate && <details className="checkout-rate-details"><summary>Rate details</summary>
      <p>{rate.source} · {rate.provider ?? 'Unspecified provider'}</p>
      <p>Effective {formatOperationalDateTime(rate.effectiveFrom)} {getReportingTimezone()}</p>
      <p>{rate.rateDate} · {rate.ageBankingDays ?? 0} banking days{rate.stale ? ' · Stale' : ''}</p>
    </details>}
    <label className="checkout-control"><span>Payment method</span><select value={entry.paymentMethod} onChange={(event) => onUpdate({ paymentMethod: event.target.value as PaymentMethod })}>
      <option value="CASH">Cash</option><option value="VISA">Visa</option>
    </select></label>
    <label className="checkout-control"><span>Amount due on this tender ({entry.currency})</span>
      <input inputMode="decimal" value={entry.amountApplied} onChange={(event) => onUpdate({
        amountApplied: event.target.value, amountReceived: tip > 0n ? entry.amountReceived ?? entry.amountApplied : undefined,
      })} />
      {quoteError && <small className="checkout-validation" role="status">{quoteError}</small>}
    </label>
    <label className="checkout-control"><span>Amount received ({entry.currency})</span>
      <input inputMode="decimal" value={entry.amountReceived ?? entry.amountApplied} aria-invalid={Boolean(splitError)}
        onBlur={(event) => { const updated = editReceived(entry, event.target.value, true); onUpdate({ tipAmount: updated.tipAmount }); }}
      onChange={(event) => { setChangeText(null); const updated = editReceived(entry, event.target.value); onUpdate({ amountReceived: updated.amountReceived, tipAmount: updated.tipAmount }); }} />
      {splitError && !tipError && <small className="checkout-validation" role="alert">{splitError}</small>}
    </label>
    {balance.remainder !== null && remainder >= 0n && <div className="checkout-split">
      <div className="checkout-split-heading"><span>Available change</span><strong>{formatMinor(remainder, entry.currency)}</strong></div>
      <div className="checkout-split-fields">
        <label className="checkout-control"><span>Change returned</span>
          <input inputMode="decimal" value={changeText ?? minorToDecimal(change)} onChange={(event) => {
            const value = event.target.value; setChangeText(value);
            const cents = decimalToMinor(value);
            if (cents !== null && cents <= remainder) onUpdate({ tipAmount: minorToDecimal(remainder - cents) });
          }} onBlur={() => setChangeText(null)} />
          {changeText !== null && (decimalToMinor(changeText) === null || (decimalToMinor(changeText) ?? 0n) > remainder) &&
            <small className="checkout-validation">Change must be within the available amount.</small>}
        </label>
        <label className="checkout-control"><span>Tip ({entry.currency})</span><input inputMode="decimal" value={entry.tipAmount ?? '0.00'}
          aria-invalid={Boolean(tipError)} onChange={(event) => { setChangeText(null); onUpdate({ tipAmount: event.target.value }); }} />
          {tipError && <small className="checkout-validation" role="alert">{tipError}</small>}</label>
        {balance.error && !tipError && <small className="checkout-validation" role="alert">{balance.error}</small>}
      </div>
    </div>}
    {entry.currency !== 'USD' && <details className="checkout-rate-details"><summary>Manual rate override</summary>
      <label><input type="checkbox" checked={Boolean(entry.override)} onChange={(event) => onUpdate({ override: event.target.checked })} /> Override rate</label>
      {entry.override && <>
        <label className="checkout-control"><span>Rate per USD</span><input inputMode="decimal" value={entry.overrideRate ?? ''} onChange={(event) => onUpdate({ overrideRate: event.target.value })} /></label>
        <label className="checkout-control"><span>Reason</span><input value={entry.overrideReason ?? ''} onChange={(event) => onUpdate({ overrideReason: event.target.value })} /></label>
        <label><input type="checkbox" checked={Boolean(entry.overrideConfirmed)} onChange={(event) => onUpdate({ overrideConfirmed: event.target.checked })} /> Confirm override</label>
        {entry.overrideConfirmed && <label className="checkout-control"><span>Operator name</span><input value={entry.confirmedBy ?? ''} onChange={(event) => onUpdate({ confirmedBy: event.target.value })} /></label>}
      </>}
    </details>}
  </div>;
}
