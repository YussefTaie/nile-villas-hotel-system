import { useEffect, useState } from 'react';
import { request } from '../shared/api/apiClient';
import { setReportingTimezone } from '../shared/date/reportingDate';
import { ErrorState, LoadingState } from '../shared/ui/AsyncState';
import { Button } from '../shared/ui/Button';
import { AppRoutes } from './routes/AppRoutes';

export default function App() {
  const [ready, setReady] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    let active = true;
    setError(null);
    request<{ timezone: string }>('/settings/reporting').then((settings) => {
      if (!active) return;
      setReportingTimezone(settings.timezone);
      setReady(true);
    }).catch((failure: unknown) => {
      if (active) setError(failure instanceof Error ? failure.message : 'Unable to load reporting settings.');
    });
    return () => { active = false; };
  }, [attempt]);
  if (error) return <ErrorState message={error} action={<Button onClick={() => setAttempt((value) => value + 1)}>Try again</Button>} />;
  if (!ready) return <LoadingState label="Loading reporting settings…" />;
  return <AppRoutes />;
}
