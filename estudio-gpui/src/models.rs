use super::*;
use std::time::Duration;

pub struct Logos;
const ICONS: &[(&str, &[u8])] = &[
    ("qwen", include_bytes!("../assets/logos/qwen.svg")),
    ("claude", include_bytes!("../assets/logos/claude.svg")),
    ("codex", include_bytes!("../assets/logos/codex.svg")),
    ("opencode", include_bytes!("../assets/logos/opencode.svg")),
    (
        "antigravity",
        include_bytes!("../assets/logos/antigravity.svg"),
    ),
    ("deepseek", include_bytes!("../assets/logos/deepseek.svg")),
    ("gemma", include_bytes!("../assets/logos/gemma.svg")),
    ("meta", include_bytes!("../assets/logos/meta.svg")),
    ("mistral", include_bytes!("../assets/logos/mistral.svg")),
    ("openai", include_bytes!("../assets/logos/openai.svg")),
    (
        "huggingface",
        include_bytes!("../assets/logos/huggingface.svg"),
    ),
];

impl gpui::AssetSource for Logos {
    fn load(&self, path: &str) -> gpui::Result<Option<Cow<'static, [u8]>>> {
        Ok(ICONS
            .iter()
            .find(|i| i.0 == path)
            .map(|i| Cow::Borrowed(i.1)))
    }
    fn list(&self, _: &str) -> gpui::Result<Vec<SharedString>> {
        Ok(ICONS.iter().map(|i| i.0.into()).collect())
    }
}

pub fn logo(name: &str) -> AnyElement {
    let lower = name.to_lowercase();
    let key = if lower.contains("llama") {
        "meta"
    } else if lower.starts_with("gpt-") {
        "openai"
    } else if let Some(i) = ICONS.iter().find(|i| lower.contains(i.0)) {
        i.0
    } else {
        return icon("\u{e977}").into_any_element();
    };
    let color = match key {
        "qwen" => 0xa69aff,
        "claude" => 0xeb9069,
        "codex" | "meta" | "deepseek" => 0x72adff,
        "mistral" | "huggingface" => 0xffbf55,
        "gemma" => 0x7ad8f5,
        _ => TEXT_PRIMARY,
    };
    gpui::svg()
        .path(key)
        .size(px(20.))
        .flex_shrink_0()
        .text_color(rgb(color))
        .into_any_element()
}

#[derive(Default)]
pub struct Catalog {
    parts: std::collections::HashMap<(String, String), Vec<download::Part>>,
    pub query: String,
    pub items: Vec<(String, String, u64)>,
    pub memory: Option<(u64, u64)>,
    pub note: String,
    pub pending: Option<Receiver<Catalog>>,
}

fn online(
    query: &str,
    downloads: &mut std::collections::HashMap<(String, String), Vec<download::Part>>,
) -> Result<Vec<(String, String, u64)>, reqwest::Error> {
    let client = reqwest::blocking::Client::builder()
        .timeout(Duration::from_secs(9))
        .build()?;
    let repos = client
        .get("https://huggingface.co/api/models")
        .query(&[
            ("search", query),
            ("filter", "gguf"),
            ("limit", "5"),
            ("sort", "downloads"),
            ("direction", "-1"),
        ])
        .send()?
        .error_for_status()?
        .json::<Vec<serde_json::Value>>()?;
    let mut items = vec![];
    for repo in repos {
        let Some(id) = repo["id"].as_str() else {
            continue;
        };
        if !id
            .chars()
            .all(|c| c.is_ascii_alphanumeric() || "-_/.".contains(c))
        {
            continue;
        }
        let files = client
            .get(format!("https://huggingface.co/api/models/{id}/tree/main"))
            .query(&[("recursive", "true"), ("limit", "1000")])
            .send()?
            .error_for_status()?
            .json::<Vec<serde_json::Value>>()?;
        let mut choices = vec![];
        let mut groups = std::collections::BTreeMap::new();
        for f in files {
            let (Some(file), Some(bytes)) = (f["path"].as_str(), f["size"].as_u64()) else {
                continue;
            };
            let lower = file.to_lowercase();
            if !lower.ends_with(".gguf") || lower.contains("mmproj") || bytes == 0 {
                continue;
            }
            let part = download::Part {
                path: file.to_owned(),
                size: bytes,
                sha: f["lfs"]["oid"].as_str().unwrap_or_default().to_string(),
            };
            if let Some((prefix, total)) = file[..file.len() - 5].rsplit_once("-of-") {
                let Some((base, index)) = prefix.rsplit_once('-') else {
                    continue;
                };
                let (Ok(index), Ok(total)) = (index.parse::<usize>(), total.parse::<usize>())
                else {
                    continue;
                };
                if index > 0 && index <= total {
                    groups
                        .entry((base.to_owned(), total))
                        .or_insert_with(std::collections::BTreeMap::new)
                        .insert(index, part);
                }
            } else {
                downloads.insert((id.to_string(), file.to_string()), vec![part]);
                choices.push((id.to_owned(), file.to_owned(), bytes));
            }
        }
        for ((base, total), parts) in groups {
            if parts.len() == total {
                choices.push((
                    id.to_owned(),
                    format!("{base} · {total} partes"),
                    parts.values().map(|p| p.size).sum(),
                ));
                downloads.insert(
                    (id.to_owned(), format!("{base} · {total} partes")),
                    parts.into_values().collect(),
                );
            }
        }
        choices.sort_by_key(|i| i.2);
        items.extend(choices.into_iter().take(16));
    }
    Ok(items)
}

