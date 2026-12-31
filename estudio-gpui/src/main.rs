#![windows_subsystem = "windows"]

mod api_proxy;
mod composer;
mod download;
mod llama;
mod local;
mod models;
mod theme;
use composer::Popup;
use models::logo;

use gpui::prelude::*;
use gpui::Focusable;
use gpui::{
    div, px, rgb, size, App, Bounds, Context, Entity, InteractiveElement, MouseButton, Render,
    SharedString, Subscription, Window, WindowBounds, WindowOptions,
};
use gpui_component::input::{Input, InputEvent, InputState, Textarea, TextareaState};
use gpui_platform::application;

use local::Chat;
use serde_json::json;
use std::borrow::Cow;
use std::path::PathBuf;
use std::process::{Child, Command, Stdio};
use std::sync::mpsc::{channel, Receiver};
use std::sync::{Arc, Mutex};
use std::time::Instant;

#[derive(Default)]
struct BackendConn {
    child: Option<Child>,
    rx: Option<Receiver<String>>,
    url: Option<String>,
    token: Option<String>,
    starting: bool,
    start_at: Option<Instant>,
    error: Option<String>,
}

#[derive(Default, Clone)]
struct BackendUiState {
    polling: bool,
    switching: bool,
    pub tela: serde_json::Value,
    pub tela_aviso: String,
}

struct Studio {
    checked: Instant,
    transfer: Option<download::Transfer>,
    catalog: models::Catalog,
    local_model: String,
    model_note: String,
    history_search: Entity<InputState>,
    search_state: Entity<InputState>,
    details_open: bool,
    pc_requested: bool,
    terminal_dirty: Arc<std::sync::atomic::AtomicBool>,
    git_notice: String,
    section: usize,
    chat: Chat,
    popup: Popup,
    checked_unload: Instant,
    unloading: bool,
    input_state: Entity<TextareaState>,
    git_branch: String,
    git_status: String,
    git_last: String,
    git_commit_state: Entity<InputState>,
    terminal_command_state: Entity<InputState>,
    tela_command_state: Entity<InputState>,
    api_key_name_state: Entity<InputState>,
    terminal_output: Arc<Mutex<String>>,
    terminal_running: Arc<Mutex<bool>>,
    terminal_child: Arc<Mutex<Option<Child>>>,
    terminal_history: Vec<String>,
    last_generated_key: Option<String>,
    backend: Arc<Mutex<BackendConn>>,
    backend_state: Arc<Mutex<BackendUiState>>,
    http_client: reqwest::blocking::Client,
    _subs: Vec<Subscription>,
}

impl Studio {
    fn new(window: &mut Window, cx: &mut Context<Self>) -> Self {
        let root = project_root();
        let chat_path = root.join("dados").join("chat-local.json");
        let chat = Chat::new(chat_path);
        let input_state = cx.new(|cx| {
            TextareaState::new(window, cx)
                .auto_grow(2, 6)
                .submit_on_enter(true)
                .placeholder("Pergunte ou descreva uma tarefa…")
        });
        let git_commit_state =
            cx.new(|cx| InputState::new(window, cx).placeholder("Mensagem do commit"));
        let terminal_command_state =
            cx.new(|cx| InputState::new(window, cx).placeholder("Comando"));
        let tela_command_state =
            cx.new(|cx| InputState::new(window, cx).placeholder("O que você quer fazer no PC?"));
        let api_key_name_state =
            cx.new(|cx| InputState::new(window, cx).placeholder("Nome da chave"));
        let search_state = cx.new(|cx| {
            InputState::new(window, cx).placeholder("Buscar modelos GGUF no Hugging Face…")
        });
        let history_search =
            cx.new(|cx| InputState::new(window, cx).placeholder("Buscar conversas"));
        let subs = vec![
            cx.subscribe_in(&history_search, window, |_, _, _: &InputEvent, _, cx| {
                cx.notify()
            }),
            cx.subscribe_in(&search_state, window, |this, _, ev: &InputEvent, _, cx| {
                if matches!(ev, InputEvent::PressEnter { .. }) {
                    this.catalog
                        .search(this.search_state.read(cx).value().trim().to_owned());
                    cx.notify()
                }
            }),
            cx.subscribe_in(
                &terminal_command_state,
                window,
                |this, _, ev: &InputEvent, w, cx| {
                    if matches!(ev, InputEvent::PressEnter { .. }) {
                        this.terminal_submit(w, cx)
                    }
                },
            ),
            cx.subscribe_in(&input_state, window, {
                let input_state = input_state.clone();
                move |this, _, ev: &InputEvent, window, cx| {
                    if matches!(ev, InputEvent::Change) {
                        this.popup = Popup::None;
                        cx.notify();
                    }
                    if let InputEvent::PressEnter { shift: false, .. } = ev {
                        let value = input_state.read(cx).value().to_string();
                        if !value.trim().is_empty() {
                            this.send_message(&value, window, cx);
                            input_state.update(cx, |s, cx| s.set_value("", window, cx));
                        }
                    }
                }
            }),
        ];
        let mut catalog = models::Catalog::default();
        catalog.search(String::new());
        let mut studio = Self {
            checked: Instant::now() - std::time::Duration::from_secs(2),
            transfer: None,
            catalog,
            history_search,
            local_model: llama::demand::selected(std::path::Path::new(llama::demand::LIBRARY))
                .unwrap_or_default(),
            model_note: String::new(),
            search_state,
            details_open: true,
            pc_requested: false,
            terminal_dirty: Default::default(),
            git_notice: String::new(),
            section: 7,
            chat,
            input_state,
            popup: if capture() && std::env::var("ESTUDIO_POPOVER").as_deref() == Ok("effort") {
                Popup::Effort
            } else {
                Popup::None
            },
            checked_unload: Instant::now(),
            unloading: false,
            git_branch: String::new(),
            git_status: String::new(),
            git_last: String::new(),
            git_commit_state,
            terminal_command_state,
            tela_command_state,
            api_key_name_state,
            terminal_output: Arc::new(Mutex::new(String::new())),
            terminal_running: Arc::new(Mutex::new(false)),
            terminal_child: Arc::new(Mutex::new(None)),
            terminal_history: Vec::new(),
            last_generated_key: None,
            backend: Arc::new(Mutex::new(BackendConn::default())),
            backend_state: Arc::new(Mutex::new(BackendUiState {
                ..Default::default()
            })),
            http_client: reqwest::blocking::Client::new(),
            _subs: subs,
        };
        if let Ok(v) = std::env::var("ESTUDIO_SECTION") {
            studio.section = match v.as_str() {
                "modelos" => 13,
                "agentes" => 8,
                "git" => 9,
                "terminal" => 10,
                "uso" => 11,
                "api" => 12,
                "conversa" => 7,
                _ => 7,
            };
        }
        cx.spawn(async move |this, cx| loop {
            cx.background_executor()
                .timer(std::time::Duration::from_millis(240))
                .await;
            if this
                .update(cx, |s, cx| {
                    if s.transfer.is_some()
                        || s.unloading
                        || s.catalog.pending.is_some()
                        || s.pc_requested
                        || s.backend.lock().unwrap().url.is_some()
                        || s.chat.busy()
                        || s.chat.prewarm_lease.is_some()
                        || s.chat.agents.request.is_some()
                        || s.chat.agents.accounts_rx.is_some()
                        || s.section == 10
                            && (*s.terminal_running.lock().unwrap()
                                || s.terminal_dirty
                                    .swap(false, std::sync::atomic::Ordering::Relaxed))
                    {
                        cx.notify()
                    }
                })
                .is_err()
            {
                break;
            }
        })
        .detach();
        studio
    }

    fn send_message(&mut self, value: &str, window: &mut Window, cx: &mut Context<Self>) {
        self.popup = Popup::None;
        let value = value.trim().to_string();
        if value.is_empty() {
            return;
        }
        let busy = self.chat.busy();
        let idx = self.chat.index;
        let c = &mut self.chat.chats[idx];
        if busy {
            c.draft = value;
            self.chat.enqueue();
            self.chat.save();
        } else {
            c.draft = value;
            let msg = std::mem::take(&mut c.draft);
            if self.chat.editing {
                c.turns.truncate(c.last_user());
                self.chat.editing = false;
            }
            c.add(msg.trim().to_string(), false);
            self.chat.run();
        }
        cx.notify();
        let _ = window;
    }

