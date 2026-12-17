//! fleetd: the control-plane agent of one environment. Runs on the ops host and acts on the fleet over SSH.
//! - POST /webhook   signed deploy request (GitHub-style HMAC), deduplicated by delivery id, rolling deploy
//! - POST /rollback  redeploy the previous release
//! - POST /page, /ticket  Alertmanager receivers (stand-in for a paging service)
//! - GET  /status, /metrics
//!
//! Background loops: reconciler (drift back to desired state) and autoscaler (spare host on/off with cooldown).
mod policy;

use std::collections::{BTreeMap, HashSet};
use std::sync::Arc;
use std::time::{Duration, Instant};

use anyhow::{Context, Result, bail};
use axum::body::Bytes;
use axum::extract::State;
use axum::http::{HeaderMap, StatusCode};
use axum::response::IntoResponse;
use axum::routing::{get, post};
use axum::{Json, Router};
use policy::Scale;
use serde::{Deserialize, Serialize};
use tokio::process::Command;
use tokio::sync::Mutex;

#[derive(Deserialize, Clone)]
struct Host {
    name: String,
    ip: String,
    region: String,
    #[serde(default)]
    spare: bool,
}

#[derive(Deserialize, Clone)]
struct Config {
    listen: String,
    ssh_key: String,
    ssh_user: String,
    prometheus: String,
    alertmanager: String,
    state_file: String,
    gateways: BTreeMap<String, String>,
    apps: Vec<Host>,
    autoscale_region: String,
    scale_up_rps_per_host: f64,
    scale_down_rps_per_host: f64,
    cooldown_secs: u64,
    reconcile_secs: u64,
}

/// A release: an app version plus optional extra environment (a systemd drop-in). Persisted as desired state.
#[derive(Deserialize, Serialize, Clone, Debug, PartialEq, Default)]
struct Release {
    version: String,
    #[serde(default)]
    extra_env: BTreeMap<String, String>,
}

#[derive(Serialize, Deserialize, Default, Clone)]
struct Desired {
    current: Option<Release>,
    previous: Option<Release>,
    spare_active: bool,
}

#[derive(Serialize, Clone)]
struct Event {
    at: u64,
    kind: String,
    detail: String,
}

struct Fleet {
    cfg: Config,
    secret: Vec<u8>,
    desired: Mutex<Desired>,
    drained: Mutex<HashSet<String>>,
    deploying: Mutex<()>,
    deliveries: Mutex<HashSet<String>>,
    events: Mutex<Vec<Event>>,
    counters: Mutex<BTreeMap<String, u64>>,
    last_scale: Mutex<Instant>,
    http: reqwest::Client,
}

type F = Arc<Fleet>;

fn now() -> u64 {
    std::time::SystemTime::now()
        .duration_since(std::time::UNIX_EPOCH)
        .unwrap()
        .as_secs()
}

impl Fleet {
    async fn ssh(&self, ip: &str, cmd: &str) -> Result<String> {
        let out = Command::new("ssh")
            .args([
                "-i",
                &self.cfg.ssh_key,
                "-o",
                "StrictHostKeyChecking=no",
                "-o",
                "UserKnownHostsFile=/dev/null",
                "-o",
                "ConnectTimeout=3",
                "-o",
                "LogLevel=ERROR",
            ])
            .arg(format!("{}@{ip}", self.cfg.ssh_user))
            .arg(cmd)
            .output()
            .await?;
        if !out.status.success() {
            bail!(
                "ssh {ip} `{cmd}`: {}",
                String::from_utf8_lossy(&out.stderr).trim()
            );
        }
        Ok(String::from_utf8_lossy(&out.stdout).trim().to_string())
    }

    async fn record(&self, kind: &str, detail: String) {
        tracing::info!(kind, %detail, "event");
        *self
            .counters
            .lock()
            .await
            .entry(kind.to_string())
            .or_default() += 1;
        let mut ev = self.events.lock().await;
        ev.push(Event {
            at: now(),
            kind: kind.into(),
            detail,
        });
        let n = ev.len();
        if n > 200 {
            ev.drain(0..n - 200);
        }
    }

