import { useState } from 'react';
import { Link } from 'react-router-dom';
import { Button } from '../../../shared/ui/Button';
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
    <Link className="ui-button ui-button--secondary" to={`/invoices/new?invoiceId=${invoiceId}`}>Edit</Link>
    <Link className="ui-button ui-button--secondary" to={`/invoices/review?invoiceId=${invoiceId}`}>Checkout</Link>
    <Button variant="destructive" disabled={pending} onClick={() => void cancel()}>Cancel invoice</Button>
    {error && <span role="alert">{error}</span>}
  </>;
}
