import { useCallback, useEffect, useState, type ChangeEvent, type FormEvent } from 'react';
import { Link } from 'react-router-dom';
import { api } from '../api';
import { ErrorAlert } from '../components/ErrorAlert';
import type { Instrument } from '../types';
import {
  errorMessage,
  instrumentCategory,
  instrumentCode,
  instrumentHourlyPrice,
  instrumentName,
  listFrom,
} from '../utilities';

interface Filters {
  category: string;
  minPrice: string;
  maxPrice: string;
}

const EMPTY_FILTERS: Filters = { category: '', minPrice: '', maxPrice: '' };

function buildQuery(filters: Filters): string {
  const params = new URLSearchParams();
  if (filters.category.trim() !== '') params.set('category', filters.category.trim());
  if (filters.minPrice.trim() !== '') params.set('min_price_cents', filters.minPrice.trim());
  if (filters.maxPrice.trim() !== '') params.set('max_price_cents', filters.maxPrice.trim());
  const query = params.toString();
  return query === '' ? '' : `?${query}`;
}

export function InstrumentsPage() {
  const [form, setForm] = useState<Filters>(EMPTY_FILTERS);
  const [instruments, setInstruments] = useState<Instrument[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async (filters: Filters) => {
    setLoading(true);
    setError(null);
    try {
      const data = await api<unknown>(`/api/instruments${buildQuery(filters)}`);
      const list = listFrom<Instrument>(data, ['instruments', 'items']).filter((item) => item && item.id != null);
      list.sort((a, b) => Number(a.id) - Number(b.id));
      setInstruments(list);
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load(EMPTY_FILTERS);
  }, [load]);

  function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    void load({ ...form });
  }

  function update(key: keyof Filters) {
    return (event: ChangeEvent<HTMLInputElement>) => {
      const value = event.target.value;
      setForm((prev) => ({ ...prev, [key]: value }));
    };
  }

  return (
    <section aria-labelledby="instruments-title">
      <header className="page-head">
        <h1 id="instruments-title">仪器列表</h1>
        <p className="muted">按类别与小时价格筛选可预约仪器。</p>
      </header>

      <ErrorAlert message={error} />

      <form className="card filter-form" onSubmit={handleSubmit} aria-label="仪器筛选">
        <div className="form-grid">
          <div className="field">
            <label htmlFor="filter-category">类别</label>
            <input
              id="filter-category"
              data-testid="filter-category"
              type="text"
              value={form.category}
              onChange={update('category')}

            />
          </div>
          <div className="field">
            <label htmlFor="filter-min-price">最低价</label>
            <input
              id="filter-min-price"
              data-testid="filter-min-price"
              type="text"
              inputMode="numeric"
              value={form.minPrice}
              onChange={update('minPrice')}

            />
          </div>
          <div className="field">
            <label htmlFor="filter-max-price">最高价</label>
            <input
              id="filter-max-price"
              data-testid="filter-max-price"
              type="text"
              inputMode="numeric"
              value={form.maxPrice}
              onChange={update('maxPrice')}

            />
          </div>
        </div>
        <div className="actions">
          <button type="submit" className="btn btn-primary" data-testid="filter-submit">
            筛选
          </button>
        </div>
      </form>

      {loading ? (
        <p className="page-state" role="status">
          加载中…
        </p>
      ) : instruments.length === 0 ? (
        <p className="empty-state">没有符合条件的仪器。</p>
      ) : (
        <div className="card-grid">
          {instruments.map((instrument) => {
            const code = instrumentCode(instrument);
            const hourlyPrice = instrumentHourlyPrice(instrument);
            return (
              <article
                key={instrument.id}
                className="card instrument-card"
                data-testid="instrument-card"
                data-instrument-code={code}
              >
                <h2 className="card-title">{instrumentName(instrument)}</h2>
                <p className="meta">编码：{code}</p>
                <p className="meta">类别：{instrumentCategory(instrument) || '—'}</p>
                <p className="price-line">
                  <span className="price" data-testid="instrument-price">
                    {hourlyPrice !== undefined ? `${hourlyPrice} 分` : '暂未定价'}
                  </span>
                  <span className="muted"> / 小时</span>
                </p>
                <Link className="btn btn-primary" to={`/instruments/${instrument.id}`}>
                  查看详情
                </Link>
              </article>
            );
          })}
        </div>
      )}
    </section>
  );
}
