use reqwest::blocking::Client;
use serde_json::{json, Value};
use std::{
    os::windows::process::CommandExt,
    process::Command,
    sync::mpsc::{channel, Receiver},
    time::{Duration, Instant},
};
use tokio::sync::oneshot;

const URL: &str = "http://127.0.0.1:8080";
const HIDDEN: u32 = 0x08000000;

pub mod demand;
pub(crate) mod guard;

#[derive(Default, Clone)]
pub struct Server {
    #[cfg(test)]
    pub fixture: Option<std::net::SocketAddr>,
    pub ready: bool,
    pub loading: bool,
    pub error: String,
    pub model: String,
    pub models: Vec<String>,
    pub slots: Option<(usize, usize, u64)>,
    pub queue: Option<u64>,
    pub gpu: Option<(u64, u64)>,
}

pub(crate) fn gpu() -> Option<(u64, u64)> {
    let out = Command::new("nvidia-smi.exe")
        .args([
            "--query-gpu=memory.used,memory.total",
            "--format=csv,noheader,nounits",
            "-i",
            "0",
        ])
        .creation_flags(HIDDEN)
        .output()
        .ok()?;
    let s = std::str::from_utf8(&out.stdout).ok()?;
    let (a, b) = s.trim().split_once(',')?;
    Some((a.trim().parse().ok()?, b.trim().parse().ok()?))
}
fn inspect(url: &str, metrics: bool) -> Server {
    let mut s = Server::default();
    let Ok(c) = Client::builder()
        .no_proxy()
        .redirect(reqwest::redirect::Policy::none())
        .timeout(Duration::from_secs(2))
        .build()
    else {
        s.error = "Falha ao iniciar cliente HTTP".into();
        return s;
    };
    let get = |path: &str| c.get(format!("{url}{path}")).send();
    let read = |path: &str| {
        get(path)
            .ok()?
            .error_for_status()
            .ok()?
            .json::<Value>()
            .ok()
    };
    match get("/health") {
        Ok(r) if r.status() == 503 => {
            s.loading = true;
            return s;
        }
        Ok(r) if r.status().is_success() => {}
        Ok(r) => {
            s.error = format!("Servidor local · HTTP {}", r.status());
            return s;
        }
        Err(e) => {
            if !e.is_connect() {
                s.error = e.to_string()
            }
            return s;
        }
    }
    let models = read("/v1/models").unwrap_or_default();
    s.models = models["data"]
        .as_array()
        .into_iter()
        .flatten()
        .filter_map(|m| m["id"].as_str())
        .filter(|id| !id.trim().is_empty())
        .map(str::to_owned)
        .collect();
    let Some(id) = s.models.first() else {
        s.error = "Nenhum modelo em /v1/models".into();
        return s;
    };
    s.ready = true;
    s.model = id.to_owned();
    if !metrics {
        return s;
    }
    s.slots = read("/slots").and_then(|v| {
        let a = v.as_array()?;
        let n = a
            .iter()
            .map(|x| x["is_processing"].as_bool().map(usize::from))
            .sum::<Option<usize>>()?;
        Some((n, a.len() - n, a.first()?["n_ctx"].as_u64()?))
    });
    s.queue = get("/metrics")
        .ok()
        .and_then(|r| r.error_for_status().ok())
        .and_then(|r| r.text().ok())
        .and_then(|t| {
            t.lines().find_map(|l| {
                l.strip_prefix("llamacpp:requests_deferred ")?
                    .trim()
                    .parse()
                    .ok()
            })
        });
    s.gpu = gpu();
    s
}
pub fn poll() -> Receiver<Server> {
    let (tx, rx) = channel();
    std::thread::spawn(move || {
        let _ = tx.send(inspect(URL, true));
    });
    rx
}

