"use strict";
const $=id=>document.getElementById(id);
const token=location.hash.slice(1)||sessionStorage.getItem("sessao");
sessionStorage.setItem("sessao",token);
history.replaceState(null,"","/");
let base,perfis,p,statusAtual,timer,alterado=false,pagina="voz",ocupado=false;
async function api(op,body={}){
  const r=await fetch("/api",{method:"POST",headers:{Authorization:"Bearer "+token,"Content-Type":"application/json"},body:JSON.stringify({op,...body})});
  if(!r.ok)throw Error("Sessão indisponível. Abra o Estúdio novamente.");
  const d=await r.json();
  if(d.erro)throw Error(d.erro);
  return d.valor;
}
function aviso(msg){
  clearTimeout(timer);$("aviso").textContent=msg;$("aviso").hidden=false;
  timer=setTimeout(()=>$("aviso").hidden=true,4400);
}
window.onunhandledrejection=e=>aviso(e.reason.message);
const icons={
 voz:"M3 10v4m4-9v14m5-17v20m5-16v12m4-9v6",
 pessoa:"M15 21v-2a5 5 0 0 0-5-5H7a5 5 0 0 0-5 5v2 M12 7a3.5 3.5 0 1 0-7 0 3.5 3.5 0 1 0 7 0 M16 4q6 3 0 6m1 4q5 1 5 7",
 chat:"M20 14a4 4 0 0 1-4 4H9l-6 3V8a4 4 0 0 1 4-4h9a4 4 0 0 1 4 4z M8 9h7m-7 4h4",
 discord:"M8 5l-3 1Q2 11 2 17l5 2 2-3m7-11 3 1q3 5 3 11l-5 2-2-3M6 8q6-3 12 0M6 15q6 3 12 0M8 12v1m8-1v1",
 ferramentas:"M3 3h7v7H3zM14 3h7v7h-7zM3 14h7v7H3zM14 14h7v7h-7z",
 bot:"M8 5l-3 1Q2 11 2 17l5 2 2-3m7-11 3 1q3 5 3 11l-5 2-2-3M6 8q6-3 12 0M6 15q6 3 12 0M8 12v1m8-1v1",ler:"M4 5h16M4 10h16M4 15h10M4 20h10",escrever:"M12 20h9M16.5 3.5a2.1 2.1 0 0 1 3 3L7 19l-4 1 1-4z",vozlocal:"M3 3h7v7H3zM14 3h7v7h-7zM3 14h7v7H3zM14 14h7v7h-7z",user:"M19 21v-2a5 5 0 0 0-5-5h-4a5 5 0 0 0-5 5v2 M16 7a4 4 0 1 0-8 0 4 4 0 1 0 8 0",
 reset:"M3 4v6h6M4 10a8 8 0 1 1 1 7",arrow:"M4 12h16m-6-6 6 6-6 6",
 folder:"M2 6q0-2 2-2h5l3 3h8q2 0 2 2v9q0 2-2 2H4q-2 0-2-2z",
 shuffle:"M3 6h3q3 0 6 6t6 6h3m-3-3 3 3-3 3M3 18h3q2 0 4-3m4-6q2-3 4-3h3m-3-3 3 3-3 3",
 play:"M7 4l13 8-13 8z",pause:"M6 5h4v14H6zM14 5h4v14h-4z"
};
function icon(k){return '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="'+icons[k]+'"/></svg>'}
document.querySelectorAll("[data-ico]").forEach(el=>el.innerHTML=icon(el.dataset.ico));
const telas={bot:"Bot do Discord",ler:"Ler mensagens",escrever:"Escrever como a pessoa",voz:"Voz e fala",vozlocal:"Voz local"};
for(const [k,v] of Object.entries(telas)){
 const b=document.createElement("button");b.id="nav"+k;b.dataset.ir=k;b.innerHTML=icon(k)+v;
 $(["ferramentas"].includes(k)?"links":"nav").append(b);
}
function ir(k){
 if(k!=="voz")player.pause();
 pagina=k;
 for(const id in telas){$(id).hidden=k!==id;$("nav"+id).classList.toggle("on",k===id)}
 $("titulo").textContent=telas[k];$("eyebrow").textContent=$("nav"+k).parentNode.id==="nav"?"ESTÚDIO":"PESSOAL";
 window.scrollTo(0,0);
 if(k==="voz"){arte();onda()}
}
document.querySelectorAll("[data-ir]").forEach(el=>el.onclick=()=>ir(el.dataset.ir));
const ranges={volume:["Volume",0,100,65],velocidade:["Velocidade",65,150,100],altura:["Altura",70,140,100],sopro:["Sopro",0,100,0]};
for(const [k,[nome,min,max]] of Object.entries(ranges)){
 const l=document.createElement("label");
 l.innerHTML='<output id="v'+k+'"></output>'+nome+'<input type="range" id="'+k+'" min="'+min+'" max="'+max+'">';
 $("controles").append(l);
}
function ajustes(){
 for(const [k,[,min,max]] of Object.entries(ranges)){
  $("v"+k).value=["velocidade","altura"].includes(k)?(p[k]/100).toFixed(2).replace(".",",")+"×":p[k]+"%";
  $(k).style.background="linear-gradient(to right,var(--accent) "+(p[k]-min)*100/(max-min)+"%,#424244 0)";
  $(k).disabled=p.modo==="Montagem"&&["altura","sopro"].includes(k);
 }
 $("modoAtual").textContent=p.modo;
}
function editar(){
 alterado=JSON.stringify(p)!==JSON.stringify(perfis.lista[perfis.ativo]);
 document.querySelectorAll(".salvar").forEach(b=>b.textContent=alterado?"Salvar alterações":"Salvar estilo");
 invalidar();ajustes();
}
for(const k of ["modo","nome","gosta","evita","tom","exemplos",...Object.keys(ranges)]){
 $(k).oninput=()=>{p[k]=ranges[k]?Number($(k).value):$(k).value;editar();if(k==="exemplos")$("resumo").textContent="Estilo ainda não analisado."};
}
$("reset").onclick=()=>{for(const [k,r] of Object.entries(ranges))$(k).value=p[k]=r[3];editar()};
async function analisar(){if(p.exemplos===base.exemplos){$("resumo").textContent="Escrita neutra. Nenhuma conversa importada.";return;}$("resumo").textContent=await api("analisar",{texto:p.exemplos})}
$("analisar").onclick=analisar;
function carregar(d){
 perfis=d;p={...d.lista[d.ativo]};
 $("lista").replaceChildren(...d.lista.map((x,i)=>new Option(x.nome,i)));
 $("lista").value=d.ativo;
 for(const [k,v] of Object.entries(p))$(k).value=v;
 editar();analisar();document.querySelector(".perfil").hidden=d.lista.length<2;
}
async function mudar(op,i=perfis.ativo,perfil=p){
 const d=await api(op,{i,p:perfil,anterior:perfis});
 if(op!=="publicar"){carregar(d);if(op!=="salvar")await limpar()}
 else atualizar(await api("status"));
}
$("lista").onchange=async()=>{
 const i=Number($("lista").value);$("lista").value=perfis.ativo;
 if(!alterado||confirm("Descartar alterações e trocar de perfil?"))await mudar("selecionar",i);
};
document.querySelectorAll(".salvar").forEach(b=>b.onclick=async()=>{await mudar("salvar");aviso("Perfil salvo neste computador.")});
$("novo").onclick=async()=>{
 const nome=prompt("Nome do novo perfil, com uma cópia dos ajustes atuais");
 if(nome)await mudar("novo",perfis.ativo,{...p,nome});
};
$("excluir").onclick=async()=>{
 if(confirm("Excluir este perfil do Estúdio? A cópia do bot e os pesos treinados são independentes."))await mudar("excluir");
};
function importar(k){
 const f=$("txt");f.value="";
 f.onchange=async()=>{
  const file=f.files[0];if(!file)return;
  if(file.size>2000000)throw Error("Arquivo muito grande.");
  const s=await file.text();
  if(s.length>$(k).maxLength)throw Error("O arquivo ultrapassa o limite do campo.");
  $(k).value=s;$(k).dispatchEvent(new Event("input"));if(k==="cola")await separar();
 };f.click();
}

