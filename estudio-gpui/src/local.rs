use crate::llama::demand::{Config, Manager};
use crate::llama::{self, Event, Job, Server, Stats};
use serde::{Deserialize, Serialize};
use serde_json::{json, Value};
use std::{
    fs,
    path::PathBuf,
    sync::mpsc::Receiver,
    time::{Duration, Instant},
};

const LEVELS: [&str; 4] = ["off", "low", "high", "xhigh"];
pub mod agents;
pub mod apikeys;
pub mod usage;
#[cfg(test)]
mod cycle;
#[cfg(test)]
mod demand_tests;
mod goal;
pub mod workspace;
use goal::{Goal, State, Wait};

#[derive(Default, Clone, Serialize, Deserialize)]
pub struct Turn {
    #[serde(default)]
    pub tools: Vec<String>,
    #[serde(default)]
    pub model: String,
    pub question: String,
    pub answer: String,
    pub automatic: bool,
    pub tokens: Option<u64>,
}
#[derive(Default, Serialize, Deserialize)]
pub struct Conversation {
    #[serde(default)]
    pub agents: agents::Config,
    #[serde(default)]
    pub imported: Option<String>,
    pub title: String,
    #[serde(default)]
    pub tree: Option<PathBuf>,
    #[serde(default)]
    pub model: String,
    #[serde(default)]
    pub queue: std::collections::VecDeque<String>,
    pub effort: usize,
    pub persistent: bool,
    #[serde(default)]
    pub goal: Goal,
    #[serde(default)]
    pub budget: Option<u64>,
    #[serde(skip)]
    pub file: String,
    #[serde(skip)]
    pub pid: u32,
    pub turns: Vec<Turn>,
    #[serde(skip)]
    pub draft: String,
}impl Conversation {
    pub fn name(&self) -> &str {
        if self.title.is_empty() {
            "Nova conversa"
        } else {
            &self.title
        }
    }
    pub fn available(&self, server: &Server) -> bool {
        self.model.is_empty() || self.model == server.model || server.models.contains(&self.model)
    }
    pub fn matches(&self, query: &str) -> bool {
        query.is_empty()
            || self.name().to_lowercase().contains(query)
            || self.turns.iter().any(|t| {
                t.question.to_lowercase().contains(query) || t.answer.to_lowercase().contains(query)
            })
    }
    pub fn fork(&self, i: usize) -> Self {
        Self {
            title: format!("↳ {}", self.name()),
            turns: self.turns[..=i].to_vec(),
            tree: self.tree.clone(),
            agents: self.agents.clone(),
            model: self.model.clone(),
            effort: self.effort,
            ..Default::default()
        }
    }
    pub fn handoff(&self) -> String {
        let answer = self.turns.last().map_or("", |t| t.answer.as_str());
        let source = self
            .turns
            .last()
            .map(|t| t.model.as_str())
            .filter(|s| !s.is_empty())
            .unwrap_or("não registrado");
        let mut result=format!("# {}\nModelo da resposta: {} · effort selecionado: {}\nPasta: {}\nEstado: {}\n\n## Pedido\n{}\n\n## Resposta mais recente (não comprova execução)\n{}",self.name(),source,LEVELS[self.effort],self.tree.as_deref().map_or("projeto principal".into(),|t|t.display().to_string()),self.goal.state.label(),self.objective(),answer);
        if let Some((end, _)) = result.char_indices().nth(16000) {
            result.truncate(end);
            result.push_str("\n[… contexto truncado]")
        }
        result
    }
    pub fn last_user(&self) -> usize {
        self.turns.iter().rposition(|t| !t.automatic).unwrap_or(0)
    }
    pub fn body(&self, model: &str) -> Value {
        let mut messages = vec![];
        for t in &self.turns {
            messages.push(json!({"role":"user","content":t.question}));
            if !t.answer.is_empty() {
                messages.push(json!({"role":"assistant","content":t.answer}))
            }
        }
        llama::payload(model, LEVELS[self.effort], messages)
    }
    pub fn add(&mut self, question: String, automatic: bool) {
        if self.title.is_empty() && !automatic {
            self.title = question
                .split_whitespace()
                .collect::<Vec<_>>()
                .join(" ")
                .chars()
                .take(40)
                .collect()
        }
        self.turns.push(Turn {
            question,
            automatic,
            ..Default::default()
        });
    }
}

