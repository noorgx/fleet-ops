// Steady traffic through the global entry point while deploys, scaling or a region failure happen.
// Half health checks, half authenticated API reads that hit the database.
import http from 'k6/http';
import { check } from 'k6';
import encoding from 'k6/encoding';

const BASE = __ENV.BASE || 'http://10.10.0.5';
const auth = { headers: { Authorization: `Basic ${encoding.b64encode(`admin:${__ENV.ADMIN_PASSWORD || 'lab-only-admin'}`)}` } };

export const options = {
  scenarios: { steady: { executor: 'constant-arrival-rate', rate: Number(__ENV.RATE || 100), timeUnit: '1s', duration: __ENV.DURATION || '90s', preAllocatedVUs: 50, maxVUs: 300 } },
  summaryTrendStats: ['med', 'p(95)', 'p(99)', 'max'],
};

export default function () {
  const r = Math.random() < 0.5 ? http.get(`${BASE}/healthcheck`, { tags: { kind: 'health' } }) : http.get(`${BASE}/v1/me`, Object.assign({ tags: { kind: 'api' } }, auth));
  check(r, { '200': (x) => x.status === 200 });
}
