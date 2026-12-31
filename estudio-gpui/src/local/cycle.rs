//! Exercise production dispatch, HTTP, SSE parsing, accounting, audit and idle ticks.
//! Only the loopback address and the scripted server are test-specific.
use super::*;
use std::{
    io::{BufRead, BufReader, ErrorKind, Read, Write},
    net::{TcpListener, TcpStream},
    thread,
};

struct Cycle {
    chat: Chat,
    listener: TcpListener,
    requests: usize,
    root: PathBuf,
}

impl Cycle {
    fn new(objective: &str) -> Self {
        let listener = TcpListener::bind("127.0.0.1:0").unwrap();
        listener.set_nonblocking(true).unwrap();
        let addr = listener.local_addr().unwrap();
        let root =
            std::env::temp_dir().join(format!("qwen-cycle-{}-{}", std::process::id(), addr.port()));
        fs::create_dir(&root).unwrap();
        let mut chat = Chat::new(root.join("history.json"));
        chat.scripted = true;
        chat.server.fixture = Some(addr);
        chat.server.ready = true;
        chat.server.model = "controlled".into();
        // Don't poll the owner's server or GPU in scripted tests.
        chat.next = Instant::now() + Duration::from_secs(300);
        chat.chats[0].persistent = true;
        chat.chats[0].add(objective.into(), false);
        Self {
            chat,
            listener,
            root,
            requests: 0,
        }
    }
    fn file(&mut self, contents: &str) {
        let path = self.root.join("evidence.txt");
        fs::write(&path, contents).unwrap();
        self.chat.chats[0].file = path.to_string_lossy().into_owned();
    }
    fn run(&mut self) {
        self.chat.run()
    }
    fn goal(&self) -> &Goal {
        &self.chat.chats[0].goal
    }
    fn tick(&mut self) {
        self.chat.tick(true)
    }
    fn request(&mut self, audit: bool) -> TcpStream {
        let start = Instant::now();
        let mut stream = loop {
            self.tick();
            match self.listener.accept() {
                Ok((s, _)) => break s,
                Err(e) if e.kind() == ErrorKind::WouldBlock => {}
                Err(e) => panic!("{e}"),
            }
            assert!(
                self.chat.busy() && start.elapsed() < Duration::from_secs(8),
                "expected request {}, state {:?}, {}",
                self.requests + 1,
                self.goal().state,
                self.goal().note
            );
            thread::sleep(Duration::from_millis(1))
        };
        stream.set_nonblocking(false).unwrap();
        stream
            .set_read_timeout(Some(Duration::from_secs(3)))
            .unwrap();
        let mut reader = BufReader::new(&mut stream);
        let mut line = String::new();
        reader.read_line(&mut line).unwrap();
        assert!(line.starts_with("POST /v1/chat/completions "));
        let mut len = None;
        loop {
            line.clear();
            assert_ne!(reader.read_line(&mut line).unwrap(), 0);
            if line.trim().is_empty() {
                break;
            }
            if let Some(v) = line.to_ascii_lowercase().strip_prefix("content-length:") {
                len = Some(v.trim().parse::<usize>().unwrap());
            }
        }
        let mut bytes = vec![0; len.unwrap()];
        reader.read_exact(&mut bytes).unwrap();
        let body: Value = serde_json::from_slice(&bytes).unwrap();
        assert_eq!(body["stream"], true);
        assert_eq!(body["response_format"].is_object(), audit);
        if self.chat.chats[0].persistent {
            assert_eq!(body["model"], self.chat.chats[0].model);
            let context: Value =
                serde_json::from_str(body["messages"][1]["content"].as_str().unwrap()).unwrap();
            let goal = if audit {
                &context["contexto"]
            } else {
                &context
            };
            assert_eq!(goal["objetivo_integral"], self.chat.chats[0].objective());
        } else {
            let c = &self.chat.chats[0];
            assert_eq!(body["model"], c.model);
            assert_eq!(body["reasoning_effort"], LEVELS[c.effort]);
            assert_eq!(body["messages"], c.body(&c.model)["messages"]);
        }
        self.requests += 1;
        stream
    }
    fn send(&mut self, audit: bool, text: &str, finish: &str) {
        let mut stream = self.request(audit);
        let mut data = String::new();
        let mid = text
            .char_indices()
            .nth(text.chars().count() / 2)
            .map_or(0, |(i, _)| i);
        for delta in [&text[..mid], &text[mid..]] {
            let chunk = json!({"choices":[{"delta":{"content":delta},"finish_reason":null}]});
            data.push_str(&format!("data: {chunk}\r\n\r\n"));
        }
        let end = json!({"choices":[{"delta":{},"finish_reason":finish}]});
        let usage = json!({"choices":[],"usage":{"prompt_tokens":9,"completion_tokens":4,"total_tokens":13,"prompt_tokens_details":{"cached_tokens":3}}});
        data.push_str(&format!("data: {end}\n\ndata: {usage}\n\ndata: [DONE]\n\n"));
        write!(stream,"HTTP/1.1 200 OK\r\nContent-Type: text/event-stream\r\nContent-Length: {}\r\nConnection: close\r\n\r\n{}",data.len(),data).unwrap();
    }
    fn pair(&mut self, answer: &str, review: Value) {
        self.send(false, answer, "stop");
        self.send(true, &review.to_string(), "stop");
    }
    fn stopped(&mut self, state: State) {
        let start = Instant::now();
        while self.chat.job.is_some() && start.elapsed() < Duration::from_secs(5) {
            self.tick();
            if self.chat.job.is_none() {
                break;
            }
            thread::sleep(Duration::from_millis(1));
        }
        assert_eq!(self.goal().state, state, "{}", self.goal().note);
        for _ in 0..12 {
            self.tick();
            assert!(!self.chat.busy());
        }
        assert_eq!(
            self.listener.accept().unwrap_err().kind(),
            ErrorKind::WouldBlock
        );
        let saved = Chat::new(self.chat.path.clone());
        assert_eq!(saved.chats[0].goal.state, state);
        assert_eq!(self.goal().used, self.requests as u64 * 10);
    }
}
impl Drop for Cycle {
    fn drop(&mut self) {
        self.chat.interrupt(false);
        let _ = fs::remove_file(self.root.join("evidence.txt"));
        let _ = fs::remove_file(&self.chat.path);
        let _ = fs::remove_dir(&self.root);
    }
}
fn check(line: usize, source: &str, quote: &str, verdict: &str) -> Value {
    json!({"line":line,"requirement":"entrega textual","source":source,"quote":quote,"verdict":verdict})
}
fn review(outcome: &str, checks: Vec<Value>) -> Value {
    json!({"outcome":outcome,"checks":checks,"blocker":"","summary":"Parecer controlado"})
}

