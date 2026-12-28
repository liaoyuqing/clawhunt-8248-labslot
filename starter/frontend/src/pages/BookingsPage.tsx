import { useCallback, useEffect, useState } from 'react';
import { api } from '../api';
import { ErrorAlert } from '../components/ErrorAlert';
import type { Booking } from '../types';
import {
  bookingPriceCents,
  bookingStatusLabel,
  errorMessage,
  formatUtc,
  listFrom,
} from '../utilities';

export function BookingsPage() {
  const [bookings, setBookings] = useState<Booking[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [cancellingId, setCancellingId] = useState<number | null>(null);
  const [refunds, setRefunds] = useState<Record<number, number>>({});
  const [notice, setNotice] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const data = await api<unknown>('/api/bookings');
      setBookings(listFrom<Booking>(data, ['bookings', 'items']).filter((item) => item && item.id != null));
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  async function cancelBooking(id: number) {
    setError(null);
    setNotice(null);
    setCancellingId(id);
    try {
      const updated = await api<Partial<Booking>>(`/api/bookings/${encodeURIComponent(String(id))}/cancel`, {
        method: 'POST',
      });
      const refund = typeof updated.refunded_cents === 'number' ? updated.refunded_cents : undefined;
      setBookings((prev) =>
        prev.map((booking) =>
          booking.id === id
            ? { ...booking, ...updated, status: updated.status ?? 'cancelled' }
            : booking,
        ),
      );
      if (refund !== undefined) {
        setRefunds((prev) => ({ ...prev, [id]: refund }));
        setNotice(`预约 #${id} 已取消，退款 ${refund} 分。`);
      } else {
        setNotice(`预约 #${id} 已取消。`);
      }
      try {
        const data = await api<unknown>('/api/bookings');
        setBookings(listFrom<Booking>(data, ['bookings', 'items']).filter((item) => item && item.id != null));
      } catch (err) {
        setError(errorMessage(err));
      }
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setCancellingId(null);
    }
  }

  return (
    <section aria-labelledby="bookings-title">
      <header className="page-head">
        <h1 id="bookings-title">我的预约</h1>
        <p className="muted">查看并取消自己的仪器预约。</p>
      </header>

      <ErrorAlert message={error} />
      {notice && (
        <p className="success-alert" role="status">
          {notice}
        </p>
      )}

      {loading ? (
        <p className="page-state" role="status">
          加载中…
        </p>
      ) : bookings.length === 0 ? (
        <p className="empty-state">暂无预约记录。</p>
      ) : (
        <div className="stack">
          {bookings.map((booking) => {
            const price = bookingPriceCents(booking);
            const isCancelled = booking.status === 'cancelled';
            const refundedAmount =
              typeof booking.refunded_cents === 'number'
                ? booking.refunded_cents
                : refunds[booking.id] ?? price;
            return (
              <article
                key={booking.id}
                className="card booking-row"
                data-testid="booking-row"
                data-booking-id={booking.id}
              >
                <header className="row-head">
                  <h2>预约 #{booking.id}</h2>
                  <span className={`status-pill status-${booking.status}`}>
                    {bookingStatusLabel(booking.status)}
                  </span>
                </header>
                <dl className="detail-grid">
                  {booking.start_at && (
                    <div>
                      <dt>开始时间</dt>
                      <dd>{formatUtc(booking.start_at)}</dd>
                    </div>
                  )}
                  {booking.end_at && (
                    <div>
                      <dt>结束时间</dt>
                      <dd>{formatUtc(booking.end_at)}</dd>
                    </div>
                  )}
                  <div>
                    <dt>价格</dt>
                    <dd>{price} 分</dd>
                  </div>
                </dl>
                {isCancelled && (
                  <p className="refund-line">已退款 {refundedAmount} 分</p>
                )}
                {booking.status === 'active' && (
                  <div className="actions">
                    <button
                      type="button"
                      className="btn btn-danger"
                      data-testid={`cancel-booking-${booking.id}`}
                      onClick={() => void cancelBooking(booking.id)}
                      disabled={cancellingId === booking.id}
                    >
                      取消预约
                    </button>
                  </div>
                )}
              </article>
            );
          })}
        </div>
      )}
    </section>
  );
}
