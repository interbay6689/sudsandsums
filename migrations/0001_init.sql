-- Orders and delivery (technical spec, "D1 schema"), plus checkout sessions and rate limits.
CREATE TABLE orders (
  order_id      TEXT PRIMARY KEY,
  provider      TEXT NOT NULL,
  checkout_id   TEXT UNIQUE,
  sku           TEXT NOT NULL,
  email         TEXT NOT NULL,
  amount_cents  INTEGER NOT NULL,
  status        TEXT NOT NULL CHECK (status IN ('paid','refunded')),
  token         TEXT NOT NULL UNIQUE,
  downloads     INTEGER NOT NULL DEFAULT 0,
  created_at    TEXT NOT NULL
);
CREATE INDEX idx_orders_email ON orders(email);

CREATE TABLE webhook_events (
  event_id      TEXT PRIMARY KEY,
  provider      TEXT NOT NULL,
  type          TEXT NOT NULL,
  received_at   TEXT NOT NULL
);

-- Checkout sessions we created; /thank-you polls by checkout_id (a 32-byte random secret).
CREATE TABLE checkouts (
  checkout_id   TEXT PRIMARY KEY,
  provider      TEXT NOT NULL,
  sku           TEXT NOT NULL,
  created_at    TEXT NOT NULL
);

CREATE TABLE kit_outbox (
  id            INTEGER PRIMARY KEY AUTOINCREMENT,
  payload       TEXT NOT NULL,
  attempts      INTEGER NOT NULL DEFAULT 0,
  next_try_at   TEXT NOT NULL,
  last_error    TEXT
);
CREATE INDEX idx_outbox_due ON kit_outbox(next_try_at);

-- Fixed-window counters keyed by route + hashed IP (raw IPs are never stored).
CREATE TABLE rate_limits (
  bucket        TEXT NOT NULL,
  window_start  INTEGER NOT NULL,
  count         INTEGER NOT NULL,
  PRIMARY KEY (bucket, window_start)
);
