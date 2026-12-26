-- Removes everything LocalOps holds about one client. Take a backup first, because this cannot be undone.
--   docker compose exec -T db psql -U localops -d localops -v client=G2 < scripts/remove_client.sql
-- Only the owner of the tables can run it, because it switches the protection of the history off for a moment.
-- Kept on purpose: the audit trail and the records of AI calls, Google calls and assistants. They hold IDs but no text.
\set ON_ERROR_STOP on
SELECT count(*) = 1 AS found FROM clients WHERE client_id = :'client' \gset
\if :found
\else
  \echo There is no client :client
  \quit
\endif
SELECT count(*) > 0 AS connected FROM google_connections WHERE client_id = :'client' \gset
\if :connected
  \echo Disconnect :client from Google in the web app first. That also ends the access at Google, which this cannot do.
  \quit
\endif

BEGIN;
CREATE TEMP TABLE gone ON COMMIT DROP AS
  SELECT listing_id FROM listing_matches WHERE client_id = :'client'
  UNION SELECT l.listing_id FROM listings l JOIN google_locations g ON g.id = l.google_location_id
    WHERE g.client_id = :'client';

ALTER TABLE work_item_versions DISABLE TRIGGER keep_history;
ALTER TABLE work_item_events DISABLE TRIGGER keep_history;
ALTER TABLE publish_attempts DISABLE TRIGGER keep_history;
DELETE FROM work_items WHERE client_id = :'client'; -- with their versions, events, confirmations and publish jobs
ALTER TABLE work_item_versions ENABLE TRIGGER keep_history;
ALTER TABLE work_item_events ENABLE TRIGGER keep_history;
ALTER TABLE publish_attempts ENABLE TRIGGER keep_history;

DELETE FROM workflow_runs WHERE client_id = :'client'; -- with every result of those runs
DELETE FROM reviews WHERE listing_id IN (SELECT listing_id FROM gone);
DELETE FROM listings WHERE listing_id IN (SELECT listing_id FROM gone);
DELETE FROM google_locations WHERE client_id = :'client'; -- with their figures
DELETE FROM offers WHERE client_id = :'client';
DELETE FROM locations WHERE client_id = :'client';
DELETE FROM user_clients WHERE client_id = :'client';
-- An access token needs at least one client, so a token for this one alone is ended.
UPDATE access_tokens SET revoked_at = coalesce(revoked_at, now()) WHERE client_ids = ARRAY[:'client'];
UPDATE access_tokens SET client_ids = array_remove(client_ids, :'client') WHERE cardinality(client_ids) > 1;
DELETE FROM analysis_cache; -- saved readings do not all say whose they are. New ones cost about $0.0002 each
DELETE FROM clients WHERE client_id = :'client';
COMMIT;
