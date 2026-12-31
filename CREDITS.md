# Créditos do Relay

O código original é publicado sob a [licença MIT](LICENSE). Cada dependência, fonte, marca e modelo mantém suas condições próprias.


A interface foi implementada em Rust com [GPUI](https://www.gpui.rs/). A organização do trabalho em conversas e painéis tomou como referências [T3 Code](https://github.com/pingdotgg/t3code), [OpenBot](https://github.com/CopilotKit/openbot), [OpenCode](https://github.com/anomalyco/opencode) e [Freebuff](https://github.com/CodebuffAI/freebuff). A biblioteca de modelos e a leitura de memória foram inspiradas no [LM Studio](https://lmstudio.ai/).

Os ícones de modelos e ferramentas são do [LobeHub Icons](https://github.com/lobehub/lobe-icons), sob [licença MIT](estudio-gpui/assets/logos/LICENSE). Tipografia [Inter](https://rsms.me/inter/) sob [SIL OFL 1.1](estudio-gpui/assets/Inter-LICENSE.txt). A inferência local usa [llama.cpp](https://github.com/ggml-org/llama.cpp). As marcas pertencem aos respectivos titulares. Os projetos citados não são afiliados a este aplicativo.

## Bibliotecas

- GPUI, GPUI Platform e GPUI Component usam Apache-2.0.
- Tokio, Axum, portable-pty, vt100 e single-instance usam MIT.
- Windows, winapi, reqwest, serde, serde_json, rand e sha2 permitem MIT ou Apache-2.0.
- As versões usadas estão nos manifestos e lockfiles Rust. Bibliotecas Python são instaladas separadamente.

## Controle do PC

As referências de design incluem [Opensky](https://github.com/saadkamal/opensky), [Freefall](https://github.com/walidboulanouar/freefall) e [FlashCUA](https://github.com/Pranjal2041/FlashCUA). Consulte as [notas de implementação](docs/TELA.md).