impl Catalog {
    pub fn search(&mut self, query: String) {
        if self.pending.is_some() {
            return;
        }
        let (tx, rx) = channel();
        self.pending = Some(rx);
        std::thread::spawn(move || {
            let mut result = Catalog::default();
            if query.is_empty() {
                match llama::demand::local_files(std::path::Path::new(llama::demand::LIBRARY)) {
                    Ok(files) => {
                        result.items = files
                            .into_iter()
                            .map(|(name, size)| ("Neste PC".to_owned(), name, size))
                            .collect()
                    }
                    Err(e) => result.note = e.to_string(),
                }
            } else {
                match online(&query, &mut result.parts) {
                    Ok(items) => result.items = items,
                    Err(e) => result.note = format!("Falha na busca: {}", e.without_url()),
                }
            }
            result.query = query;
            result.memory = llama::gpu();
            let _ = tx.send(result);
        });
    }
}

fn estimate(bytes: u64, memory: Option<(u64, u64)>) -> (&'static str, u32) {
    let Some((used, total)) = memory else {
        return ("VRAM desconhecida", TEXT_SECONDARY);
    };
    let mib = bytes.div_ceil(1048576);
    let budget = total.saturating_sub(used);
    if mib + 1536 <= budget {
        ("Provável na GPU", 0x87d6ae)
    } else if mib <= budget {
        ("Pouca margem", 0xf3c67c)
    } else if mib <= total {
        ("VRAM livre insuficiente", 0xf3c67c)
    } else {
        ("Requer RAM ou SSD", 0xeab47c)
    }
}

impl Studio {
    pub fn choose_model(&mut self, name: &str, cx: &mut Context<Self>) {
        let dir = std::path::Path::new(llama::demand::LIBRARY);
        let client = &self.chat.manager.client;
        if self.chat.busy() || client.busy() || self.chat.prewarm_lease.is_some() {
            self.model_note = "Aguarde a geração ou o carregamento terminar.".into();
        } else if client.owned() && name != self.local_model {
            self.model_note = "Descarregue o modelo no painel da conversa antes de trocar.".into();
        } else if !dir.join(name).is_file() {
            self.model_note = "Arquivo indisponível. Atualize a biblioteca.".into();
        } else if let Err(e) = std::fs::write(dir.join(llama::demand::SELECTION), name) {
            self.model_note = e.to_string();
        } else {
            self.chat.chats[self.chat.index].model.clear();
            self.chat.save();
            self.local_model = name.into();
            self.chat.server = Default::default();
            self.chat.prewarm_error.clear();
            self.model_note="Seleção salva para a próxima inicialização local. Servidores externos mantêm seu próprio modelo.".into();
        }
        cx.notify();
    }

