//! The only process we may terminate is the child whose handle we retained.
//! The worker sleeps without polling while no one needs a model and we own none.
use super::{guard, inspect, Server};
use std::{
    io::ErrorKind,
    net::{SocketAddr, TcpStream},
    path::Path,
    process::Command,
    sync::{
        atomic::{AtomicBool, Ordering},
        mpsc::{self, Receiver, Sender, TryRecvError},
        Arc,
    },
    thread,
    time::{Duration, Instant},
};

const EXE: &str = r"C:\llama.cpp\llama-server.exe";
pub const LIBRARY: &str = r"C:\models";
pub const SELECTION: &str = ".relay-model";

pub fn local_files(dir: &Path) -> std::io::Result<Vec<(String, u64)>> {
    let mut files = Vec::new();
    for entry in std::fs::read_dir(dir)? {
        let entry = entry?;
        let Ok(name) = entry.file_name().into_string() else {
            continue;
        };
        let key = name.to_ascii_lowercase();
        if !key.ends_with(".gguf") || key.contains("mmproj") {
            continue;
        }
        let meta = entry.metadata()?;
        if !meta.is_file() || meta.len() == 0 {
            continue;
        }
        let mut bytes = meta.len();
        if let Some((prefix, total)) = name[..name.len() - 5].rsplit_once("-of-") {
            let Some(base) = prefix.strip_suffix("-00001") else {
                continue;
            };
            let Ok(n) = total.parse::<usize>() else {
                continue;
            };
            if total.len() != 5 || !(1..=99999).contains(&n) {
                continue;
            }
            for i in 2..=n {
                let path = dir.join(format!("{base}-{i:05}-of-{total}.gguf"));
                match path.metadata() {
                    Ok(meta) if meta.is_file() && meta.len() > 0 => {
                        bytes = bytes.saturating_add(meta.len())
                    }
                    _ => {
                        bytes = 0;
                        break;
                    }
                }
            }
        }
        if bytes > 0 {
            files.push((name, bytes));
        }
    }
    files.sort();
    Ok(files)
}

pub fn selected(dir: &Path) -> Result<String, String> {
    let files = local_files(dir).map_err(|e| e.to_string())?;
    let name = match std::fs::read_to_string(dir.join(SELECTION)) {
        Ok(name) => name.trim().to_owned(),
        Err(e) if e.kind() == ErrorKind::NotFound && files.len() == 1 => {
            return Ok(files[0].0.clone())
        }
        Err(e) if e.kind() == ErrorKind::NotFound => {
            return Err("Escolha um GGUF local em Modelos.".into())
        }
        Err(e) => return Err(e.to_string()),
    };
    files
        .into_iter()
        .find(|f| f.0 == name)
        .map(|f| f.0)
        .ok_or_else(|| "Modelo indisponível. Escolha outro em Modelos.".into())
}
const FLAGS:&str="-c 32768 -np 2 --kv-unified -fa on --load-mode mmap --lazy-mode on --temp 1.0 --top-p 0.95 --top-k 20 --min-p 0.01 --presence-penalty 1.5 --port 8080 --host 127.0.0.1";

fn command(exe: &Path, model: &Path) -> Result<Command, String> {
    for (name, path) in [("Executável llama-server", exe), ("Modelo GGUF", model)] {
        if !path.is_file() {
            return Err(format!("{name} não encontrado em {}", path.display()));
        }
    }
    let mut cmd = Command::new(exe);
    cmd.arg("-m").arg(model).args(FLAGS.split_whitespace());
    Ok(cmd)
}
fn cs2() -> bool {
    use winapi::um::{
        handleapi::{CloseHandle, INVALID_HANDLE_VALUE},
        tlhelp32::*,
    };
    // One read-only snapshot, only while an owned model is idle.
    unsafe {
        let h = CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0);
        if h == INVALID_HANDLE_VALUE {
            return false;
        }
        let mut entry: PROCESSENTRY32W = std::mem::zeroed();
        entry.dwSize = std::mem::size_of_val(&entry) as u32;
        let mut ok = Process32FirstW(h, &mut entry);
        let mut found = false;
        while ok != 0 {
            let len = entry
                .szExeFile
                .iter()
                .position(|x| *x == 0)
                .unwrap_or(entry.szExeFile.len());
            if len == 7
                && String::from_utf16_lossy(&entry.szExeFile[..len]).eq_ignore_ascii_case("cs2.exe")
            {
                found = true;
                break;
            }
            ok = Process32NextW(h, &mut entry)
        }
        CloseHandle(h);
        found
    }
}