    fn refresh_git(&mut self) {
        let root = project_root();
        let dir = root.clone();
        self.git_branch =
            crate::local::workspace::git_pub(&dir, &["rev-parse", "--abbrev-ref", "HEAD"])
                .unwrap_or_else(|e| e);
        self.git_status =
            crate::local::workspace::git_pub(&dir, &["status", "--short"]).unwrap_or_else(|e| e);
        self.git_last = crate::local::workspace::git_pub(&dir, &["log", "-1", "--oneline"])
            .unwrap_or_else(|e| e);
    }

    fn run_terminal(&mut self, cmd: String) {
        if cmd.trim().is_empty() {
            return;
        }
        self.terminal_history.push(cmd.clone());
        let out = self.terminal_output.clone();
        let running = self.terminal_running.clone();
        let dirty = self.terminal_dirty.clone();
        let child_slot = self.terminal_child.clone();
        *running.lock().unwrap() = true;
        *out.lock().unwrap() = String::new();
        std::thread::spawn(move || {
            use std::os::windows::process::CommandExt;
            let mut c = Command::new("cmd.exe");
            c.current_dir(project_root())
                .args(["/D", "/C", &cmd])
                .stdout(Stdio::piped())
                .stderr(Stdio::piped())
                .creation_flags(0x08000000);
            let mut child = match c.spawn() {
                Ok(ch) => ch,
                Err(e) => {
                    *out.lock().unwrap() = format!("erro: {e}");
                    *running.lock().unwrap() = false;
                    dirty.store(true, std::sync::atomic::Ordering::Relaxed);
                    return;
                }
            };
            let stdout = child.stdout.take();
            let stderr = child.stderr.take();
            *child_slot.lock().unwrap() = Some(child);
            if let Some(s) = stdout {
                let out2 = out.clone();
                std::thread::spawn(move || {
                    use std::io::Read;
                    let mut buf = [0u8; 4096];
                    let mut r = s;
                    loop {
                        match r.read(&mut buf) {
                            Ok(0) => break,
                            Ok(n) => {
                                let chunk = String::from_utf8_lossy(&buf[..n]);
                                out2.lock().unwrap().push_str(&chunk);
                            }
                            Err(_) => break,
                        }
                    }
                });
            }
            if let Some(s) = stderr {
                let out2 = out.clone();
                std::thread::spawn(move || {
                    use std::io::Read;
                    let mut buf = [0u8; 4096];
                    let mut r = s;
                    loop {
                        match r.read(&mut buf) {
                            Ok(0) => break,
                            Ok(n) => {
                                let chunk = String::from_utf8_lossy(&buf[..n]);
                                out2.lock().unwrap().push_str(&chunk);
                            }
                            Err(_) => break,
                        }
                    }
                });
            }
            loop {
                let mut slot = child_slot.lock().unwrap();
                if !matches!(slot.as_mut().map(|ch| ch.try_wait()), Some(Ok(None))) {
                    slot.take();
                    break;
                }
                drop(slot);
                std::thread::sleep(std::time::Duration::from_millis(80));
            }
            *running.lock().unwrap() = false;
            dirty.store(true, std::sync::atomic::Ordering::Relaxed);
        });
    }
}

fn project_root() -> PathBuf {
    let exe = std::env::current_exe().unwrap();
    exe.parent()
        .unwrap()
        .parent()
        .unwrap()
        .parent()
        .unwrap()
        .parent()
        .unwrap()
        .to_path_buf()
}

use gpui::{relative, AnyElement, Div, FontWeight};
use theme::*;

const SECTIONS: [(usize, &str, &str); 6] = [
    (13, "\u{e977}", "Modelos"),
    (8, "\u{e716}", "Agentes"),
    (9, "\u{e8ab}", "Git"),
    (10, "\u{e756}", "Terminal"),
    (11, "\u{e9d2}", "Uso de tokens"),
    (12, "\u{e968}", "API local"),
];
fn capture() -> bool {
    std::env::var("ESTUDIO_CAPTURE").as_deref() == Ok("1")
}
fn stack() -> Div {
    div().flex().flex_col().min_w(px(0.))
}
fn row() -> Div {
    div().flex().items_center().gap(px(SP_3)).min_w(px(0.))
}
fn text(s: impl Into<String>) -> Div {
    div().child(SharedString::from(s.into()))
}
fn sub(s: impl Into<String>) -> Div {
    text(s)
        .text_size(px(FONT_MD))
        .text_color(rgb(TEXT_SECONDARY))
}
fn muted(s: impl Into<String>) -> Div {
    text(s)
        .text_size(px(FONT_SM))
        .text_color(rgb(TEXT_TERTIARY))
}
fn title(s: impl Into<String>) -> Div {
    text(s).font_weight(FontWeight::SEMIBOLD)
}
fn code(s: impl Into<String>) -> Div {
    text(s)
        .font_family("Consolas")
        .text_size(px(FONT_BASE))
        .line_height(px(21.))
}
fn icon(s: &'static str) -> Div {
    text(s)
        .font_family("Segoe Fluent Icons")
        .text_size(px(16.))
        .flex_shrink_0()
}
fn tile(s: &'static str) -> Div {
    row()
        .size(px(34.))
        .justify_center()
        .bg(rgb(ACCENT_SOFT))
        .text_color(rgb(ACCENT))
        .rounded(px(RADIUS_INNER))
        .child(icon(s))
}
fn card() -> Div {
    stack()
        .flex_shrink_0()
        .border_1()
        .border_color(rgb(BORDER_SUBTLE))
        .bg(rgb(SURFACE_2))
        .rounded(px(RADIUS_CARD))
        .p(px(18.))
        .gap(px(SP_3))
}
fn line() -> Div {
    row()
        .py(px(SP_3))
        .border_b_1()
        .border_color(rgb(BORDER_SUBTLE))
        .flex_shrink_0()
}
fn button(s: &'static str, primary: bool) -> Div {
    row()
        .flex_shrink_0()
        .cursor_pointer()
        .justify_center()
        .h(px(34.))
        .px(px(SP_3))
        .rounded(px(RADIUS_INNER))
        .text_size(px(FONT_MD))
        .font_weight(FontWeight::SEMIBOLD)
        .bg(rgb(if primary { ACCENT } else { SURFACE_3 }))
        .text_color(rgb(if primary { BG } else { TEXT_PRIMARY }))
        .hover(move |v| v.bg(rgb(if primary { ACCENT_HOVER } else { BORDER })))
        .child(s)
}
fn field(state: &Entity<InputState>) -> Div {
    div().flex_1().min_w(px(0.)).child(Input::new(state))
}
fn empty(symbol: &'static str, label: &str, detail: &str) -> Div {
    row().py(px(SP_4)).child(tile(symbol)).child(
        stack()
            .flex_1()
            .gap(px(SP_1))
            .child(title(label))
            .child(sub(detail)),
    )
}
fn page(id: &'static str, body: Div) -> AnyElement {
    stack()
        .flex_1()
        .min_h(px(0.))
        .id(id)
        .overflow_y_scroll()
        .items_center()
        .child(
            body.w_full()
                .max_w(px(CONTENT_MAX))
                .flex_shrink_0()
                .p(px(SP_6))
                .gap(px(SP_6)),
        )
        .into_any_element()
}
fn number(n: u64) -> String {
    let s = n.to_string();
    s.chars().enumerate().fold(String::new(), |mut a, (i, c)| {
        if i > 0 && (s.len() - i) % 3 == 0 {
            a.push('.')
        }
        a.push(c);
        a
    })
}
fn model_label(name: &str) -> &str {
    let file = name.rsplit(['/', '\\']).next().unwrap_or("").trim();
    if file.is_empty() || file == "None" {
        "Modelo local"
    } else {
        file.strip_suffix(".gguf").unwrap_or(file)
    }
}
fn short_model(name: &str) -> (String, &str) {
    let stem = model_label(name);
    let (base, quant) = stem
        .rsplit_once('-')
        .filter(|(_, q)| {
            let q = q.to_ascii_uppercase();
            q.starts_with("IQ")
                || q.starts_with('Q') && q.as_bytes().get(1).is_some_and(u8::is_ascii_digit)
                || matches!(q.as_str(), "BF16" | "F16" | "F32")
        })
        .unwrap_or((stem, ""));
    let mut parts = base.split('-').collect::<Vec<_>>();
    if let Some(i) = parts.iter().position(|part| {
        part.ends_with('B') && part.chars().next().is_some_and(|c| c.is_ascii_digit())
    }) {
        parts.truncate(i + 1);
    }
    (parts.join(" "), quant)
}
fn mark() -> Div {
    let mut glyph = row().gap(px(3.)).justify_center();
    for (i, h) in [9., 18., 26., 18., 9.].into_iter().enumerate() {
        glyph = glyph.child(
            div()
                .rounded(px(3.))
                .w(px(4.))
                .h(px(h))
                .bg(rgb([0x796bc2, 0x9988ec, 0xc4baff, 0x9988ec, 0x796bc2][i])),
        );
    }
    glyph
}
fn meter(f: f64) -> Div {
    div()
        .h(px(6.))
        .w_full()
        .rounded(px(RADIUS_SM))
        .bg(rgb(SURFACE_3))
        .child(
            div()
                .h_full()
                .rounded(px(RADIUS_SM))
                .bg(rgb(ACCENT))
                .w(relative((f / 100.).clamp(0., 1.) as f32)),
        )
}
fn stat(label: &str, value: String) -> Div {
    card()
        .flex_1()
        .gap(px(SP_1))
        .child(sub(label))
        .child(title(value).text_size(px(FONT_XL)).truncate())
}
fn nav(active: bool) -> Div {
    row()
        .h(px(36.))
        .px(px(SP_3))
        .rounded(px(RADIUS_INNER))
        .flex_shrink_0()
        .cursor_pointer()
        .bg(rgb(if active { ACCENT_SOFT } else { SURFACE_1 }))
        .hover(move |s| if active { s } else { s.bg(rgb(SURFACE_3)) })
        .text_color(rgb(if active { ACCENT } else { TEXT_SECONDARY }))
        .text_size(px(FONT_MD))
        .font_weight(if active {
            FontWeight::SEMIBOLD
        } else {
            FontWeight::NORMAL
        })
}

