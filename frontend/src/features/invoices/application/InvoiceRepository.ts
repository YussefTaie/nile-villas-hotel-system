import type { CheckoutPaymentInput, InvoiceDetail, InvoiceListQuery, InvoicePage, InvoicePayment, InvoiceTip } from '../domain/invoice';

export interface InvoiceRepository {
  create(idempotencyKey: string): Promise<{ id: number; invoiceNumber: string }>;
  listInvoices(query: InvoiceListQuery): Promise<InvoicePage>;
  get(invoiceId: number): Promise<InvoiceDetail>;
  cancel(invoiceId: number): Promise<void>;
  listPayments(invoiceId: number): Promise<InvoicePayment[]>;
  listTips(invoiceId: number): Promise<InvoiceTip[]>;
  checkout(invoiceId: number, payments: CheckoutPaymentInput[], staleConfirmed?: boolean, tipAmount?: string): Promise<InvoiceDetail['status']>;
  addItem(invoiceId: number, productId: number, quantity: number): Promise<InvoiceDetail>;
  updateItem(invoiceId: number, itemId: number, quantity: number): Promise<InvoiceDetail>;
  removeItem(invoiceId: number, itemId: number): Promise<InvoiceDetail>;
}