async function limpar(){$("historico").replaceChildren();await api("limpar")}
$("limpar").onclick=limpar;
function balao(t,c){
 const el=document.createElement("p");el.className=c;el.textContent=t;$("historico").append(el);el.scrollIntoView({block:"nearest"});
}
$("enviar").onsubmit=async e=>{
 e.preventDefault();const texto=$("msg").value.trim();if(!texto)return;
 $("msg").value="";balao(texto,"eu");balao((await api("chat",{texto,p})).replace("[Paródia • bot fictício] ",""),"ela");
};
function atualizar(s){
 statusAtual=s;
 $("foot").textContent="Pronto para uso";
 const ligado=s.bot!=="parado";
 $("credencial").textContent=(s.chave?"Credencial salva. ":"Sem credencial. ")+(s.alvo?"Modo salvo de menções.":"Modo privado.");
 $("conectar").disabled=ligado||!s.chave||trocando;
 $("pararBot").disabled=!ligado||trocando;
 $("guardarChave").disabled=ligado||trocando;
 $("removerChave").disabled=ligado||!s.chave||trocando;
 $("estadoBot").textContent=ligado?s.bot:"parado";
 $("orientacao").textContent=!s.chave?"Configure a credencial local do bot primeiro.":s.erro?"Falha ao conectar. Confira Message Content Intent no portal do Discord e a credencial.":ligado&&!s.alvo?"O modo antigo ainda está ligado. Ativar menções vai reiniciar o bot.":"";
 $("permissao").hidden=!!s.alvo&&!s.erro;
 $("ativar").disabled=!s.chave||trocando;
 $("ativar").textContent=trocando?"Aguarde…":ligado&&s.alvo?"Aplicar e reiniciar":"Ativar menções";
 $("desligar").disabled=!ligado||trocando;
}
let trocando=false;
$("portal").onclick=async()=>{
 const url=await api("portal");
 window.open(url,"_blank","noopener,noreferrer");
};
$("ativar").onclick=async()=>{
 const alvo=$("alvo").value.trim();
 if(!/^[1-9][0-9]{15,19}$/.test(alvo))return aviso("Confira o ID da pessoa.");
 if(!confirm("Salvar o estilo e conectar o bot em modo de menções? A sessão anterior será encerrada. O bot só vai responder em público após o convite e o aceite."))return;
 trocando=true;atualizar(statusAtual);
 try{
  await api("verificar_bot",{alvo});
  if(alterado)await mudar("salvar");
  if(statusAtual.bot!=="parado"){
   await api("desligar");
   for(let i=0;i<20;i++){
    await new Promise(r=>setTimeout(r,500));
    if((await api("status")).bot==="parado")break;
   }
  }
  await api("mencao",{alvo,p});
  await api("ligar");
  aviso("Conectando. Aguarde o estado mudar para aguardando convite.");
  await new Promise(r=>setTimeout(r,1500));
 }finally{trocando=false;atualizar(await api("status"))}
};

