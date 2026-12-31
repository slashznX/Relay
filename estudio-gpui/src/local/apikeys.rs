use serde::{Deserialize, Serialize};
use sha2::{Digest, Sha256};
use std::fs;
use std::path::{Path, PathBuf};

#[derive(Clone, Serialize, Deserialize)]
pub struct ApiKey {
    pub name: String,
    pub prefix: String,
    pub last4: String,
    pub hash: String,
    pub created: String,
    pub last_used: Option<String>,
    pub revoked: bool,
}

#[derive(Serialize, Deserialize, Default)]
struct Store {
    keys: Vec<ApiKey>,
}

pub fn store_path(root: &Path) -> PathBuf {
    root.join("dados").join("api-keys.json")
}

pub fn load(root: &Path) -> Vec<ApiKey> {
    let p = store_path(root);
    if let Ok(b) = fs::read(&p) {
        if let Ok(s) = serde_json::from_slice::<Store>(&b) {
            return s.keys;
        }
    }
    Vec::new()
}

fn save(root: &Path, keys: &[ApiKey]) {
    let p = store_path(root);
    if let Some(parent) = p.parent() {
        let _ = fs::create_dir_all(parent);
    }
    let s = Store { keys: keys.to_vec() };
    if let Ok(b) = serde_json::to_vec_pretty(&s) {
        let _ = fs::write(&p, b);
    }
}

fn now() -> String {
    // simple timestamp without chrono: use SystemTime
    use std::time::{SystemTime, UNIX_EPOCH};
    let secs = SystemTime::now().duration_since(UNIX_EPOCH).map(|d| d.as_secs()).unwrap_or(0);
    format!("{}", secs)
}

fn hash_key(key: &str) -> String {
    let mut h = Sha256::new();
    h.update(key.as_bytes());
    format!("{:x}", h.finalize())
}

pub fn generate_name_prefix() -> String {
    "estudio-".to_string()
}

pub fn create(root: &Path, name: &str) -> (ApiKey, String) {
    let mut raw = String::from("estudio-");
    // 32 hex chars
    use rand::Rng;
    let mut rng = rand::thread_rng();
    for _ in 0..32 {
        raw.push_str(&format!("{:x}", rng.gen::<u8>() & 0xf));
    }
    let h = hash_key(&raw);
    let prefix = raw[..8].to_string();
    let last4 = raw[raw.len() - 4..].to_string();
    let key = ApiKey {
        name: name.to_string(),
        prefix,
        last4,
        hash: h,
        created: now(),
        last_used: None,
        revoked: false,
    };
    let mut keys = load(root);
    keys.push(key.clone());
    save(root, &keys);
    (key, raw)
}

pub fn revoke(root: &Path, hash: &str) {
    let mut keys = load(root);
    for k in &mut keys {
        if k.hash == hash {
            k.revoked = true;
        }
    }
    save(root, &keys);
}

pub fn validate(root: &Path, raw: &str) -> bool {
    let h = hash_key(raw);
    let mut keys = load(root);
    let mut ok = false;
    for k in &mut keys {
        if k.hash == h && !k.revoked {
            k.last_used = Some(now());
            ok = true;
        }
    }
    if ok {
        save(root, &keys);
    }
    ok
}