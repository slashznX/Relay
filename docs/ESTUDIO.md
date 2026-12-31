# Relay · Guia do aplicativo

Abra [Iniciar.cmd](../Iniciar.cmd) na raiz do projeto. A janela começa em Conversa. A busca na barra lateral encontra títulos, perguntas e respostas. Os atalhos da tela inicial preenchem a mensagem para edição antes do envio.

- **Conversa** envia mensagens ao modelo local.
- **Modelos** lista os GGUF locais e consulta o catálogo público do Hugging Face. Clique no nome do modelo no campo de mensagem para abrir a biblioteca.
- **Agentes** identifica ferramentas de linha de comando e contas.
- **Git** exibe a branch e as alterações. Prepare os arquivos no terminal antes do commit.
- **Terminal** executa comandos na pasta do projeto.
- **Uso e tokens** agrupa o consumo por modelo e omite os registros de teste.
- **API local** permite gerar e revogar chaves para clientes compatíveis com OpenAI.
- **Controlar PC** fica no menu **+** junto à mensagem. Ative o controle para exibir o campo separado de comandos.

O histórico e as configurações locais ficam na pasta dados/. Guarde a chave de API ao criá-la. O valor completo é exibido uma vez.

## Conversa

O menu **Effort** aplica o nível escolhido à próxima mensagem. A seleção fica salva com o histórico. Para inserir código de um arquivo, abra **+ → Inserir arquivo de texto**. O conteúdo de até 64 KiB entra no rascunho. Confira se não há segredos antes de enviar.

![Esforço de raciocínio](relay-effort.png)

![Conversa de demonstração com bloco de código](relay-codigo.png)

![Controles em janela compacta](relay-compacto.png)

## Biblioteca de modelos

Uma pesquisa online envia o termo ao Hugging Face. O botão **Baixar** grava no disco local. O modelo só fica disponível depois da verificação de todas as partes. O cancelamento pode aguardar a leitura atual terminar. Arquivos existentes com o mesmo nome impedem o download. O aplicativo não converte formatos nem executa código do repositório.

![Modelos e estimativa de memória](relay-modelos.png)
