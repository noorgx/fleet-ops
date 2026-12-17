#!/usr/bin/env bash
# Region failover drill under load. Region A is killed hard (power-off, no graceful shutdown), then the
# failover runbook runs. Prints the timeline; scripts/drill_report.py turns the logs into RTO and RPO.
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p results/drill
MSYS_NO_PATHCONV=1 docker run --rm --network fleet_backbone -v "$(cygpath -m "$PWD/load" 2>/dev/null || echo "$PWD/load"):/load" \
  -v "$(cygpath -m "$PWD/results/drill" 2>/dev/null || echo "$PWD/results/drill"):/out" -e DURATION=150s \
  grafana/k6 run --quiet --out csv=/out/reads.csv.gz --summary-export /out/reads-summary.json /load/steady.js > results/drill/k6.log 2>&1 &
python scripts/writer.py 150 20 results/drill/writes.csv > results/drill/writer.log 2>&1 &
sleep 40
echo "kill_region_a $(date +%s.%N)" | tee results/drill/timeline.txt
docker kill fleet-a-gw-1 fleet-a-app1-1 fleet-a-app2-1 fleet-a-app3-1 fleet-a-db-1 >/dev/null
sleep 5   # detection: HostDown fires after 15 s; an operator or automation starts the runbook
echo "runbook_start $(date +%s.%N)" | tee -a results/drill/timeline.txt
docker compose exec -T ctl ansible-playbook failover.yml > results/drill/failover.log 2>&1
echo "runbook_done $(date +%s.%N)" | tee -a results/drill/timeline.txt
wait
echo "load_done $(date +%s.%N)" | tee -a results/drill/timeline.txt
