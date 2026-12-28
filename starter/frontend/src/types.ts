export interface User {
  id: number;
  username: string;
  display_name?: string;
  role?: string;
  personal_balance_cents?: number;
  [key: string]: unknown;
}

export interface Instrument {
  id: number;
  code?: string;
  name?: string;
  category?: string | { code?: string; name?: string } | null;
  hourly_price_cents?: number;
  current_hourly_price_cents?: number;
  [key: string]: unknown;
}

export interface Booking {
  id: number;
  status: string;
  instrument_id?: number;
  user_id?: number;
  start_at?: string;
  end_at?: string;
  price_cents?: number | null;
  refunded_cents?: number | null;
  created_at?: string;
  [key: string]: unknown;
}
