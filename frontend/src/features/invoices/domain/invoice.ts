import type { CurrencyCode, FinancialRateSource, PaymentMethod as SharedPaymentMethod } from '../../../shared/domain/financial';

export interface Invoice {
  id: number;
  invoiceNumber: string;
  status: 'OPEN' | 'PAID' | 'CANCELLED';
  totalAmountUsd: string;
  createdAt: string;
  updatedAt: string;
  completedAt: string | null;
  cancelledAt: string | null;
  staleRateConfirmations?: Array<{ currency: string; rate: string; rate_date: string; confirmed_at: string }> | null;
  rateOverrides?: Array<{ currency: string; rate: string; reason: string; confirmed_by?: string; confirmed_at?: string }> | null;
}

export interface InvoiceItem {
  id: number;
  invoiceId: number;
  productId: number | null;
  productNameSnapshot: string;
  categoryNameSnapshot: string;
  unitPriceUsd: string;
  quantity: number;
  lineTotalUsd: string;
}

export interface InvoiceDetail extends Invoice {
  items: InvoiceItem[];
}

export interface InvoicePayment {
  id: number;
  invoiceId: number;
  currency: CheckoutCurrency;
  amountApplied: string;
  exchangeRate: string;
  amountUsdEquivalent: string;
  rateSource: FinancialRateSource;
  rateProvider?: string | null;
  paymentMethod: PaymentMethod;
  createdAt: string;
}

export interface InvoiceTip {
  id: number;
  invoiceId: number | null;
  currency: CheckoutCurrency;
  amountReceived: string;
  exchangeRate: string;
  amountUsdEquivalent: string;
  rateSource: FinancialRateSource;
  paymentMethod: PaymentMethod;
  createdAt: string;
}

export interface InvoiceListQuery {
  status?: Invoice['status'];
  invoiceNumber?: string;
  createdFrom?: string;
  createdTo?: string;
  offset: number;
  limit: number;
}

export interface InvoicePage {
  items: Invoice[];
  total: number;
  offset: number;
  limit: number;
}

export type CheckoutCurrency = CurrencyCode;
export type PaymentMethod = SharedPaymentMethod;

export interface PaymentDraft {
  key: number;
  currency: CheckoutCurrency;
  paymentMethod: PaymentMethod;
  amountApplied: string;
  amountReceived?: string;
  tipAmount?: string;
  override?: boolean;
  overrideRate?: string;
  overrideReason?: string;
  overrideConfirmed?: boolean;
  confirmedBy?: string;
}

export function minorToDecimal(value: bigint): string {
  return `${value / 100n}.${String(value % 100n).padStart(2, '0')}`;
}

/** Convert USD cents to payment currency cents using the checkout rate. */
export function currencyAmountForUsd(cents: bigint, rate: string): string {
  const micros = decimalToMinor(rate, 6, 18);
  if (micros === null || micros <= 0n || cents <= 0n) return '0.00';
  return minorToDecimal((cents * micros + 500_000n) / 1_000_000n);
}

export function prefillTender(invoiceTotalUsd: string, rate = '1', priorUsdCents = 0n): string {
  return currencyAmountForUsd((decimalToMinor(invoiceTotalUsd) ?? 0n) - priorUsdCents, rate);
}

export function tenderBalance(entry: PaymentDraft) {
  const due = decimalToMinor(entry.amountApplied);
  const received = decimalToMinor(entry.amountReceived ?? entry.amountApplied);
  const tip = decimalToMinor(entry.tipAmount ?? '0.00');
  const remainder = due !== null && received !== null ? received - due : null;
  const error = due === null || due <= 0n ? 'Enter a positive amount due with up to two decimals.'
    : received === null || received <= 0n ? 'Enter a positive amount received with up to two decimals.'
    : tip === null ? 'Enter a valid tip with up to two decimals.'
    : tip > (remainder !== null && remainder > 0n ? remainder : 0n) ? 'Tip cannot exceed the amount left after payment.' : null;
  return { due, received, remainder, tip, change: remainder !== null && remainder > 0n && tip !== null && remainder >= tip ? remainder - tip : 0n, error };
}

export function tipConversionError(entry: PaymentDraft, rate: string | undefined): string | null {
  const tip = decimalToMinor(entry.tipAmount ?? '0');
  if (tip === null) return 'Enter a valid tip with up to two decimals.';
  if (tip > 0n && (!rate || paymentUsdCents(entry.tipAmount ?? '', rate) === null ||
    paymentUsdCents(entry.tipAmount ?? '', rate) === 0n)) return 'Tip must convert to at least $0.01 USD.';
  return null;
}

export function editReceived(entry: PaymentDraft, amountReceived: string, commit = false): PaymentDraft {
  const updated = { ...entry, amountReceived };
  const received = decimalToMinor(amountReceived);
  const due = decimalToMinor(entry.amountApplied);
  const tip = decimalToMinor(entry.tipAmount ?? '0');
  if (commit && received !== null && due !== null && tip !== null && received - due < tip && tip > 0n) {
    updated.tipAmount = undefined;
  }
  return updated;
}

