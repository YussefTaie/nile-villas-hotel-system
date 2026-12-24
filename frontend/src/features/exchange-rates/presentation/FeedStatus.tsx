import { useEffect, useState } from 'react';
import { request } from '../../../shared/api/apiClient';

export function FeedStatus() {
  const [attempt, setAttempt] = useState<{ status: string; message: string | null; banking_date: string; slot: string } | null>(null);
  useEffect(() => {
    let active = true;
    void request<{ last_attempt: { status: string; message: string | null; banking_date: string; slot: string } | null }>('/exchange-rates/feed-status')
      .then((result) => {
        if (active) setAttempt(result.last_attempt);
      }).catch(() => { /* Stored rates remain available independently. */ });
    return () => { active = false; };
  }, []);
  if (!attempt) return null;
  return <p role={attempt.status === 'FAILED' ? 'alert' : 'status'}>
    Last rate update {attempt.banking_date} ({attempt.slot}) · {attempt.status}
    {attempt.message && ` · ${attempt.message}`}
    {attempt.status === 'FAILED' && ' · The last stored rate remains available.'}
  </p>;
}