impl Render for Studio {
    fn render(&mut self, window: &mut Window, cx: &mut Context<Self>) -> impl IntoElement {
        self.poll_backend();
        if let Some(result) = self
            .transfer
            .as_ref()
            .and_then(|t| t.result.try_recv().ok())
        {
            self.transfer = None;
            self.model_note = match result {
                Ok(()) => {
                    self.catalog.search(String::new());
                    if self.local_model.is_empty() {
                        self.local_model =
                            llama::demand::selected(std::path::Path::new(llama::demand::LIBRARY))
                                .unwrap_or_default();
                    }
                    "Download concluído. Tamanho e SHA-256 verificados.".into()
                }
                Err(e) => e,
            };
        }
        if self.unloading
            && self.checked_unload.elapsed().as_secs() >= 10
            && self.chat.manager.client.owned()
        {
            self.unloading = false;
            self.model_note =
                "O servidor ainda está em uso. Tente novamente após a geração.".into();
            self.chat.notice = self.model_note.clone();
        }

        if self.section != 7 {
            self.popup = Popup::None;
        }
        if self.unloading && !self.chat.manager.client.owned() {
            self.unloading = false;
            self.chat.server = Default::default();
            self.model_note = "Servidor local encerrado. Escolha um modelo.".into();
            self.catalog.search(String::new());
        }
        if let Some(result) = self
            .catalog
            .pending
            .as_ref()
            .and_then(|rx| rx.try_recv().ok())
        {
            self.catalog = result;
        }
        if self.pc_requested && self.backend.lock().unwrap().error.is_some() {
            self.pc_requested = false
        }
        if !self.backend_url().0.is_empty() {
            let state = self.backend_state.lock().unwrap().clone();
            if self.pc_requested && !state.switching && !state.polling {
                self.pc_requested = false;
                self.pc("tela_ligar", String::new());
            } else if !state.switching
                && !state.polling
                && self.checked.elapsed().as_secs_f32() > 1.
            {
                self.checked = Instant::now();
                self.backend_state.lock().unwrap().polling = true;
                self.pc("tela_inicio", String::new());
            }
        }
        if !capture() {
            self.chat.tick(true);
        }

        let root = project_root();
        let panel = &mut self.chat.agents;
        if let Some(result) = panel.accounts_rx.as_ref().and_then(|r| r.try_recv().ok()) {
            panel.accounts_rx = None;
            match result {
                Ok(v) if v["accounts"].is_array() => {
                    if let Ok(s) =
                        serde_json::from_value::<Vec<local::usage::Account>>(v["accounts"].clone())
                    {
                        panel.accounts = s;
                        panel.accounts_loaded = true;
                    }
                }
                Ok(_) => {}
                Err(e) => panel.notice = e,
            }
        }
        if let Some(result) = panel.request.as_ref().and_then(|r| r.try_recv().ok()) {
            panel.request = None;
            match result {
                Ok(v) if v["installed"].is_object() => {
                    panel.inventory = Some(v);
                }
                Ok(v) if v["accounts"].is_array() => {
                    if let Ok(s) =
                        serde_json::from_value::<Vec<local::usage::Account>>(v["accounts"].clone())
                    {
                        panel.accounts = s;
                        panel.accounts_loaded = true;
                    }
                }
                Ok(_) => {}
                Err(e) => panel.notice = e,
            }
        }
        if self.section == 8
            && panel.inventory.is_none()
            && panel.request.is_none()
            && panel.notice.is_empty()
        {
            panel.load(root.clone(), json!({"op":"detect"}));
        }
        if self.section == 8
            && panel.notice.is_empty()
            && !panel.accounts_loaded
            && panel.accounts_rx.is_none()
        {
            panel.load_accounts(root.clone(), false);
        }

        let compact = window.viewport_size().width < px(980.);
        let side = self.sidebar(compact, cx);
        let heading = SECTIONS.iter().find(|s| s.0 == self.section).map(|s| s.2);
        let content = match self.section {
            8 => self.render_agentes(cx),
            9 => self.render_git(cx),
            10 => self.render_terminal(cx),
            11 => self.render_uso(cx),
            12 => self.render_api(cx),
            13 => self.models_page(cx),
            _ => self.render_conversa(window, cx),
        };
        div()
            .size_full()
            .flex()
            .overflow_hidden()
            .font_family(FONT_FAMILY)
            .text_size(px(FONT_BASE))
            .text_color(rgb(TEXT_PRIMARY))
            .bg(rgb(BG))
            .child(side)
            .child(
                stack()
                    .flex_1()
                    .h_full()
                    .overflow_hidden()
                    .when_some(heading, |s, name| {
                        s.child(
                            row().justify_center().pt(px(SP_6)).flex_shrink_0().child(
                                title(name)
                                    .text_size(px(FONT_2XL))
                                    .w_full()
                                    .max_w(px(CONTENT_MAX))
                                    .px(px(SP_6)),
                            ),
                        )
                    })
                    .child(content),
            )
    }
}
impl Studio {
    fn sidebar(&self, compact: bool, cx: &mut Context<Self>) -> Div {
        let mut side = stack()
            .h_full()
            .w(px(if compact { 196. } else { SIDEBAR_WIDTH }))
            .flex_shrink_0()
            .bg(rgb(SURFACE_1))
            .border_r_1()
            .border_color(rgb(BORDER_SUBTLE))
            .p(px(SP_3))
            .gap(px(2.))
            .child(
                row()
                    .h(px(50.))
                    .px(px(SP_3))
                    .mb(px(SP_3))
                    .child(mark())
                    .child(title("Relay").text_size(px(19.))),
            )
            .child(
                nav(false)
                    .bg(rgb(ACCENT_SOFT))
                    .mb(px(SP_3))
                    .text_color(rgb(ACCENT))
                    .font_weight(FontWeight::SEMIBOLD)
                    .child(icon("\u{e710}"))
                    .child("Nova conversa")
                    .on_mouse_down(
                        MouseButton::Left,
                        cx.listener(|this, _, w, cx| {
                            if this.chat.busy() {
                                return;
                            }
                            this.history_search
                                .update(cx, |s, cx| s.set_value("", w, cx));
                            let current = &this.chat.chats[this.chat.index];
                            if !current.turns.is_empty()
                                || !this.input_state.read(cx).value().trim().is_empty()
                            {
                                this.chat.chats.push(local::Conversation::default());
                                this.switch_chat(this.chat.chats.len() - 1, w, cx);
                            } else {
                                this.section = 7;
                            }
                            this.input_state.read(cx).focus_handle(cx).focus(w, cx);
                            cx.notify();
                        }),
                    ),
            );
        for (i, g, n) in SECTIONS.into_iter().take(4) {
            side = side.child(
                nav(self.section == i)
                    .child(icon(g))
                    .child(n)
                    .on_mouse_down(
                        MouseButton::Left,
                        cx.listener(move |this, _, _, cx| {
                            this.section = i;
                            this.last_generated_key = None;
                            if i == 13 {
                                this.open_models(cx)
                            }
                            if i == 9 {
                                this.refresh_git()
                            }
                            cx.notify()
                        }),
                    ),
            );
        }
        side = side.child(
            row()
                .mt(px(SP_6))
                .px(px(SP_3))
                .gap(px(7.))
                .child(icon("\u{e721}").text_color(rgb(TEXT_TERTIARY)))
                .child(
                    div()
                        .flex_1()
                        .min_w(px(0.))
                        .child(Input::new(&self.history_search).appearance(false)),
                ),
        );
        let query = self.history_search.read(cx).value().trim().to_lowercase();
        let mut found = false;
        let mut recent = stack()
            .flex_1()
            .min_h(px(0.))
            .id("recent")
            .overflow_y_scroll()
            .mt(px(SP_2));
        for (i, c) in self.chat.chats.iter().enumerate().rev() {
            if (c.turns.is_empty() && c.draft.is_empty()) || !c.matches(&query) {
                continue;
            }
            found = true;
            recent = recent.child(
                nav(self.section == 7 && i == self.chat.index)
                    .child(text(c.name()).truncate().flex_1())
                    .on_mouse_down(
                        MouseButton::Left,
                        cx.listener(move |this, _, w, cx| {
                            if !this.chat.busy() {
                                this.switch_chat(i, w, cx)
                            }
                        }),
                    ),
            );
        }
        if !found {
            recent = recent.child(
                muted(if query.is_empty() {
                    "Nenhuma conversa salva"
                } else {
                    "Nenhum resultado"
                })
                .px(px(SP_3))
                .mt(px(SP_2)),
            );
        }
        side = side
            .child(recent)
            .child(div().h(px(1.)).bg(rgb(BORDER_SUBTLE)).my(px(SP_2)));
        for (i, glyph, name) in SECTIONS.into_iter().skip(4) {
            side = side.child(
                nav(self.section == i)
                    .child(icon(glyph))
                    .child(name)
                    .on_mouse_down(
                        MouseButton::Left,
                        cx.listener(move |this, _, _, cx| {
                            this.section = i;
                            this.last_generated_key = None;
                            cx.notify();
                        }),
                    ),
            );
        }
        side
    }
    fn switch_chat(&mut self, i: usize, w: &mut Window, cx: &mut Context<Self>) {
        self.chat.chats[self.chat.index].draft = self.input_state.read(cx).value().to_string();
        self.popup = Popup::None;
        self.chat.select(i);
        self.chat.save();
        self.section = 7;
        self.last_generated_key = None;
        self.input_state.update(cx, |s, cx| {
            s.set_value(self.chat.chats[i].draft.clone(), w, cx)
        });
        cx.notify();
    }
    fn render_conversa(&self, window: &Window, cx: &mut Context<Self>) -> AnyElement {
        let c = &self.chat.chats[self.chat.index];
        let busy = self.chat.busy();
        let show_details = self.details_open && window.viewport_size().width >= px(1090.);
        let mut body = stack()
            .size_full()
            .max_w(px(792.))
            .px(px(SP_6))
            .py(px(SP_4))
            .gap(px(SP_3));
        let empty_chat = c.turns.is_empty() && !busy;
        let mut bar = row()
            .flex_shrink_0()
            .child(title(c.name()).flex_1().truncate());
        if self.chat.chats.len() > 1 && !busy {
            bar = bar.child(
                button(
                    if self.chat.delete {
                        "Confirmar exclusão"
                    } else {
                        "Apagar"
                    },
                    false,
                )
                .on_mouse_down(
                    MouseButton::Left,
                    cx.listener(|this, _, w, cx| {
                        if !this.chat.delete {
                            this.chat.delete = true;
                            cx.notify();
                            return;
                        }
                        this.chat.chats.remove(this.chat.index);
                        this.chat
                            .select(this.chat.index.min(this.chat.chats.len() - 1));
                        this.chat.save();
                        this.input_state.update(cx, |s, cx| {
                            s.set_value(this.chat.chats[this.chat.index].draft.clone(), w, cx)
                        });
                        cx.notify();
                    }),
                ),
            );
        }
        if !empty_chat {
            body = body.child(bar);
        } else {
            body = body.justify_center().when(self.popup == Popup::None, |s| {
                s.child(
                    row()
                        .justify_center()
                        .mb(px(SP_3))
                        .child(title("O que vamos fazer?").text_size(px(30.))),
                )
            });
        }
        let mut feed = stack()
            .flex_1()
            .min_h(px(0.))
            .id(("feed", self.chat.index))
            .overflow_y_scroll()
            .gap(px(SP_6))
            .py(px(SP_4));
        for t in &c.turns {
            if !t.automatic {
                feed = feed.child(
                    row().justify_end().flex_shrink_0().child(
                        text(t.question.clone())
                            .max_w(relative(0.86))
                            .py(px(SP_3))
                            .px(px(SP_4))
                            .rounded(px(RADIUS_CARD))
                            .bg(rgb(SURFACE_3))
                            .line_height(px(23.)),
                    ),
                );
            }
            let mut reply = stack().flex_shrink_0().gap(px(SP_2)).child(
                row()
                    .child(logo(&t.model))
                    .child(title(short_model(&t.model).0).truncate())
                    .when_some(t.tokens, |s, n| s.child(muted(format!("{n} tokens")))),
            );
            for (i, part) in t.answer.split("```").enumerate() {
                if !part.trim().is_empty() {
                    reply = reply.child(if i % 2 == 1 {
                        let (lang, content) =
                            part.trim_end().split_once('\n').unwrap_or(("", part));
                        let (lang, content) = if lang.len() <= 20 && !lang.contains(' ') {
                            (lang, content)
                        } else {
                            ("", part)
                        };
                        let copied = content.to_owned();
                        stack()
                            .flex_shrink_0()
                            .border_1()
                            .border_color(rgb(BORDER_SUBTLE))
                            .rounded(px(12.))
                            .bg(rgb(SURFACE_1))
                            .child(
                                row()
                                    .px(px(14.))
                                    .py(px(9.))
                                    .bg(rgb(SURFACE_2))
                                    .rounded_t(px(12.))
                                    .child(
                                        code(if lang.is_empty() { "Código" } else { lang })
                                            .text_color(rgb(ACCENT))
                                            .flex_1(),
                                    )
                                    .child(
                                        row()
                                            .gap(px(6.))
                                            .cursor_pointer()
                                            .child(icon("\u{e8c8}").text_size(px(13.)))
                                            .child(sub("Copiar"))
                                            .on_mouse_down(
                                                MouseButton::Left,
                                                cx.listener(move |_, _, _, cx| {
                                                    cx.write_to_clipboard(
                                                        gpui::ClipboardItem::new_string(
                                                            copied.clone(),
                                                        ),
                                                    )
                                                }),
                                            ),
                                    ),
                            )
                            .child(code(content).p(px(SP_4)).text_color(rgb(0xd5deee)))
                    } else {
                        text(part.trim()).text_size(px(15.)).line_height(px(24.))
                    });
                }
            }
            feed = feed.child(reply);
        }
        if !empty_chat {
            body = body.child(feed);
        }
        let stats = &self.chat.stats;
        let mut signals = vec![];
        if let Some(v) = stats.decode {
            signals.push(format!("{v:.1} tok/s"))
        }
        if let Some(v) = stats.generated {
            signals.push(format!("{v} gerados"))
        }
        if let Some(v) = stats.prompt_tokens {
            signals.push(format!("{v} de entrada"))
        }
        if let Some(v) = stats.cache_tokens {
            signals.push(format!("{v} em cache"))
        }
        if let Some(v) = stats.prefill {
            signals.push(format!("Prefill {v:.0} tok/s"))
        }
        if !show_details && !empty_chat && !signals.is_empty() {
            body = body.child(muted(signals.join("   ·   ")).truncate());
        }
        for msg in [
            &self.chat.notice,
            &self.chat.store_error,
            &self.chat.prewarm_error,
        ] {
            if !msg.is_empty() {
                body = body.child(sub(msg).truncate());
            }
        }
        let model = if !c.model.is_empty() {
            c.model.as_str()
        } else if !self.chat.server.model.is_empty() {
            &self.chat.server.model
        } else {
            model_label(&self.local_model)
        };
        let pc = self.backend_state.lock().unwrap().clone();
        if pc.tela["ligado"] == true
            || !pc.tela_aviso.is_empty()
            || self.backend.lock().unwrap().error.is_some()
        {
            body = body.child(self.pc_control(cx)).child(self.pc_task(cx));
        }
        let send = row()
            .size(px(34.))
            .flex_shrink_0()
            .rounded(px(17.))
            .justify_center()
            .bg(rgb(ACCENT))
            .text_color(rgb(BG))
            .cursor_pointer()
            .hover(|s| s.bg(rgb(ACCENT_HOVER)))
            .child(icon(if busy { "\u{e71a}" } else { "\u{e74a}" }))
            .on_mouse_down(
                MouseButton::Left,
                cx.listener(|this, _, w, cx| {
                    if this.chat.busy() {
                        this.chat.interrupt(false);
                        cx.notify();
                        return;
                    }
                    let v = this.input_state.read(cx).value().to_string();
                    if !v.trim().is_empty() {
                        this.send_message(&v, w, cx);
                        this.input_state.update(cx, |s, cx| s.set_value("", w, cx));
                    }
                }),
            );
        if empty_chat && self.popup == Popup::None && self.input_state.read(cx).value().is_empty() {
            let mut prompts = row().justify_center().gap(px(8.)).mt(px(6.));
            for (glyph, label, prompt) in [
                (
                    "\u{e943}",
                    "Explicar código",
                    "Explique o código abaixo passo a passo:\n",
                ),
                (
                    "\u{e90f}",
                    "Depurar",
                    "Ajude a encontrar a causa deste erro e sugira uma correção:\n",
                ),
                (
                    "\u{e9d5}",
                    "Planejar",
                    "Crie um plano de implementação para a seguinte ideia:\n",
                ),
            ] {
                prompts = prompts.child(
                    row()
                        .px(px(12.))
                        .h(px(32.))
                        .gap(px(7.))
                        .rounded(px(8.))
                        .border_1()
                        .border_color(rgb(BORDER_SUBTLE))
                        .cursor_pointer()
                        .hover(|s| s.bg(rgb(SURFACE_3)))
                        .child(icon(glyph).text_size(px(14.)).text_color(rgb(ACCENT)))
                        .child(sub(label))
                        .on_mouse_down(
                            MouseButton::Left,
                            cx.listener(move |this, _, w, cx| {
                                this.input_state
                                    .update(cx, |s, cx| s.set_value(prompt, w, cx));
                                this.input_state.read(cx).focus_handle(cx).focus(w, cx);
                                cx.notify();
                            }),
                        ),
                );
            }
            body = body.child(prompts);
        }
        if self.popup != Popup::None {
            body = body.child(self.popover(cx));
        }
        body = body.child(
            card()
                .rounded(px(16.))
                .p(px(14.))
                .gap(px(16.))
                .bg(rgb(0x191b1e))
                .border_color(rgb(
                    if self
                        .input_state
                        .read(cx)
                        .focus_handle(cx)
                        .is_focused(window)
                    {
                        0x686874
                    } else {
                        0x42464b
                    },
                ))
                .child(Textarea::new(&self.input_state).appearance(false))
                .child(self.toolbar(model, send, cx)),
        );
        let wide = window.viewport_size().width >= px(1090.);
        let mut center = stack().flex_1().h_full().items_center();
        if wide && !show_details {
            center = center.child(
                row()
                    .w_full()
                    .justify_end()
                    .px(px(SP_4))
                    .pt(px(SP_3))
                    .child(button("Sessão", false).on_mouse_down(
                        MouseButton::Left,
                        cx.listener(|this, _, _, cx| {
                            this.details_open = true;
                            cx.notify()
                        }),
                    )),
            );
        }
        row()
            .flex_1()
            .min_h(px(0.))
            .gap(px(0.))
            .child(center.child(body))
            .when(show_details, |s| {
                s.child(
                    div()
                        .id("session-scroll")
                        .h_full()
                        .flex_shrink_0()
                        .bg(rgb(SURFACE_1))
                        .overflow_y_scroll()
                        .child(self.details(cx)),
                )
            })
            .into_any_element()
    }
    fn details(&self, cx: &mut Context<Self>) -> Div {
        let server = &self.chat.server;
        let stats = &self.chat.stats;
        let metric =
            |name: &str, value: String| row().justify_between().child(sub(name)).child(text(value));
        let model = if server.model.is_empty() {
            model_label(&self.local_model)
        } else {
            model_label(&server.model)
        };
        let (name, quant) = short_model(model);
        let label = if self.chat.busy() {
            "Processando"
        } else if !server.model.is_empty() {
            "Último modelo"
        } else if self.local_model.is_empty() {
            "Selecione um GGUF"
        } else {
            "Local"
        };
        let summary = if quant.is_empty() {
            label.to_string()
        } else {
            format!("{label} · {quant}")
        };
        let mut panel = stack()
            .w(px(254.))
            .flex_shrink_0()
            .min_h(relative(1.))
            .px(px(SP_4))
            .py(px(SP_6))
            .bg(rgb(SURFACE_1))
            .border_l_1()
            .border_color(rgb(BORDER_SUBTLE))
            .gap(px(SP_4))
            .child(row().child(title("Sessão").flex_1()).child(
                icon("\u{e711}").cursor_pointer().on_mouse_down(
                    MouseButton::Left,
                    cx.listener(|this, _, _, cx| {
                        this.details_open = false;
                        cx.notify()
                    }),
                ),
            ))
            .child(
                row().child(logo(model)).child(
                    stack()
                        .gap(px(3.))
                        .flex_1()
                        .child(title(name).truncate())
                        .child(muted(summary).truncate()),
                ),
            );
        let rate = stats
            .decode
            .map(|v| format!("{v:.1} tok/s"))
            .unwrap_or_else(|| "—".into());
        let mut data = card()
            .p(px(SP_3))
            .child(muted(if self.chat.busy() {
                "Geração"
            } else {
                "Última resposta"
            }))
            .child(title(rate).text_size(px(FONT_XL)))
            .child(metric(
                "Entrada",
                stats
                    .prompt_tokens
                    .map(number)
                    .unwrap_or_else(|| "—".into()),
            ))
            .child(metric(
                "Saída",
                stats.generated.map(number).unwrap_or_else(|| "—".into()),
            ));
        if let Some((active, free, ctx)) = server.slots.filter(|_| self.chat.busy()) {
            data = data
                .child(metric(
                    "Slots em uso",
                    format!("{active} / {}", active + free),
                ))
                .child(metric("Contexto", number(ctx)));
        }
        if let Some(n) = server.queue.filter(|_| self.chat.busy()) {
            data = data.child(metric("Na fila", number(n)))
        }
        if stats.decode.is_some() || stats.prompt_tokens.is_some() || self.chat.busy() {
            panel = panel.child(data);
        }
        let mut gpu = stack()
            .gap(px(10.))
            .py(px(SP_4))
            .border_t_1()
            .border_color(rgb(BORDER_SUBTLE))
            .child(row().child(muted("VRAM · última leitura").flex_1()).child(
                icon("\u{e72c}").cursor_pointer().on_mouse_down(
                    MouseButton::Left,
                    cx.listener(|this, _, _, cx| {
                        if !this.chat.busy() && this.catalog.pending.is_none() {
                            this.chat.server.gpu = None;
                            this.catalog.search(String::new());
                            cx.notify()
                        }
                    }),
                ),
            ));

        if let Some((used, total)) = server.gpu.or(self.catalog.memory) {
            gpu = gpu
                .child(title(format!(
                    "{:.1} / {:.1} GiB",
                    used as f64 / 1024.,
                    total as f64 / 1024.
                )))
                .child({
                    let mut bars = row().gap(px(3.));
                    for i in 0..32 {
                        let filled = i * total < used * 32;
                        bars = bars.child(
                            div().flex_1().h(px(22.)).rounded(px(2.)).bg(rgb(if filled {
                                ACCENT
                            } else {
                                SURFACE_3
                            })),
                        );
                    }
                    bars
                })
                .child(sub(format!(
                    "{:.1} GiB livres",
                    total.saturating_sub(used) as f64 / 1024.
                )));
        } else {
            gpu = gpu.child(sub(if self.catalog.pending.is_some() {
                "Consultando…"
            } else {
                "Sem leitura da GPU"
            }))
        }
        let on = self.chat.prewarm;
        let toggle = row()
            .cursor_pointer()
            .justify_between()
            .py(px(10.))
            .child(sub("Pré-carregar modelo"))
            .child(
                row()
                    .w(px(32.))
                    .h(px(18.))
                    .rounded(px(10.))
                    .px(px(3.))
                    .bg(rgb(if on { ACCENT } else { BORDER }))
                    .when(on, |s| s.justify_end())
                    .child(div().size(px(12.)).rounded(px(6.)).bg(rgb(if on {
                        BG
                    } else {
                        TEXT_PRIMARY
                    }))),
            )
            .on_mouse_down(
                MouseButton::Left,
                cx.listener(|this, _, _, cx| {
                    this.chat.prewarm = !this.chat.prewarm;
                    let path = project_root().join("dados/prewarm.txt");
                    if let Err(e) = std::fs::write(path, if this.chat.prewarm { "1" } else { "0" })
                    {
                        this.chat.notice = e.to_string()
                    }
                    cx.notify()
                }),
            );
        panel
            .child(toggle)
            .child(self.unload_button(cx))
            .child(gpu)
            .child(button("Gerenciar modelos", false).on_mouse_down(
                MouseButton::Left,
                cx.listener(|this, _, _, cx| this.open_models(cx)),
            ))
    }

