import { useState } from 'react';
import { NavLink, Outlet, useNavigate } from 'react-router-dom';
import { useAuth } from '../auth';
import { errorMessage } from '../utilities';
import { ErrorAlert } from './ErrorAlert';

function navClass({ isActive }: { isActive: boolean }): string {
  return isActive ? 'nav-link nav-link-active' : 'nav-link';
}

export function Layout() {
  const { user, logout } = useAuth();
  const navigate = useNavigate();
  const [error, setError] = useState<string | null>(null);
  const [loggingOut, setLoggingOut] = useState(false);

  async function handleLogout() {
    setError(null);
    setLoggingOut(true);
    try {
      await logout();
      navigate('/login', { replace: true });
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setLoggingOut(false);
    }
  }

  const displayName = user?.display_name || user?.username || '';

  return (
    <div className="app-shell">
      <header className="topbar">
        <div className="brand">LabSlot</div>
        <nav className="nav" aria-label="主导航">
          <NavLink to="/instruments" className={navClass}>
            仪器列表
          </NavLink>
          <NavLink to="/bookings" className={navClass}>
            我的预约
          </NavLink>
        </nav>
        <div className="userbox">
          <span className="user-name">{displayName}</span>
          <button
            type="button"
            className="btn btn-secondary btn-small"
            onClick={() => void handleLogout()}
            disabled={loggingOut}
          >
            退出登录
          </button>
        </div>
      </header>
      {error && (
        <div className="container">
          <ErrorAlert message={error} />
        </div>
      )}
      <main className="container">
        <Outlet />
      </main>
    </div>
  );
}
