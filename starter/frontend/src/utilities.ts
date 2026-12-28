import type { Booking, Instrument } from './types';

export function toNumber(value: unknown): number | undefined {
  if (typeof value === 'number') return Number.isFinite(value) ? value : undefined;
  if (typeof value === 'string' && value.trim() !== '') {
    const parsed = Number(value);
    return Number.isFinite(parsed) ? parsed : undefined;
  }
  return undefined;
}

export function toText(value: unknown): string | undefined {
  return typeof value === 'string' && value.trim() !== '' ? value : undefined;
}

export function errorMessage(error: unknown): string {
  if (error instanceof Error && error.message !== '') return error.message;
  if (typeof error === 'string' && error !== '') return error;
  return '操作失败，请稍后重试';
}

export function categoryText(category: unknown): string {
  if (typeof category === 'string') return category;
  if (category && typeof category === 'object') {
    const value = category as Record<string, unknown>;
    return toText(value.name) ?? toText(value.code) ?? '';
  }
  return '';
}

export function instrumentCode(inst: Instrument): string {
  return toText(inst.code) ?? toText(inst.instrument_code) ?? toText(inst.instrumentCode) ?? `#${inst.id}`;
}

export function instrumentName(inst: Instrument): string {
  return toText(inst.name) ?? toText(inst.title) ?? instrumentCode(inst);
}

export function instrumentCategory(inst: Instrument): string {
  return categoryText(inst.category);
}

export function instrumentHourlyPrice(inst: Instrument): number | undefined {
  return toNumber(inst.hourly_price_cents) ?? toNumber(inst.current_hourly_price_cents) ?? toNumber(inst.hourly_price);
}

export function listFrom<T>(data: unknown, keys: string[] = []): T[] {
  if (Array.isArray(data)) return data as T[];
  if (data && typeof data === 'object') {
    for (const key of keys) {
      const value = (data as Record<string, unknown>)[key];
      if (Array.isArray(value)) return value as T[];
    }
  }
  return [];
}

export function formatUtc(value: string | null | undefined): string {
  if (!value) return '—';
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  const pad = (part: number) => String(part).padStart(2, '0');
  return `${date.getUTCFullYear()}-${pad(date.getUTCMonth() + 1)}-${pad(date.getUTCDate())} ${pad(date.getUTCHours())}:${pad(
    date.getUTCMinutes(),
  )}:${pad(date.getUTCSeconds())} UTC`;
}

export function bookingStatusLabel(status: string): string {
  switch (status) {
    case 'active':
      return '生效中';
    case 'cancelled':
      return '已取消';
    default:
      return status || '未知';
  }
}

export function bookingPriceCents(booking: Booking): number {
  return typeof booking.price_cents === 'number' ? booking.price_cents : 0;
}