    fn open_models(&mut self, cx: &mut Context<Self>) {
        self.popup = Popup::None;
        self.section = 13;
        self.last_generated_key = None;
        self.catalog.search(String::new());
        cx.notify()
    }

    fn pc_control(&self, cx: &mut Context<Self>) -> Div {
        let state = self.backend_state.lock().unwrap().clone();
        let on = state.tela["ligado"] == true;
        let busy = state.tela["ocupado"] == true;
        let waiting = self.pc_requested || state.switching;
        let mut control = row()
            .gap(px(6.))
            .cursor_pointer()
            .rounded(px(12.))
            .px(px(9.))
            .py(px(5.))
            .bg(rgb(if on { 0x204638 } else { SURFACE_3 }))
            .text_color(rgb(if on { 0xa9f3cd } else { TEXT_SECONDARY }))
            .child(icon("\u{e7f4}"))
            .child(
                text(if waiting {
                    "Aguarde…"
                } else if on {
                    "Parar controle"
                } else {
                    "Controlar PC"
                })
                .text_size(px(FONT_MD)),
            )
            .on_mouse_down(
                MouseButton::Left,
                cx.listener(move |this, _, _, cx| {
                    if waiting || capture() {
                        return;
                    }
                    if on {
                        this.pc("tela_desligar", String::new())
                    } else {
                        this.pc_requested = true;
                        this.ensure_backend();
                    }
                    cx.notify();
                }),
            );
        if busy {
            control = control.child(muted("Em ação"));
        }
        control
    }