    pub fn models_page(&self, cx: &mut Context<Self>) -> AnyElement {
        let cat = &self.catalog;
        let mut body = stack().child(
            row()
                .child(logo("huggingface"))
                .child(field(&self.search_state))
                .child(button("Buscar", true).on_mouse_down(
                    MouseButton::Left,
                    cx.listener(|this, _, _, cx| {
                        this.catalog
                            .search(this.search_state.read(cx).value().trim().to_owned());
                        cx.notify()
                    }),
                ))
                .child(button("Neste PC", false).on_mouse_down(
                    MouseButton::Left,
                    cx.listener(|this, _, w, cx| {
                        this.search_state.update(cx, |s, cx| s.set_value("", w, cx));
                        this.open_models(cx);
                    }),
                )),
        );
        body = body.child(self.unload_button(cx));
        if let Some(t) = &self.transfer {
            body = body.child(t.panel(cx));
        }
        if cat.pending.is_some() {
            return page("models", body.child(sub("Consultando modelos e VRAM…")));
        }
        if let Some((used, total)) = cat.memory {
            body=body.child(card().child(row().child(title("Memória da GPU").flex_1()).child(sub(format!("{:.1} de {:.1} GiB livres",total.saturating_sub(used) as f64/1024.,total as f64/1024.))))
                .child(meter(100.*used as f64 / total.max(1) as f64))
                .child(sub("Estimativa pelo tamanho dos pesos com margem de 1,5 GiB. Contexto, cache e arquitetura alteram o consumo.")));
        }
        body = body.child(
            row()
                .child(
                    title(if cat.query.is_empty() {
                        "Biblioteca local".to_owned()
                    } else {
                        format!("Hugging Face · {}", cat.query)
                    })
                    .flex_1()
                    .truncate(),
                )
                .child(muted(if cat.items.len() == 1 {
                    "1 arquivo".into()
                } else {
                    format!("{} arquivos", cat.items.len())
                })),
        );
        if !self.model_note.is_empty() {
            body = body.child(sub(&self.model_note));
        }
        if !cat.note.is_empty() {
            body = body.child(sub(&cat.note))
        } else if cat.items.is_empty() {
            body = body.child(sub("Nenhum GGUF completo encontrado."))
        }
        let mut list = stack();
        for (source, file, bytes) in &cat.items {
            let (label, color) = estimate(*bytes, cat.memory);
            let mut entry = line()
                .child(logo(file))
                .child(
                    stack()
                        .flex_1()
                        .child(title(file).truncate())
                        .child(muted(source).truncate()),
                )
                .child(sub(format!("{:.2} GiB", *bytes as f64 / 1073741824.)))
                .child(sub(label).text_color(rgb(color)));
            if source != "Neste PC" {
                let url = format!("https://huggingface.co/{source}/tree/main");
                entry = entry.child(icon("\u{e8a7}").cursor_pointer().on_mouse_down(
                    MouseButton::Left,
                    cx.listener(move |_, _, _, cx| cx.open_url(&url)),
                ));
                if self.transfer.is_none() {
                    if let Some(parts) = cat.parts.get(&(source.clone(), file.clone())) {
                        let parts = parts.clone();
                        let repo = source.clone();
                        let name = file.clone();
                        let size = *bytes;
                        entry = entry.child(button("Baixar", false).on_mouse_down(
                            MouseButton::Left,
                            cx.listener(move |this, _, _, cx| {
                                if this.transfer.is_none() {
                                    this.model_note.clear();
                                    this.transfer = Some(download::Transfer::start(
                                        repo.clone(),
                                        name.clone(),
                                        size,
                                        parts.clone(),
                                    ));
                                    cx.notify();
                                }
                            }),
                        ));
                    }
                }
            } else if file == &self.local_model {
                entry = entry.child(sub("Selecionado").text_color(rgb(ACCENT)));
            } else {
                let filename = file.clone();
                entry = entry.child(button("Usar", false).on_mouse_down(
                    MouseButton::Left,
                    cx.listener(move |this, _, _, cx| this.choose_model(&filename, cx)),
                ));
            }
            list = list.child(entry);
        }
        page("models", body.child(list))
    }
}
