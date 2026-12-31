//! Real hidden child and loopback HTTP, but no model, CUDA, or production port.
use super::*;
use crate::llama::demand::PcBridge;
use std::{
    net::{SocketAddr, TcpListener},
    os::windows::process::CommandExt,
    process::{Child, Command, Stdio},
    sync::{
        atomic::{AtomicBool, AtomicUsize, Ordering},
        Arc,
    },
    thread,
};
const MOCK: &str = r#"
from http.server import BaseHTTPRequestHandler, HTTPServer
import sys
class Fake(BaseHTTPRequestHandler):
    loading=True
    other=False
    def reply(self, code, data):
        self.send_response(code)
        self.send_header('Content-Type', 'text/event-stream' if self.command=='POST' else 'application/json')
        self.end_headers()
        self.wfile.write(data.encode())
    def do_GET(self):
        if self.path=='/health':
            if Fake.loading:
                Fake.loading=False
                self.reply(503,'{}')
            else:
                self.reply(200,'{}')
        elif self.path=='/v1/models' and not Fake.loading:
            self.reply(200,'{"data":[{"id":"controlled"}]}')
        elif self.path=='/slots':
            self.reply(200,'[{"is_processing":true}]' if Fake.other else '[]')
        elif self.path in ('/busy','/free'):
            Fake.other=self.path=='/busy'
            self.reply(200,'{}')
        else:
            self.reply(404,'{}')
    def do_POST(self):
        import json
        payload=json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        assert self.path=='/v1/chat/completions' and not Fake.loading
        assert payload['model']=='controlled'
        answer=payload['messages'][-1]['content']
        if answer=='lenta':
            import time
            time.sleep(2)
        data={'choices':[{'delta':{'content':'echo '+answer},'finish_reason':'stop'}]}
        self.reply(200,'data: '+json.dumps(data)+'\n\ndata: [DONE]\n\n')
HTTPServer(('127.0.0.1',int(sys.argv[1])),Fake).serve_forever()
"#;
fn fake(addr: SocketAddr) -> Result<Child, String> {
    Command::new("python.exe")
        .args(["-B", "-c", MOCK, &addr.port().to_string()])
        .creation_flags(0x08000000)
        .stdin(Stdio::null())
        .stdout(Stdio::null())
        .stderr(Stdio::null())
        .spawn()
        .map_err(|e| e.to_string())
}
fn until(mut done: impl FnMut() -> bool) {
    let since = Instant::now();
    while !done() {
        assert!(since.elapsed() < Duration::from_secs(18), "timeout");
        thread::sleep(Duration::from_millis(20));
    }
}
struct Fixture {
    chat: Chat,
    addr: SocketAddr,
    starts: Arc<AtomicUsize>,
    gaming: Arc<AtomicBool>,
}
impl Fixture {
    fn new() -> Self {
        let addr = TcpListener::bind("127.0.0.1:0")
            .unwrap()
            .local_addr()
            .unwrap();
        let dir = std::env::temp_dir().join(format!(
            "studio-demand-{}-{}",
            std::process::id(),
            addr.port()
        ));
        let starts = Arc::new(AtomicUsize::new(0));
        let count = starts.clone();
        let gaming = Arc::new(AtomicBool::new(false));
        let game = gaming.clone();
        let mut chat = Chat::new(dir.join("chat.json"));
        chat.manager = Manager::new(Config {
            addr,
            idle: Duration::from_secs(120),
            spawn: Box::new(move || {
                count.fetch_add(1, Ordering::Relaxed);
                let mut cmd = Command::new("python.exe");
                cmd.args(["-B", "-c", MOCK, &addr.port().to_string()]);
                crate::llama::guard::spawn(&cmd).map_err(|e| e.to_string())
            }),
            gaming: Box::new(move || game.load(Ordering::Acquire)),
        });
        Self {
            chat,
            addr,
            starts,
            gaming,
        }
    }
    fn send(&mut self, msg: &str) {
        self.chat.chats[0].add(msg.into(), false);
        self.chat.run();
        assert!(self.chat.waking.is_some() && self.chat.job.is_some());
        until(|| {
            self.chat.tick(true);
            !self.chat.busy()
        });
        assert_eq!(
            self.chat.chats[0].turns.last().unwrap().answer,
            format!("echo {msg}"),
            "{}",
            self.chat.notice
        );
    }
}
impl Drop for Fixture {
    fn drop(&mut self) {
        let _ = fs::remove_file(&self.chat.path);
        let _ = fs::remove_dir(self.chat.path.parent().unwrap());
    }
}
#[test]
fn demand_first_send_waits_reuses_and_idles_offscreen() {
    let mut f = Fixture::new();
    for _ in 0..8 {
        f.chat.tick(true)
    }
    assert_eq!(f.starts.load(Ordering::Relaxed), 0);
    f.send("primeira");
    f.send("segunda");
    assert_eq!(f.starts.load(Ordering::Relaxed), 1);
    let client = &f.chat.manager.client;
    assert!(client.owned());
    client.idle(1);
    until(|| !client.owned());
    f.send("de novo");
    assert_eq!(f.starts.load(Ordering::Relaxed), 2);
}
#[test]
fn demand_close_terminates_only_our_child() {
    let mut f = Fixture::new();
    f.send("oi");
    let client = f.chat.manager.client.clone();
    let addr = f.addr;
    assert!(client.owned());
    drop(f);
    assert!(!client.owned());
    assert!(TcpListener::bind(addr).is_ok());
}
#[test]
fn demand_cs2_releases_after_last_pc_or_chat_task() {
    let mut f = Fixture::new();
    f.gaming.store(true, Ordering::Release);
    let mut pc = PcBridge::new(f.chat.manager.client.clone());
    pc.observe(Some("pedido"));
    until(|| pc.reply()["qwen_pedido"] == "pedido");
    assert!(pc.reply()["qwen_erro"].is_null());
    f.send("simultânea");
    assert!(f.chat.manager.client.owned());
    assert_eq!(f.starts.load(Ordering::Relaxed), 1);
    pc.observe(None);
    until(|| !f.chat.manager.client.owned());
}
#[test]
fn demand_manual_stop_and_cancel_loading() {
    let mut f = Fixture::new();
    f.chat.chats[0].add("interromper".into(), false);
    f.chat.run();
    until(|| f.chat.manager.client.owned());
    f.chat.interrupt(false);
    until(|| !f.chat.manager.client.owned());
    assert!(!f.chat.busy());
    f.send("depois");
    f.chat.manager.client.stop();
    until(|| !f.chat.manager.client.owned());
}
#[test]
fn demand_external_survives_idle_stop_cs2_and_close() {
    struct External(Child);
    impl Drop for External {
        fn drop(&mut self) {
            let _ = self.0.kill();
            let _ = self.0.wait();
        }
    }
    let mut f = Fixture::new();
    let mut outside = External(fake(f.addr).unwrap());
    until(|| std::net::TcpStream::connect_timeout(&f.addr, Duration::from_millis(100)).is_ok());
    f.gaming.store(true, Ordering::Release);
    f.chat.manager.client.idle(1);
    f.send("externo");
    assert!(!f.chat.manager.client.owned());
    f.chat.manager.client.stop();
    assert_eq!(f.starts.load(Ordering::Relaxed), 0);
    drop(f);
    assert!(outside.0.try_wait().unwrap().is_none());
}
#[test]
fn demand_failure_keeps_message() {
    let mut f = Fixture::new();
    f.chat.manager = Manager::new(Config {
        addr: f.addr,
        spawn: Box::new(|| Err("Modelo ausente".into())),
        ..Default::default()
    });
    f.chat.chats[0].add("não perder".into(), false);
    f.chat.run();
    until(|| {
        f.chat.tick(false);
        !f.chat.busy()
    });
    assert_eq!(f.chat.notice, "Modelo ausente");
    assert_eq!(f.chat.chats[0].turns[0].question, "não perder");
    assert!(!f.chat.manager.client.owned());
}