    fn pc_task(&self, cx: &mut Context<Self>) -> Div {
        let state = self.backend_state.lock().unwrap().clone();
        let busy = state.tela["ocupado"] == true;
        let mut panel = stack().gap(px(SP_2));
        if state.tela["ligado"] == true {
            panel = panel.child(
                row().child(field(&self.tela_command_state)).child(
                    button(
                        if busy {
                            "Parar ação"
                        } else {
                            "Executar no PC"
                        },
                        false,
                    )
                    .on_mouse_down(
                        MouseButton::Left,
                        cx.listener(move |this, _, w, cx| {
                            if busy {
                                this.pc("tela_parar", String::new());
                                return;
                            }
                            let text = this.tela_command_state.read(cx).value().to_string();
                            if !text.trim().is_empty()
                                && this.backend_state.lock().unwrap().tela["ligado"] == true
                            {
                                this.pc("tela_perguntar", text);
                                this.tela_command_state
                                    .update(cx, |s, cx| s.set_value("", w, cx));
                            }
                        }),
                    ),
                ),
            );
        }
        if !state.tela_aviso.is_empty() {
            panel = panel.child(sub(state.tela_aviso));
        }
        if let Some(error) = self.backend.lock().unwrap().error.clone() {
            panel = panel.child(sub(error));
        }
        panel
    }