export function stagePartialTender(
  entries: PaymentDraft[], invoiceTotal: string,
  rates: Partial<Record<'EUR' | 'EGP', { rateToUsd: string; source: string }>>, key: number,
): PaymentDraft[] {
  const last = entries.at(-1);
  if (!last) return entries;
  const balance = tenderBalance(last);
  if (balance.error || balance.received === null || balance.due === null) return entries;
  const applied = balance.received < balance.due ? balance.received : balance.due;
  const staged = [...entries.slice(0, -1), { ...last, amountApplied: minorToDecimal(applied), amountReceived: undefined, tipAmount: undefined }];
  const rateFor = (entry: PaymentDraft) => entry.currency === 'USD' ? '1' : entry.override ? entry.overrideRate ?? '' : rates[entry.currency]?.rateToUsd ?? '';
  const equivalents = staged.map((entry) => paymentUsdCents(entry.amountApplied, rateFor(entry)));
  if (equivalents.some((value) => value === null)) return entries;
  const remaining = (decimalToMinor(invoiceTotal) ?? 0n) - equivalents.reduce<bigint>((sum, value) => sum + (value ?? 0n), 0n);
  if (remaining <= 0n) return entries;
  const amountApplied = minorToDecimal(decimalToMinor(currencyAmountForUsd(remaining, rateFor(last))) ?? 0n);
  const tip = balance.tip ?? 0n;
  return [...staged, { ...last, key, amountApplied, tipAmount: tip > 0n ? minorToDecimal(tip) : undefined,
    amountReceived: tip > 0n ? minorToDecimal((decimalToMinor(amountApplied) ?? 0n) + tip) : undefined }];
}

export interface CheckoutPaymentInput {
  currency: CheckoutCurrency;
  amount_applied: string;
  exchange_rate: string;
  amount_usd_equivalent: string;
  rate_source: 'MANUAL' | 'CENTRAL_BANK' | 'BASE';
  payment_method: PaymentMethod;
  override_reason?: string;
  override_confirmed?: boolean;
  confirmed_by?: string;
}

/** Formats API Decimal strings without converting financial values to floating point. */
export function formatUsd(value: string): string {
  const match = /^(\d+)(?:\.(\d{1,2}))?$/.exec(value);
  if (!match) return `$${value}`;
  const dollars = BigInt(match[1]).toLocaleString('en-US');
  const cents = (match[2] ?? '').padEnd(2, '0');
  return `$${dollars}.${cents}`;
}

export function previewUsd(unitPriceUsd: string, quantity: number): string {
  const match = /^(\d+)(?:\.(\d{1,2}))?$/.exec(unitPriceUsd);
  if (!match) return formatUsd(unitPriceUsd);
  const cents = BigInt(match[1]) * 100n + BigInt((match[2] ?? '').padEnd(2, '0') || '0');
  const total = cents * BigInt(quantity);
  return formatUsd(`${total / 100n}.${String(total % 100n).padStart(2, '0')}`);
}

export function decimalToMinor(value: string, scale = 2, maxDigits = 12): bigint | null {
  const match = /^(\d+)(?:\.(\d+))?$/.exec(value.trim());
  if (!match || (match[2]?.length ?? 0) > scale) return null;
  const significantWholeDigits = match[1].replace(/^0+/, '').length || 1;
  if (significantWholeDigits + (match[2]?.length ?? 0) > maxDigits) return null;
  const fraction = (match[2] ?? '').padEnd(scale, '0');
  return BigInt(match[1]) * (10n ** BigInt(scale)) + BigInt(fraction || '0');
}

/** Convert an amount in foreign units to USD cents, rounding half up like backend Decimal.quantize. */
export function paymentUsdCents(amountApplied: string, currencyUnitsPerUsd: string): bigint | null {
  const amountCents = decimalToMinor(amountApplied, 2);
  const rateMicros = decimalToMinor(currencyUnitsPerUsd, 6, 18);
  if (amountCents === null || rateMicros === null || amountCents <= 0n || rateMicros <= 0n) return null;
  const numerator = amountCents * 1_000_000n;
  const quotient = numerator / rateMicros;
  const remainder = numerator % rateMicros;
  return quotient + (remainder * 2n >= rateMicros ? 1n : 0n);
}

export function formatMinor(value: bigint, currency: CheckoutCurrency = 'USD'): string {
  const symbol = currency === 'USD' ? '$' : currency === 'EUR' ? '€' : 'EGP ';
  const major = (value / 100n).toLocaleString('en-US');
  return `${symbol}${major}.${String(value % 100n).padStart(2, '0')}`;
}

export interface PaymentQuote {
  drafts: PaymentDraft[];
  equivalents: Array<bigint | null>;
  totalEquivalentCents: bigint;
  remainingCents: bigint;
  valid: boolean;
  error: string | null;
}