pub(crate) struct Config {
    pub addr: SocketAddr,
    pub idle: Duration,
    pub spawn: Box<dyn Fn() -> Result<guard::Guard, String> + Send>,
    pub gaming: Box<dyn Fn() -> bool + Send>,
}
impl Default for Config {
    fn default() -> Self {
        Self {
            addr: "127.0.0.1:8080".parse().unwrap(),
            idle: Duration::from_secs(120),
            gaming: Box::new(cs2),
            spawn: Box::new(|| {
                let dir = Path::new(LIBRARY);
                let cmd = command(Path::new(EXE), &dir.join(selected(dir)?))?;
                if cfg!(test) {
                    return Err("Inicialização real desativada no teste".into());
                }
                guard::spawn(&cmd).map_err(|e| format!("Não foi possível iniciar o modelo · {e}"))
            }),
        }
    }
}

type Reply = Result<Server, String>;
enum Control {
    Acquire(Sender<Reply>),
    Warm(Sender<Reply>),
    Release,
    Stop,
    Idle(Duration),
    Close,
}
#[derive(Clone)]
pub struct Client {
    tx: Sender<Control>,
    owned: Arc<AtomicBool>,
    busy: Arc<AtomicBool>,
}
pub struct Lease {
    tx: Sender<Control>,
    rx: Receiver<Reply>,
}
impl Drop for Lease {
    fn drop(&mut self) {
        let _ = self.tx.send(Control::Release);
    }
}
impl Lease {
    pub fn result(&self) -> Option<Reply> {
        match self.rx.try_recv() {
            Ok(r) => Some(r),
            Err(TryRecvError::Empty) => None,
            Err(_) => Some(Err("Gerenciador local encerrado.".into())),
        }
    }
}
impl Client {
    pub fn acquire(&self) -> Lease {
        let (tx, rx) = mpsc::channel();
        let _ = self.tx.send(Control::Acquire(tx));
        Lease {
            tx: self.tx.clone(),
            rx,
        }
    }
    pub fn warm(&self) -> Lease {
        let (tx, rx) = mpsc::channel();
        let _ = self.tx.send(Control::Warm(tx));
        Lease {
            tx: self.tx.clone(),
            rx,
        }
    }
    pub fn busy(&self) -> bool {
        self.busy.load(Ordering::Acquire)
    }
    pub fn owned(&self) -> bool {
        self.owned.load(Ordering::Acquire)
    }
    pub fn stop(&self) {
        let _ = self.tx.send(Control::Stop);
    }
    pub fn idle(&self, seconds: u64) {
        let _ = self.tx.send(Control::Idle(Duration::from_secs(seconds)));
    }
}
// Reuse the authenticated backend status channel. The Python controller
// keeps the same request ID until all capture/approval steps have finished.
pub struct PcBridge {
    client: Client,
    task: Option<(String, Lease)>,
    reply: serde_json::Value,
    last: Instant,
}
impl PcBridge {
    pub fn new(client: Client) -> Self {
        Self {
            client,
            task: None,
            reply: serde_json::json!({}),
            last: Instant::now(),
        }
    }
    pub fn active(&self) -> bool {
        self.task.is_some()
    }
    pub fn observe(&mut self, id: Option<&str>) {
        self.last = Instant::now();
        if id != self.task.as_ref().map(|(s, _)| s.as_str()) {
            self.task = id.map(|s| (s.to_string(), self.client.acquire()));
            self.reply = serde_json::json!({});
        }
    }
    pub fn reply(&mut self) -> serde_json::Value {
        if self.last.elapsed() > Duration::from_secs(15) {
            self.observe(None)
        }
        if let Some((id, lease)) = &self.task {
            if self.reply.get("qwen_pedido").is_none() {
                if let Some(r) = lease.result() {
                    self.reply = serde_json::json!({"qwen_pedido":id,"qwen_erro":r.err()});
                }
            }
        }
        self.reply.clone()
    }
}