    fn accounts(&self) -> Div {
        let panel = &self.chat.agents;
        // A local CLI directory or cached quota is not proof of a signed-in session.
        let mut list = stack().gap(px(SP_2)).child(title("Contas"));
        if panel.accounts_rx.is_some() {
            return list.child(sub("Consultando perfis locais…"));
        }
        for a in panel.accounts.iter().filter(|a| a.manual) {
            list = list.child(
                line()
                    .child(text(&a.agent).flex_1())
                    .child(sub(&a.alias).truncate())
                    .child(muted("Perfil manual")),
            );
        }
        list.child(sub(
            "Login não verificado. Gerencie sua sessão no aplicativo de cada agente.",
        ))
    }
    fn render_agentes(&self, cx: &mut Context<Self>) -> AnyElement {
        let p = &self.chat.agents;
        let mut body = stack().child(
            row()
                .child(title("Ferramentas").flex_1())
                .child(button("Verificar instalação", false).on_mouse_down(
                    MouseButton::Left,
                    cx.listener(|this, _, _, cx| {
                        this.chat
                            .agents
                            .load(project_root(), json!({"op":"detect"}));
                        cx.notify()
                    }),
                ))
                .child(button("Atualizar perfis", false).on_mouse_down(
                    MouseButton::Left,
                    cx.listener(|this, _, _, cx| {
                        this.chat.agents.load_accounts(project_root(), true);
                        cx.notify()
                    }),
                )),
        );
        if !p.notice.is_empty() {
            body = body.child(sub(&p.notice));
        }
        let mut tools = stack();
        for name in ["Claude Code", "Codex", "OpenCode", "Antigravity"] {
            let installed = p
                .inventory
                .as_ref()
                .and_then(|v| v["installed"][name].as_str())
                .is_some_and(|s| !s.is_empty());
            let status = if p.request.is_some() {
                "Procurando…"
            } else if installed {
                "Instalado"
            } else if p.inventory.is_none() {
                "Não verificado"
            } else {
                "Não encontrado"
            };
            tools = tools.child(
                line()
                    .child(logo(name))
                    .child(text(name).flex_1())
                    .child(sub(status)),
            );
        }
        page("agents", body.child(tools).child(self.accounts()))
    }