    async fn save(&self) -> Result<()> {
        let d = self.desired.lock().await.clone();
        let tmp = format!("{}.tmp", self.cfg.state_file);
        tokio::fs::write(&tmp, serde_json::to_vec_pretty(&d)?).await?;
        tokio::fs::rename(&tmp, &self.cfg.state_file).await?;
        Ok(())
    }

    /// Hosts that should take traffic in a region: not drained, and the spare only while scaled up.
    async fn serving(&self, region: &str) -> Vec<&Host> {
        let drained = self.drained.lock().await.clone();
        let spare_active = self.desired.lock().await.spare_active;
        self.cfg
            .apps
            .iter()
            .filter(|h| {
                h.region == region && !drained.contains(&h.name) && (!h.spare || spare_active)
            })
            .collect()
    }

    async fn push_gateway(&self, region: &str) -> Result<()> {
        let ips: Vec<String> = self
            .serving(region)
            .await
            .iter()
            .map(|h| h.ip.clone())
            .collect();
        let gw = self
            .cfg
            .gateways
            .get(region)
            .context("no gateway for region")?;
        let file = policy::gateway_file(&ips).replace('\'', "'\\''");
        // Written outside the watched directory, then renamed in: Traefik never reads a half-written file.
        self.ssh(gw, &format!("printf '%s' '{file}' > /etc/traefik/app.yml.next && mv /etc/traefik/app.yml.next /etc/traefik/dynamic/app.yml")).await?;
        Ok(())
    }

    async fn healthy(&self, ip: &str, secs: u64) -> bool {
        let deadline = Instant::now() + Duration::from_secs(secs);
        while Instant::now() < deadline {
            if let Ok(r) = self
                .http
                .get(format!("http://{ip}:8080/healthcheck"))
                .timeout(Duration::from_secs(2))
                .send()
                .await
                && r.status().is_success()
            {
                return true;
            }
            tokio::time::sleep(Duration::from_millis(500)).await;
        }
        false
    }

    async fn install(&self, h: &Host, r: &Release) -> Result<()> {
        let env_file = policy::release_env_file(&r.extra_env).replace('\'', "'\\''");
        let cmd = format!(
            "set -e; cur=$(cat /etc/fleet-release 2>/dev/null || true); \
             if [ \"$cur\" != \"{v}\" ]; then curl -fsSL -o /tmp/mf.deb https://github.com/miniflux/v2/releases/download/{v}/miniflux_{v}_amd64.deb && sudo apt-get install -y -q --allow-downgrades /tmp/mf.deb >/dev/null; fi; \
             sudo mkdir -p /etc/systemd/system/miniflux.service.d; \
             printf '%s' '{env_file}' | sudo tee /etc/miniflux.release.env >/dev/null; \
             printf '[Service]\\nEnvironmentFile=-/etc/miniflux.release.env\\n' | sudo tee /etc/systemd/system/miniflux.service.d/release.conf >/dev/null; \
             echo {v} | sudo tee /etc/fleet-release >/dev/null; sudo systemctl daemon-reload; sudo systemctl restart miniflux",
            v = r.version
        );
        self.ssh(&h.ip, &cmd).await.map(|_| ())
    }

    async fn page(&self, name: &str, summary: &str) {
        let alert = serde_json::json!([{ "labels": { "alertname": name, "severity": "page", "source": "fleetd" }, "annotations": { "summary": summary } }]);
        if let Err(e) = self
            .http
            .post(format!("{}/api/v2/alerts", self.cfg.alertmanager))
            .json(&alert)
            .send()
            .await
        {
            tracing::warn!(error = %e, "could not raise alert");
        }
    }

