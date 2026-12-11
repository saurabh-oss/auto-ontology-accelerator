-- The decision ledger's tables, for AOA_LEDGER_STORE=postgres.
--
-- Run as the database's owner (not as the gateway), with psql variable
-- `role` naming the gateway's login role:
--     psql -d aoa_ledger -v role=aoa_ledger -f ledger_schema.sql
-- ledger_init.sh does this for the stack's own Postgres. Idempotent.
--
-- The gateway may only read and append. It cannot update, delete or truncate,
-- so what was proposed, ruled and carried out stays as it was written.

CREATE TABLE IF NOT EXISTS decision_events (
    id          bigserial   PRIMARY KEY,
    recorded_at timestamptz NOT NULL DEFAULT now(),
    event       jsonb       NOT NULL
);

-- The key the ledger's target fingerprints are made with. One row, written once.
CREATE TABLE IF NOT EXISTS ledger_secret (
    id      smallint PRIMARY KEY DEFAULT 1 CHECK (id = 1),
    key_hex text     NOT NULL
);

-- Call budgets shared by every gateway: one row per charge. Not part of the
-- record: old rows are pruned, the one table the gateway may delete from.
CREATE TABLE IF NOT EXISTS budget_charges (
    id        bigserial   PRIMARY KEY,
    meter     text        NOT NULL,
    identity  text        NOT NULL,
    at        timestamptz NOT NULL DEFAULT now(),
    calls     integer     NOT NULL,
    questions integer     NOT NULL
);
CREATE INDEX IF NOT EXISTS budget_charges_window ON budget_charges (meter, identity, at);

REVOKE ALL ON decision_events, ledger_secret, budget_charges FROM PUBLIC;
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
REVOKE ALL ON decision_events, ledger_secret, budget_charges FROM :"role";
GRANT USAGE ON SCHEMA public TO :"role";
GRANT SELECT, INSERT ON decision_events, ledger_secret TO :"role";
GRANT USAGE ON SEQUENCE decision_events_id_seq TO :"role";
GRANT SELECT, INSERT, DELETE ON budget_charges TO :"role";
GRANT USAGE ON SEQUENCE budget_charges_id_seq TO :"role";
