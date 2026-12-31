"""Atalho do bot dedicado. Apenas um servidor, uma instância e o dono do app."""
import asyncio
import os
from pathlib import Path
import sys
import msvcrt
from .credencial import PASTA,carregar,guardar,validar,remover
from .bot_resenha import criar
from ..estudio import BASE, ler, personagem, validar


def estado(s):
    (PASTA/"estado.txt").write_text(str(os.getpid())+" "+s,encoding="utf8")
    print(s,flush=True)


async def iniciar():
    token = carregar()
    if not token:
        raise ValueError("Configure uma credencial.")
    c = validar(token)
    servidores = c.chamar("/users/@me/guilds?limit=2")
    if len(servidores)!=1:
        raise ValueError("Use o modo de configuração para escolher o servidor.")
    servidor = int(servidores[0]["id"])
    p = personagem(validar(ler(PASTA/"perfil.json",BASE)))
    id_pessoa = ler(PASTA/"mencao.json",{}).get("id")
    bot = criar(servidor,p,automatico=True,notificar=estado,
                participante=int(id_pessoa) if id_pessoa else None,publico=bool(id_pessoa))
    async with bot:
        tarefa = asyncio.create_task(bot.start(token))
        try:
            while not tarefa.done():
                if bot.sala:
                    bot.sala.expirar()
                if (PASTA/"parar").exists():
                    await bot.close()
                    break
                await asyncio.sleep(1)
            await tarefa
        finally:
            if not tarefa.done():
                tarefa.cancel()


def main():
    PASTA.mkdir(parents=True,exist_ok=True)
    opcao = sys.argv[1] if len(sys.argv)>1 else ""
    if opcao=="parar":
        (PASTA/"parar").touch()
        return
    with (PASTA/"execucao.lock").open("a+b") as f:
        try:
            msvcrt.locking(f.fileno(),msvcrt.LK_NBLCK,1)
        except OSError:
            print("O bot já está em execução. Use Bot do Discord → Parar antes de reiniciar.")
            return
        try:
            if opcao=="remover":
                remover()
                estado("credencial removida")
                return
            if opcao=="trocar" or not carregar():
                from getpass import getpass
                token = getpass("Novo token do bot (oculto): ").strip()
                if not token:
                    return
                guardar(token)
            (PASTA/"parar").unlink(missing_ok=True)
            estado("conectando")
            asyncio.run(iniciar())
            estado("encerrado")
        except KeyboardInterrupt:
            estado("encerrado")
        except Exception as erro:
            estado("falha "+type(erro).__name__)
            print("Confira a credencial, o aplicativo e o servidor. Veja docs/RESENHA.md.")
            raise SystemExit(1)


if __name__=="__main__":
    main()