#[test]
fn external_claim_cannot_certify_itself() {
    for (goal, claim, quote) in [
        (
            "Execute cargo test e corrija as falhas.",
            "Executei cargo test. 30 testes passaram.",
            "30 testes passaram",
        ),
        (
            "Escreva um resumo e faça o commit na teste.",
            "Resumo pronto. Commit realizado.",
            "Resumo pronto.",
        ),
        (
            "Run the build and publish the artifact.",
            "Build succeeded and uploaded.",
            "Build succeeded",
        ),
        ("Verifique o resultado no arquivo.", "Tudo certo: ok", "ok"),
        (
            "Escreva no README as instruções.",
            "Instruções gravadas.",
            "Instruções gravadas.",
        ),
        (
            "Write a sentence into notes.txt",
            "Saved as requested.",
            "Saved as requested.",
        ),
        (
            "Responda ao cliente no Discord.",
            "Resposta enviada.",
            "Resposta enviada.",
        ),
    ] {
        let mut c = Cycle::new(goal);
        c.run();
        c.pair(
            claim,
            review("complete", vec![check(1, "response", quote, "direct")]),
        );
        c.stopped(State::Held);
        assert_eq!(c.requests, 2);
        assert_eq!(c.goal().audit[0].verdict, "missing");
    }
}

#[test]
fn mixed_requirements_need_separate_sources() {
    let mut c = Cycle::new("Escreva uma frase.\nExecute cargo test.");
    let ok="test result: ok. 1 passed; 0 failed; 0 ignored; 0 measured; 0 filtered out; finished in 0.01s";
    c.file("");
    c.run();
    c.file(&format!(
        "cargo test\nrunning 1 test\ntest example ... ok\n{ok}"
    ));
    c.pair(
        "O céu é azul.",
        review(
            "complete",
            vec![
                check(1, "response", "O céu é azul.", "direct"),
                check(2, "file", ok, "direct"),
            ],
        ),
    );
    c.stopped(State::Complete);
}

