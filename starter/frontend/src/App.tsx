import { Navigate, Route, Routes } from 'react-router-dom';
import { ProtectedRoute } from './components/ProtectedRoute';
import { BookingsPage } from './pages/BookingsPage';
import { InstrumentDetailPage } from './pages/InstrumentDetailPage';
import { InstrumentsPage } from './pages/InstrumentsPage';
import { LoginPage } from './pages/LoginPage';

export function App() {
  return (
    <Routes>
      <Route path="/" element={<Navigate to="/instruments" replace />} />
      <Route path="/login" element={<LoginPage />} />
      <Route element={<ProtectedRoute />}>
        <Route path="/instruments" element={<InstrumentsPage />} />
        <Route path="/instruments/:id" element={<InstrumentDetailPage />} />
        <Route path="/bookings" element={<BookingsPage />} />
      </Route>
      <Route path="*" element={<Navigate to="/instruments" replace />} />
    </Routes>
  );
}
