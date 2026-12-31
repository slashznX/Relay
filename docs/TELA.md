# Controle do PC

No menu **+** da conversa, escolha **Controlar PC**. O campo de comandos fica separado do chat. O controle usa entradas reais de mouse e teclado. Feche janelas com informações sensíveis antes de ativá-lo. Verifique o provedor configurado, pois tarefas de visão podem enviar capturas e instruções a ele. O modelo precisa aceitar imagens. Acompanhe a execução e revise os pedidos de aprovação.

Use **Parar ação** para interromper a tarefa e **Parar controle** para desligar a função.

## Captura pela GPU (DXGI)

- `captura-rs/` é uma DLL Rust (`captura_gpu.dll`, crate `captura_gpu`) com o DXGI Desktop Duplication. O Python a chama por `ctypes` em `assistente/tela/captura_gpu.py`.
- A DLL copia o quadro do monitor e já o reduz por filtro de caixa para a largura de envio (1280 px; 3440×1440 vira 1280×536). O primeiro quadro após abrir a duplicação pode vir preto e é descartado.
- Compile com `cargo build --release` dentro de `captura-rs/`. O binário fica em `captura-rs/target/release/captura_gpu.dll` (ignorado pelo Git); `CAPTURA_GPU_DLL` aponta outro caminho.
- Sem a DLL, com falha de acesso à GPU ou perda de acesso, o código cai sozinho para Pillow/GDI (4 quadros por segundo) e volta a tentar a GPU. Tela parada não é tratada como falha: com a GPU aberta, a captura continua esperando mudança, sem cair para GDI.
- A diferença por blocos (`assistente/tela/diferenca.py`) divide o quadro em uma grade 16×9, compara amostras com passo 4 e limiar 6 e devolve a caixa alterada. Quadro igual não gera JPEG.
- O alimentador (`assistente/tela/video.py`) publica no máximo um quadro a cada 0,12 s, sempre o mais recente que mudou. O controlador envia o quadro publicado mais novo a cada passo do modelo (até 12 passos) e informa à parte se a tela não mudou ou a região alterada na grade 0..1000.

## Fontes e licenças

Foram lidos projetos abertos como referência. Nenhum código foi copiado literalmente; a implementação é própria, em Python, Rust (DXGI), Tk e a API do Windows já usada no projeto.

| Projeto | Licença | Ideias aproveitadas |
| --- | --- | --- |
| [Opensky](https://github.com/saadkamal/opensky) (`app/commands.js`, `app/controls/windows-helper.cs`, `app/input-guard.js`, `app/overlay.js`, `app/headless/approve.js`, `SECURITY.md`, `docs/commands.md`) | MIT | Plataforma Windows, comandos locais sem modelo, barra de comando, regras locais de "perguntar antes" (pagar, comprar, apagar, instalar, enviar, executar, aceitar termos, fechar janela por atalho), aprovação com prazo e resposta única, overlay com marca e ponteiro, cuidado com DPI e com texto digitado. |
| [Freefall](https://github.com/walidboulanouar/freefall) (`src/freefall/commands.py`, `src/freefall/act/interrupt.py`, `src/freefall/safety/killswitch.py`) | MIT | Uma ação por vez executada assim que chega completa, `Esc` duas vezes em 1 segundo para parar, texto digitado fora do histórico, portão de segurança separado do planejador. |
| [FlashCUA](https://github.com/Pranjal2041/FlashCUA) (`live/ril.py`, `live/README.md`, `live/mac/Sources/Live/Overlay.swift`) | Apache-2.0 | Ação executada assim que chega completa, interrupção imediata pelo painel/`Esc`, marca de apontamento na tela sem mover o cursor, aviso de que capturas e instruções são privadas. |

Licenças: Opensky — MIT, Copyright (c) 2026 Saad Kamal e contribuidores. Freefall — MIT, Copyright (c) 2026 Freefall contributors. FlashCUA — Apache License 2.0. Para escolher a captura por GPU, foram consultadas a documentação da Microsoft (DXGI Desktop Duplication) e as buscas sobre DXcam/BetterCam; nenhum código desses projetos foi usado, a DLL `captura-rs/` foi escrita do zero em Rust.