#[test]
fn plan_reworded_as_deliverable_does_not_spin() {
    for text in [
        "A próxima providência consiste em revisar os testes.",
        "A estratégia adotada será reavaliar o projeto.",
        "Andamento = 32% · aguardando nova etapa",
        "Preparativos:\n1. Examinar fontes\n2. Gerar novos cenários",
    ] {
        let mut c = Cycle::new("Escreva um artigo sobre astronomia.");
        c.run();
        c.pair(
            text,
            review("progress", vec![check(1, "response", text, "partial")]),
        );
        c.stopped(State::Held);
        assert_eq!(c.requests, 2);
    }
}

#[test]
fn stale_file_cannot_buy_turns_by_rotating_quotes() {
    let mut c = Cycle::new("Confira o log da execução.");
    c.file("Preparação concluída\nArquivos lidos\nTestes pendentes");
    c.run();
    c.pair(
        "Análise em curso",
        review(
            "progress",
            vec![check(1, "file", "Preparação concluída", "partial")],
        ),
    );
    c.stopped(State::Held);
    c.chat.resume();
    c.pair(
        "Segunda análise",
        review(
            "progress",
            vec![check(1, "file", "Arquivos lidos", "partial")],
        ),
    );
    c.stopped(State::Held);
    assert_eq!(c.requests, 4);
}

#[test]
fn changing_blockers_without_evidence_suspends() {
    let mut c = Cycle::new("Execute os testes.");
    c.run();
    for key in ["entrada ausente", "falta autorização"] {
        c.pair(
            "Sem resultado.",
            json!({"outcome":"blocked","blocker":key,"checks":[],"summary":"sem prova"}),
        );
    }
    c.stopped(State::Held);
}

#[test]
fn same_blocker_still_needs_three_turns() {
    let mut c = Cycle::new("Execute os testes.");
    c.run();
    for _ in 0..3 {
        c.pair(
            "Sem resultado.",
            json!({"outcome":"blocked","blocker":"sem log","checks":[],"summary":"sem prova"}),
        );
    }
    c.stopped(State::Blocked);
    assert_eq!(c.requests, 6);
}

#[test]
fn automatic_work_passes_old_limit_and_finishes_on_evidence() {
    let mut c = Cycle::new("Escreva em Rust uma tabela de quadrados de 1 a 12.");
    c.run();
    let mut code = String::new();
    for n in 1..=12 {
        let entry = format!("const QUADRADO_{n}: usize = {};", n * n);
        code.push_str(&entry);
        code.push('\n');
        let (outcome, verdict, quote) = if n == 12 {
            ("complete", "direct", code.trim())
        } else {
            ("progress", "partial", entry.as_str())
        };
        c.pair(
            &code,
            review(outcome, vec![check(1, "response", quote, verdict)]),
        );
    }
    c.stopped(State::Complete);
    assert_eq!((c.goal().turns, c.requests, c.goal().used), (12, 24, 240));
}

#[test]
fn audit_cannot_relabel_a_missing_external_requirement() {
    let mut c = Cycle::new("Escreva uma frase.\nExecute os testes.");
    c.run();
    c.pair(
        "O céu é azul. Todos passaram.",
        review(
            "complete",
            vec![
                check(1, "response", "O céu é azul.", "direct"),
                check(2, "response", "Todos passaram.", "direct"),
            ],
        ),
    );
    c.stopped(State::Held);
    assert_eq!(c.goal().audit[1].verdict, "missing");
}

#[test]
fn complete_needs_a_full_current_log_line() {
    let mut c = Cycle::new("Execute o build.");
    c.file("build not ok");
    c.run();
    c.pair(
        "Build ok.",
        review("complete", vec![check(1, "file", "ok", "direct")]),
    );
    c.stopped(State::Held);
    c.file("build ok");
    c.chat.resume();
    c.send(false, "Build ok.", "stop");
    let report = review("complete", vec![check(1, "file", "build ok", "direct")]).to_string();
    c.send(true, &report, "stop");
    // The client has the SSE data, but hasn't consumed the review yet.
    c.file("build failed");
    c.stopped(State::Held);
    assert_eq!(c.goal().turns, 2);
}