#[test]
fn demand_frozen_before_ready_and_during_stream() {
    let mut f = Fixture::new();
    f.chat.manager.client.idle(1);
    f.gaming.store(true, Ordering::Release);
    f.chat.chats[0].add("lenta".into(), false);
    f.chat.run();
    // No tick at all, including the transition from HTTP 503 to 200.
    until(|| f.chat.manager.client.owned());
    thread::sleep(Duration::from_millis(1800));
    assert!(f.chat.manager.client.owned());
    until(|| !f.chat.manager.client.owned());
    assert!(f.chat.busy()); // End is still in the UI mailbox.
    until(|| {
        f.chat.tick(false);
        !f.chat.busy()
    });
    assert_eq!(f.chat.chats[0].turns[0].answer, "echo lenta");
}

#[test]
fn demand_shared_controller_outlives_frozen_chat() {
    let mut f = Fixture::new();
    let mut pc = PcBridge::new(f.chat.manager.client.clone());
    pc.observe(Some("controle"));
    until(|| pc.reply()["qwen_pedido"] == "controle");
    f.chat.manager.client.idle(1);
    f.chat.chats[0].add("rápido".into(), false);
    f.chat.run();
    thread::sleep(Duration::from_millis(1600));
    assert!(f.chat.manager.client.owned());
    pc.observe(None);
    until(|| !f.chat.manager.client.owned());
    f.chat.tick(false);
    assert_eq!(f.chat.chats[0].turns[0].answer, "echo rápido");
}

#[test]
fn demand_other_active_slot_prevents_idle_and_manual_shutdown() {
    let mut f = Fixture::new();
    f.send("teste");
    let http = reqwest::blocking::Client::builder()
        .no_proxy()
        .timeout(Duration::from_secs(3))
        .build()
        .unwrap();
    let signal = |path: &str| {
        http.get(format!("http://{}/{path}", f.addr))
            .send()
            .unwrap()
            .error_for_status()
            .unwrap()
    };
    signal("busy");
    let manager = &f.chat.manager.client;
    manager.idle(1);
    manager.stop();
    thread::sleep(Duration::from_millis(1500));
    assert!(manager.owned());
    signal("free");
    until(|| !manager.owned());
}
