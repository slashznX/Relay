# Relay

Aplicativo nativo em Rust e GPUI para conversar com modelos locais, consultar o consumo da GPU e trabalhar com ferramentas de desenvolvimento.

## Primeiros passos

Use Windows 11 x64, Git, Rust nightly para MSVC, as ferramentas de compilação C++ do Visual Studio e o Windows SDK. Para os serviços Python, use Python 3.12 ou posterior no PATH. Instale as dependências opcionais de captura e áudio conforme os arquivos [requirements-tela.txt](requirements-tela.txt) e [requirements-audio.txt](requirements-audio.txt).

Para inferência local, instale uma versão compatível do [llama.cpp](https://github.com/ggml-org/llama.cpp/releases) com as DLLs correspondentes em C:\llama.cpp. O aplicativo procura llama-server.exe e usa a porta 8080 na interface de loopback. Guarde seus GGUF em C:\models ou use a biblioteca do app. Verifique a licença de cada modelo antes de baixá-lo.

Abra [Iniciar.cmd](Iniciar.cmd) no Windows. O aplicativo abre diretamente na interface gráfica. Na primeira execução sem o binário, o iniciador compila o release com Rust nightly.

[Guia de uso](docs/ESTUDIO.md) · [Conversa](docs/CHAT_LOCAL.md) · [Controlar o PC](docs/TELA.md)

![Campo de mensagem e seletor de esforço](docs/relay-effort.png)

## Esforço de raciocínio

No chat local, clique em **Effort** ao lado do modelo. Direto, Baixo, Alto e Máximo correspondem respectivamente a off, low, high e xhigh. A preferência pertence à conversa. O suporte depende do servidor e do modelo. **Enter** envia e **Shift+Enter** cria uma linha. Use **+** para inserir texto UTF-8 ou acessar o controle do PC.

## Escolher o modelo

Abra **Modelos → Neste PC**. O aplicativo procura arquivos GGUF individuais ou conjuntos completos de partes numeradas em `C:\models`. Com um único arquivo elegível, a escolha é automática. Com vários, clique em **Usar**. O servidor local aplica a escolha na próxima inicialização. Se houver um modelo em execução pelo app, descarregue-o em **Local → Descarregar modelo** ou na biblioteca antes de trocar. Conversas antigas podem estar vinculadas ao modelo anterior. Comece uma nova conversa para usar o escolhido.

O [iniciador opcional](scripts/server/start-server.bat) e o [controle de parada](scripts/server/stop-server.bat) usam Python no Windows. Mantenha o [controlador](scripts/server/server.py) ao lado dos dois. O app chama o llama-server diretamente. Ambos leem a preferência local em C:\models\.relay-model, que contém somente o nome do arquivo. A busca online consulta o Hugging Face ao enviar um termo. O ícone de link abre o repositório. **Baixar** inicia a transferência com verificação de tamanho e SHA-256. A estimativa de VRAM não garante compatibilidade.

## Desenvolvimento

Na raiz do projeto, execute os comandos em sequência.

~~~powershell
cargo +nightly build --release -j 1 --manifest-path estudio-gpui/Cargo.toml
cargo +nightly test --release -j 1 --manifest-path estudio-gpui/Cargo.toml -- --test-threads=1
python -B -m unittest testes.test_iniciar.Iniciar.test_entrada_unica
~~~

As fontes Inter estão em [estudio-gpui/assets](estudio-gpui/assets/). O aplicativo mantém histórico, configurações e métricas em dados/.


## Referências e créditos

A interface foi implementada em Rust com [GPUI](https://www.gpui.rs/). A organização do trabalho em conversas e painéis tomou como referências [T3 Code](https://github.com/pingdotgg/t3code), [OpenBot](https://github.com/CopilotKit/openbot), [OpenCode](https://github.com/anomalyco/opencode) e [Freebuff](https://github.com/CodebuffAI/freebuff). A biblioteca de modelos e a leitura de memória foram inspiradas no [LM Studio](https://lmstudio.ai/).

Os ícones de modelos e ferramentas são do [LobeHub Icons](https://github.com/lobehub/lobe-icons), sob [licença MIT](estudio-gpui/assets/logos/LICENSE). Tipografia [Inter](https://rsms.me/inter/) sob [SIL OFL 1.1](estudio-gpui/assets/Inter-LICENSE.txt). A inferência local usa [llama.cpp](https://github.com/ggml-org/llama.cpp). As marcas pertencem aos respectivos titulares. Os projetos citados não são afiliados a este aplicativo.


## Distribuição e privacidade

Este repositório distribui código-fonte. Não inclui pesos GGUF nem os pesos experimentais de audição e voz. Recursos e testes que dependem desses pesos exigem arquivos externos. Não inclua chaves, capturas pessoais ou históricos em relatórios de erro.

[Licença MIT](LICENSE) · [Créditos](CREDITS.md) · [Publicação](docs/PUBLICACAO.md)
