import { Navigate } from 'react-router-dom';
import { useAuth } from '../auth';
import { Layout } from './Layout';

export function ProtectedRoute() {
  const { user, loading } = useAuth();
  if (loading) {
    return (
      <div className="page-state" role="status">
        加载中…
      </div>
    );
  }
  if (!user) return <Navigate to="/login" replace />;
  return <Layout />;
}
