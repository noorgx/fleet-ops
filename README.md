# Linux fleet ops: deploys, monitoring and disaster recovery

Showcase project. A two-region fleet of Ubuntu 24.04 hosts runs Miniflux (open-source, PostgreSQL-backed), managed end to end:

- **Ansible**, in ordered tiers.
- **fleetd**, a Rust control-plane agent: signed webhook deploys, rolling restarts with health gates and rollback, a reconciler and an autoscaler.
- **Monitoring and paging:** Prometheus, Alertmanager, Grafana and Uptime Kuma.
- **Backups:** nightly encrypted restic backups with weekly restore drills.
- **Disaster recovery:** a region failover drill with measured recovery time and data loss.

![Region failover under load](docs/screenshots/03-failover-drill.png)

## Results

| What | Result |
|---|---|
| Region A killed hard under load (100 reads/s + 20 writes/s) | **10 of 14,959 reads failed**, read outage **2.3 s** |
| Write outage | **7.9 s**: 5 s detection pause + 2.3 s runbook (promote region B) |
| Data loss (RPO) | **0 of 799** acknowledged writes lost (async replication, measured) |
| Rolling deploy under 100 req/s (3 hosts, real package swap) | **0 of 10,000** requests failed; 34.1 s |
| Bad release (broken DB config) under load | caught on the first host, rolled back, paged; **0 of 7,908** failed |
| Webhook security | forged signature 401, replayed delivery ignored, concurrent deploy 409 |
| Autoscaler | spare host started at 100 req/s over 2 hosts (over 40 per host), stopped when load fell; 60 s cooldown |
| Backup / restore drill | backup 1 s; restore into a scratch DB 1.54 s, row counts match (2,001 rows: a small lab DB) |
| Provision 9 empty hosts | **624 s**, 0 failures; repeat runs change nothing |
| Tests | fleetd: 4 unit tests (signatures, gateway file, release env, scaling), clippy clean; Terraform validates |

## What testing found

1. **PgBouncer transaction pooling gave users wrong answers.** In the first deploy test, 10.7% of requests failed: 401 "invalid password", 404 "user not found" and 500s. The cause was Miniflux's driver, which sends parse and execute as separate round trips; in transaction mode they can land on different server connections. Session mode with right-sized pools: 0 failures.
2. **A bad release passed health.** Release settings were written as `Environment=` in a systemd drop-in, but `EnvironmentFile=` in the base unit overrides them. A broken `DATABASE_URL` silently did nothing. Releases now load a second environment file; the rollback test then caught it on the first host.
3. **The first failover drill lost 31.7 s, not 2.** Requests sent in the first seconds after the kill hung on Traefik's default 30 s dial timeout and failed late. With a 1 s dial timeout and retries: 480 failed reads became 10.
4. **The autoscaler scaled up mid-deploy.** A drained host looked like missing capacity ("71 req/s over 1 host"). It now waits for rollouts.
5. **A replication alert could never resolve.** It used a metric this exporter does not publish. It now uses the primary's replication slot state, plus a WAL-bytes-behind alert.
6. **restic hung for 15 minutes on a missing bucket** in a check-then-init step. The repository is now created once by Ansible.
7. **Lab and host details:**
   - Windows line endings broke a backup script (`bash\r`); `.gitattributes` now forces LF.
   - Units get no `$HOME`, so restic needed `CacheDirectory=`.
   - Miniflux's migrations must own the `hstore` extension.
   - Ansible's apt cache check trusted a stale timestamp from the image build.

## How it works

| Tier | What Ansible sets up |
|---|---|
| 1 exporters | node_exporter on every host (systemd, textfile collector for backup metrics) |
| 2 database | PostgreSQL 16 primary (A), streaming standby with a slot (B), PgBouncer, postgres_exporter |
| 3 messaging | empty for this app; the slot keeps tier order the same across stacks |
| 4 app | Miniflux from the pinned `.deb`, one host at a time, health-gated |
| 5 gateway | Traefik per region, file provider (the agent drains hosts by rewriting it) |
| 6 observability | Prometheus (targets from the inventory), 10 alert rules, Alertmanager, Grafana dashboards as code |
| 7 ops | restic backup and restore-drill timers, fleetd |