    /// Rolling deploy: region by region, one host at a time: drain, install, health check, restore.
    /// The first failure rolls that host back, stops the rollout and pages.
    async fn deploy(&self, release: Release) -> Result<()> {
        let _guard = self
            .deploying
            .try_lock()
            .context("a deploy is already running")?;
        let started = Instant::now();
        let previous = self.desired.lock().await.current.clone();
        self.record("deploy_start", format!("{release:?}")).await;
        let regions: Vec<String> = self.cfg.gateways.keys().cloned().collect();
        for region in regions {
            let spare_active = self.desired.lock().await.spare_active;
            let hosts: Vec<Host> = self
                .cfg
                .apps
                .iter()
                .filter(|h| h.region == region && (!h.spare || spare_active))
                .cloned()
                .collect();
            for h in hosts {
                self.drained.lock().await.insert(h.name.clone());
                self.push_gateway(&region).await?;
                tokio::time::sleep(Duration::from_secs(2)).await; // let in-flight requests finish
                let ok = self.install(&h, &release).await.is_ok() && self.healthy(&h.ip, 30).await;
                if !ok {
                    self.record(
                        "deploy_failed",
                        format!("{} unhealthy on {}", release.version, h.name),
                    )
                    .await;
                    if let Some(prev) = &previous {
                        let _ = self.install(&h, prev).await;
                        if self.healthy(&h.ip, 30).await {
                            self.drained.lock().await.remove(&h.name);
                            self.push_gateway(&region).await?;
                        }
                    }
                    self.record(
                        "rollback",
                        format!(
                            "{} back to {:?}",
                            h.name,
                            previous.as_ref().map(|p| &p.version)
                        ),
                    )
                    .await;
                    self.page(
                        "DeployRolledBack",
                        &format!(
                            "release {} failed health on {}; rolled back",
                            release.version, h.name
                        ),
                    )
                    .await;
                    return Ok(());
                }
                self.drained.lock().await.remove(&h.name);
                self.push_gateway(&region).await?;
                self.record(
                    "host_upgraded",
                    format!("{} -> {}", h.name, release.version),
                )
                .await;
            }
        }
        {
            let mut d = self.desired.lock().await;
            d.previous = d.current.replace(release.clone());
        }
        self.save().await?;
        self.record(
            "deploy_done",
            format!(
                "{} in {:.1}s",
                release.version,
                started.elapsed().as_secs_f64()
            ),
        )
        .await;
        Ok(())
    }

    /// Brings every serving host back to the desired release and running state.
    async fn reconcile(&self) {
        let Some(want) = self.desired.lock().await.current.clone() else {
            return;
        };
        if self.deploying.try_lock().is_err() {
            return; // a rollout owns the fleet right now
        }
        let spare_active = self.desired.lock().await.spare_active;
        for h in self.cfg.apps.iter().filter(|h| !h.spare || spare_active) {
            match self
                .ssh(
                    &h.ip,
                    "systemctl is-active miniflux; cat /etc/fleet-release",
                )
                .await
            {
                Ok(out) => {
                    let mut lines = out.lines();
                    let active = lines.next() == Some("active");
                    let version = lines.next().unwrap_or("");
                    if version != want.version {
                        self.record(
                            "reconcile_version",
                            format!("{} had {version}, want {}", h.name, want.version),
                        )
                        .await;
                        let _ = self.install(h, &want).await;
                    } else if !active {
                        self.record(
                            "reconcile_restart",
                            format!("{} miniflux was not running", h.name),
                        )
                        .await;
                        let _ = self.ssh(&h.ip, "sudo systemctl restart miniflux").await;
                    }
                }
                Err(e) => tracing::warn!(host = %h.name, error = %e, "unreachable"), // HostDown pages via Prometheus
            }
        }
    }

    async fn query(&self, q: &str) -> Result<f64> {
        let v: serde_json::Value = self
            .http
            .get(format!("{}/api/v1/query", self.cfg.prometheus))
            .query(&[("query", q)])
            .send()
            .await?
            .json()
            .await?;
        Ok(v["data"]["result"][0]["value"][1]
            .as_str()
            .and_then(|s| s.parse().ok())
            .unwrap_or(0.0))
    }