    fn render_git(&mut self, cx: &mut Context<Self>) -> AnyElement {
        if self.git_branch.is_empty() {
            self.refresh_git()
        }
        let mut list = stack().child(title(format!(
            "Alterações  ·  {}",
            self.git_status.lines().count()
        )));
        if self.git_status.trim().is_empty() {
            list = list.child(empty(
                "\u{e73e}",
                "Tudo em dia",
                "Os arquivos modificados vão aparecer aqui.",
            ));
        }
        for file in self.git_status.lines() {
            list = list.child(
                line()
                    .child(
                        code(file.get(..2).unwrap_or(""))
                            .text_color(rgb(ACCENT))
                            .w(px(28.)),
                    )
                    .child(code(file.get(3..).unwrap_or(file)).flex_1().truncate()),
            );
        }
        let mut body = stack().child(
            card()
                .child(
                    row()
                        .child(tile("\u{e8ab}"))
                        .child(
                            stack()
                                .flex_1()
                                .child(muted("Branch atual"))
                                .child(title(self.git_branch.trim()).truncate()),
                        )
                        .child(button("Atualizar", false).on_mouse_down(
                            MouseButton::Left,
                            cx.listener(|this, _, _, cx| {
                                this.refresh_git();
                                cx.notify()
                            }),
                        )),
                )
                .child(sub(self.git_last.trim()).truncate()),
        );
        let commit = button("Commit local", true).on_mouse_down(
            MouseButton::Left,
            cx.listener(|this, _, w, cx| {
                let msg = this.git_commit_state.read(cx).value().to_string();
                if msg.trim().is_empty() {
                    this.git_notice = "Escreva uma mensagem de commit.".into()
                } else {
                    match local::workspace::git_pub(&project_root(), &["commit", "-m", msg.trim()])
                    {
                        Ok(_) => {
                            this.git_notice = "Commit criado.".into();
                            this.git_commit_state
                                .update(cx, |s, cx| s.set_value("", w, cx));
                        }
                        Err(e) => this.git_notice = e,
                    }
                    this.refresh_git()
                }
                cx.notify()
            }),
        );
        body = body.child(
            card()
                .child(title("Novo commit"))
                .child(sub(
                    "Inclui os arquivos preparados com git add no terminal.",
                ))
                .child(row().child(field(&self.git_commit_state)).child(commit)),
        );
        if !self.git_notice.is_empty() {
            body = body.child(code(&self.git_notice))
        }
        page("git", body.child(list))
    }
    fn render_uso(&self, cx: &mut Context<Self>) -> AnyElement {
        use local::usage::*;
        let path = project_root().join("dados/uso-tokens.json");
        let mut records = load_records(&path);
        let sample = |r: &TokenRecord| r.source == "Codex" && r.model == "teste";
        records.retain(|r| !sample(r));
        let filters = stack();
        if records.is_empty() {
            return page(
                "usage",
                filters.child(card().child(empty(
                    "\u{e9d2}",
                    "Sem registros de uso",
                    "Envie uma mensagem para registrar o primeiro consumo de tokens.",
                ))),
            );
        }
        let total = total_tokens(&records);
        let input = records.iter().map(|r| r.prompt_tokens).sum::<u64>();
        let mut top = card()
            .child(
                row()
                    .child(tile("\u{e9d2}"))
                    .child(title("Tokens acumulados").flex_1())
                    .child(sub(if records.len() == 1 {
                        "1 registro".to_string()
                    } else {
                        format!("{} registros", records.len())
                    })),
            )
            .child(title(number(total)).text_size(px(32.)))
            .child(meter(100. * input as f64 / total.max(1) as f64))
            .child(
                row()
                    .justify_between()
                    .child(sub(format!("Entrada   {}", number(input))))
                    .child(sub(format!("Saída   {}", number(total - input)))),
            );
        if let Some(pct) = cache_hit(&records) {
            top = top.child(muted(
                format!("{pct:.1}% da entrada em cache").replace(".", ","),
            ))
        }
        let today = today_string();
        let summary = row()
            .child(stat("Hoje", number(today_tokens(&records, &today))))
            .child(stat(
                "Últimos 7 dias",
                number(week_tokens(&records, &today)),
            ))
            .child(stat(
                "Em cache",
                number(records.iter().map(|r| r.cache_tokens).sum()),
            ));
        let mut breakdown = card().child(title("Por modelo"));
        for m in aggregate_models(&records) {
            let name = if m.model.trim().is_empty() || m.model == "None" {
                "Não identificado"
            } else {
                model_label(&m.model)
            };
            breakdown = breakdown
                .child(
                    row()
                        .child(sub(name).flex_1().truncate())
                        .child(code(number(m.tokens)))
                        .child(
                            sub(if m.pct > 0. && m.pct < 0.1 {
                                "<0,1%".into()
                            } else {
                                format!("{:.1}%", m.pct).replace(".", ",")
                            })
                            .w(px(55.)),
                        ),
                )
                .child(meter(m.pct));
        }
        page("usage", filters.child(top).child(summary).child(breakdown))
    }
    fn render_api(&self, cx: &mut Context<Self>) -> AnyElement {
        let base = "http://127.0.0.1:8090/v1";
        let endpoint = card().child(
            row()
                .child(tile("\u{e968}"))
                .child(stack().flex_1().child(muted("URL base")).child(code(base)))
                .child(button("Copiar URL", false).on_mouse_down(
                    MouseButton::Left,
                    cx.listener(move |_, _, _, cx| {
                        cx.write_to_clipboard(gpui::ClipboardItem::new_string(base.into()))
                    }),
                )),
        );
        let mut keys = card().child(title("Chaves de acesso")).child(
            row().child(field(&self.api_key_name_state)).child(
                button("Gerar chave", true).on_mouse_down(
                    MouseButton::Left,
                    cx.listener(|this, _, w, cx| {
                        let name = this.api_key_name_state.read(cx).value().to_string();
                        let (_, raw) = local::apikeys::create(
                            &project_root(),
                            if name.trim().is_empty() {
                                "chave"
                            } else {
                                name.trim()
                            },
                        );
                        this.last_generated_key = Some(raw);
                        this.api_key_name_state
                            .update(cx, |s, cx| s.set_value("", w, cx));
                        cx.notify();
                    }),
                ),
            ),
        );
        if let Some(raw) = &self.last_generated_key {
            keys = keys
                .child(sub("Copie agora. A chave completa só aparece uma vez."))
                .child(row().child(code(raw).flex_1()).child(
                    button("Copiar", false).on_mouse_down(
                        MouseButton::Left,
                        cx.listener(|this, _, _, cx| {
                            if let Some(v) = this.last_generated_key.take() {
                                cx.write_to_clipboard(gpui::ClipboardItem::new_string(v));
                                cx.notify()
                            }
                        }),
                    ),
                ));
        }
        let active: Vec<_> = local::apikeys::load(&project_root())
            .into_iter()
            .filter(|k| !k.revoked)
            .collect();
        if active.is_empty() {
            keys = keys.child(sub(
                "Nenhuma chave ativa. Gere uma para conectar seu editor.",
            ));
        }
        for k in active {
            keys = keys.child(
                line()
                    .child(text(k.name).truncate().flex_1())
                    .child(code(format!("•••• {}", k.last4)))
                    .child(button("Revogar", false).on_mouse_down(
                        MouseButton::Left,
                        cx.listener(move |this, _, _, cx| {
                            local::apikeys::revoke(&project_root(), &k.hash);
                            this.last_generated_key = None;
                            cx.notify()
                        }),
                    )),
            );
        }
        let example=card().child(title("Testar a conexão")).child(sub("Liste os modelos com curl e use o ID retornado no JSON.")).child(code(format!("curl {base}/models \\\n  -H \"Authorization: Bearer SUA_CHAVE\"")).bg(rgb(SURFACE_1)).p(px(SP_3)).rounded(px(RADIUS_INNER))).child(sub("POST  /v1/chat/completions")).child(code("{\n  \"model\": \"ID_DO_MODELO\",\n  \"messages\": [{\"role\":\"user\", \"content\":\"Olá\"}]\n}"));
        page("api", stack().child(endpoint).child(keys).child(example))
    }
    fn terminal_submit(&mut self, w: &mut Window, cx: &mut Context<Self>) {
        let cmd = self.terminal_command_state.read(cx).value().to_string();
        if !cmd.trim().is_empty() && !*self.terminal_running.lock().unwrap() {
            self.run_terminal(cmd);
            self.terminal_command_state
                .update(cx, |s, cx| s.set_value("", w, cx));
            cx.notify()
        }
    }
    fn render_terminal(&self, cx: &mut Context<Self>) -> AnyElement {
        let running = *self.terminal_running.lock().unwrap();
        let output = self.terminal_output.lock().unwrap().clone();
        let mut term = stack()
            .flex_1()
            .min_h(px(0.))
            .bg(rgb(SURFACE_1))
            .rounded(px(RADIUS_CARD))
            .border_1()
            .border_color(rgb(BORDER_SUBTLE))
            .overflow_hidden()
            .child(
                row()
                    .bg(rgb(SURFACE_2))
                    .px(px(SP_4))
                    .h(px(44.))
                    .flex_shrink_0()
                    .child(icon("\u{e756}"))
                    .child(title("cmd.exe"))
                    .child(sub("ai").flex_1())
                    .child(muted(if running { "Executando…" } else { "Pronto" })),
            );
        let mut log = stack()
            .flex_1()
            .min_h(px(0.))
            .p(px(SP_4))
            .gap(px(SP_2))
            .id("log")
            .overflow_y_scroll();
        if let Some(cmd) = self.terminal_history.last() {
            log = log
                .child(code(format!("ai > {cmd}")).text_color(rgb(ACCENT)))
                .child(code(output));
        } else {
            log = log
                .child(code(project_root().display().to_string()).text_color(rgb(ACCENT)))
                .child(sub("Digite um comando abaixo e pressione Enter."));
        }
        term = term.child(log);
        if !self.terminal_history.is_empty() {
            term = term.child(
                sub(format!(
                    "Histórico   {}",
                    self.terminal_history
                        .iter()
                        .rev()
                        .take(5)
                        .cloned()
                        .collect::<Vec<_>>()
                        .join("   ·   ")
                ))
                .truncate()
                .px(px(SP_4)),
            );
        }
        let action = button(if running { "Parar" } else { "Executar" }, true).on_mouse_down(
            MouseButton::Left,
            cx.listener(move |this, _, w, cx| {
                if running {
                    if let Some(ch) = this.terminal_child.lock().unwrap().as_mut() {
                        let _ = ch.kill();
                    }
                } else {
                    this.terminal_submit(w, cx)
                }
            }),
        );
        stack()
            .flex_1()
            .min_h(px(0.))
            .p(px(SP_6))
            .child(
                term.child(
                    row()
                        .p(px(SP_3))
                        .child(code(">").text_color(rgb(ACCENT)))
                        .child(field(&self.terminal_command_state))
                        .child(action),
                ),
            )
            .into_any_element()
    }

