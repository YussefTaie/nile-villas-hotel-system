import { useEffect, useState } from 'react';
import { request } from '../../../shared/api/apiClient';

export function FeedStatus() {
  const [failure, setFailure] = useState<string | null>(null);
  useEffect(() => {
    let active = true;
    void request<{ last_attempt: { status: string; message: string | null } | null }>('/exchange-rates/feed-status')
      .then((result) => {
        if (active) setFailure(result.last_attempt?.status === 'FAILED'
          ? result.last_attempt.message ?? 'Exchange-rate update failed' : null);
      }).catch(() => { /* Stored rates remain available independently. */ });
    return () => { active = false; };
  }, []);
  return failure ? <p role="alert">{failure}. The last stored rate remains available.</p> : null;
}