    async fn autoscale(&self) -> Result<()> {
        if self.deploying.try_lock().is_err() {
            return Ok(()); // never change capacity in the middle of a rollout
        }
        let region = self.cfg.autoscale_region.clone();
        let Some(spare) = self
            .cfg
            .apps
            .iter()
            .find(|h| h.spare && h.region == region)
            .cloned()
        else {
            return Ok(());
        };
        let rps = self.query(&format!(r#"sum(rate(traefik_service_requests_total{{job="gateway",instance="{region}-gw"}}[30s]))"#)).await?;
        let serving = self.serving(&region).await.len();
        let spare_active = self.desired.lock().await.spare_active;
        let since = self.last_scale.lock().await.elapsed().as_secs();
        match policy::autoscale(
            rps,
            serving,
            spare_active,
            self.cfg.scale_up_rps_per_host,
            self.cfg.scale_down_rps_per_host,
            since,
            self.cfg.cooldown_secs,
        ) {
            Scale::Up => {
                if let Some(r) = self.desired.lock().await.current.clone() {
                    self.install(&spare, &r).await?;
                } else {
                    self.ssh(&spare.ip, "sudo systemctl start miniflux").await?;
                }
                if !self.healthy(&spare.ip, 30).await {
                    bail!("spare {} did not become healthy", spare.name);
                }
                self.desired.lock().await.spare_active = true;
                self.push_gateway(&region).await?;
                self.record(
                    "scale_up",
                    format!(
                        "{rps:.0} req/s over {serving} hosts: started {}",
                        spare.name
                    ),
                )
                .await;
            }
            Scale::Down => {
                self.desired.lock().await.spare_active = false;
                self.push_gateway(&region).await?;
                tokio::time::sleep(Duration::from_secs(3)).await; // drain before stopping
                self.ssh(&spare.ip, "sudo systemctl stop miniflux").await?;
                self.record(
                    "scale_down",
                    format!("{rps:.0} req/s: stopped {}", spare.name),
                )
                .await;
            }
            Scale::Hold => return Ok(()),
        }
        *self.last_scale.lock().await = Instant::now();
        self.save().await
    }
}

#[derive(Deserialize)]
struct DeployRequest {
    release: Release,
}

async fn webhook(State(f): State<F>, headers: HeaderMap, body: Bytes) -> impl IntoResponse {
    let sig = headers
        .get("x-hub-signature-256")
        .and_then(|v| v.to_str().ok());
    if !policy::verify_signature(&f.secret, &body, sig) {
        f.record("webhook_rejected", "bad signature".into()).await;
        return (StatusCode::UNAUTHORIZED, "bad signature").into_response();
    }
    let delivery = headers
        .get("x-github-delivery")
        .and_then(|v| v.to_str().ok())
        .unwrap_or("")
        .to_string();
    if delivery.is_empty() || !f.deliveries.lock().await.insert(delivery.clone()) {
        return (StatusCode::OK, "duplicate delivery ignored").into_response();
    }
    let Ok(req) = serde_json::from_slice::<DeployRequest>(&body) else {
        return (
            StatusCode::BAD_REQUEST,
            "expected {\"release\": {\"version\": ...}}",
        )
            .into_response();
    };
    if f.deploying.try_lock().is_err() {
        return (StatusCode::CONFLICT, "deploy in progress").into_response();
    }
    let ff = f.clone();
    tokio::spawn(async move {
        if let Err(e) = ff.deploy(req.release).await {
            ff.record("deploy_error", e.to_string()).await;
        }
    });
    (StatusCode::ACCEPTED, delivery).into_response()
}

async fn rollback(State(f): State<F>, headers: HeaderMap, body: Bytes) -> impl IntoResponse {
    if !policy::verify_signature(
        &f.secret,
        &body,
        headers
            .get("x-hub-signature-256")
            .and_then(|v| v.to_str().ok()),
    ) {
        return (StatusCode::UNAUTHORIZED, "bad signature").into_response();
    }
    let Some(prev) = f.desired.lock().await.previous.clone() else {
        return (StatusCode::CONFLICT, "no previous release").into_response();
    };
    let ff = f.clone();
    tokio::spawn(async move {
        if let Err(e) = ff.deploy(prev).await {
            ff.record("deploy_error", e.to_string()).await;
        }
    });
    (StatusCode::ACCEPTED, "rolling back").into_response()
}

async fn receiver(f: F, kind: &str, body: serde_json::Value) {
    for a in body["alerts"].as_array().cloned().unwrap_or_default() {
        f.record(
            kind,
            format!(
                "{} {} {}",
                a["status"].as_str().unwrap_or(""),
                a["labels"]["alertname"].as_str().unwrap_or(""),
                a["annotations"]["summary"].as_str().unwrap_or("")
            ),
        )
        .await;
    }
}
async fn page(State(f): State<F>, Json(b): Json<serde_json::Value>) -> StatusCode {
    receiver(f, "page", b).await;
    StatusCode::OK
}
async fn ticket(State(f): State<F>, Json(b): Json<serde_json::Value>) -> StatusCode {
    receiver(f, "ticket", b).await;
    StatusCode::OK
}

async fn status(State(f): State<F>) -> impl IntoResponse {
    Json(serde_json::json!({
        "desired": *f.desired.lock().await,
        "drained": *f.drained.lock().await,
        "events": *f.events.lock().await,
    }))
}

async fn metrics(State(f): State<F>) -> String {
    let mut s = String::from("# TYPE fleetd_actions_total counter\n");
    for (k, v) in f.counters.lock().await.iter() {
        s.push_str(&format!("fleetd_actions_total{{action=\"{k}\"}} {v}\n"));
    }
    s.push_str(&format!(
        "# TYPE fleetd_spare_active gauge\nfleetd_spare_active {}\n",
        f.desired.lock().await.spare_active as u8
    ));
    s
}

#[tokio::main]
async fn main() -> Result<()> {
    tracing_subscriber::fmt()
        .json()
        .with_env_filter(std::env::var("RUST_LOG").unwrap_or_else(|_| "info".into()))
        .init();
    let path = std::env::args()
        .nth(1)
        .unwrap_or_else(|| "/etc/fleetd/fleetd.json".into());
    let cfg: Config = serde_json::from_slice(&tokio::fs::read(&path).await?)?;
    let desired: Desired = tokio::fs::read(&cfg.state_file)
        .await
        .ok()
        .and_then(|b| serde_json::from_slice(&b).ok())
        .unwrap_or_default();
    let fleet = Arc::new(Fleet {
        secret: std::env::var("FLEETD_WEBHOOK_SECRET")
            .context("FLEETD_WEBHOOK_SECRET")?
            .into_bytes(),
        desired: Mutex::new(desired),
        drained: Mutex::new(HashSet::new()),
        deploying: Mutex::new(()),
        deliveries: Mutex::new(HashSet::new()),
        events: Mutex::new(Vec::new()),
        counters: Mutex::new(BTreeMap::new()),
        last_scale: Mutex::new(Instant::now() - Duration::from_secs(3600)),
        http: reqwest::Client::new(),
        cfg: cfg.clone(),
    });
    let f = fleet.clone();
    tokio::spawn(async move {
        loop {
            tokio::time::sleep(Duration::from_secs(f.cfg.reconcile_secs)).await;
            f.reconcile().await;
        }
    });
    let f = fleet.clone();
    tokio::spawn(async move {
        loop {
            tokio::time::sleep(Duration::from_secs(10)).await;
            if let Err(e) = f.autoscale().await {
                f.record("autoscale_error", e.to_string()).await;
            }
        }
    });
    let app = Router::new()
        .route("/webhook", post(webhook))
        .route("/rollback", post(rollback))
        .route("/page", post(page))
        .route("/ticket", post(ticket))
        .route("/status", get(status))
        .route("/metrics", get(metrics))
        .with_state(fleet);
    let listener = tokio::net::TcpListener::bind(&cfg.listen).await?;
    tracing::info!(listen = %cfg.listen, "fleetd up");
    axum::serve(listener, app).await?;
    Ok(())
}
