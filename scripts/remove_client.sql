-- Removes everything LocalOps holds about one client. Take a backup first, because this cannot be undone.
--   docker compose exec -T db psql -U localops -d localops -v client=G2 < scripts/remove_client.sql
-- Only the owner of the tables can run it, because it switches the protection of the history off for a moment.
-- Kept on purpose: the cost ledger and the audit trail, which hold the client's ID but no text.
\set ON_ERROR_STOP on
SELECT count(*) = 1 AS found FROM clients WHERE client_id = :'client' \gset
\if :found
\else
  \echo There is no client :client
  \quit
\endif

BEGIN;
CREATE TEMP TABLE gone ON COMMIT DROP AS
  SELECT DISTINCT listing_id FROM listing_matches WHERE client_id = :'client';

ALTER TABLE work_item_versions DISABLE TRIGGER keep_history;
ALTER TABLE work_item_events DISABLE TRIGGER keep_history;
DELETE FROM work_items WHERE client_id = :'client'; -- with their versions, events and publish jobs
ALTER TABLE work_item_versions ENABLE TRIGGER keep_history;
ALTER TABLE work_item_events ENABLE TRIGGER keep_history;

DELETE FROM workflow_runs WHERE client_id = :'client'; -- with every result of those runs
DELETE FROM reviews WHERE listing_id IN (SELECT listing_id FROM gone);
DELETE FROM listings WHERE listing_id IN (SELECT listing_id FROM gone);
DELETE FROM offers WHERE client_id = :'client';
DELETE FROM locations WHERE client_id = :'client';
DELETE FROM user_clients WHERE client_id = :'client';
DELETE FROM clients WHERE client_id = :'client';
DELETE FROM analysis_cache; -- saved readings do not say whose they are. New readings cost about $0.0002 each
COMMIT;
