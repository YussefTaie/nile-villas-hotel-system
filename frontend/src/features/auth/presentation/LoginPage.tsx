import { useState, type FormEvent } from 'react';
import { Navigate, useLocation, useNavigate } from 'react-router-dom';
import { ApiError } from '../../../shared/api/ApiError';
import { Button } from '../../../shared/ui/Button';
import { Card } from '../../../shared/ui/Card';
import { InputField } from '../../../shared/ui/Field';
import { Icon } from '../../../shared/ui/Icon';
import { useAuth } from '../application/AuthContext';
import './login.css';

interface LocationState {
  from?: { pathname?: string; search?: string; hash?: string };
}

export function LoginPage() {
  const { status, login } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const state = (location.state as LocationState | null) ?? null;
  const destination = state?.from?.pathname
    ? `${state.from.pathname}${state.from.search ?? ''}${state.from.hash ?? ''}`
    : '/dashboard';

  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  if (status === 'authenticated') {
    return <Navigate to={destination} replace />;
  }

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError(null);
    if (!username.trim() || !password) {
      setError('Enter your username and password.');
      return;
    }
    setSubmitting(true);
    try {
      await login(username.trim(), password);
      navigate(destination, { replace: true });
    } catch (failure: unknown) {
      if (failure instanceof ApiError) {
        setError(failure.message);
      } else {
        setError('Unable to sign in. Please try again.');
      }
      setPassword('');
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <main className="login-page">
      <Card className="login-card">
        <div className="login-card__header">
          <span className="login-card__brand">Nile Villas</span>
          <h1 className="login-card__title">Operator sign in</h1>
          <p className="login-card__subtitle">Sign in to access billing, invoices, and reporting.</p>
        </div>
        <form className="login-form" onSubmit={(event) => void handleSubmit(event)} noValidate>
          {error && (
            <div className="ui-alert ui-alert--warning" role="alert">
              {error}
            </div>
          )}
          <InputField
            label="Username"
            name="username"
            autoComplete="username"
            value={username}
            onChange={(event) => setUsername(event.target.value)}
            disabled={submitting}
            required
          />
          <InputField
            label="Password"
            name="password"
            type="password"
            autoComplete="current-password"
            value={password}
            onChange={(event) => setPassword(event.target.value)}
            disabled={submitting}
            required
          />
          <Button type="submit" variant="primary" fullWidth disabled={submitting}>
            <Icon name="login" />
            {submitting ? 'Signing in…' : 'Sign in'}
          </Button>
        </form>
      </Card>
    </main>
  );
}