Environments:
- `inventories/prod`: two regions.
- `staging`: the same layout.
- `testing`: one region, one host per role.

The prod control node is the only place with the prod SSH key.

## Screenshots

<!-- gallery:screenshots:start -->
8 screenshots from local runs (showcase, not client data).

<table>
<tr><td width="50%" valign="top"><a href="docs/screenshots/01-grafana-fleet.png"><img src="docs/screenshots/01-grafana-fleet.png" alt="Grafana (dashboard as code) during the drill: requests by region gateway, 5xx at the edge, CPU by host, replication lag, last backup age, agent actions"></a><br><sub>Grafana (dashboard as code) during the drill: requests by region gateway, 5xx at the edge, CPU by host, replication lag, last backup age, agent actions</sub></td><td width="50%" valign="top"><a href="docs/screenshots/02-uptime-kuma.png"><img src="docs/screenshots/02-uptime-kuma.png" alt="Uptime Kuma right after region A was killed: region A gateway down, region B and the global entry still up"></a><br><sub>Uptime Kuma right after region A was killed: region A gateway down, region B and the global entry still up</sub></td></tr>
<tr><td width="50%" valign="top"><a href="docs/screenshots/03-failover-drill.png"><img src="docs/screenshots/03-failover-drill.png" alt="Region failover under 100 reads/s and 20 writes/s: 10 of 14,959 reads failed, 0 acknowledged writes lost"></a><br><sub>Region failover under 100 reads/s and 20 writes/s: 10 of 14,959 reads failed, 0 acknowledged writes lost</sub></td><td width="50%" valign="top"><a href="docs/screenshots/04-drill-report.png"><img src="docs/screenshots/04-drill-report.png" alt="Drill report data: read outage 2.3 s, write RTO 7.9 s, runbook 2.3 s, 0 of 799 acknowledged writes lost"></a><br><sub>Drill report data: read outage 2.3 s, write RTO 7.9 s, runbook 2.3 s, 0 of 799 acknowledged writes lost</sub></td></tr>
<tr><td width="50%" valign="top"><a href="docs/screenshots/05-ansible-recap.png"><img src="docs/screenshots/05-ansible-recap.png" alt="site.yml on 9 empty hosts across 2 regions: 0 failed, 814 s on this run (624 s in the measured run)"></a><br><sub>site.yml on 9 empty hosts across 2 regions: 0 failed, 814 s on this run (624 s in the measured run)</sub></td><td width="50%" valign="top"><a href="docs/screenshots/06-prometheus-targets.png"><img src="docs/screenshots/06-prometheus-targets.png" alt="Prometheus targets from the inventory; a-app3 is the stopped spare (spare=true), which the AppInstanceDown rule excludes"></a><br><sub>Prometheus targets from the inventory; a-app3 is the stopped spare (spare=true), which the AppInstanceDown rule excludes</sub></td></tr>
<tr><td width="50%" valign="top"><a href="docs/screenshots/07-alert-rules.png"><img src="docs/screenshots/07-alert-rules.png" alt="The 10 alert rules (hosts, apps, gateways, replication, backups, restore drill, disk, 5xx), all inactive on a healthy fleet"></a><br><sub>The 10 alert rules (hosts, apps, gateways, replication, backups, restore drill, disk, 5xx), all inactive on a healthy fleet</sub></td><td width="50%" valign="top"><a href="docs/screenshots/08-rolling-deploy.png"><img src="docs/screenshots/08-rolling-deploy.png" alt="Signed deploy webhook: accepted, a concurrent deploy refused (409), a replayed delivery ignored; 3 hosts upgraded one at a time in 10.3 s"></a><br><sub>Signed deploy webhook: accepted, a concurrent deploy refused (409), a replayed delivery ignored; 3 hosts upgraded one at a time in 10.3 s</sub></td></tr>
</table>
<!-- gallery:screenshots:end -->

## Architecture

<!-- gallery:architecture:start -->
Nine draw.io diagrams; source in `docs/diagrams/architecture.drawio`. Click for full size.

