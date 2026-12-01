-- Business data the agent reads (Environment) and the actions it takes.
CREATE EXTENSION IF NOT EXISTS vector;

CREATE TABLE IF NOT EXISTS customers (
  id          text PRIMARY KEY,
  name        text NOT NULL,
  email       text NOT NULL
);

CREATE TABLE IF NOT EXISTS orders (
  id           text PRIMARY KEY,               -- ORD-123456
  customer_id  text NOT NULL REFERENCES customers(id),
  item         text NOT NULL,
  category     text NOT NULL,                  -- electronics, home, clothing
  amount       numeric(12,2) NOT NULL,
  status       text NOT NULL,                  -- delivered, shipped
  delivered_at timestamptz
);

CREATE TABLE IF NOT EXISTS payments (
  id          text PRIMARY KEY,                -- PAY-...
  order_id    text NOT NULL REFERENCES orders(id),
  amount      numeric(12,2) NOT NULL,
  card_last4  text NOT NULL,
  created_at  timestamptz NOT NULL,
  status      text NOT NULL DEFAULT 'captured'
);

CREATE TABLE IF NOT EXISTS refunds (
  id               bigserial PRIMARY KEY,
  order_id         text NOT NULL REFERENCES orders(id),
  payment_id       text NOT NULL REFERENCES payments(id),
  amount           numeric(12,2) NOT NULL,
  reason           text NOT NULL,
  idempotency_key  text NOT NULL UNIQUE,       -- the same key never refunds twice
  approval_id      bigint,
  created_at       timestamptz NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX IF NOT EXISTS refunds_one_per_payment ON refunds(payment_id);

CREATE TABLE IF NOT EXISTS replacements (
  id               bigserial PRIMARY KEY,
  order_id         text NOT NULL REFERENCES orders(id),
  reason           text NOT NULL,
  idempotency_key  text NOT NULL UNIQUE,
  created_at       timestamptz NOT NULL DEFAULT now()
);

-- 1·14 Human intervention: one row per action that waits for a person
CREATE TABLE IF NOT EXISTS approvals (
  id           bigserial PRIMARY KEY,
  thread_id    text NOT NULL,
  customer_id  text NOT NULL,
  action       jsonb NOT NULL,                 -- {"tool": "refund_issue", "args": {...}}
  evidence     text NOT NULL,
  status       text NOT NULL DEFAULT 'pending',-- pending, approved, rejected
  decided_by   text,
  note         text,
  created_at   timestamptz NOT NULL DEFAULT now(),
  decided_at   timestamptz
);

-- 1·11 Memory (long-term): one summary per resolved case, read back on the customer's next case
CREATE TABLE IF NOT EXISTS case_notes (
  id           bigserial PRIMARY KEY,
  thread_id    text NOT NULL,
  customer_id  text NOT NULL,
  summary      text NOT NULL,
  created_at   timestamptz NOT NULL DEFAULT now()
);

-- 1·10 Retrieval: contextualized chunks, embeddings (pgvector) and full text (BM25-style ranking)
CREATE TABLE IF NOT EXISTS policy_chunks (
  id         bigserial PRIMARY KEY,
  doc        text NOT NULL,
  section    text NOT NULL,
  context    text NOT NULL,                    -- Contextual Retrieval: where this chunk sits
  content    text NOT NULL,
  embedding  vector(1024) NOT NULL,
  tsv        tsvector GENERATED ALWAYS AS (to_tsvector('english', context || ' ' || content)) STORED
);
CREATE INDEX IF NOT EXISTS policy_chunks_tsv ON policy_chunks USING gin(tsv);
CREATE INDEX IF NOT EXISTS policy_chunks_vec ON policy_chunks USING hnsw (embedding vector_cosine_ops);
