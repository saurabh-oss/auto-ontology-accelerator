-- ============================================================================
-- SELECT-only role that Auto Ontology uses to reach the synthetic warehouse.
-- The sidecar reads metadata and data; it must never be able to write.
-- psql variables: db, reader, reader_pw
-- ============================================================================
\set ON_ERROR_STOP on

SELECT format('CREATE ROLE %I LOGIN', :'reader')
WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = :'reader') \gexec

ALTER ROLE :"reader" WITH LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE PASSWORD :'reader_pw';
ALTER ROLE :"reader" SET default_transaction_read_only = on;

REVOKE ALL ON DATABASE :"db" FROM PUBLIC;
GRANT CONNECT ON DATABASE :"db" TO :"reader";

REVOKE ALL ON SCHEMA public FROM PUBLIC;
GRANT USAGE ON SCHEMA mktg_gold, hr_gold TO :"reader";
GRANT SELECT ON ALL TABLES IN SCHEMA mktg_gold, hr_gold TO :"reader";
ALTER DEFAULT PRIVILEGES IN SCHEMA mktg_gold, hr_gold GRANT SELECT ON TABLES TO :"reader";