<table>
<tr><td width="33%" valign="top"><a href="docs/diagrams/1-context.png"><img src="docs/diagrams/1-context.png" alt="1. System context"></a><br><sub>1. System context</sub></td><td width="33%" valign="top"><a href="docs/diagrams/2-containers.png"><img src="docs/diagrams/2-containers.png" alt="2. Containers"></a><br><sub>2. Containers</sub></td><td width="33%" valign="top"><a href="docs/diagrams/3-deployment.png"><img src="docs/diagrams/3-deployment.png" alt="3. Deployment"></a><br><sub>3. Deployment</sub></td></tr>
<tr><td width="33%" valign="top"><a href="docs/diagrams/4-data-flow.png"><img src="docs/diagrams/4-data-flow.png" alt="4. Data flow"></a><br><sub>4. Data flow</sub></td><td width="33%" valign="top"><a href="docs/diagrams/5-sequence.png"><img src="docs/diagrams/5-sequence.png" alt="5. Sequence"></a><br><sub>5. Sequence</sub></td><td width="33%" valign="top"><a href="docs/diagrams/6-use-cases.png"><img src="docs/diagrams/6-use-cases.png" alt="6. Use cases"></a><br><sub>6. Use cases</sub></td></tr>
<tr><td width="33%" valign="top"><a href="docs/diagrams/7-modules.png"><img src="docs/diagrams/7-modules.png" alt="7. Modules"></a><br><sub>7. Modules</sub></td><td width="33%" valign="top"><a href="docs/diagrams/8-data-model.png"><img src="docs/diagrams/8-data-model.png" alt="8. Data model"></a><br><sub>8. Data model</sub></td><td width="33%" valign="top"><a href="docs/diagrams/9-state-machines.png"><img src="docs/diagrams/9-state-machines.png" alt="9. State machines"></a><br><sub>9. State machines</sub></td></tr>
</table>
<!-- gallery:architecture:end -->

## Run it

Needs Docker; the hosts are systemd containers.

```bash
cp .env.example .env
ssh-keygen -t ed25519 -N '' -f lab/keys/ops
docker build -f lab/host.Dockerfile -t fleet-host .
docker compose up -d
docker compose exec ctl ansible-playbook site.yml           # about 10 minutes from empty hosts
python scripts/deploy.py 2.3.6                               # signed deploy webhook
bash scripts/drill.sh && python scripts/drill_report.py results/drill   # region failover drill
```

To build the agent: `cd fleetd && cargo build --release`, then copy it to `ansible/files/fleetd`.

Local addresses:
- Grafana: http://localhost:3000
- Prometheus: http://localhost:9090
- Uptime Kuma: http://localhost:3001
- App: http://localhost:8088

## Cloud version

`infra/aws` (Terraform, validates):

- **Regions:** eu-west-1 and eu-central-1, with peered VPCs.
- **Hosts:** gateways in public subnets; everything else private, with SSH only from the VPN or bastion CIDR.
- **Global entry:** Route 53 health checks with failover records.
- **Backups:** an S3 bucket in the standby region with versioning, KMS encryption and Object Lock.

About **USD 440/month** on demand: two r6i.large databases, six t3 app and gateway hosts, an ops host and two NAT gateways. Not applied (needs an AWS account).

## Decisions

<!-- gallery:decisions:start -->
- [0001. Ansible in ordered tiers, one control plane per environment class](docs/adr/0001-ansible-tiers-and-control-planes.md)
- [0002. PostgreSQL: streaming standby in the second region, PgBouncer in session mode](docs/adr/0002-postgres-ha-and-pooling.md)
- [0003. A small Rust agent for deploys, reconcile and autoscale](docs/adr/0003-rust-control-plane-agent.md)
- [0004. Encrypted backups with weekly restore drills; health-checked regional failover](docs/adr/0004-backups-and-failover.md)
<!-- gallery:decisions:end -->

## Limits

- **The lab is one machine.** Regions are Docker networks; a hard `docker kill` stands in for losing a region. Per-host CPU in Grafana shows the whole Docker host, so lines overlap.
- **Promotion is not automatic.** The runbook takes 2.3 s, but someone or something must start it. That is deliberate, to avoid two primaries after a network split. In the drill, a 5 s pause stood in for that decision.
- **Failback is manual:** re-clone region A as a standby of B, then switch back.
- **The database is small** (thousands of rows), so restore time will scale with real data.
- **CI is committed but has not run** (GitHub Actions billing).
