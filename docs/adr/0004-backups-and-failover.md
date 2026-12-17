# 0004. Encrypted backups with weekly restore drills; health-checked regional failover

Date: 2026-12-17. Status: accepted.

## Backups
- Nightly `pg_dump` streamed into restic (encrypted, deduplicated) in S3 in the other region; retention 7 daily, 4 weekly, 6 monthly. In AWS the bucket has versioning and Object Lock.
- Weekly restore drill restores the latest snapshot into a scratch database and compares row counts with production; the result is a metric, and a mismatch pages.
- The repository is created once by Ansible. A check-then-init in the nightly script hung because restic retries a missing bucket for about 15 minutes.

## Failover
- Global entry with health checks (Traefik failover in the lab, Route 53 failover records in AWS) sends traffic to region B as soon as region A's gateway fails.
- Promotion of region B's database is a runbook (Ansible play), started by a person or automation after HostDown pages; not automatic, so a network split cannot create two primaries.
- Edge timeouts: 1 s dial, 10 s response header, retry 3. With Traefik's default 30 s dial timeout, requests sent in the first seconds of the outage hung and failed 30 s later (drill 1: 480 failed reads; drill 2: 10).
