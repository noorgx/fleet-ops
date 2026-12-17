#!/usr/bin/env bash
# Nightly: logical dump of the app database, encrypted and deduplicated by restic into S3, then retention.
# Writes a Prometheus textfile metric on success so a missed backup pages (BackupStale).
set -euo pipefail
# The repository is created once by Ansible. (A check-then-init here hung: restic retries a missing
# bucket for about 15 minutes instead of failing.)
start=$(date +%s)
sudo -u postgres pg_dump --format=custom --compress=0 miniflux \
  | restic backup --stdin --stdin-filename miniflux.dump --tag nightly --host "$(hostname)"
restic forget --keep-daily 7 --keep-weekly 4 --keep-monthly 6 --prune --tag nightly
end=$(date +%s)
cat > /var/lib/node_exporter/backup.prom.tmp <<PROM
fleet_backup_last_success_timestamp_seconds $end
fleet_backup_duration_seconds $((end - start))
PROM
mv /var/lib/node_exporter/backup.prom.tmp /var/lib/node_exporter/backup.prom
