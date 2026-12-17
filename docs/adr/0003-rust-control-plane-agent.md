# 0003. A small Rust agent for deploys, reconcile and autoscale

Date: 2026-12-17. Status: accepted.

## Decision
`fleetd` runs on the ops host of each environment and acts on hosts over SSH:
- Signed deploy webhooks (GitHub-style HMAC-SHA256, constant-time compare), deduplicated by delivery id; 409 while a rollout runs.
- Rolling deploy: drain at the gateway (atomic file rename, Traefik reloads), install, health check, undrain; on failure roll that host back, stop and page.
- Reconciler every 15 s: restarts stopped services and reinstalls the desired release on drifted hosts.
- Autoscaler: starts the spare host above 40 req/s per host, stops it below 15, 60 s cooldown, never during a rollout.

## Options compared
| | fleetd (chosen) | Ansible from CI on every push | Kubernetes |
|---|---|---|---|
| Health-gated, per-host rollback | yes | possible, slow (full play) | yes |
| Runs on plain Ubuntu hosts | yes | yes | needs a cluster |
| Reconcile and autoscale loops | yes | no | yes |

## Found in testing
- Release settings were first written as `Environment=` in a drop-in; systemd lets the base `EnvironmentFile=` override them, so a broken `DATABASE_URL` "deployed" and passed health. Releases now use a second environment file loaded after the base one (unit-tested).
- The autoscaler counted a drained host as missing capacity mid-deploy and started the spare; it now waits for rollouts.
