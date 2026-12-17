//! Pure decisions, unit-tested: webhook signatures, gateway backend files, autoscaling.
use hmac::{Hmac, Mac};
use sha2::Sha256;
use subtle::ConstantTimeEq;

/// GitHub-style `X-Hub-Signature-256: sha256=<hex>` over the raw body, compared in constant time.
pub fn verify_signature(secret: &[u8], body: &[u8], header: Option<&str>) -> bool {
    let Some(hex_sig) = header.and_then(|h| h.strip_prefix("sha256=")) else {
        return false;
    };
    let Ok(given) = hex::decode(hex_sig) else {
        return false;
    };
    let mut mac = Hmac::<Sha256>::new_from_slice(secret).expect("any key length");
    mac.update(body);
    mac.finalize().into_bytes().as_slice().ct_eq(&given).into()
}

#[cfg(test)]
pub fn sign(secret: &[u8], body: &[u8]) -> String {
    let mut mac = Hmac::<Sha256>::new_from_slice(secret).expect("any key length");
    mac.update(body);
    format!("sha256={}", hex::encode(mac.finalize().into_bytes()))
}

/// Traefik file-provider config for one region's gateway. An empty list keeps the router with no servers,
/// so the gateway answers 503 and the edge health check fails over to the other region.
pub fn gateway_file(backends: &[String]) -> String {
    let mut s = String::from(
        "http:\n  routers:\n    app: { rule: \"PathPrefix(`/`)\", service: app, entryPoints: [web] }\n  services:\n    app:\n      loadBalancer:\n        healthCheck: { path: /healthcheck, interval: 2s, timeout: 1s }\n        servers:\n",
    );
    if backends.is_empty() {
        s.push_str("          []\n");
    }
    for b in backends {
        s.push_str(&format!("          - url: \"http://{b}:8080\"\n"));
    }
    s
}

/// Release settings as an environment file. It is loaded by a drop-in *after* the base config file:
/// systemd lets EnvironmentFile= override Environment=, so a plain Environment= drop-in was silently
/// ignored for any key the base file sets (a bad DATABASE_URL "deployed" and passed health).
pub fn release_env_file(env: &std::collections::BTreeMap<String, String>) -> String {
    env.iter().map(|(k, v)| format!("{k}={v}\n")).collect()
}

#[derive(Debug, Clone, Copy, PartialEq)]
pub enum Scale {
    Up,
    Down,
    Hold,
}

/// Requests per second per serving host decide; the cooldown stops flapping after any change.
pub fn autoscale(
    rps: f64,
    serving: usize,
    spare_active: bool,
    up_per_host: f64,
    down_per_host: f64,
    secs_since_change: u64,
    cooldown: u64,
) -> Scale {
    if secs_since_change < cooldown || serving == 0 {
        return Scale::Hold;
    }
    let per_host = rps / serving as f64;
    if !spare_active && per_host > up_per_host {
        Scale::Up
    } else if spare_active && rps / (serving.saturating_sub(1).max(1) as f64) < down_per_host {
        // Only scale down if the remaining hosts would still sit under the low-water mark.
        Scale::Down
    } else {
        Scale::Hold
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn signature_roundtrip_and_tamper() {
        let body = br#"{"version":"2.3.6"}"#;
        let sig = sign(b"k", body);
        assert!(verify_signature(b"k", body, Some(&sig)));
        assert!(!verify_signature(b"other", body, Some(&sig)));
        assert!(!verify_signature(
            b"k",
            br#"{"version":"9.9.9"}"#,
            Some(&sig)
        ));
        assert!(!verify_signature(b"k", body, None));
        assert!(!verify_signature(b"k", body, Some("sha1=abc")));
    }

    #[test]
    fn gateway_file_lists_backends() {
        let f = gateway_file(&["10.10.1.21".into(), "10.10.1.22".into()]);
        assert!(f.contains("http://10.10.1.21:8080") && f.contains("http://10.10.1.22:8080"));
        assert!(gateway_file(&[]).contains("[]"));
    }

    #[test]
    fn release_env_is_key_value_lines() {
        let mut m = std::collections::BTreeMap::new();
        m.insert("DATABASE_URL".to_string(), "postgres://x".to_string());
        m.insert("A".to_string(), "1".to_string());
        assert_eq!(release_env_file(&m), "A=1\nDATABASE_URL=postgres://x\n");
        assert_eq!(release_env_file(&Default::default()), "");
    }

    #[test]
    fn autoscale_up_down_cooldown() {
        assert_eq!(autoscale(100.0, 2, false, 40.0, 15.0, 999, 60), Scale::Up);
        assert_eq!(autoscale(100.0, 2, false, 40.0, 15.0, 10, 60), Scale::Hold);
        assert_eq!(autoscale(40.0, 3, true, 40.0, 15.0, 999, 60), Scale::Hold); // 2 hosts left would get 20/s each: stay
        assert_eq!(autoscale(10.0, 3, true, 40.0, 15.0, 999, 60), Scale::Down);
        assert_eq!(autoscale(60.0, 3, true, 40.0, 15.0, 999, 60), Scale::Hold);
    }
}
