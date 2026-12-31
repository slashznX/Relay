use serde::{Deserialize, Serialize};

#[derive(Clone, Default, Serialize, Deserialize, PartialEq)]
pub struct UsageWindow {
    #[serde(default)]
    pub kind: String,
    #[serde(default)]
    pub used_percent: Option<f64>,
    #[serde(default)]
    pub used: Option<u64>,
    #[serde(default)]
    pub limit: Option<u64>,
    #[serde(default)]
    pub reset_at: Option<i64>,
    #[serde(default)]
    pub source: String,
    #[serde(default)]
    pub fetched_at: Option<i64>,
}

#[derive(Clone, Default, Serialize, Deserialize, PartialEq)]
pub struct Account {
    #[serde(default)]
    pub id: String,
    #[serde(default)]
    pub agent: String,
    #[serde(default)]
    pub alias: String,
    #[serde(default)]
    pub config_dir: String,
    #[serde(default)]
    pub active: bool,
    #[serde(default)]
    pub manual: bool,
    #[serde(default)]
    pub windows: Vec<UsageWindow>,
}

#[derive(Clone, Default, Serialize, Deserialize, PartialEq)]
pub struct AccountStore {
    #[serde(default)]
    pub accounts: Vec<Account>,
}

pub fn disponivel(acc: &Account, now: i64) -> bool {
    let mut has_data = false;
    for w in &acc.windows {
        if let Some(pct) = w.used_percent {
            has_data = true;
            if pct >= 100.0 {
                match w.reset_at {
                    Some(r) if r <= now => {}
                    _ => return false,
                }
            }
        }
    }
    if !has_data {
        return true;
    }
    true
}

pub fn selecionar_conta(accounts: &[Account], agent: &str, now: i64) -> Option<String> {
    let candidatas: Vec<&Account> = accounts.iter().filter(|a| a.agent == agent).collect();
    let disponiveis: Vec<&Account> = candidatas
        .iter()
        .copied()
        .filter(|a| disponivel(a, now))
        .collect();
    if disponiveis.is_empty() {
        return None;
    }
    if let Some(a) = disponiveis.iter().find(|a| a.active) {
        return Some(a.id.clone());
    }
    Some(disponiveis[0].id.clone())
}

pub fn tempo_ate_reset(reset_at: Option<i64>, now: i64) -> Option<i64> {
    reset_at.map(|r| (r - now).max(0))
}

pub fn formatar_duracao(segundos: Option<i64>) -> String {
    match segundos {
        None => "sem dado".into(),
        Some(s) if s < 0 => "0m".into(),
        Some(s) => {
            let h = s / 3600;
            let m = (s % 3600) / 60;
            if h >= 24 {
                let d = h / 24;
                let hr = h % 24;
                format!("{}d {}h {}m", d, hr, m)
            } else if h > 0 {
                format!("{}h {:02}m", h, m)
            } else {
                format!("{}m", m)
            }
        }
    }
}