#[derive(Default)]
struct Pending {
    audit: bool,
    response: String,
    evidence: String,
    accounted: u64,
}
pub struct Chat {
    pub agents: agents::Panel,
    pub auto_queue: bool,
    pub path: PathBuf,
    pub chats: Vec<Conversation>,
    pub index: usize,
    pub delete: bool,
    pub editing: bool,
    pub job: Option<Job>,
    pub request: Pending,
    pub wait: Option<Wait>,
    pub notice: String,
    pub store_error: String,
    pub locked: bool,
    pub server: Server,
    pub pending: Option<Receiver<Server>>,
    pub next: Instant,
    pub manager: Manager,
    #[cfg(test)]
    pub scripted: bool,
    pub waking: Option<Instant>,
    pub prewarm: bool,
    pub prewarm_lease: Option<crate::llama::demand::Lease>,
    pub prewarm_since: Option<Instant>,
    pub prewarm_error: String,
    pub stats: Stats,
}
impl Chat {
    pub fn new(path: PathBuf) -> Self {
        let mut store_error = String::new();
        let mut chats = match fs::read(&path).and_then(|bytes| {
            serde_json::from_slice::<Vec<Conversation>>(&bytes).map_err(std::io::Error::other)
        }) {
            Ok(v) => v,
            Err(e) => {
                if e.kind() != std::io::ErrorKind::NotFound {
                    store_error = format!("Histórico protegido contra sobrescrita · {e}")
                }
                vec![]
            }
        };
        if chats.is_empty() {
            chats.push(Conversation::default())
        }
        for c in &mut chats {
            if c.goal.state.running() {
                c.goal
                    .set(State::Paused, "Sessão interrompida. Retome para continuar.")
            }
            if c.goal.effort >= LEVELS.len() {
                c.goal.effort = 0
            }
            if c.effort >= LEVELS.len() {
                c.effort = 0
            }
        }
        let idle_secs = fs::read_to_string(path.with_file_name("qwen-idle.txt"))
            .ok()
            .and_then(|s| s.trim().parse::<u64>().ok())
            .unwrap_or(120)
            .clamp(1, 3600);
        #[cfg(not(test))]
        let prewarm = fs::read_to_string(path.with_file_name("prewarm.txt")).or_else(|_|fs::read_to_string(path.with_file_name("qwen-prewarm.txt")))
            .ok()
            .map(|s| s.trim() != "0")
            .unwrap_or(false);
        #[cfg(test)]
        let prewarm = false;
        let manager = Manager::new(Config {
            idle: Duration::from_secs(idle_secs),
            ..Default::default()
        });
        Self {
            agents: agents::Panel::default(),
            auto_queue: false,
            path,
            chats,
            index: 0,
            delete: false,
            editing: false,
            job: None,
            request: Pending::default(),
            wait: None,
            notice: String::new(),
            locked: !store_error.is_empty(),
            store_error,
            server: Server::default(),
            pending: None,
            next: Instant::now(),
            manager,
            #[cfg(test)]
            scripted: false,
            waking: None,
            prewarm,
            prewarm_lease: None,
            prewarm_since: None,
            prewarm_error: String::new(),
            stats: Stats::default(),
        }
    }
    pub fn save(&mut self) {
        if self.locked {
            return;
        }
        let write = || -> std::io::Result<()> {
            let tmp = self.path.with_extension("json.tmp");
            fs::create_dir_all(self.path.parent().unwrap())?;
            fs::write(&tmp, serde_json::to_vec(&self.chats)?)?;
            fs::rename(tmp, &self.path)
        };
        self.store_error = write()
            .err()
            .map(|e| format!("Histórico não salvo · {e}"))
            .unwrap_or_default();
    }
    pub fn busy(&self) -> bool {
        self.waking.is_some() || self.job.is_some() || self.chats[self.index].goal.state.running()
    }
    pub fn select(&mut self, i: usize) {
        self.auto_queue = false;
        self.index = i;
        self.delete = false;
        self.editing = false;
        self.notice.clear();
        self.stats = Stats::default();
    }
    pub fn enqueue(&mut self) {
        let c = &mut self.chats[self.index];
        if c.persistent
            || (self.job.is_none() && self.waking.is_none())
            || c.draft.trim().is_empty()
        {
            return;
        }
        if c.queue.is_empty() {
            self.auto_queue = true
        }
        c.queue.push_back(std::mem::take(&mut c.draft));
        self.save()
    }
    pub fn next_queued(&mut self) {
        self.auto_queue = false;
        let c = &mut self.chats[self.index];
        if c.persistent
            || self.job.is_some()
            || self.waking.is_some()
            || c.queue.front().is_none_or(|q| q.trim().is_empty())
            || !c.agents.external() && self.server.ready && !c.available(&self.server)
        {
            self.save();
            return;
        }
        let msg = c.queue.pop_front().unwrap();
        c.add(msg, false);
        self.auto_queue = !c.queue.is_empty();
        self.run()
    }
    pub fn run(&mut self) {
        self.notice.clear();
        let c = &mut self.chats[self.index];
        c.goal = Goal::default();
        if c.agents.external() && !c.persistent {
            if c.agents.incomplete() {
                self.notice = "Complete o time em Agentes antes de enviar.".into();
                self.auto_queue = false;
                self.save();
                return;
            }
            // resolver contas
            let root = self.path.parent().unwrap().parent().unwrap().to_owned();
            let store = fs::read(root.join("dados/agentes-contas.json"))
                .ok()
                .and_then(|b| serde_json::from_slice::<usage::AccountStore>(&b).ok())
                .unwrap_or_default();
            let now = std::time::SystemTime::now()
                .duration_since(std::time::UNIX_EPOCH)
                .map(|d| d.as_secs() as i64)
                .unwrap_or(0);
            let mut agents_cfg = c.agents.clone();
            let mut unavailable: Option<String> = None;
            for m in [&mut agents_cfg.lead, &mut agents_cfg.planner, &mut agents_cfg.reviewer] {
                if m.agent.is_empty() {
                    continue;
                }
                if m.auto_account {
                    let avail = usage::selecionar_conta(&store.accounts, &m.agent, now);
                    if store.accounts.iter().any(|a| a.agent == m.agent) && avail.is_none() {
                        unavailable = Some(m.agent.clone());
                        break;
                    }
                    if let Some(id) = avail {
                        m.account = id.clone();
                        if let Some(acc) = store.accounts.iter().find(|a| a.id == id) {
                            m.config_dir = acc.config_dir.clone();
                        }
                    }
                } else if !m.account.is_empty() {
                    if let Some(acc) = store.accounts.iter().find(|a| a.id == m.account) {
                        m.config_dir = acc.config_dir.clone();
                    }
                }
            }
            if let Some(agent) = unavailable {
                self.notice = format!("Todas as contas de {} estão esgotadas.", agent);
                self.auto_queue = false;
                return;
            }
            c.agents = agents_cfg;
            self.request = Pending::default();
            self.agents.segments.clear();
            self.agents.approval = None;
            let t = c.turns.last_mut().unwrap();
            t.model = c.agents.label();
            t.tools.clear();
            let root = self.path.parent().unwrap().parent().unwrap().to_owned();
            self.job = Some(agents::launch(root, c));
            self.save();
            return;
        }
        if !c.persistent {
            self.start_request(false);
            return;
        }
        c.goal.begin(&c.evidence().unwrap_or_default());
        c.goal.effort = c.effort;
        c.goal.resume();
        self.start_wait_or_work();
    }
    pub fn start_wait_or_work(&mut self) {
        let c = &mut self.chats[self.index];
        if c.pid != 0 {
            let pid = c.pid;
            match Wait::open(pid).and_then(|w| Ok((w.live()?, w))) {
                Ok((true, w)) => {
                    self.wait = Some(w);
                    c.goal.set(
                        State::Sleeping,
                        format!("Processo {pid} ativo · sem consumo de tokens"),
                    );
                    self.save();
                    return;
                }
                Ok((false, _)) => c.pid = 0,
                Err(e) => {
                    c.goal.set(State::Error, e);
                    self.save();
                    return;
                }
            }
        }
        self.start_request(false)
    }
    pub fn start_request(&mut self, audit: bool) {
        let c = &mut self.chats[self.index];
        self.request = Pending {
            audit,
            ..Default::default()
        };
        if c.persistent && c.goal.spent(c.budget) {
            c.goal.limit(&c.turns.last().unwrap().answer);
            self.save();
            return;
        }
        #[cfg(test)]
        let scripted = self.scripted;
        #[cfg(not(test))]
        let scripted = false;
        if scripted && c.model.is_empty() {
            c.model = self.server.model.clone()
        }
        let body = if c.persistent {
            match c.evidence() {
                Ok(s) => self.request.evidence = s,
                Err(e) => {
                    c.goal.set(State::Error, e);
                    self.save();
                    return;
                }
            }
            if !audit {
                if c.goal.turns > 0
                    && c.turns
                        .last()
                        .is_some_and(|t| t.automatic || !t.answer.is_empty())
                {
                    c.add("Continue o objetivo integral.".into(), true)
                }
                c.goal.turns += 1;
            }
            c.request(&c.model, &self.request.evidence, audit)
        } else {
            c.body(&c.model)
        };
        if !audit {
            c.turns.last_mut().unwrap().model = c.model.clone();
            self.stats = Stats::default();
        }
        self.pending = None;
        let lease = (!scripted).then(|| self.manager.client.acquire());
        self.waking = lease.as_ref().map(|_| Instant::now());
        self.job = Some(self.server.generate(body, lease));
        self.save()
    }
    pub fn interrupt(&mut self, pause: bool) {
        self.auto_queue = false;
        self.job = None;
        self.agents.approval = None;
        self.waking = None;
        self.wait = None;
        let c = &mut self.chats[self.index];
        if c.persistent {
            c.goal
                .set(if pause { State::Paused } else { State::Stopped }, "")
        } else {
            self.notice = "Geração interrompida".into()
        }
        self.save()
    }
    pub fn resume(&mut self) {
        let c = &mut self.chats[self.index];
        if !c.goal.state.resumable() || c.goal.spent(c.budget) {
            return;
        }
        c.goal.resume();
        c.effort = c.goal.effort;
        self.start_wait_or_work()
    }
    pub fn advance(&mut self) {
        if self.waking.is_some() || self.job.is_some() {
            return;
        }
        let c = &mut self.chats[self.index];
        if let Some(w) = &self.wait {
            match w.live() {
                Ok(true) => return,
                Err(e) => {
                    c.goal.note = e;
                    return;
                }
                Ok(false) => {
                    self.wait = None;
                    c.pid = 0;
                    c.goal.set(
                        State::Active,
                        "Processo encerrado. Verificando o resultado.",
                    )
                }
            }
        }
        if c.goal.state != State::Active {
            return;
        }
        if !c.draft.trim().is_empty() {
            c.goal.set(
                State::Held,
                "Rascunho pendente. Envie a mensagem ou retome.",
            );
            self.save();
            return;
        }
        self.start_request(false)
    }
    pub fn end(&mut self, result: Result<String, String>) {
        self.job = None;
        let c = &mut self.chats[self.index];
        let last = &c.turns.last().unwrap().answer;
        if !c.persistent {
            self.notice = match result {
                Err(e) => e,
                Ok(_) if last.trim().is_empty() => {
                    "Sem resposta visível. Tente reduzir o effort.".into()
                }
                Ok(reason) if reason != "stop" => {
                    "Geração interrompida pelo servidor ou limite de tokens atingido".into()
                }
                _ => String::new(),
            };
            if self.notice.is_empty() && self.auto_queue {
                self.next_queued();
                return;
            }
            self.auto_queue = false;
        } else if c.goal.spent(c.budget) {
            c.goal.limit(last)
        } else if let Err(e) = result {
            c.goal.set(State::Error, e)
        } else if self.request.audit && result.as_deref() != Ok("stop") {
            c.goal.set(
                State::Held,
                "Auditoria interrompida. Nenhum requisito foi confirmado.",
            )
        } else if self.request.accounted == 0 && c.budget.is_some() {
            c.goal.set(
                State::Error,
                "Uso de tokens indisponível. Orçamento protegido.",
            )
        } else if !self.request.audit {
            if last.trim().is_empty() {
                c.goal
                    .set(State::Held, "Sem entrega visível. Continuação suspensa.")
            } else if !c.draft.trim().is_empty() {
                c.goal.set(
                    State::Held,
                    "Rascunho pendente. Envie a mensagem ou retome.",
                )
            } else {
                self.start_request(true);
                return;
            }
        } else {
            match serde_json::from_str::<goal::Review>(&self.request.response) {
                Ok(review) => {
                    let objective = c.objective().to_owned();
                    let repeated = c.repeated();
                    match c.evidence() {
                        Ok(file) if file == self.request.evidence => {
                            c.goal.verify_age(&c.file, &file);
                            c.goal.review(review, &objective, last, &file, repeated)
                        }
                        Ok(_) => c.goal.set(
                            State::Held,
                            "O arquivo mudou durante a auditoria. Retome para verificar.",
                        ),
                        Err(e) => c.goal.set(State::Error, e),
                    }
                }
                Err(e) => c
                    .goal
                    .set(State::Error, format!("Auditoria inválida · {e}")),
            }
        }
        // Registrar uso de tokens do turno do Estúdio (métrica real do llama-server).
        let root = self.path.parent().and_then(|p| p.parent()).map(|p| p.to_owned());
        if let Some(root) = root {
            let stats = self.stats.clone();
            let has_data = stats.total.is_some()
                || stats.generated.is_some()
                || stats.prompt_tokens.is_some();
            if has_data {
                let prompt = stats.prompt_tokens.unwrap_or_else(|| {
                    stats
                        .total
                        .unwrap_or(0)
                        .saturating_sub(stats.generated.unwrap_or(0))
                });
                let completion = stats.generated.unwrap_or(0);
                let cache = stats.cache_tokens.unwrap_or(0);
                let tok_s = stats.decode;
                let duration_ms = match (completion, tok_s) {
                    (c, Some(ts)) if ts > 0.0 => (c as f64 / ts * 1000.0) as u64,
                    _ => 0,
                };
                usage::append_record(
                    &root.join("dados/uso-tokens.json"),
                    usage::TokenRecord {
                        day: usage::today_string(),
                        model: self.server.model.clone(),
                        prompt_tokens: prompt,
                        completion_tokens: completion,
                        cache_tokens: cache,
                        duration_ms,
                        tok_per_s: tok_s,
                        source: "llama-server".into(),
                    },
                );
            }
        }
        self.save()
    }
    pub fn tick(&mut self, visible: bool) {
        if !visible && !self.busy() && self.prewarm_lease.is_none() {
            return;
        }
        if let Some(s) = self.pending.as_ref().and_then(|rx| rx.try_recv().ok()) {
            self.pending = None;
            if s.ready {
                self.server = s
            }
            self.next = Instant::now() + Duration::from_millis(850);
        }
        // Don't wake a sleeping external server or sample the GPU at rest.
        if visible
            && !self.chats[self.index].agents.external()
            && self.waking.is_none()
            && self.job.is_some()
            && self.pending.is_none()
            && Instant::now() >= self.next
        {
            #[cfg(test)]
            let real = self.server.fixture.is_none();
            #[cfg(not(test))]
            let real = true;
            if real {
                self.pending = Some(llama::poll())
            }
        }
        // Pré-aquecimento em segundo plano quando habilitado.
        if !self.prewarm && self.prewarm_lease.is_some() {
            self.prewarm_lease = None;
            self.prewarm_since = None;
        }
        if self.prewarm
            && !self.busy()
            && self.job.is_none()
            && self.waking.is_none()
            && self.prewarm_lease.is_none()
            && !self.manager.client.owned()
        {
            self.prewarm_lease = Some(self.manager.client.warm());
            self.prewarm_since = Some(Instant::now());
            self.prewarm_error.clear();
        }
        if let Some(lease) = self.prewarm_lease.as_ref() {
            if let Some(result) = lease.result() {
                match result {
                    Ok(s) => {
                        if s.ready {
                            self.server = s
                        }
                    }
                    Err(e) => {
                        self.prewarm_error = e;
                    }
                }
                self.prewarm_lease = None;
                self.prewarm_since = None;
            }
        }
        self.advance();
        while let Some(job) = &self.job {
            let event = match job.rx.try_recv() {
                Ok(e) => e,
                Err(std::sync::mpsc::TryRecvError::Empty) => break,
                Err(_) => Event::End(Err("Falha na conexão local".into())),
            };
            let c = &mut self.chats[self.index];
            match event {
                Event::Approval(msg, reply) => self.agents.approval = Some((msg, reply)),
                Event::Tool(info) => c.turns.last_mut().unwrap().tools.push(info),
                Event::AgentText(source, text) => {
                    let t = c.turns.last_mut().unwrap();
                    if c.agents.team {
                        let parts = &mut self.agents.segments;
                        if let Some((_, v)) = parts.iter_mut().find(|(k, _)| *k == source) {
                            v.push_str(&text)
                        } else {
                            parts.push((source, text))
                        }
                        t.answer = parts
                            .iter()
                            .map(|(name, body)| format!("### {name}\n\n{body}"))
                            .collect::<Vec<_>>()
                            .join("\n\n");
                    } else {
                        t.answer.push_str(&text)
                    }
                }
                Event::Ready(server) => {
                    self.waking = None;
                    self.server = server;
                    self.next = Instant::now();
                    if c.model.is_empty() {
                        c.model = self.server.model.clone()
                    }
                    if !self.request.audit {
                        c.turns.last_mut().unwrap().model = c.model.clone()
                    }
                }
                Event::Delta(s, stats) => {
                    if c.persistent {
                        if let Some(n) = stats.charge {
                            c.goal.used = c
                                .goal
                                .used
                                .saturating_add(n.saturating_sub(self.request.accounted));
                            self.request.accounted = self.request.accounted.max(n);
                        }
                    }
                    if self.request.audit {
                        self.request.response.push_str(&s)
                    } else {
                        let t = c.turns.last_mut().unwrap();
                        t.answer.push_str(&s);
                        t.tokens = stats.generated;
                        self.stats = stats;
                    }
                    if c.persistent && c.goal.spent(c.budget) {
                        c.goal.limit(&c.turns.last().unwrap().answer);
                        self.job = None;
                        self.save();
                        break;
                    }
                }
                Event::End(result) => {
                    self.waking = None;
                    self.end(result);
                    break;
                }
            }
        }
        if self.waking.is_none()
            && self.job.is_none()
            && self.chats[self.index].goal.state != State::Active
        {
            self.pending = None;
        }
    }
}
impl Drop for Chat {
    fn drop(&mut self) {
        if self.busy() {
            if self.chats[self.index].persistent {
                self.chats[self.index]
                    .goal
                    .set(State::Paused, "Sessão encerrada.");
            }
            self.save()
        }
    }
}
#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn relay_effort_roundtrip() {
        for (index,expected) in ["off","low","high","xhigh"].iter().enumerate(){
            let mut chat=Conversation::default();
            chat.effort=index;
            chat.add("Teste".into(),false);
            let saved=serde_json::to_vec(&chat).unwrap();
            let reloaded:Conversation=serde_json::from_slice(&saved).unwrap();
            assert_eq!(reloaded.body("local")["reasoning_effort"].as_str(),Some(*expected));
        }
    }
    #[test]
    fn history_roundtrip() {
        let path = std::env::temp_dir().join(format!("estudio-chat-{}.json", std::process::id()));
        let mut chat = Chat::new(path.clone());
        chat.chats[0].add("Olá\nmundo".into(), false);
        chat.chats[0].effort = 3;
        chat.save();
        chat.chats[0].turns[0].answer = "**Olá**".into();
        chat.save();
        let reopened = Chat::new(path.clone());
        assert_eq!(reopened.chats[0].title, "Olá mundo");
        let body = reopened.chats[0].body("local");
        assert_eq!(body["reasoning_effort"], "xhigh");
        assert_eq!(body["messages"][1]["content"], "**Olá**");
        fs::remove_file(path).unwrap()
    }

    fn conversation() -> Conversation {
        let mut c = Conversation {
            persistent: true,
            ..Default::default()
        };
        c.add("Escreva A\nEscreva B".into(), false);
        c.goal.resume();
        c
    }
    fn report(outcome: &str, key: &str) -> goal::Review {
        let checks = ["A", "B"]
            .iter()
            .enumerate()
            .map(|(i, v)| goal::Check {
                line: i + 1,
                requirement: format!("Escreva {v}"),
                source: "response".into(),
                quote: v.to_string(),
                verdict: "direct".into(),
            })
            .collect();
        goal::Review {
            checks,
            outcome: outcome.into(),
            blocker: key.into(),
            summary: "parcial".into(),
        }
    }
    fn partial(quote: &str) -> goal::Review {
        let mut r = report("progress", "");
        r.checks.truncate(1);
        r.checks[0].requirement = "Entregar o resultado".into();
        r.checks[0].quote = quote.into();
        r.checks[0].verdict = "partial".into();
        r
    }

    #[test]
    fn plans_and_status_cannot_drive_continuations_even_with_positive_reviews() {
        let mut chat = fixture("repetition");
        let cases = [
            (
                "Vou analisar os arquivos e corrigir o problema.",
                "analisar os arquivos",
            ),
            (
                "O próximo passo é examinar o projeto antes de aplicar a solução.",
                "examinar o projeto",
            ),
            (
                "Em seguida, farei a correção e rodarei os testes.",
                "farei a correção",
            ),
            ("[10:04:02] Status: compilando 43% (etapa 7).", "compilando"),
            ("Etapa 8 – compilação em andamento, 44%.", "compilação"),
            (
                "Continuo verificando os resultados, faltam 3 itens.",
                "verificando os resultados",
            ),
            ("Compilação 65% concluída (rodada 22).", "Compilação"),
        ];
        for (text, quote) in cases {
            let c = &mut chat.chats[0];
            c.goal.resume();
            c.turns.last_mut().unwrap().answer = text.into();
            chat.request.audit = true;
            chat.request.response=json!({"outcome":"progress","summary":"avançou","blocker":"",
              "checks":[{"line":1,"requirement":"teste","source":"response","quote":quote,"verdict":"direct"}]}).to_string();
            chat.end(Ok("stop".into()));
            assert_eq!(chat.chats[0].goal.state, State::Held, "{text}");
            chat.advance();
            assert!(chat.job.is_none());
            chat.chats[0].add("Continue".into(), true);
        }
        fs::remove_file(&chat.path).unwrap();
    }

    #[test]
    fn recycled_evidence_stays_seen_after_reopen_and_resume() {
        let mut g = Goal::default();
        let part = "A chuva alterou profundamente a paisagem costeira daquela região.";
        g.review(partial(part), "Escreva um ensaio", part, "", false);
        assert_eq!(g.state, State::Active);
        let mut restored: Goal = serde_json::from_str(&serde_json::to_string(&g).unwrap()).unwrap();
        restored.resume();
        for text in [
            "A paisagem costeira daquela região mudou profundamente com a chuva.",
            "A chuva alterou profundamente a paisagem costeira daquela região. 99%",
        ] {
            restored.review(partial(text), "Escreva um ensaio", text, "", false);
            assert_eq!(restored.state, State::Held);
        }
    }

    #[test]
    fn changing_reports_and_missing_quotes_cannot_claim_progress() {
        for outcome in ["progress", "complete"] {
            let mut g = Goal::default();
            let mut r = partial("resultado inventado");
            r.outcome = outcome.into();
            g.review(r, "Objetivo", "Qualquer novidade de status", "", false);
            assert_eq!(g.state, State::Held);
        }
    }

    #[test]
    fn new_file_evidence_can_advance_even_with_identical_messages() {
        let mut g = Goal::default();
        let path = std::env::temp_dir().join(format!("proof-{}.txt", std::process::id()));
        g.begin("");
        // NTFS write timestamps update on coarse clock ticks; wait one tick.
        std::thread::sleep(Duration::from_millis(20));
        for (line, state) in [
            ("return 1;", State::Active),
            ("return 2;", State::Active),
            ("return 1;", State::Held),
        ] {
            let mut r = partial(line);
            r.checks[0].source = "file".into();
            g.review(r, "Corrija", "Verificando", "", true);
            assert_eq!(g.state, State::Held);
            let mut r = partial(line);
            r.checks[0].source = "file".into();
            fs::write(&path, line).unwrap();
            g.verify_age(path.to_str().unwrap(), line);
            g.review(r, "Corrija", "Verificando", line, true);
            assert_eq!(g.state, state)
        }
        fs::remove_file(path).unwrap();
    }

    #[test]
    fn rotating_blocker_labels_do_not_restart_forever() {
        let mut g = Goal::default();
        for key in ["sem log", "sem arquivo"] {
            g.review(report("blocked", key), "A", "B", "", true);
        }
        assert_eq!(g.state, State::Held);
        g.resume();
        for key in ["sem log 1", "log sem 2", "sem log 3"] {
            g.review(report("blocked", key), "A", "B", "", true);
        }
        assert_eq!(g.state, State::Blocked)
    }

    #[test]
    fn unbounded_turns_preserve_objective() {
        let mut c = conversation();
        assert!(c.budget.is_none());
        c.turns[0].question =
            "Escreva em Rust uma tabela de quadrados e explique cada entrada.".into();
        let original = c.objective().to_owned();
        for n in 1..=100 {
            let entry = format!("const QUADRADO_{n}: usize = {};", n * n);
            let text = format!("{entry}\n{}", "Explicação da tabela. ".repeat(20));
            c.turns.last_mut().unwrap().answer = text.clone();
            c.goal
                .review(partial(&entry), &original, &text, "", c.repeated());
            assert_eq!(c.goal.state, State::Active);
            c.add("Continue".into(), true);
            let body = c.request("local", "", false);
            let data: Value =
                serde_json::from_str(body["messages"][1]["content"].as_str().unwrap()).unwrap();
            assert_eq!(data["objetivo_integral"], original);
        }
    }
    #[test]
    fn audit_needs_all_lines_and_exact_direct_evidence() {
        let mut c = conversation();
        let obj = c.objective().to_owned();
        for i in 0..5 {
            let mut r = report("complete", "");
            match i {
                0 => r.checks.clear(),
                1 => {
                    r.checks.pop();
                }
                2 => r.checks[0].quote = "inexistente".into(),
                3 => r.checks[1].verdict = "missing".into(),
                _ => r.checks[0].source = "file".into(),
            }
            c.goal.review(r, &obj, "A B [[CONCLUIDO]]", "", false);
            assert_ne!(c.goal.state, State::Complete)
        }
        c.goal
            .review(report("complete", ""), &obj, "A B", "", false);
        assert_eq!(c.goal.state, State::Complete)
    }
    #[test]
    fn same_blocker_three_times_and_reset() {
        let mut g = Goal::default();
        for key in ["sem log", "sem log"] {
            g.review(report("blocked", key), "A", "B", "", true);
            assert_eq!(g.state, State::Active)
        }
        g.review(
            partial("return 1;"),
            "Escreva código",
            "return 1;",
            "",
            false,
        );
        assert_eq!(g.state, State::Active);
        assert_eq!(g.streak, 0);
        for n in 1..=3 {
            g.review(report("blocked", "SEM ARQUIVO!"), "A", "B", "", true);
            assert_eq!(g.streak, n);
            assert_eq!(g.state == State::Blocked, n == 3)
        }
        g.resume();
        assert_eq!(g.streak, 0);
        assert_eq!(g.state, State::Active)
    }
    #[test]
    fn idle_and_repeated_work_suppress_auto_continue() {
        let mut c = conversation();
        c.turns[0].answer = "Vou fazer.".into();
        c.add("Continue".into(), true);
        c.turns[1].answer = "Vou fazer!".into();
        assert!(c.repeated());
        for (state, repeated) in [("idle", false), ("progress", true)] {
            c.goal
                .review(report(state, ""), "A", "Vou fazer!", "", repeated);
            assert_eq!(c.goal.state, State::Held)
        }
    }
    fn fixture(name: &str) -> Chat {
        let mut chat = Chat::new(
            std::env::temp_dir().join(format!("goal-{name}-{}.json", std::process::id())),
        );
        chat.chats = vec![conversation()];
        chat
    }
    #[test]
    fn budget_summarizes_without_another_request() {
        let mut chat = fixture("budget");
        let c = &mut chat.chats[0];
        c.budget = Some(123);
        c.goal.used = 120;
        assert_eq!(c.request("local", "", false)["max_tokens"], 3);
        c.goal.used = 124;
        c.turns[0].answer = "Resultado parcial".into();
        chat.end(Ok("length".into()));
        chat.resume();
        let c = &chat.chats[0];
        assert_eq!(c.goal.state, State::Limited);
        assert!(c.goal.note.contains("Resultado parcial"));
        assert_eq!(c.objective(), "Escreva A\nEscreva B");
        assert!(chat.job.is_none());
        fs::remove_file(&chat.path).unwrap()
    }
    #[test]
    fn pause_resume_sleep_and_stop() {
        let mut chat = fixture("pause");
        chat.chats[0].pid = std::process::id();
        chat.chats[0].goal.used = 42;
        chat.start_wait_or_work();
        assert_eq!(chat.chats[0].goal.state, State::Sleeping);
        chat.interrupt(true);
        chat.advance();
        assert_eq!(chat.chats[0].goal.state, State::Paused);
        assert!(chat.job.is_none() && chat.wait.is_none());
        chat.resume();
        chat.advance();
        assert_eq!(chat.chats[0].goal.state, State::Sleeping);
        assert!(chat.wait.is_some() && chat.job.is_none());
        assert_eq!(chat.chats[0].goal.used, 42);
        chat.interrupt(false);
        chat.resume();
        assert_eq!(chat.chats[0].goal.state, State::Stopped);
        fs::remove_file(&chat.path).unwrap()
    }
    #[test]
    fn supplement_keeps_scope_and_usage() {
        let mut c = conversation();
        c.goal.set(State::Held, "");
        c.goal.turns = 12;
        c.goal.used = 1200;
        c.budget = Some(1500);
        c.supplement("Inclua C".into());
        assert_eq!(c.objective(), "Escreva A\nEscreva B\nInclua C");
        assert_eq!((c.goal.turns, c.goal.used), (12, 1200));
        assert_eq!(c.request("local", "", false)["max_tokens"], 300);
    }
    #[test]
    fn pending_input_and_error_prevent_dispatch() {
        let mut chat = fixture("input");
        chat.chats[0].draft = "ajuste".into();
        chat.advance();
        assert_eq!(chat.chats[0].goal.state, State::Held);
        chat.end(Err("HTTP 429".into()));
        assert_eq!(chat.chats[0].goal.state, State::Error);
        assert!(chat.job.is_none());
        fs::remove_file(&chat.path).unwrap()
    }
    #[test]
    #[ignore = "requer llama-server local"]
    fn real_audit() {
        let mut chat = fixture("real");
        chat.server = llama::poll().recv().unwrap();
        assert!(chat.server.ready);
        chat.chats[0].turns[0].question =
            "Escreva apenas a palavra azul em letras minúsculas.".into();
        chat.chats[0].budget = Some(3000);
        chat.run();
        let start = Instant::now();
        while chat.busy() && start.elapsed().as_secs() < 90 {
            chat.tick(true);
            std::thread::sleep(Duration::from_millis(40));
        }
        let c = &chat.chats[0];
        println!(
            "real {:?}, {} turnos, {} tokens, {} · {:?}",
            c.goal.state, c.goal.turns, c.goal.used, c.goal.note, c.goal.audit
        );
        assert_eq!(c.goal.state, State::Complete);
        assert!(c.goal.used > 0);
        fs::remove_file(&chat.path).unwrap()
    }
}
