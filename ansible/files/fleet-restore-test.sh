#!/usr/bin/env bash
# Weekly restore drill: latest restic snapshot -> scratch database -> compare row counts with production.
# A backup nobody has restored is not a backup. Writes the result as Prometheus metrics.
set -euo pipefail
export RESTIC_CACHE_DIR=/var/cache/restic
start=$(date +%s.%N)
sudo -u postgres dropdb --if-exists restore_test
sudo -u postgres createdb restore_test
restic dump latest miniflux.dump --tag nightly | sudo -u postgres pg_restore --no-owner --dbname restore_test
end=$(date +%s.%N)
q='SELECT (SELECT count(*) FROM categories) || '"'"','"'"' || (SELECT count(*) FROM users)'
prod=$(sudo -u postgres psql -tAd miniflux -c "$q")
restored=$(sudo -u postgres psql -tAd restore_test -c "$q")
ok=0; [ "$prod" = "$restored" ] && ok=1
secs=$(python3 -c "print(round($end - $start, 2))")
echo "restore took ${secs}s; production=$prod restored=$restored match=$ok"
cat > /var/lib/node_exporter/restore.prom.tmp <<PROM
fleet_restore_test_success $ok
fleet_restore_test_duration_seconds $secs
fleet_restore_test_timestamp_seconds $(date +%s)
PROM
mv /var/lib/node_exporter/restore.prom.tmp /var/lib/node_exporter/restore.prom
sudo -u postgres dropdb restore_test
[ "$ok" = 1 ]