export function quotePayments(
  invoiceTotalUsd: string,
  drafts: PaymentDraft[],
  rates: Partial<Record<'EUR' | 'EGP', { rateToUsd: string; source: string }>>,
): PaymentQuote {
  const invalidOverride = drafts.some((draft) => draft.currency !== 'USD' && draft.override &&
    (!draft.overrideReason?.trim() || (draft.overrideConfirmed && !draft.confirmedBy?.trim()) || !draft.overrideRate || (decimalToMinor(draft.overrideRate, 6, 18) ?? 0n) <= 0n));
  if (invalidOverride) return { drafts, equivalents: [], totalEquivalentCents: 0n, remainingCents: 0n, valid: false, error: 'Enter a valid override rate and reason.' };
  const invoiceCents = decimalToMinor(invoiceTotalUsd, 2);
  if (invoiceCents === null) return { drafts, equivalents: [], totalEquivalentCents: 0n, remainingCents: 0n, valid: false, error: 'The invoice total has an invalid amount.' };
  if (drafts.length === 0) return { drafts, equivalents: [], totalEquivalentCents: 0n, remainingCents: invoiceCents, valid: false, error: 'Add at least one payment entry.' };

  const equivalents = drafts.map((draft) => {
    const rate = draft.currency === 'USD' ? '1.000000' : draft.override ? draft.overrideRate : rates[draft.currency]?.rateToUsd;
    return rate ? paymentUsdCents(draft.amountApplied, rate) : null;
  });
  if (equivalents.some((value) => value === null)) {
    return { drafts, equivalents, totalEquivalentCents: 0n, remainingCents: invoiceCents, valid: false, error: 'Enter a positive amount with no more than two decimal places, and ensure a current rate is available.' };
  }
  const exact = equivalents as bigint[];
  if (exact.some((value) => value <= 0n)) {
    return { drafts, equivalents, totalEquivalentCents: exact.reduce((sum, value) => sum + value, 0n), remainingCents: invoiceCents, valid: false, error: 'Each payment must convert to at least $0.01 USD.' };
  }
  const totalEquivalentCents = exact.reduce((sum, value) => sum + value, 0n);
  const priorCents = exact.slice(0, -1).reduce((sum, value) => sum + value, 0n);
  const remainingCents = invoiceCents - totalEquivalentCents;
  if (exact.length === 1) {
    const valid = remainingCents >= -1n && remainingCents <= 1n;
    return { drafts, equivalents, totalEquivalentCents, remainingCents, valid, error: valid ? null : totalEquivalentCents < invoiceCents ? 'Payment entries must cover the invoice total.' : 'Payment entries exceed the invoice total.' };
  }
  const lastRemainder = invoiceCents - priorCents;
  const difference = exact[exact.length - 1] - lastRemainder;
  const valid = priorCents < invoiceCents && difference >= -1n && difference <= 1n;
  return {
    drafts, equivalents, totalEquivalentCents, remainingCents, valid,
    error: valid ? null : priorCents >= invoiceCents || totalEquivalentCents > invoiceCents + 1n
      ? 'Payment entries exceed the invoice total.'
      : 'Payment entries must cover the invoice total. The final payment may differ by at most $0.01 due to currency rounding.',
  };
}

export function buildCheckoutPayments(
  drafts: PaymentDraft[],
  rates: Partial<Record<'EUR' | 'EGP', { rateToUsd: string; source: string }>>,
  invoiceTotalUsd?: string,
): CheckoutPaymentInput[] {
  let prior = 0n;
  const total = invoiceTotalUsd === undefined ? null : decimalToMinor(invoiceTotalUsd);
  return drafts.map((draft, index) => {
    const rate = draft.currency === 'USD' ? '1.000000' : draft.override ? draft.overrideRate! : rates[draft.currency]!.rateToUsd;
    const computed = paymentUsdCents(draft.amountApplied, rate)!;
    const remainder = total === null ? null : total - prior;
    const equivalent = index === drafts.length - 1 && remainder !== null && remainder > 0n &&
      computed - remainder >= -1n && computed - remainder <= 1n ? remainder : computed;
    prior += computed;
    const appliedCents = decimalToMinor(draft.amountApplied, 2)!;
    return {
      currency: draft.currency,
      amount_applied: `${appliedCents / 100n}.${String(appliedCents % 100n).padStart(2, '0')}`,
      exchange_rate: rate,
      amount_usd_equivalent: `${equivalent / 100n}.${String(equivalent % 100n).padStart(2, '0')}`,
      rate_source: draft.currency === 'USD' ? 'BASE' : draft.override ? 'MANUAL' : rates[draft.currency]!.source as 'MANUAL' | 'CENTRAL_BANK',
      ...(draft.currency !== 'USD' && draft.override ? { override_reason: draft.overrideReason?.trim(), ...(draft.overrideConfirmed ? { override_confirmed: true, confirmed_by: draft.confirmedBy?.trim() } : {}) } : {}),
      payment_method: draft.paymentMethod,
    };
  });
}
