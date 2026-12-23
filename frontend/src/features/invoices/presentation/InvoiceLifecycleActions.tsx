import { useState } from 'react';
import { Link } from 'react-router-dom';
import { invoiceApi } from '../infrastructure/invoiceApi';

export function InvoiceLifecycleActions({ invoiceId, onCancelled }: { invoiceId: number; onCancelled: () => void }) {
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function cancel() {
    if (!window.confirm('Cancel this open invoice? This cannot be undone.')) return;
    setPending(true);
    setError(null);
    try {
      await invoiceApi.cancel(invoiceId);
      onCancelled();
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : 'Unable to cancel invoice.');
    } finally {
      setPending(false);
    }
  }

  return <>
    <Link to={`/invoices/new?invoiceId=${invoiceId}`}>Edit</Link>
    <Link to={`/invoices/review?invoiceId=${invoiceId}`}>Checkout</Link>
    <button type="button" disabled={pending} onClick={() => void cancel()}>Cancel invoice</button>
    {error && <span role="alert">{error}</span>}
  </>;
}