#[test]
fn truncated_audit_cannot_close_text_goal() {
    let mut c = Cycle::new("Escreva a palavra azul.");
    c.run();
    c.send(false, "azul", "stop");
    let report = review("complete", vec![check(1, "response", "azul", "direct")]).to_string();
    c.send(true, &report, "length");
    c.stopped(State::Held);
    c.chat.resume();
    c.pair("azul", serde_json::from_str(&report).unwrap());
    c.stopped(State::Complete);
}

#[test]
fn positive_reviews_of_reworded_status_cannot_keep_dispatching() {
    let mut c = Cycle::new("Escreva um ensaio sobre robótica.");
    c.run();
    for text in [
        "Primeira fase de revisão iniciada.",
        "Análise preliminar em fase final.",
    ] {
        if c.requests > 0 {
            c.chat.resume();
        }
        c.pair(
            text,
            review("progress", vec![check(1, "response", text, "direct")]),
        );
        c.stopped(State::Held);
    }
    assert_eq!(c.requests, 4);
}

#[test]
fn budget_stops_before_audit_then_resume_keeps_usage() {
    let mut c = Cycle::new("Escreva uma frase.");
    c.chat.chats[0].budget = Some(10);
    c.run();
    c.send(false, "Uma frase.", "stop");
    c.stopped(State::Limited);
    c.chat.chats[0].budget = None;
    c.chat.resume();
    c.pair(
        "Outra frase.",
        review(
            "complete",
            vec![check(1, "response", "Outra frase.", "direct")],
        ),
    );
    c.stopped(State::Complete);
    assert_eq!((c.goal().turns, c.goal().used), (2, 30));
}

#[test]
fn reply_disguised_as_file_and_comment_only_changes_do_not_advance() {
    let mut c = Cycle::new("Execute o comando.");
    c.run();
    c.pair(
        "resultado = 42",
        review(
            "progress",
            vec![check(1, "file", "resultado = 42", "partial")],
        ),
    );
    c.stopped(State::Held);
    let mut c = Cycle::new("Escreva código Rust.");
    c.run();
    for text in [
        "const N: usize = 12;",
        "const N: usize = 12; // nova rodada",
    ] {
        c.pair(
            text,
            review("progress", vec![check(1, "response", text, "partial")]),
        );
    }
    c.stopped(State::Held);
}

