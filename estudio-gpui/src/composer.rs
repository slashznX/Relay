use super::*;

const LABELS: [&str; 4] = ["Direto", "Baixo", "Alto", "Máximo"];
const DESCRIPTIONS: [&str; 4] = [
    "Resposta sem raciocínio estendido",
    "Perguntas simples e ajustes rápidos",
    "Análise de código e decisões técnicas",
    "Problemas complexos, com mais tempo",
];

fn bars(level: usize) -> Div {
    let mut b = row().gap(px(2.)).items_end().flex_shrink_0();
    for i in 0..4 {
        b = b.child(
            div()
                .w(px(3.))
                .h(px(5. + i as f32 * 3.))
                .rounded(px(1.))
                .bg(rgb(if i <= level { ACCENT } else { BORDER })),
        );
    }
    b
}

#[derive(Clone, Copy, PartialEq)]
pub enum Popup {
    None,
    Effort,
    Models,
    Tools,
}

impl Studio {
    fn toggle(&mut self, popup: Popup, cx: &mut Context<Self>) {
        self.popup = if self.popup == popup {
            Popup::None
        } else {
            popup
        };
        if self.popup == Popup::Models {
            self.catalog.search(String::new());
        }
        cx.notify()
    }

    pub fn toolbar(&self, model: &str, send: Div, cx: &mut Context<Self>) -> Div {
        let c = &self.chat.chats[self.chat.index];
        let level = c.effort.min(3);
        let active = self.backend_state.lock().unwrap().tela["ligado"] == true;
        let chevron = |open| {
            icon(if open { "\u{e70e}" } else { "\u{e70d}" })
                .text_size(px(10.))
                .text_color(rgb(TEXT_TERTIARY))
        };
        let trigger = |popup| {
            row()
                .gap(px(6.))
                .rounded(px(7.))
                .px(px(7.))
                .h(px(30.))
                .cursor_pointer()
                .when(self.popup == popup, |s| s.bg(rgb(SURFACE_3)))
                .hover(|s| s.bg(rgb(SURFACE_3)))
                .on_mouse_down(
                    MouseButton::Left,
                    cx.listener(move |this, _, _, cx| this.toggle(popup, cx)),
                )
        };
        row()
            .gap(px(4.))
            .child(
                trigger(Popup::Tools).child(icon(if self.popup == Popup::Tools {
                    "\u{e711}"
                } else {
                    "\u{e710}"
                })),
            )
            .child(
                trigger(Popup::Models)
                    .child(icon("\u{e7f4}").text_size(px(14.)))
                    .child(sub(if active { "PC ativo" } else { "Local" }))
                    .child(chevron(self.popup == Popup::Models)),
            )
            .child(div().flex_1())
            .child(
                trigger(Popup::Models)
                    .child(logo(model))
                    .child(text(short_model(model).0).text_size(px(13.)).truncate()),
            )
            .when(!c.agents.external(), |s| {
                s.child(
                    trigger(Popup::Effort)
                        .flex_shrink_0()
                        .child(bars(level))
                        .child(sub(format!("Effort · {}", LABELS[level])))
                        .child(chevron(self.popup == Popup::Effort)),
                )
            })
            .child(send)
    }