    fn pc(&mut self, op: &'static str, msg: String) {
        let (base, token) = self.backend_url();
        if base.is_empty() {
            return;
        }
        let client = self.http_client.clone();
        let state = self.backend_state.clone();
        if matches!(op, "tela_ligar" | "tela_desligar") {
            state.lock().unwrap().switching = true;
        }
        std::thread::spawn(move || {
            let result = backend_api(&client, &base, &token, op, json!({"texto":msg}));
            let mut s = state.lock().unwrap();
            if matches!(op, "tela_ligar" | "tela_desligar") {
                s.switching = false;
            }
            if op == "tela_inicio" {
                s.polling = false
            }
            match result {
                Ok(v) => {
                    if op != "tela_inicio" {
                        s.tela_aviso = v["resposta"]["resposta"].as_str().unwrap_or("").into();
                    }
                    s.tela = v;
                }
                Err(e) => s.tela_aviso = e,
            }
        });
    }
    fn backend_url(&self) -> (String, String) {
        let c = self.backend.lock().unwrap();
        (
            c.url.clone().unwrap_or_default(),
            c.token.clone().unwrap_or_default(),
        )
    }

    fn poll_backend(&mut self) {
        let mut conn = self.backend.lock().unwrap();
        if conn.url.is_some() {
            return;
        }
        // collect received lines first
        let mut lines = Vec::new();
        if let Some(rx) = &conn.rx {
            while let Ok(line) = rx.try_recv() {
                lines.push(line);
            }
        }
        for line in lines {
            if line.starts_with("ESTUDIO_URL ") {
                let u = line.trim_start_matches("ESTUDIO_URL ").to_string();
                let parts: Vec<&str> = u.split("/#").collect();
                conn.url = Some(parts[0].to_string());
                conn.token = Some(parts.get(1).unwrap_or(&"").to_string());
                conn.starting = false;
                conn.start_at = None;
                conn.error = None;
            } else if line.starts_with("ESTUDIO_ERRO ") {
                let root = project_root();
                let url_file = root.join("dados").join("estudio").join("sessao.url");
                if let Ok(u) = std::fs::read_to_string(&url_file) {
                    let u = u.trim().to_string();
                    if !u.is_empty() {
                        let parts: Vec<&str> = u.split("/#").collect();
                        conn.url = Some(parts[0].to_string());
                        conn.token = Some(parts.get(1).unwrap_or(&"").to_string());
                        conn.starting = false;
                        conn.start_at = None;
                        conn.error = None;
                    }
                }
            }
        }
        if conn.url.is_none() && conn.starting {
            if let Some(t) = conn.start_at {
                if t.elapsed().as_secs() >= 8 {
                    conn.error = Some(
                        "O backend não respondeu em 8 segundos. Veja dados/estudio_backend.log."
                            .to_string(),
                    );
                    if let Some(mut c) = conn.child.take() {
                        let _ = c.kill();
                    }
                    conn.starting = false;
                    conn.rx = None;
                }
            }
        }
    }

    fn ensure_backend(&mut self) {
        let mut conn = self.backend.lock().unwrap();
        if conn.url.is_some() || conn.starting {
            return;
        }
        conn.error = None;
        let root = project_root();
        let (tx, rx) = channel();
        let log_path = root.join("dados").join("estudio_backend.log");
        let _ = std::fs::create_dir_all(root.join("dados"));
        let log_file = std::fs::File::create(&log_path).ok();
        use std::os::windows::process::CommandExt;
        let mut cmd = Command::new("python.exe");
        cmd.env("ESTUDIO_QWEN", "1")
            .args(["-B", "-m", "assistente.estudio", "--servidor"])
            .current_dir(&root)
            .stdout(Stdio::piped())
            .stderr(if log_file.is_some() {
                Stdio::from(log_file.unwrap())
            } else {
                Stdio::null()
            });
        #[cfg(windows)]
        cmd.creation_flags(0x08000000);
        let mut child = match cmd.spawn() {
            Ok(c) => c,
            Err(e) => {
                conn.error = Some(format!("falha ao iniciar backend: {e}"));
                return;
            }
        };
        let mut out = child.stdout.take().unwrap();

        std::thread::spawn(move || {
            use std::io::Read;
            let mut buf = [0u8; 4096];
            let mut acc = String::new();
            loop {
                match out.read(&mut buf) {
                    Ok(0) => break,
                    Ok(n) => {
                        let chunk = String::from_utf8_lossy(&buf[..n]);
                        acc.push_str(&chunk);
                        for line in acc.lines() {
                            if line.starts_with("ESTUDIO_URL ") || line.starts_with("ESTUDIO_ERRO ")
                            {
                                let _ = tx.send(line.trim().to_string());
                            }
                        }
                    }
                    Err(_) => break,
                }
            }
        });
        conn.child = Some(child);
        conn.rx = Some(rx);
        conn.starting = true;
        conn.start_at = Some(Instant::now());
        conn.error = None;
    }
}

fn backend_api(
    client: &reqwest::blocking::Client,
    base: &str,
    token: &str,
    op: &str,
    body: serde_json::Value,
) -> Result<serde_json::Value, String> {
    let mut b = body.as_object().cloned().unwrap_or_default();
    b.insert("op".to_string(), serde_json::json!(op));
    let url = format!("{}/api", base.trim_end_matches('/'));
    let r = client
        .post(&url)
        .header("Origin", base.trim_end_matches('/'))
        .header("Authorization", format!("Bearer {}", token))
        .header("Content-Type", "application/json")
        .json(&b)
        .send()
        .map_err(|e| e.to_string())?;
    let d: serde_json::Value = r.json().map_err(|e| e.to_string())?;
    if let Some(err) = d.get("erro") {
        return Err(err.as_str().unwrap_or("erro").to_string());
    }
    Ok(d.get("valor").cloned().unwrap_or(serde_json::Value::Null))
}

fn main() {
    // Instância única: se já houver uma instância rodando, avisa e sai.
    let instance = match single_instance::SingleInstance::new(if capture() {
        "estudio-gpui-capture"
    } else {
        "estudio-gpui"
    }) {
        Ok(i) => i,
        Err(_) => {
            unsafe {
                use winapi::um::winuser::{MessageBoxW, MB_ICONINFORMATION, MB_OK};
                let text: Vec<u16> = "O aplicativo já está aberto.\0".encode_utf16().collect();
                let title: Vec<u16> = "Relay\0".encode_utf16().collect();
                MessageBoxW(
                    std::ptr::null_mut(),
                    text.as_ptr(),
                    title.as_ptr(),
                    MB_OK | MB_ICONINFORMATION,
                );
            }
            return;
        }
    };
    if !instance.is_single() {
        unsafe {
            use winapi::um::winuser::{MessageBoxW, MB_ICONINFORMATION, MB_OK};
            let text: Vec<u16> = "O aplicativo já está aberto.\0".encode_utf16().collect();
            let title: Vec<u16> = "Relay\0".encode_utf16().collect();
            MessageBoxW(
                std::ptr::null_mut(),
                text.as_ptr(),
                title.as_ptr(),
                MB_OK | MB_ICONINFORMATION,
            );
        }
        return;
    }
    application()
        .with_assets(models::Logos)
        .with_quit_mode(gpui::QuitMode::LastWindowClosed)
        .run(|cx: &mut App| {
            gpui_component::init(cx);
            gpui_component::Theme::change(gpui_component::ThemeMode::Dark, None, cx);
            let _ = cx.text_system().add_fonts(vec![
                Cow::Borrowed(include_bytes!("../assets/Inter-Regular.ttf")),
                Cow::Borrowed(include_bytes!("../assets/Inter-Bold.ttf")),
            ]);
            let root = project_root();
            if !capture() {
                api_proxy::start(root.clone());
            }
            let w: f32 = std::env::var("ESTUDIO_W")
                .ok()
                .and_then(|s| s.parse().ok())
                .unwrap_or(1200.0);
            let h: f32 = std::env::var("ESTUDIO_H")
                .ok()
                .and_then(|s| s.parse().ok())
                .unwrap_or(800.0);
            let bounds = Bounds::centered(None, size(px(w), px(h)), cx);
            cx.open_window(
                WindowOptions {
                    window_bounds: Some(WindowBounds::Windowed(bounds)),
                    titlebar: Some(gpui::TitlebarOptions {
                        title: Some("Relay".into()),
                        ..Default::default()
                    }),
                    window_min_size: Some(size(px(820.0), px(600.0))),
                    ..Default::default()
                },
                |window, cx| cx.new(|cx| Studio::new(window, cx)),
            )
            .detach_and_log_err(cx);
            cx.activate(true);
        });
}