for(const op of ["desligar"])$(op).onclick=async()=>{
 if(op==="ligar"&&!confirm("Conectar o bot ao Discord com o perfil salvo para ele?"))return;
 if(op==="desligar"&&!confirm("Encerrar o bot Resenha agora?"))return;
 atualizar(await api(op));
};
$("importar").onclick=()=>importar("cola");
let selecao=null;
async function previa(){
 const i=Number($("autores").value);
 selecao=null;$("usar").disabled=true;
 try{
  const d=await api("extrair",{i});
  if(Number($("autores").value)!==i)return;
  selecao=d;$("amostra").textContent=d.usadas+" mensagens distintas. Exemplo de escrita — "+d.amostra;
  $("usar").disabled=false;
 }catch(e){$("amostra").textContent=e.message}
}
async function separar(){
 $("escolher").hidden=true;
 const lista=await api("historico",{texto:$("cola").value});
 $("autores").replaceChildren(...lista.map((x,i)=>new Option(x.nome+" ("+x.total+")",i)));
 $("escolher").hidden=false;
 await previa();
}
$("separar").onclick=separar;
$("autores").onchange=previa;
$("cola").oninput=()=>{$("escolher").hidden=true;selecao=null};
$("descartar").onclick=async()=>{
 $("cola").value="";$("escolher").hidden=true;selecao=null;$("autores").replaceChildren();$("amostra").textContent="";
 await api("descartar");
};
$("usar").onclick=async()=>{
 if(!selecao)return;
 $("exemplos").value=p.exemplos=selecao.texto;editar();await analisar();await $("descartar").onclick();await limpar();
 aviso("Estilo pronto para testar. Ao salvar, os exemplos ficam no computador.");
 $("msg").focus();
};
document.querySelectorAll("[data-local]").forEach(b=>b.onclick=async()=>{
 $("confirmar").hidden=true;
 const d=await api("local",{acao:b.dataset.local,titulo:$("tituloNota").value,texto:$("nota").value});
 $("resultado").textContent=d.texto;$("confirmar").hidden=!d.pendente;
});
for(const k of ["aplicar","padrao"])$(k).onclick=async()=>{
 const usar=k==="aplicar";
 if(!confirm("Salvar a voz "+(usar?p.modo:"do Windows")+" nas respostas? A reprodução continua sob seu controle."))return;
 await api("aplicar",{p:usar?p:perfis.lista[perfis.ativo],usar});
 aviso("Ajustes salvos para a próxima abertura da assistente.");
};
$("abrirAssistente").onclick=()=>api("assistente");
$("esperar").onclick=async()=>{
 await api("esperar");
 aviso("Se a conversa já estiver aberta, use Sessão → Segundo plano nela.");
};
$("encerrar_espera").onclick=async()=>{
 await api("encerrar_espera");aviso("Pedido de encerramento da espera enviado.");
};
$("pararBot").onclick=()=>$("desligar").click();
$("conectar").onclick=async()=>{
 if(!confirm("Conectar ao Discord com a configuração salva?"))return;
 if(statusAtual.alvo)await api("verificar_bot",{alvo:statusAtual.alvo});
 atualizar(await api("ligar"));
};
$("configBot").ontoggle=()=>{if(!$("configBot").open)$("tokenBot").value=""};
$("guardarChave").onclick=async()=>{
 const chave=$("tokenBot").value.trim();$("tokenBot").value="";
 atualizar(await api("guardar_chave",{chave}));
 aviso("Credencial salva. O bot continua parado.");
};
$("removerChave").onclick=async()=>{
 if(!confirm("Remover a credencial deste PC? O token continuará válido no Discord."))return;
 $("tokenBot").value="";
 atualizar(await api("remover_chave",{confirmado:true}));aviso("Credencial removida deste PC.");
};
window.onbeforeunload=e=>{if(alterado||statusAtual?.ocupado){e.preventDefault();e.returnValue=true}};
const player=new Audio();
let amostras=null,versao=0,frase=0;
function tela(id){
 const c=$(id),w=c.clientWidth,h=c.clientHeight,r=devicePixelRatio;
 c.width=w*r;c.height=h*r;const ctx=c.getContext("2d");ctx.scale(r,r);return [ctx,w,h];
}
function arte(){
 const [c,w,h]=tela("arte");if(!w)return;
 let seed=123;
 const rand=()=>((seed=seed*16807%2147483647)/2147483647);
 const g=c.createLinearGradient(0,0,w*.1,h*.85);
 ["#63547d","#c77880","#ffab77","#ffe0a2"].forEach((v,i)=>g.addColorStop(i/3,v));
 c.fillStyle=g;c.fillRect(0,0,w,h);
 const sx=.72*w,sy=.44*h;
 const halo=c.createRadialGradient(sx,sy,0,sx,sy,h);
 halo.addColorStop(0,"#ffda95bb");halo.addColorStop(1,"#ffbd8100");c.fillStyle=halo;c.fillRect(0,0,w,h);
 c.fillStyle="#ffefc2";c.beginPath();c.arc(sx,sy,h*.205,0,7);c.fill();
 for(let i=0;i<100;i++){c.fillStyle="rgba(255,235,201,"+rand()*.13+")";c.fillRect(rand()*w,rand()*h*.52,rand()*w*.18,rand()*1.4)}
 const cols=["#d88571","#ae646a","#874c62","#573954","#342840","#211d30"];
 cols.forEach((col,i)=>{
  let line=[0,0];
  for(let j=0;j<11;j++){
   let t=[0];for(let k=1;k<line.length;k++)t.push((line[k-1]+line[k])/2+(rand()-.5)*.21*.62**j,line[k]);line=t;
  }
  c.beginPath();c.moveTo(0,h);
  line.forEach((v,j)=>{
   const x=j/(line.length-1);
   const y=.52+.067*i+v-.20*Math.abs(x-.64)+.07*Math.sin(x*9+i*.96)-.09*Math.cos(x*6+i*.8);
   c.lineTo(x*w,h*y);
   if(i>2)c.lineTo(x*w,h*y-rand()*(i-2)*2.8);
  });c.lineTo(w,h);c.fillStyle=col;c.fill();
 });
 const im=c.getImageData(0,0,c.canvas.width,c.canvas.height);
 for(let i=0;i<im.data.length;i+=4){const n=(rand()-.5)*17;for(let k=0;k<3;k++)im.data[i+k]+=n}
 c.putImageData(im,0,0);
}
function onda(){
 if(pagina!=="voz")return;
 const [c,w,h]=tela("onda"),n=Math.floor(w/4);
 const dur=player.duration||0,t=player.currentTime||0;
 for(let i=0;i<n;i++){
  let a=0;
  if(amostras){
   const m=amostras.length/n;
   for(let j=Math.floor(i*m);j<(i+1)*m;j++)a=Math.max(a,Math.abs(amostras[j]/32768));
   a=Math.sqrt(a);
  }else a=(.2+.7*Math.sin(i*1.42)**2)*(.1+.8*Math.cos(i*.13)**2)*(.65+.35*Math.sin(i*.047)**2);
  c.fillStyle=dur&&i/n<t/dur?"#ffae80":"#fff5ec";
  const altura=3+a*(h-5);c.fillRect(i*4,(h-altura)/2,2.2,altura);
 }
 const s=Math.round(t||dur);
 $("duracao").textContent=String(Math.floor(s/60)).padStart(2,"0")+":"+String(s%60).padStart(2,"0");
}
function invalidar(){
 versao++;player.pause();if(player.src){URL.revokeObjectURL(player.src);player.removeAttribute("src");player.load()}
 amostras=null;onda();
}
$("frase").oninput=invalidar;
$("troca").onclick=()=>{$("frase").value=["Boa noite. Como foi o seu dia?","Olá, tudo bem?","Hoje o dia está lindo."][++frase%3];invalidar()};
$("play").onclick=async()=>{
 if(!player.paused)return player.pause();
 const v=versao;
 if(!amostras){
  $("play").disabled=true;$("duracao").textContent="…";
  try{
   const data=await api("ouvir",{p,texto:$("frase").value});if(v!==versao)return;
   const bytes=Uint8Array.from(atob(data),s=>s.charCodeAt(0));
   amostras=new Int16Array(bytes.buffer,44);
   player.src=URL.createObjectURL(new Blob([bytes],{type:"audio/wav"}));
  }finally{$("play").disabled=false;onda()}
 }
 await player.play();
};
player.onplay=()=>{$("play").innerHTML=icon("pause");$("play").ariaLabel="Pausar"};
player.onpause=()=>{$("play").innerHTML=icon("play");$("play").ariaLabel="Ouvir prévia"};
player.ontimeupdate=player.onloadedmetadata=onda;
$("onda").onclick=e=>{if(player.duration)player.currentTime=e.offsetX/$("onda").clientWidth*player.duration};
window.onresize=()=>{if(pagina==="voz"){arte();onda()}};
function popularModos(v){
 const sel=$("modo");const atual=p?p.modo:"Base neural";
 sel.replaceChildren();
 for(const o of ["Base neural","Adaptada","Pessoal","Montagem"]) sel.append(new Option(o,o));
 for(const [id,d] of Object.entries((v&&v.itens)||{})) if(d.pronta) sel.append(new Option(d.nome,"voz:"+id));
 if([...sel.options].some(o=>o.value===atual)) sel.value=atual;
}
$("lerHist").onclick=async()=>{
 try{
  $("progressoHist").textContent="Lendo servidores e canais...";
  const canal=$("canalHist").value.trim();
  const limite=Number($("limiteHist").value)||100;
  const d=await api("ler_historico",{canal,alvo:$("alvo").value.trim(),limite});
  $("progressoHist").textContent="Lidos "+d.servidores+" servidores e "+d.canais+" canais.";
  $("resumoHist").textContent=d.total+" mensagens de "+d.autor+". Estilo criado. Teste abaixo.";
  const box=$("listaHist");box.replaceChildren();
  for(const it of d.itens){
   const card=document.createElement("div");card.className="painel";card.style.marginBottom="8px";
   if(it.anterior){const p=document.createElement("p");p.style.opacity=".7";p.textContent="Antes: "+it.anterior.autor+" — "+it.anterior.texto;card.append(p)}
   const m=document.createElement("p");m.innerHTML="<b>"+it.autor+"</b>: "+it.texto+" <small>"+it.horario+"</small>";card.append(m);
   if(it.posterior){const p=document.createElement("p");p.style.opacity=".7";p.textContent="Depois: "+it.posterior.autor+" — "+it.posterior.texto;card.append(p)}
   box.append(card);
  }
  await limpar();
 }catch(e){$("progressoHist").textContent="";aviso(e.message)}
};
async function inicio(){
 const d=await api("inicio");
 $("tom").replaceChildren(...d.tons.map(t=>new Option(t,t)));
 base=d.base;$("alvo").value=d.status.alvo||d.sugestao;carregar(d.perfis);atualizar(d.status);popularModos(d.status.vozes);ir("bot");
 async function poll(){
  try{const s=await api("status");if(statusAtual.ocupado&&!s.ocupado)invalidar();atualizar(s);popularModos(s.vozes)}
  catch{$("foot").textContent="Sem conexão local"}
  finally{setTimeout(poll,2000)}
 }
 setTimeout(poll,2000);
}
inicio();