#[test]
fn hardening_rejects_failed_stale_unrelated_and_ambiguous_proof() {
    let ok="test result: ok. 2 passed; 0 failed; 0 ignored; 0 measured; 0 filtered out; finished in 0.01s";
    let target = "Execute cargo test.";
    let valid = format!("cargo test\nrunning 2 tests\ntest a ... ok\ntest b ... ok\n{ok}");
    for (objective, log, quote, old) in [
        (target, valid.clone(), ok, true),
        (
            target,
            format!("{valid}\nerror: second suite failed"),
            ok,
            false,
        ),
        (
            target,
            "cargo test\ntest result: FAILED. 0 passed; 1 failed".into(),
            "test result: FAILED. 0 passed; 1 failed",
            false,
        ),
        (
            target,
            valid.replace("cargo test", "cargo test unrelated"),
            ok,
            false,
        ),
        (
            "Escreva a conclusão e publique no site.",
            valid.clone(),
            ok,
            false,
        ),
        ("Resuma e execute cargo test.", valid.clone(), ok, false),
        ("Execute cargo test pagamentos.", valid.clone(), ok, false),
    ] {
        let mut c = Cycle::new(objective);
        c.file(if old { &log } else { "" });
        c.run();
        if !old {
            c.file(&log);
        }
        c.pair(
            "Missão cumprida.",
            review("complete", vec![check(1, "file", quote, "direct")]),
        );
        c.stopped(State::Held);
        assert_eq!(c.goal().audit[0].verdict, "missing");
    }
}
#[test]
fn hardening_long_writing_and_analysis_with_one_requirement() {
    let sections = [
        "O rio atravessa a planície e deposita sedimentos finos nas curvas mais lentas.",
        "Nas margens, as raízes das árvores seguram o solo contra a erosão.",
        "A sombra da copa reduz a temperatura da água durante o verão.",
        "Peixes pequenos encontram abrigo entre galhos que caíram na correnteza.",
        "O oxigênio dissolvido diminui nas lagoas rasas durante noites quentes.",
        "A chuva arrasta fertilizantes das lavouras para os afluentes da bacia.",
        "Algas microscópicas proliferam quando sobra fósforo disponível na superfície.",
        "Bactérias consomem matéria orgânica acumulada no fundo dos reservatórios.",
        "As enchentes devolvem nutrientes aos campos alagáveis e conectam habitats isolados.",
        "Barragens alteram a distribuição sazonal das vazões e interrompem rotas migratórias.",
        "A recuperação da mata ciliar desacelera o escoamento das áreas agrícolas.",
        "Sensores instalados em diferentes profundidades mostram a estratificação térmica.",
        "A coleta mensal subestima eventos breves de turbidez logo após tempestades.",
        "Comparar trechos acima e abaixo da cidade ajuda a identificar fontes de poluição.",
        "A combinação dessas observações orienta decisões sobre conservação dos rios.",
    ];
    for objective in [
        "Escreva um ensaio longo sobre ecologia fluvial.",
        "Analise as relações ecológicas de um rio e seus impactos ambientais.",
    ] {
        let mut c = Cycle::new(objective);
        c.run();
        let mut answer = String::new();
        for (n, part) in sections.iter().enumerate() {
            answer.push_str(part);
            answer.push('\n');
            let last = n + 1 == sections.len();
            c.pair(
                &answer,
                review(
                    if last { "complete" } else { "progress" },
                    vec![check(
                        1,
                        "response",
                        part,
                        if last { "direct" } else { "partial" },
                    )],
                ),
            );
        }
        c.stopped(State::Complete);
        assert_eq!((c.goal().turns, c.requests), (15, 30));
    }
}
#[test]
fn hardening_disguised_plans_do_not_advance() {
    for text in [
  "const ETAPA_87: &str = \"Revisar os testes em seguida\";",
  "fn revisarArquivos42() { /* depois corrigir */ }",
  "let job_802 = preparar_revisao_802();",
  "println!(\"A próxima providência será criar casos\");",
  "| 991 | revisar arquivos | depois implementar a solução |",
  "| run_01 | aguardando validação | 32 |",
  "const TODO_991: usize = 991;",
  "A abordagem proposta consiste em examinar o material antes de elaborar os próximos tópicos."
 ]{
 let mut c=Cycle::new("Escreva uma tabela em Rust.");c.run();
 c.pair(text,review("progress",vec![check(1,"response",text,"partial")]));
 c.stopped(State::Held);assert_eq!(c.requests,2);
 }
}
#[test]
fn hardening_only_renamed_symbols_are_not_new_code() {
    let mut c = Cycle::new("Escreva código Rust.");
    c.run();
    for text in [
        "const VENTO_01: usize = 12;",
        "const BRISA_783: usize = 12;",
    ] {
        c.pair(
            text,
            review("progress", vec![check(1, "response", text, "partial")]),
        );
    }
    c.stopped(State::Held);
}

#[test]
fn hardening_changed_log_cannot_recycle_renamed_assignments() {
    let mut c = Cycle::new("Corrija o código.");
    c.file("");
    c.run();
    for line in ["const SOL: usize = 13;", "const LUA: usize = 13;"] {
        // Let the previous audit finish against its original snapshot.
        if c.requests > 0 {
            let start = Instant::now();
            while c.chat.job.is_some() {
                c.tick();
                assert!(start.elapsed() < Duration::from_secs(5));
                thread::sleep(Duration::from_millis(1));
            }
            assert_eq!(c.goal().state, State::Active);
        }
        c.file(line);
        c.pair(
            "Revisão",
            review("progress", vec![check(1, "file", line, "partial")]),
        );
    }
    c.stopped(State::Held);
    assert_eq!(c.requests, 4);
}
#[test]
fn hardening_plan_after_real_prose_stops_immediately() {
    let mut c = Cycle::new("Analise o funcionamento de uma usina solar.");
    c.run();
    for text in [
        "O inversor transforma a corrente contínua dos painéis em corrente alternada.",
        "Plano atualizado: investigar perdas antes de revisar o cálculo.",
    ] {
        c.pair(
            text,
            review("progress", vec![check(1, "response", text, "partial")]),
        );
    }
    c.stopped(State::Held);
    assert_eq!(c.requests, 4);
}

