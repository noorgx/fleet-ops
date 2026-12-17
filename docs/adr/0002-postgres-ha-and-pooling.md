# 0002. PostgreSQL: streaming standby in the second region, PgBouncer in session mode

Date: 2026-12-17. Status: accepted.

## Decision
- Primary in region A; hot standby in region B cloned with `pg_basebackup` and fed through a replication slot. The standby serves read-only traffic (read replica) and is promoted with `pg_promote()` by the failover runbook.
- Replication is asynchronous: a synchronous standby across regions would add the inter-region round trip to every commit. The drill measured the cost of that choice: 0 acknowledged writes lost.
- PgBouncer on each database host in **session** mode; Miniflux limited to 10 connections per host.

## Why session mode
Transaction mode broke the app under load: Miniflux's driver (lib/pq) sends parse and execute as separate round trips, which can land on different server connections. Users saw wrong answers (401 "invalid password", 404 "user not found") and 500s: 10.7% of requests in the first test. Session mode: 0 failures in the same test.

## Consequences
- Pool sizes must add up: 4 app hosts x 10 connections fit a pool of 60 with room for ops tools.
- Failback is manual: rebuild region A's database as a standby of B (re-clone), then switch back in a quiet window.