pub fn cor_por_sobra(pct: Option<f64>) -> (u8, u8, u8) {
    // retorna RGB conforme sobra (verde muito, amarelo medio, vermelho pouco)
    match pct {
        None => (120, 120, 120),
        Some(p) if p >= 100.0 => (220, 80, 80),
        Some(p) if p >= 80.0 => (220, 170, 70),
        Some(p) if p >= 50.0 => (200, 200, 90),
        _ => (120, 200, 140),
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    fn w(kind: &str, pct: Option<f64>, reset: Option<i64>) -> UsageWindow {
        UsageWindow {
            kind: kind.into(),
            used_percent: pct,
            reset_at: reset,
            source: if pct.is_some() { "detected".into() } else { "none".into() },
            ..Default::default()
        }
    }
    fn acc(id: &str, agent: &str, active: bool, windows: Vec<UsageWindow>) -> Account {
        Account { id: id.into(), agent: agent.into(), active, windows, ..Default::default() }
    }
    #[test]
    fn tudo_esgotado() {
        let now = 1000;
        let accounts = vec![
            acc("c1", "Codex", true, vec![w("session_5h", Some(100.0), Some(2000)), w("weekly", Some(100.0), Some(2000))]),
            acc("c2", "Codex", false, vec![w("session_5h", Some(100.0), Some(2000)), w("weekly", Some(50.0), Some(2000))]),
        ];
        assert_eq!(selecionar_conta(&accounts, "Codex", now), None);
    }
    #[test]
    fn uma_disponivel() {
        let now = 1000;
        let accounts = vec![
            acc("c1", "Codex", true, vec![w("session_5h", Some(100.0), Some(2000))]),
            acc("c2", "Codex", false, vec![w("session_5h", Some(10.0), Some(2000))]),
        ];
        assert_eq!(selecionar_conta(&accounts, "Codex", now), Some("c2".into()));
    }
    #[test]
    fn reset_proximo() {
        let now = 1000;
        let accounts = vec![acc("c1", "Codex", true, vec![w("session_5h", Some(100.0), Some(999))])];
        assert_eq!(selecionar_conta(&accounts, "Codex", now), Some("c1".into()));
    }
    #[test]
    fn sem_dado_disponivel() {
        let now = 1000;
        let accounts = vec![acc("c1", "Codex", true, vec![w("session_5h", None, None)])];
        assert_eq!(selecionar_conta(&accounts, "Codex", now), Some("c1".into()));
    }
    #[test]
    fn formatar() {
        assert_eq!(formatar_duracao(None), "sem dado");
        assert_eq!(formatar_duracao(Some(3661)), "1h 01m");
    }
    #[test]
    fn desserializa() {
        let j = r#"{"accounts":[{"id":"x","agent":"Codex","alias":"a","config_dir":"","active":true,"manual":false,"windows":[{"kind":"session_5h","used_percent":10.0,"source":"detected"}]}]}"#;
        let s: AccountStore = serde_json::from_str(j).unwrap();
        assert_eq!(s.accounts.len(), 1);
        assert_eq!(s.accounts[0].windows[0].used_percent, Some(10.0));
    }
}

#[derive(Clone, Default, Serialize, Deserialize, PartialEq)]
pub struct TokenRecord {
    #[serde(default)]
    pub day: String,
    #[serde(default)]
    pub model: String,
    #[serde(default)]
    pub prompt_tokens: u64,
    #[serde(default)]
    pub completion_tokens: u64,
    #[serde(default)]
    pub cache_tokens: u64,
    #[serde(default)]
    pub duration_ms: u64,
    #[serde(default)]
    pub tok_per_s: Option<f64>,
    #[serde(default)]
    pub source: String,
}

#[derive(Clone, Default, Serialize, Deserialize, PartialEq)]
pub struct ModelAgg {
    pub model: String,
    pub tokens: u64,
    pub pct: f64,
    pub tok_s: f64,
    pub requests: u64,
}

pub fn today_string() -> String {
    let ts = std::time::SystemTime::now()
        .duration_since(std::time::UNIX_EPOCH)
        .map(|d| d.as_secs() as i64)
        .unwrap_or(0);
    days_to_ymd(ts / 86400)
}

fn days_to_ymd(days: i64) -> String {
    let (y, m, d) = civil(days);
    format!("{:04}-{:02}-{:02}", y, m, d)
}

fn civil(days: i64) -> (i32, i32, i32) {
    let z = days + 719468;
    let era = if z >= 0 { z } else { z - 146096 } / 146097;
    let doe = z - era * 146097;
    let yoe = (doe - doe / 1460 + doe / 36524 - doe / 146096) / 365;
    let y = yoe + era * 400;
    let doy = doe - (365 * yoe + yoe / 4 - yoe / 100);
    let mp = (5 * doy + 2) / 153;
    let d = doy - (153 * mp + 2) / 5 + 1;
    let m = if mp < 10 { mp + 3 } else { mp - 9 };
    let y = if m <= 2 { y + 1 } else { y };
    (y as i32, m as i32, d as i32)
}

pub fn last_84_days(today: &str) -> Vec<String> {
    // parse today
    let mut parts = today.split('-');
    let y: i32 = parts.next().and_then(|s| s.parse().ok()).unwrap_or(1970);
    let m: i32 = parts.next().and_then(|s| s.parse().ok()).unwrap_or(1);
    let d: i32 = parts.next().and_then(|s| s.parse().ok()).unwrap_or(1);
    // convert to days since epoch
    let days = ymd_to_days(y, m, d);
    let mut out = Vec::with_capacity(84);
    for i in (0..84).rev() {
        out.push(days_to_ymd(days - i));
    }
    out
}

fn ymd_to_days(y: i32, m: i32, d: i32) -> i64 {
    let y = if m <= 2 { y - 1 } else { y } as i64;
    let era = if y >= 0 { y } else { y - 399 } / 400;
    let yoe = y - era * 400;
    let doy = (153 * (if m > 2 { m - 3 } else { m + 9 }) as i64 + 2) / 5 + d as i64 - 1;
    let doe = yoe * 365 + yoe / 4 - yoe / 100 + doy;
    era * 146097 + doe - 719468
}

pub fn load_records(path: &std::path::Path) -> Vec<TokenRecord> {
    if let Ok(bytes) = std::fs::read(path) {
        if let Ok(v) = serde_json::from_slice::<Vec<TokenRecord>>(&bytes) {
            return v;
        }
    }
    Vec::new()
}

pub fn append_record(path: &std::path::Path, record: TokenRecord) {
    let mut records = load_records(path);
    records.push(record);
    if let Some(parent) = path.parent() {
        let _ = std::fs::create_dir_all(parent);
    }
    if let Ok(bytes) = serde_json::to_vec_pretty(&records) {
        let _ = std::fs::write(path, bytes);
    }
}

pub fn total_tokens(records: &[TokenRecord]) -> u64 {
    records.iter().map(|r| r.prompt_tokens + r.completion_tokens).sum()
}

pub fn today_tokens(records: &[TokenRecord], today: &str) -> u64 {
    records.iter().filter(|r| r.day == today).map(|r| r.prompt_tokens + r.completion_tokens).sum()
}

pub fn week_tokens(records: &[TokenRecord], today: &str) -> u64 {
    // ultimos 7 dias
    let mut parts = today.split('-');
    let y: i32 = parts.next().and_then(|s| s.parse().ok()).unwrap_or(1970);
    let m: i32 = parts.next().and_then(|s| s.parse().ok()).unwrap_or(1);
    let d: i32 = parts.next().and_then(|s| s.parse().ok()).unwrap_or(1);
    let today_days = ymd_to_days(y, m, d);
    records
        .iter()
        .filter(|r| {
            let mut p = r.day.split('-');
            let ry: i32 = p.next().and_then(|s| s.parse().ok()).unwrap_or(1970);
            let rm: i32 = p.next().and_then(|s| s.parse().ok()).unwrap_or(1);
            let rd: i32 = p.next().and_then(|s| s.parse().ok()).unwrap_or(1);
            let rd = ymd_to_days(ry, rm, rd);
            rd >= today_days - 6 && rd <= today_days
        })
        .map(|r| r.prompt_tokens + r.completion_tokens)
        .sum()
}

pub fn last_tok_s(records: &[TokenRecord]) -> Option<f64> {
    records.iter().rev().find_map(|r| r.tok_per_s)
}

pub fn cache_hit(records: &[TokenRecord]) -> Option<f64> {
    let prompt: u64 = records.iter().map(|r| r.prompt_tokens).sum();
    let cache: u64 = records.iter().map(|r| r.cache_tokens).sum();
    if prompt == 0 {
        return None;
    }
    Some(cache as f64 / prompt as f64 * 100.0)
}

pub fn streak(records: &[TokenRecord], today: &str) -> (usize, usize) {
    let mut days_with = 0usize;
    let mut set: std::collections::HashSet<String> = std::collections::HashSet::new();
    for r in records {
        if r.prompt_tokens + r.completion_tokens > 0 {
            set.insert(r.day.clone());
        }
    }
    days_with = set.len();
    // sequencia atual a partir de hoje para tras
    let mut parts = today.split('-');
    let y: i32 = parts.next().and_then(|s| s.parse().ok()).unwrap_or(1970);
    let m: i32 = parts.next().and_then(|s| s.parse().ok()).unwrap_or(1);
    let d: i32 = parts.next().and_then(|s| s.parse().ok()).unwrap_or(1);
    let mut cur_days = ymd_to_days(y, m, d);
    let mut seq = 0usize;
    while set.contains(&days_to_ymd(cur_days)) {
        seq += 1;
        cur_days -= 1;
    }
    (days_with, seq)
}

pub fn aggregate_models(records: &[TokenRecord]) -> Vec<ModelAgg> {
    use std::collections::HashMap;
    let mut map: HashMap<String, (u64, f64, u64)> = HashMap::new();
    for r in records {
        let toks = r.prompt_tokens + r.completion_tokens;
        let e = map.entry(r.model.clone()).or_insert((0, 0.0, 0));
        e.0 += toks;
        if let Some(ts) = r.tok_per_s {
            e.1 += ts;
            e.2 += 1;
        }
    }
    let total: u64 = map.values().map(|v| v.0).sum();
    let mut out: Vec<ModelAgg> = map
        .into_iter()
        .map(|(model, (tokens, ts_sum, n))| ModelAgg {
            model,
            tokens,
            pct: if total > 0 { tokens as f64 / total as f64 * 100.0 } else { 0.0 },
            tok_s: if n > 0 { ts_sum / n as f64 } else { 0.0 },
            requests: n,
        })
        .collect();
    out.sort_by(|a, b| b.tokens.cmp(&a.tokens));
    out
}

#[cfg(test)]
mod token_tests {
    use super::*;
    #[test]
    fn today_and_week() {
        let r = vec![TokenRecord { day: "2026-12-28".into(), model: "m".into(), prompt_tokens: 10, completion_tokens: 5, ..Default::default() }];
        assert_eq!(today_tokens(&r, "2026-12-28"), 15);
        assert_eq!(week_tokens(&r, "2026-12-28"), 15);
        assert_eq!(total_tokens(&r), 15);
    }
    #[test]
    fn streak_broken() {
        let r = vec![
            TokenRecord { day: "2026-12-28".into(), prompt_tokens: 1, ..Default::default() },
            TokenRecord { day: "2026-12-26".into(), prompt_tokens: 1, ..Default::default() },
        ];
        let (days, seq) = streak(&r, "2026-12-28");
        assert_eq!(days, 2);
        assert_eq!(seq, 1);
    }
    #[test]
    fn cache_absent() {
        let r = vec![TokenRecord { day: "2026-12-28".into(), prompt_tokens: 10, cache_tokens: 0, ..Default::default() }];
        assert_eq!(cache_hit(&r), Some(0.0));
        let r2: Vec<TokenRecord> = vec![];
        assert_eq!(cache_hit(&r2), None);
    }
    #[test]
    fn aggregate_model() {
        let r = vec![
            TokenRecord { day: "d".into(), model: "a".into(), prompt_tokens: 10, completion_tokens: 5, tok_per_s: Some(10.0), ..Default::default() },
            TokenRecord { day: "d".into(), model: "b".into(), prompt_tokens: 2, completion_tokens: 1, tok_per_s: Some(5.0), ..Default::default() },
            TokenRecord { day: "d".into(), model: "a".into(), prompt_tokens: 5, completion_tokens: 2, tok_per_s: Some(20.0), ..Default::default() },
        ];
        let m = aggregate_models(&r);
        assert_eq!(m[0].model, "a");
        assert_eq!(m[0].tokens, 22);
        assert_eq!(m[1].tokens, 3);
    }
    #[test]
    fn last_84_days_count() {
        let days = last_84_days("2026-12-28");
        assert_eq!(days.len(), 84);
        assert_eq!(days[83], "2026-12-28");
    }
    #[test]
    fn io_roundtrip() {
        let dir = std::env::temp_dir().join("tokentest");
        let _ = std::fs::create_dir_all(&dir);
        let path = dir.join("uso-tokens.json");
        let _ = std::fs::remove_file(&path);
        append_record(&path, TokenRecord { day: "2026-12-28".into(), model: "m".into(), prompt_tokens: 1, ..Default::default() });
        let v = load_records(&path);
        assert_eq!(v.len(), 1);
        let _ = std::fs::remove_file(&path);
    }
}
