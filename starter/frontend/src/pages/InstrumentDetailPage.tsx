import { useEffect, useState, type FormEvent } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import { api } from '../api';
import { ErrorAlert } from '../components/ErrorAlert';
import type { Instrument } from '../types';
import {
  errorMessage,
  instrumentCategory,
  instrumentCode,
  instrumentHourlyPrice,
  instrumentName,
} from '../utilities';

export function InstrumentDetailPage() {
  const params = useParams<{ id: string }>();
  const instrumentParam = params.id ?? '';
  const navigate = useNavigate();
  const [instrument, setInstrument] = useState<Instrument | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [startAt, setStartAt] = useState('');
  const [endAt, setEndAt] = useState('');
  const [submitting, setSubmitting] = useState(false);

  useEffect(() => {
    let alive = true;
    setLoading(true);
    setError(null);
    setInstrument(null);
    setStartAt('');
    setEndAt('');
    void (async () => {
      try {
        const data = await api<Instrument>(`/api/instruments/${encodeURIComponent(instrumentParam)}`);
        if (alive) setInstrument(data);
      } catch (err) {
        if (alive) setError(errorMessage(err));
      } finally {
        if (alive) setLoading(false);
      }
    })();
    return () => {
      alive = false;
    };
  }, [instrumentParam]);

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!instrument) return;
    setError(null);
    const start = startAt.trim();
    const end = endAt.trim();
    if (start === '' || end === '') {
      setError('请填写开始时间和结束时间（UTC）');
      return;
    }
    setSubmitting(true);
    try {
      await api<unknown>('/api/bookings', {
        method: 'POST',
        json: { instrument_id: Number(instrument.id), start_at: start, end_at: end },
      });
      navigate('/bookings');
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setSubmitting(false);
    }
  }

  if (loading) {
    return (
      <section>
        <header className="page-head">
          <h1>仪器详情</h1>
        </header>
        <p className="page-state" role="status">
          加载中…
        </p>
      </section>
    );
  }

  if (!instrument) {
    return (
      <section>
        <header className="page-head">
          <h1>仪器详情</h1>
        </header>
        <ErrorAlert message={error ?? '仪器不存在'} />
        <p>
          <Link to="/instruments">← 返回仪器列表</Link>
        </p>
      </section>
    );
  }

  const hourlyPrice = instrumentHourlyPrice(instrument);

  return (
    <section aria-labelledby="instrument-title">
      <p className="breadcrumb">
        <Link to="/instruments">← 返回仪器列表</Link>
      </p>
      <header className="page-head">
        <h1 id="instrument-title">{instrumentName(instrument)}</h1>
        <p className="meta">
          编码：{instrumentCode(instrument)} · 类别：{instrumentCategory(instrument) || '—'}
        </p>
        <p className="price-line">
          当前小时价格：
          <span className="price" data-testid="instrument-price">
            {hourlyPrice !== undefined ? `${hourlyPrice} 分` : '暂未定价'}
          </span>
        </p>
      </header>

      <ErrorAlert message={error} />

      <form className="card booking-form" onSubmit={(event) => void handleSubmit(event)} noValidate aria-label="预约表单">
        <h2>预约信息</h2>
        <p className="hint">开始与结束时间须为同一 UTC 自然日，格式 YYYY-MM-DDTHH:MM:SSZ。</p>
        <div className="form-grid">
          <div className="field">
            <label htmlFor="booking-start">开始时间（UTC）</label>
            <input
              id="booking-start"
              data-testid="booking-start"
              type="text"
              value={startAt}
              onChange={(event) => setStartAt(event.target.value)}

              spellCheck={false}
              autoComplete="off"
            />
          </div>
          <div className="field">
            <label htmlFor="booking-end">结束时间（UTC）</label>
            <input
              id="booking-end"
              data-testid="booking-end"
              type="text"
              value={endAt}
              onChange={(event) => setEndAt(event.target.value)}

              spellCheck={false}
              autoComplete="off"
            />
          </div>
        </div>
        <div className="actions">
          <button
            type="submit"
            className="btn btn-primary"
            data-testid="booking-submit"
            disabled={submitting}
          >
            提交预约
          </button>
        </div>
      </form>
    </section>
  );
}