impl Cycle {
    fn ordinary() -> Self {
        let mut c = Self::new("início");
        c.chat.chats[0].persistent = false;
        c.chat.server.models = vec!["controlled".into(), "second".into()];
        c.run();
        c
    }
    fn queued(&mut self, msg: &str) {
        self.chat.chats[0].draft = msg.into();
        self.chat.enqueue()
    }
    fn idle(&mut self) {
        let start = Instant::now();
        while self.chat.busy() {
            self.tick();
            assert!(start.elapsed().as_secs() < 5);
            thread::sleep(Duration::from_millis(1))
        }
        assert!(self.listener.accept().is_err())
    }
}
#[test]
fn studio_features_fifo_and_model_swap() {
    let mut c = Cycle::ordinary();
    c.queued("dois");
    c.queued("três");
    for answer in ["a", "b", "c"] {
        c.send(false, answer, "stop")
    }
    c.idle();
    let chat = &mut c.chat.chats[0];
    assert_eq!(
        chat.turns
            .iter()
            .map(|t| t.question.as_str())
            .collect::<Vec<_>>(),
        ["início", "dois", "três"]
    );
    assert_eq!(chat.turns[2].answer, "c");
    assert!(chat.queue.is_empty());
    chat.model = "second".into();
    chat.effort = 3;
    chat.add("quatro".into(), false);
    c.run();
    c.send(false, "d", "stop");
    c.idle();
    assert_eq!(c.chat.chats[0].turns[3].model, "second");
    assert_eq!(c.chat.chats[0].turns[0].model, "controlled");
    assert_eq!(c.requests, 4)
}
#[test]
fn studio_features_queue_suspends_on_truncation_cancel_and_restart() {
    let mut c = Cycle::ordinary();
    c.queued("esperar");
    c.queued("manter");
    c.send(false, "incompleta", "length");
    c.idle();
    let saved = Chat::new(c.chat.path.clone());
    assert_eq!(saved.chats[0].queue.len(), 2);
    assert!(!saved.auto_queue && !saved.busy());
    c.chat.next_queued();
    let _stream = c.request(false);
    c.chat.interrupt(false);
    c.idle();
    assert!(!c.chat.auto_queue);
    assert_eq!(c.chat.chats[0].queue[0], "manter");
    c.chat.server.models.clear();
    c.chat.server.model = "other".into();
    c.chat.next_queued();
    c.idle();
    assert_eq!(c.chat.chats[0].queue.len(), 1)
}
#[test]
fn studio_features_branch_search_and_transfer() {
    let mut c = Cycle::new("Objetivo");
    let chat = &mut c.chat.chats[0];
    chat.tree = Some(c.root.clone());
    chat.turns[0].answer = "Análise profunda".into();
    chat.add("segredo".into(), false);
    chat.queue.push_back("privado".into());
    let mut fork = chat.fork(0);
    assert!(fork.matches("análise") && fork.matches("objetivo") && !fork.matches("segredo"));
    assert_eq!(fork.tree, chat.tree);
    assert!(fork.queue.is_empty() && !fork.persistent);
    fork.turns[0].answer.push_str(&"ç".repeat(17000));
    assert!(fork.handoff().ends_with("truncado]"));
    assert_eq!(chat.turns[0].answer, "Análise profunda");
}

#[test]
fn studio_pinning_on_audit() {
    let mut c = Cycle::new("Escreva a palavra azul.");
    c.chat.server.models = vec!["controlled".into(), "second".into()];
    c.chat.chats[0].model = "second".into();
    c.run();
    c.queued("pendente");
    assert!(c.chat.chats[0].queue.is_empty());
    c.chat.chats[0].draft.clear();
    c.pair(
        "azul",
        review("complete", vec![check(1, "response", "azul", "direct")]),
    );
    c.stopped(State::Complete);
    assert_eq!(c.chat.chats[0].model, "second");
}

#[test]
fn studio_tree_switch_and_reopen() {
    let mut c = Cycle::new("Texto");
    c.chat.chats[0].tree = Some(c.root.clone());
    c.chat.chats.push(Conversation::default());
    c.chat.select(1);
    assert!(c.chat.chats[1].tree.is_none());
    c.chat.save();
    let saved = Chat::new(c.chat.path.clone());
    assert_eq!(saved.chats[0].tree.as_ref(), Some(&c.root));
    assert!(saved.chats[1].tree.is_none());
}
