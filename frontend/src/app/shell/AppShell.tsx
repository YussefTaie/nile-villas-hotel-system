import { Outlet } from 'react-router-dom';
import { Sidebar } from './Sidebar';
import { TopBar } from './TopBar';
import './shell.css';

export function AppShell({
  degraded,
  operatorName,
  onLogout,
}: {
  degraded: string | null;
  operatorName?: string | null;
  onLogout?: () => Promise<void> | void;
}) {
  return (
    <div className="app-shell">
      <Sidebar />
      <div className="app-shell__main">
        <TopBar operatorName={operatorName} onLogout={onLogout} />
        <main className="app-shell__content">
          <div className="app-shell__notice-slot">
            {degraded && <div className="ui-alert ui-alert--warning" role="status">{degraded}</div>}
          </div>
          <Outlet />
        </main>
      </div>
    </div>
  );
}
