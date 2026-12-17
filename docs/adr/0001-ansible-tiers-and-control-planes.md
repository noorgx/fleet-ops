# 0001. Ansible in ordered tiers, one control plane per environment class

Date: 2026-12-17. Status: accepted.

## Decision
- One `site.yml` with tiers in a fixed order: exporters, database (primary, then standby), messaging (empty slot for this app), app (`serial: 1`), gateway, observability, ops. A tier starts only when the one before it passed on every host.
- Inventories for `prod`, `staging` (same topology, smaller sizes) and `testing` (one region, one host per role).
- Separate control nodes for prod and non-prod: only the prod control node holds the prod SSH key.

## Why
- Order matters: exporters first so every later step is observable; the database before the app that migrates it; the gateway after its backends exist.
- `serial: 1` on the app tier stopped the first broken rollout (an extension owned by the wrong role) at one host.

## Consequences
- Full provisioning from empty hosts: 624 s for 9 hosts. A repeat run changes nothing (checked after each fix).
