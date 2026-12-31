"use strict";

const id = nome => document.getElementById(nome);
const codigo = id("codigo");
const pedido = id("pedido");
const atalhos = document.querySelectorAll("[data-pedido]");
let token = "";
let ocupado = false;

// Nenhum código ou token é salvo no armazenamento do navegador.
if (location.hash || location.search) history.replaceState(null, "", location.pathname);

function mensagem(elemento, texto, erro = false) {
  elemento.classList.toggle("erro", erro);
  elemento.textContent = texto;
}

function bloquear(estado) {
  ocupado = estado;
  document.querySelectorAll("button, textarea, input").forEach(c => c.disabled = estado);
}

function limpar() {
  id("original").textContent = "";
  mensagem(id("resposta"), "");
  id("resultado").hidden = true;
}

function encerrar(texto, erro = false) {
  token = "";
  codigo.value = pedido.value = "";
  limpar();
  id("painel").hidden = id("sair").hidden = true;
  id("pareamento").hidden = false;
  mensagem(id("aviso"), texto, erro);
}

async function api(rota, corpo) {
  const controle = new AbortController();
  const temporizador = setTimeout(() => controle.abort(), rota === "/sair" ? 8000 : 60000);
  const headers = { "Content-Type": "application/json" };
  if (token) headers.Authorization = "Bearer " + token;
  try {
    const resposta = await fetch(rota, {
      method: "POST", headers, body: JSON.stringify(corpo),
      signal: controle.signal, credentials: "omit", redirect: "error",
      mode: "same-origin", cache: "no-store"
    });
    const dados = await resposta.json().catch(() => null);
    if (!resposta.ok || !dados || dados.erro) {
      const erro = new Error(typeof dados?.erro === "string" ? dados.erro : "O PC não aceitou o pedido.");
      erro.status = resposta.status;
      throw erro;
    }
    return dados;
  } catch (erro) {
    if (erro.status) throw erro;
    const motivo = controle.signal.aborted ? "Tempo de espera esgotado." : "A conexão foi interrompida.";
    throw new Error(motivo + " Confira a assistente no PC antes de tentar novamente.");
  } finally {
    clearTimeout(temporizador);
  }
}

async function parear(valor) {
  if (ocupado || token || location.protocol !== "https:") return;
  if (!/^[0-9]{10}$/.test(valor)) {
    mensagem(id("aviso"), "Informe os dez dígitos exibidos no PC.", true);
    return;
  }
  codigo.value = "";
  bloquear(true);
  mensagem(id("aviso"), "Conectando… Confira a janela no PC.");
  try {
    const dados = await api("/parear", {codigo: valor});
    if (typeof dados.token !== "string" || !dados.token) throw new Error("Sessão indisponível.");
    token = dados.token;
    id("pareamento").hidden = true;
    id("painel").hidden = id("sair").hidden = false;
    id("painel").querySelector("h1").focus();
  } catch (erro) {
    encerrar(erro.message, true);
  } finally {
    bloquear(false);
  }
}

async function enviar(texto, digitado = false) {
  if (ocupado || !token || !texto) return;
  bloquear(true);
  id("resultado").hidden = false;
  id("original").textContent = texto;
  mensagem(id("resposta"), "Aguardando o PC… Verifique se há um pedido de aprovação na tela.");
  id("resultado").scrollIntoView({block: "nearest"});
  try {
    const dados = await api("/pedido", {texto});
    if (typeof dados.resposta !== "string") throw new Error("Resposta incompleta. Confira o PC antes de repetir.");
    mensagem(id("resposta"), dados.resposta);
    if (digitado) pedido.value = "";
  } catch (erro) {
    if (erro.status === 401) encerrar("Sessão encerrada. Use um novo código do PC.", true);
    else mensagem(id("resposta"), erro.message, true);
  } finally {
    bloquear(false);
  }
}

id("conectar").addEventListener("submit", evento => {
  evento.preventDefault();
  parear(codigo.value.trim());
});
id("enviar").addEventListener("submit", evento => {
  evento.preventDefault();
  enviar(pedido.value.trim(), true);
});
atalhos.forEach(botao => botao.addEventListener("click", () => enviar(botao.dataset.pedido)));
id("limpar").addEventListener("click", limpar);
id("sair").addEventListener("click", async () => {
  if (ocupado || !token) return;
  bloquear(true);
  try {
    await api("/sair", {});
    encerrar("Celular desconectado.");
  } catch {
    encerrar("Acesso removido deste celular. Confira no PC se a sessão foi encerrada.", true);
  } finally {
    bloquear(false);
  }
});

if (location.protocol !== "https:") {
  bloquear(true);
  mensagem(id("aviso"), "Use o endereço HTTPS exibido no PC.", true);
}
