# Chat local

Abra [Iniciar.cmd](../Iniciar.cmd). O cliente usa a API compatível com OpenAI em 127.0.0.1 na porta 8080. O histórico local é salvo em texto simples. Evite incluir credenciais em mensagens, anexos e capturas.

Em **Local**, escolha um modelo. Para gerenciar os arquivos, abra **Modelos**. O servidor que o aplicativo inicia fica sob seu controle. Um servidor que já estava ativo mantém a própria configuração. Os [scripts opcionais](../scripts/server/) usam o processo que iniciaram e conferem a disponibilidade pelo endpoint de saúde.

A escolha de esforço é salva por conversa. O servidor precisa aceitar o nível escolhido. Veja o [guia](ESTUDIO.md) e as instruções de [controle do PC](TELA.md).

## Referências e decisões

Adaptação nativa dos fluxos, sem incorporar a interface web ou copiar código do [T3 Code](https://t3.codes/) ([repositório](https://github.com/pingdotgg/t3code)).

| Referência consultada | Decisão no Estúdio |
| --- | --- |
| T3 [composer](https://github.com/pingdotgg/t3code/blob/main/docs/user/composer.md), [fila](https://github.com/pingdotgg/t3code/blob/main/apps/web/src/components/chat/QueuedRunsControl.tsx) e [modelos](https://github.com/pingdotgg/t3code/blob/main/apps/web/src/components/chat/ProviderModelPicker.logic.ts) | Fila editável e seleção baseada no servidor local. |
| T3 [threads](https://github.com/pingdotgg/t3code/blob/main/docs/user/thread-sidebar.md) e [handoff](https://github.com/pingdotgg/t3code/blob/main/docs/user/portable-handoffs.md), [Claude Code](https://code.claude.com/docs/en/common-workflows) e [OpenCode](https://opencode.ai/docs/cli/tui/) | Busca e ramificações locais, transferência manual delimitada. |
| [Codex worktrees](https://learn.chatgpt.com/docs/environments/git-worktrees), T3 [Git](https://github.com/pingdotgg/t3code/blob/main/docs/user/source-control.md), [diff](https://github.com/pingdotgg/t3code/blob/main/apps/web/src/components/DiffPanel.tsx) e [Antigravity](https://antigravity.google/docs/ide/agent-side-panel/) | Pasta por conversa e revisão explícita antes de gravar. |
| T3 [terminal](https://github.com/pingdotgg/t3code/blob/main/docs/user/terminal.md) e [OpenCode agents](https://opencode.ai/docs/agents/) | Terminal persistente separado do modelo. As permissões dos agentes passam pelos protocolos próprios dos CLIs. |
| T3 [acesso remoto](https://github.com/pingdotgg/t3code/blob/main/docs/user/remote-access.md) e [Claude Remote Control](https://code.claude.com/docs/en/remote-control) | Adiar acesso móvel até existir autorização no sentido celular → PC para cada ação. |
