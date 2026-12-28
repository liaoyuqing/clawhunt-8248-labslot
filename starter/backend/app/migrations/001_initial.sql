CREATE TABLE users (
    id serial PRIMARY KEY,
    username text NOT NULL UNIQUE,
    password_hash text NOT NULL,
    display_name text NOT NULL,
    role text NOT NULL DEFAULT 'user' CHECK (role IN ('user','admin')),
    personal_balance_cents bigint NOT NULL DEFAULT 0 CHECK (personal_balance_cents >= 0)
);

CREATE TABLE teams (
    id serial PRIMARY KEY,
    name text NOT NULL UNIQUE
);

CREATE TABLE team_members (
    user_id int PRIMARY KEY REFERENCES users(id),
    team_id int NOT NULL REFERENCES teams(id),
    role_in_team text NOT NULL DEFAULT 'member' CHECK (role_in_team IN ('leader','member'))
);

CREATE TABLE instruments (
    id serial PRIMARY KEY,
    code text NOT NULL UNIQUE,
    name text NOT NULL,
    category text NOT NULL,
    location text NOT NULL,
    description text NOT NULL DEFAULT '',
    hourly_price_cents int NOT NULL CHECK (hourly_price_cents > 0)
);

CREATE TABLE maintenance_windows (
    id serial PRIMARY KEY,
    instrument_id int NOT NULL REFERENCES instruments(id),
    start_at timestamptz NOT NULL,
    end_at timestamptz NOT NULL,
    reason text,
    created_by int REFERENCES users(id),
    created_at timestamptz NOT NULL DEFAULT now(),
    CHECK (end_at > start_at)
);

CREATE TABLE bookings (
    id serial PRIMARY KEY,
    user_id int NOT NULL REFERENCES users(id),
    instrument_id int NOT NULL REFERENCES instruments(id),
    start_at timestamptz NOT NULL,
    end_at timestamptz NOT NULL,
    status text NOT NULL DEFAULT 'active' CHECK (status IN ('active','cancelled')),
    price_cents bigint NOT NULL CHECK (price_cents >= 0),
    created_at timestamptz NOT NULL DEFAULT now(),
    cancelled_at timestamptz,
    CHECK (end_at > start_at)
);

CREATE INDEX bookings_instrument_active_idx ON bookings (instrument_id, start_at, end_at) WHERE status = 'active';
CREATE INDEX bookings_user_idx ON bookings (user_id, created_at DESC);

CREATE TABLE sessions (
    token text PRIMARY KEY,
    user_id int NOT NULL REFERENCES users(id),
    created_at timestamptz NOT NULL DEFAULT now(),
    expires_at timestamptz NOT NULL
);