#[derive(Default, Clone, Debug)]
pub struct Stats {
    pub decode: Option<f64>,
    pub prefill: Option<f64>,
    pub ttft: Option<f64>,
    pub generated: Option<u64>,
    pub total: Option<u64>,
    pub charge: Option<u64>,
    pub prompt_tokens: Option<u64>,
    pub cache_tokens: Option<u64>,
}
impl Stats {
    fn update(&mut self, v: &Value) {
        let t = &v["timings"];
        let u = &v["usage"];
        self.decode = t["predicted_per_second"].as_f64().or(self.decode);
        self.prefill = t["prompt_per_second"].as_f64().or(self.prefill);
        self.prompt_tokens = t["prompt_n"].as_u64().or(self.prompt_tokens);
        self.cache_tokens = t["cache_n"]
            .as_u64()
            .or(u["prompt_tokens_details"]["cached_tokens"].as_u64())
            .or(self.cache_tokens);
        self.generated = u["completion_tokens"]
            .as_u64()
            .or(t["predicted_n"].as_u64())
            .or(self.generated);
        self.total = u["total_tokens"]
            .as_u64()
            .or_else(|| Some(t["prompt_n"].as_u64()? + t["cache_n"].as_u64()? + self.generated?))
            .or(self.total);
        // Same accounting as goals: uncached prompt plus completion, including reasoning.
        self.charge = self.total.map(|n| {
            n.saturating_sub(
                u["prompt_tokens_details"]["cached_tokens"]
                    .as_u64()
                    .or(t["cache_n"].as_u64())
                    .unwrap_or(0),
            )
        });
    }
}
pub enum Event {
    Approval(String, std::sync::mpsc::Sender<bool>),
    Tool(String),
    AgentText(String, String),
    Ready(Server),
    Delta(String, Stats),
    End(Result<String, String>),
}
pub struct Job {
    pub rx: Receiver<Event>,
    pub(crate) _cancel: oneshot::Sender<()>,
}

impl Server {
    pub fn generate(
        &self,
        mut body: Value,
        lease: Option<demand::Lease>,
    ) -> Job {
        let fallback = self.clone();
        let (tx, rx) = channel();
        let (cancel, mut stop) = oneshot::channel();
        std::thread::spawn(move || {
            // The request owns the lease, including readiness and cancellation.
            // Releasing it must not depend on a frame consuming the End event.
            let run = || -> Result<String, String> {
                let server = if let Some(ticket) = &lease {
                    loop {
                        if !matches!(stop.try_recv(), Err(oneshot::error::TryRecvError::Empty)) {
                            return Err("Interrompido".into());
                        }
                        if let Some(reply) = ticket.result() {
                            break reply?;
                        }
                        std::thread::sleep(Duration::from_millis(30));
                    }
                } else {
                    fallback
                };
                let id = body["model"].as_str().unwrap_or_default();
                if id.is_empty() {
                    body["model"] = json!(&server.model)
                } else if id != server.model && !server.models.iter().any(|m| m == id) {
                    tx.send(Event::Ready(server)).ok();
                    return Err("Modelo indisponível. Selecione outro modelo local.".into());
                }
                let endpoint = URL.to_owned();
                #[cfg(test)]
                let endpoint = server
                    .fixture
                    .map_or(endpoint, |addr| format!("http://{addr}"));
                tx.send(Event::Ready(server)).map_err(|_| "Interrompido")?;
                let rt = tokio::runtime::Builder::new_current_thread()
                    .enable_all()
                    .build()
                    .map_err(|e| e.to_string())?;
                rt.block_on(async {
                    tokio::select! {
                        biased;
                        _=stop=>Err("Interrompido".into()),
                        result=stream(&endpoint,body,|content,stats|{
                            let _=tx.send(Event::Delta(content,stats));
                        })=>result
                    }
                })
            };
            let result = run();
            drop(lease);
            let _ = tx.send(Event::End(result));
        });
        Job {
            rx,
            _cancel: cancel,
        }
    }
}