    pub fn popover(&self, cx: &mut Context<Self>) -> Div {
        let chat = &self.chat.chats[self.chat.index];
        let close = icon("\u{e711}").cursor_pointer().on_mouse_down(
            MouseButton::Left,
            cx.listener(|this, _, _, cx| {
                this.popup = Popup::None;
                cx.notify()
            }),
        );
        let heading = match self.popup {
            Popup::Effort => "Esforço de raciocínio",
            Popup::Models => "Modelos locais",
            _ => "Ferramentas",
        };
        let mut menu = card()
            .p(px(10.))
            .gap(px(3.))
            .w(px(364.))
            .border_color(rgb(BORDER))
            .child(
                row()
                    .px(px(9.))
                    .py(px(6.))
                    .child(title(heading).flex_1())
                    .child(close),
            );
        match self.popup {
            Popup::Effort => {
                for (i, label) in LABELS.iter().enumerate() {
                    let selected = i == chat.effort;
                    menu = menu.child(
                        nav(selected)
                            .h(px(46.))
                            .gap(px(12.))
                            .child(bars(i))
                            .child(
                                stack()
                                    .flex_1()
                                    .child(text(*label))
                                    .child(muted(DESCRIPTIONS[i])),
                            )
                            .when(selected, |s| s.child(icon("\u{e73e}")))
                            .on_mouse_down(
                                MouseButton::Left,
                                cx.listener(move |this, _, _, cx| {
                                    if this.chat.busy() {
                                        this.chat.notice =
                                            "Aguarde o fim da resposta para alterar o esforço."
                                                .into();
                                    } else {
                                        this.chat.chats[this.chat.index].effort = i;
                                        this.chat.save();
                                    }
                                    this.popup = Popup::None;
                                    cx.notify()
                                }),
                            ),
                    );
                }
            }
            Popup::Models => {
                if self.catalog.pending.is_some() {
                    menu = menu.child(muted("Lendo biblioteca…"))
                } else {
                    let mut items = stack()
                        .max_h(px(124.))
                        .id("local-choices")
                        .overflow_y_scroll();
                    for (source, name, _) in &self.catalog.items {
                        if source != "Neste PC" {
                            continue;
                        }
                        let file = name.clone();
                        let selected = file == self.local_model;
                        items = items.child(
                            nav(selected)
                                .child(logo(name))
                                .child(sub(name).flex_1().truncate())
                                .when(selected, |s| s.child(icon("\u{e73e}")))
                                .on_mouse_down(
                                    MouseButton::Left,
                                    cx.listener(move |this, _, _, cx| {
                                        this.choose_model(&file, cx);
                                        this.chat.notice = this.model_note.clone();
                                        this.popup = Popup::None;
                                        cx.notify();
                                    }),
                                ),
                        );
                    }
                    menu = menu.child(items);
                }
                menu = menu.child(self.unload_button(cx)).child(
                    nav(false)
                        .child(icon("\u{e721}"))
                        .child("Explorar biblioteca")
                        .on_mouse_down(
                            MouseButton::Left,
                            cx.listener(|this, _, _, cx| this.open_models(cx)),
                        ),
                );
            }
            Popup::Tools => {
                menu=menu.child(nav(false).child(icon("\u{e723}")).child("Inserir arquivo de texto").on_mouse_down(MouseButton::Left,cx.listener(|this,_,window,cx|{
                    this.popup=Popup::None;
                    let paths=cx.prompt_for_paths(gpui::PathPromptOptions{files:true,directories:false,multiple:false,prompt:Some("Inserir texto".into())});
                    let input=this.input_state.clone();
                    let index=this.chat.index;
                    let weak=cx.entity().downgrade();
                    window.spawn(cx,async move |cx|{
                        let Ok(Ok(Some(paths)))=paths.await else{return};
                        let Some(path)=paths.first() else{return};
                        let content=std::fs::metadata(path).ok().filter(|m|m.is_file() && m.len()<=65536)
                            .and_then(|_|std::fs::read_to_string(path).ok()).filter(|s|!s.contains('\0'));
                        let _=cx.update(|w,cx|weak.update(cx,|this,cx|{
                            if this.chat.index!=index{return}
                            if let Some(body)=content {
                                let value=format!("{}\n\n{}\n```\n{}\n```",input.read(cx).value(),path.file_name().unwrap_or_default().to_string_lossy(),body);
                                input.update(cx,|s,cx|s.set_value(value,w,cx));
                            }else{this.chat.notice="Escolha um arquivo de texto UTF-8 de até 64 KiB.".into()}
                            cx.notify();
                        }));
                    }).detach();
                    cx.notify()
                }))).child(self.pc_control(cx));
            }
            _ => {}
        }
        row()
            .flex_shrink_0()
            .when(self.popup != Popup::Tools, |s| s.justify_end())
            .child(menu)
    }

    pub fn unload_button(&self, cx: &mut Context<Self>) -> Div {
        let mut container = stack().flex_shrink_0();
        if self.chat.manager.client.owned() {
            container = container.child(button("Descarregar modelo", false).on_mouse_down(
                MouseButton::Left,
                cx.listener(|this, _, _, cx| {
                    if this.chat.busy() || this.chat.manager.client.busy() {
                        this.chat.notice = "O modelo está em uso.".into();
                    } else {
                        this.chat.prewarm = false;
                        this.chat.prewarm_lease = None;
                        this.chat.manager.client.stop();
                        this.model_note = "Aguardando o servidor encerrar…".into();
                        this.checked_unload = Instant::now();
                        this.unloading = true;
                    }
                    cx.notify();
                }),
            ));
        }
        container
    }
}