pub struct Manager {
    pub client: Client,
    worker: Option<thread::JoinHandle<()>>,
}
impl Manager {
    pub(crate) fn new(config: Config) -> Self {
        let (tx, rx) = mpsc::channel();
        let owned = Arc::new(AtomicBool::new(false));
        let busy = Arc::new(AtomicBool::new(false));
        let client = Client {
            tx,
            owned: owned.clone(),
            busy: busy.clone(),
        };
        let worker = thread::spawn(move || serve(config, rx, owned, busy));
        Self {
            client,
            worker: Some(worker),
        }
    }
}
impl Drop for Manager {
    fn drop(&mut self) {
        let _ = self.client.tx.send(Control::Close);
        if let Some(w) = self.worker.take() {
            let _ = w.join();
        }
    }
}

struct Owned {
    child: Option<guard::Guard>,
    flag: Arc<AtomicBool>,
}
impl Drop for Owned {
    fn drop(&mut self) {
        self.child.take();
        self.flag.store(false, Ordering::Release);
    }
}
fn exited(child: &mut Option<Owned>) -> Option<String> {
    let status = child.as_ref()?.child.as_ref()?.status()?;
    child.take();
    Some(format!(
        "O llama-server encerrou ({status}). Confira o modelo e a memória disponível."
    ))
}

// A different client can be using the Studio-owned listener. Check slots
// only at the shutdown boundary, never poll a server we did not start.
fn processing(url: &str) -> bool {
    let result = || -> Option<bool> {
        let client = reqwest::blocking::Client::builder()
            .no_proxy()
            .redirect(reqwest::redirect::Policy::none())
            .timeout(Duration::from_secs(1))
            .build()
            .ok()?;
        let slots = client
            .get(format!("{url}/slots"))
            .send()
            .ok()?
            .error_for_status()
            .ok()?
            .json::<serde_json::Value>()
            .ok()?;
        Some(slots.as_array()?.iter().any(|s| s["is_processing"] == true))
    };
    result().unwrap_or(false)
}

