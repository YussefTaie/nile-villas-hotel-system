import { useEffect, useState } from 'react';
import { API_BASE_URL } from '../shared/api/config';
import { setReportingTimezone } from '../shared/date/reportingDate';
import { ErrorState, LoadingState } from '../shared/ui/AsyncState';
import { Button } from '../shared/ui/Button';
import { AuthProvider } from '../features/auth/application/AuthContext';
import { AppRoutes } from './routes/AppRoutes';

export default function App() {
  const [ready, setReady] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [attempt, setAttempt] = useState(0);
  const [degraded, setDegraded] = useState<string | null>(null);
  useEffect(() => {
    let active = true;
    setError(null);
    async function checkHealth() {
      try {
        const response = await fetch(`${API_BASE_URL}/health`);
        if (!response.ok && response.status !== 503) throw new Error('Unable to check application status.');
        const health: { timezone: string; status: string; schema_revision: string | null; expected_revision: string } = await response.json();
        if (!active) return;
        setReportingTimezone(health.timezone);
        setDegraded(health.status === 'healthy' ? null :
          `Database revision ${health.schema_revision ?? 'unavailable'}; expected ${health.expected_revision}. Check PostgreSQL and run alembic upgrade head.`);
        setReady(true);
      } catch (failure: unknown) {
        if (active) setError(failure instanceof Error ? failure.message : 'Unable to load application settings.');
      }
    }
    void checkHealth();
    const timer = window.setInterval(() => void checkHealth(), 15000);
    return () => { active = false; window.clearInterval(timer); };
  }, [attempt]);
  if (error && !ready) return <ErrorState message={error} action={<Button onClick={() => setAttempt((value) => value + 1)}>Try again</Button>} />;
  if (!ready) return <LoadingState label="Loading reporting settings…" />;
  return (
    <AuthProvider>
      <AppRoutes degraded={degraded} />
    </AuthProvider>
  );
}