async fn stream(
    endpoint: &str,
    body: Value,
    mut push: impl FnMut(String, Stats),
) -> Result<String, String> {
    let client = reqwest::Client::builder()
        .no_proxy()
        .redirect(reqwest::redirect::Policy::none())
        .connect_timeout(Duration::from_secs(4))
        .read_timeout(Duration::from_secs(180))
        .build()
        .map_err(|e| e.to_string())?;
    let start = Instant::now();
    let mut r = client
        .post(format!("{endpoint}/v1/chat/completions"))
        .json(&body)
        .send()
        .await
        .map_err(|e| format!("Falha ao conectar ao llama-server · {e}"))?;
    if !r.status().is_success() {
        let status = r.status();
        let v = r.json::<Value>().await.unwrap_or_default();
        return Err(format!(
            "HTTP {status} · {}",
            v["error"]["message"]
                .as_str()
                .unwrap_or("Falha no servidor local")
        ));
    }
    let mut pending = Vec::new();
    let mut stats = Stats::default();
    let mut finish = None;
    while let Some(chunk) = r.chunk().await.map_err(|e| e.to_string())? {
        pending.extend_from_slice(&chunk);
        while let Some(i) = pending.iter().position(|&b| b == b'\n') {
            let line = pending.drain(..=i).collect::<Vec<_>>();
            let Some(data) = line.strip_prefix(b"data:") else {
                continue;
            };
            if data.trim_ascii() == b"[DONE]" {
                return finish.ok_or_else(|| "Stream sem motivo de término".into());
            }
            let v: Value =
                serde_json::from_slice(data).map_err(|e| format!("SSE inválido · {e}"))?;
            if let Some(msg) = v["error"]["message"].as_str() {
                return Err(msg.into());
            }
            let choice = &v["choices"][0];
            if let Some(reason) = choice["finish_reason"].as_str() {
                finish = Some(reason.to_owned())
            }
            let delta = &choice["delta"];
            let text = delta["content"].as_str().unwrap_or_default();
            if !text.is_empty()
                || delta["reasoning_content"]
                    .as_str()
                    .is_some_and(|s| !s.is_empty())
            {
                stats
                    .ttft
                    .get_or_insert(start.elapsed().as_secs_f64() * 1000.);
            }
            stats.update(&v);
            push(text.into(), stats.clone());
        }
    }
    Err("Conexão interrompida antes do fim da resposta".into())
}

pub fn payload(model: &str, effort: &str, messages: Vec<Value>) -> Value {
    json!({"model":model,"messages":messages,"reasoning_effort":effort,"stream":true,"stream_options":{"include_usage":true},"timings_per_token":true,"max_tokens":4096})
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn usage_overrides_partial() {
        let mut s = Stats::default();
        s.update(&json!({"timings":{"prompt_n":15,"cache_n":13,"predicted_n":1}}));
        assert_eq!(s.total, Some(29));
        s.update(&json!({"usage":{"completion_tokens":12,"total_tokens":40}}));
        assert_eq!((s.total, s.generated), (Some(40), Some(12)));
    }
    #[test]
    #[ignore = "requer llama-server local"]
    fn real_sse() {
        let server = inspect(URL, true);
        assert!(server.ready);
        let mut body = payload(
            &server.model,
            "off",
            vec![json!({"role":"user","content":"Say OK"})],
        );
        body["max_tokens"] = json!(16);
        let mut text = String::new();
        let mut last = Stats::default();
        let reason = tokio::runtime::Builder::new_current_thread()
            .enable_all()
            .build()
            .unwrap()
            .block_on(stream(URL, body, |s, stats| {
                text += &s;
                last = stats
            }))
            .unwrap();
        println!("{reason} {last:?}");
        assert!(
            !text.is_empty()
                && last.ttft.is_some()
                && last.total.is_some()
                && last.decode.is_some()
        );
    }
}