fn serve(mut config: Config, rx: Receiver<Control>, owned: Arc<AtomicBool>, busy: Arc<AtomicBool>) {
    let url = format!("http://{}", config.addr);
    let mut child = None;
    let mut users = 0usize;
    let mut pending: Vec<Sender<Reply>> = vec![];
    let mut since = Instant::now();
    let mut idle = Instant::now();
    let mut launching = false;
    let mut warm_pending = false;
    loop {
        let interval = if !pending.is_empty() {
            Duration::from_millis(500)
        } else if users == 0 && child.is_some() {
            Duration::from_secs(1).min(config.idle.saturating_sub(idle.elapsed()))
        } else {
            Duration::from_secs(3600)
        };
        match rx.recv_timeout(interval) {
            Ok(Control::Close) | Err(mpsc::RecvTimeoutError::Disconnected) => break,
            Ok(Control::Idle(d)) => config.idle = d,
            Ok(Control::Stop) => {
                if users == 0 && child.is_some() && !processing(&url) {
                    child.take();
                }
                continue;
            }
            Ok(Control::Acquire(reply)) => {
                users += 1;
                busy.store(true, Ordering::Release);
                if pending.is_empty() {
                    since = Instant::now();
                    launching = false;
                }
                pending.push(reply);
            }
            Ok(Control::Warm(reply)) => {
                users += 1;
                busy.store(true, Ordering::Release);
                if pending.is_empty() {
                    since = Instant::now();
                    launching = false;
                }
                warm_pending = true;
                pending.push(reply);
            }
            Ok(Control::Release) => {
                users = users.saturating_sub(1);
                if users == 0 {
                    busy.store(false, Ordering::Release);
                    warm_pending = false;
                    idle = Instant::now();
                    if !pending.is_empty() {
                        pending.clear();
                        if launching {
                            child.take();
                        }
                    }
                }
            }
            Err(mpsc::RecvTimeoutError::Timeout) => {}
        }
        let exit = exited(&mut child);
        if users == 0
            && child.is_some()
            && (idle.elapsed() >= config.idle
                || (idle.elapsed() >= Duration::from_millis(800) && (config.gaming)()))
        {
            if processing(&url) {
                idle = Instant::now()
            } else {
                child.take();
            }
        }
        if pending.is_empty() {
            continue;
        }
        let check = || -> Result<Option<Server>, String> {
            if since.elapsed() >= Duration::from_secs(180) {
                return Err("O modelo não ficou pronto em 3 minutos.".into());
            }
            if launching {
                if let Some(e) = exit {
                    return Err(e);
                }
            }
            // CS2 aberto durante pré-aquecimento cancela o load.
            if warm_pending && (config.gaming)() {
                if launching {
                    child.take();
                }
                return Err("CS2 aberto · modelo descarregado".into());
            }
            // Never launch a second process on HTTP errors, timeouts, or a 503 during load.
            if child.is_none() {
                match TcpStream::connect_timeout(&config.addr, Duration::from_secs(4)) {
                    Err(e) if e.kind() == ErrorKind::ConnectionRefused => {
                        let process = (config.spawn)()?;
                        owned.store(true, Ordering::Release);
                        child = Some(Owned {
                            child: Some(process),
                            flag: owned.clone(),
                        });
                        launching = true;
                        return Ok(None);
                    }
                    Err(e) => return Err(format!("Falha ao verificar a porta local · {e}")),
                    Ok(_) => {}
                }
            }
            #[allow(unused_mut)]
            let mut s = inspect(&url, false);
            #[cfg(test)]
            {
                s.fixture = Some(config.addr);
            }
            if s.ready {
                return Ok(Some(s));
            }
            if s.loading || s.error.is_empty() {
                return Ok(None);
            }
            Err(s.error)
        };
        let reply = match check() {
            Ok(None) => continue,
            Ok(Some(s)) => Ok(s),
            Err(e) => {
                if launching {
                    child.take();
                }
                Err(e)
            }
        };
        for tx in pending.drain(..) {
            let _ = tx.send(reply.clone());
        }
    }
}

#[test]
fn demand_missing_binary_and_model_report_paths() {
    let missing = Path::new("absent-llama-fixture.exe");
    let exe = std::env::current_exe().unwrap();
    let e = command(missing, missing).unwrap_err();
    assert!(e.contains("Executável") && e.contains("absent-llama"));
    let e = command(&exe, missing).unwrap_err();
    assert!(e.contains("Modelo") && e.contains("absent-llama"));
    let cmd = command(&exe, &exe).unwrap();
    assert_eq!(cmd.get_args().count(), 2 + FLAGS.split_whitespace().count());
}

#[test]
fn relay_split_gguf() {
    use std::fs;
    let dir=std::env::temp_dir().join(format!("relay-fixture-{:x}",rand::random::<u64>()));
    fs::create_dir(&dir).unwrap();
    let first="a-00001-of-00002.gguf";
    let second="a-00002-of-00002.gguf";
    fs::write(dir.join(first),b"abc").unwrap();
    assert!(selected(&dir).is_err());
    fs::write(dir.join(second),b"def").unwrap();
    assert_eq!(local_files(&dir).unwrap(),vec![(first.into(),6)]);
    assert_eq!(selected(&dir).unwrap(),first);
    for file in [first,second] {fs::remove_file(dir.join(file)).unwrap();}
    fs::remove_dir(dir).unwrap();
}
