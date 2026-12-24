# Connection report

Date: 2026-12-24. Result: connected, read-only confirmed, no writes attempted.

The database hostname, username and password are left out of this repository on purpose.

## How the connection was made

| Item | Value |
|---|---|
| Client | `psql` 17 from the official `postgres:17-alpine` image, in throwaway containers |
| Server | PostgreSQL 17.6 on Supabase |
| Encryption | `sslmode=require`; negotiated TLS 1.3 (`TLS_AES_256_GCM_SHA384`) |
| Session settings | `default_transaction_read_only=on`, 60-second statement timeout |
| Password handling | `0600` pgpass file in a temporary directory outside the project, mounted read-only |

`sslmode=require` encrypts traffic but does not verify the server's certificate. A production service should use `verify-full` with the Supabase CA certificate.

## Problem found: the direct host is IPv6 only

The first attempt failed with "Address not available". The direct hostname has no IPv4 address, and Docker's default network on this Mac has no IPv6 route. The Mac itself could reach the host.

The fix was a temporary relay on the Mac, bound to `127.0.0.1`, that forwarded the encrypted bytes unchanged. The session pooler was not needed.

This will come up again: any deployment platform or CI runner without outbound IPv6 will need the session pooler, and Passionfruit has to supply its hostname.

## Permission check

| Check | Result |
|---|---|
| Superuser, create database, create role, replication, bypass RLS | All false |
| Role memberships | None |
| Read-only default | Set on the role itself, as well as by our session |
| Table and view privileges | SELECT on 7 relations; no INSERT, UPDATE, DELETE or TRUNCATE on any of them |
| CREATE on the database or any schema | None |
| Row-level security | Enabled on all 5 base tables, with a read policy that returns every row |

Two leftover privileges come from PostgreSQL defaults. The role has the TEMP privilege on the database, and it can execute one function in `public`, `increment_reaction`. Neither was used.

## What was deliberately not accessed

The database also holds an `answer_key` schema and schemas that appear to belong to other assignments. This role has no access to them. They were not queried, and the definitions of the label views were not read, because those could reveal how the hidden answers are organised.

One catalog query did return the column names of `train_labels` views for other assignments. They are not used or exported here.

## Data handling

- Every statement was a SELECT or a `psql` display command.
- Reviewer names were hashed inside the database query and never displayed. Escalation contacts were masked.
- Review text, listings, offers and client rules were read by Claude Code during this analysis, so that content was processed by Anthropic's API. If the "no external AI services" rule was meant to cover this too, raise it with Passionfruit before the next phase.
- The exports contain schema metadata, aggregates, record IDs and business listing checks. They contain no review text, reviewer names or contacts.
- The temporary password file, working copy and relay were removed at the end of the session.
