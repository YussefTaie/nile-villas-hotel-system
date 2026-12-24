import { useState } from 'react';
import { matchPath, useLocation, useNavigate } from 'react-router-dom';
import { appRoutes, featureRoutes } from '../routes/routeConfig';
import { useOptionalAuth } from '../../features/auth/application/AuthContext';
import { Button } from '../../shared/ui/Button';
import { Icon } from '../../shared/ui/Icon';

export function TopBar({ operatorName, onLogout }: { operatorName?: string | null; onLogout?: () => Promise<void> | void }) {
  const { pathname } = useLocation();
  const navigate = useNavigate();
  const auth = useOptionalAuth();
  const [loggingOut, setLoggingOut] = useState(false);

  const current = [...appRoutes, ...featureRoutes].find((route) => matchPath({ path: route.path, end: true }, pathname));
  const title = current ? ('label' in current ? current.label : current.title) : 'Nile Villas';
  const operator = operatorName !== undefined ? operatorName : auth?.operator ?? null;
  const logoutHandler = onLogout ?? auth?.logout;

  async function handleLogout() {
    if (!logoutHandler) return;
    setLoggingOut(true);
    try {
      await logoutHandler();
      navigate('/login', { replace: true });
    } finally {
      setLoggingOut(false);
    }
  }

  return (
    <header className="top-bar">
      <div className="top-bar__title-group">
        <span className="top-bar__context">Nile Villas</span>
        <span className="top-bar__separator" aria-hidden="true">•</span>
        <span className="top-bar__page">{title}</span>
      </div>
      {operator && (
        <div className="top-bar__account">
          <span className="top-bar__operator">
            <Icon name="person" />
            <span>{operator}</span>
          </span>
          {logoutHandler && (
            <Button
              variant="quiet"
              className="top-bar__logout"
              onClick={() => void handleLogout()}
              disabled={loggingOut}
            >
              <Icon name="logout" />
              <span>{loggingOut ? 'Signing out…' : 'Log out'}</span>
            </Button>
          )}
        </div>
      )}
    </header>
  );
}
