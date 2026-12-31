"""Consulta pontual de exportações em texto. Nenhum índice persistente."""
from collections import Counter, deque
from pathlib import Path
import re
import unicodedata


LIMITE = 10 * 1024 * 1024
CABECALHO = re.compile(
    r"^\[?(\d{1,4}[/.-]\d{1,2}[/.-]\d{1,4},?\s+"
    r"\d{1,2}:\d{2}(?::\d{2})?(?:\s?[AP]M)?)(?:\]\s*|\s+-\s+)(.*)$", re.I)


def normalizar(texto):
    return "".join(c for c in unicodedata.normalize("NFD", texto.casefold())
                   if not unicodedata.combining(c))


def mensagens(arquivo):
    """Reconhece cabeçalhos comuns de Android e iOS e agrega continuações."""
    hora = None
    partes = []
    with arquivo.open("r", encoding="utf-8-sig") as fluxo:
        for linha in fluxo:
            limpa = "".join(c for c in linha if c.isprintable() or c.isspace()).strip()
            cabecalho = CABECALHO.match(limpa)
            if cabecalho:
                if hora:
                    yield hora, " ".join(partes)
                hora, inicio = cabecalho.groups()
                partes = [inicio]
            elif hora and limpa:
                partes.append(limpa)
        if hora:
            yield hora, " ".join(partes)


def arquivos(pasta: Path):
    if pasta.is_symlink() or pasta.is_junction():
        raise ValueError("Use uma pasta local direta em dados/whatsapp, sem atalhos.")
    pasta.mkdir(exist_ok=True)
    return {f.name: f for f in pasta.iterdir()
            if f.suffix.casefold() == ".txt" and not f.is_symlink()
            and not f.is_junction() and f.is_file() and f.stat().st_nlink == 1}


def consultar(pasta, comando, entrada):
    disponiveis = arquivos(pasta)
    if comando == "listar":
        return "\n".join(sorted(disponiveis)) or "Coloque o .txt exportado em dados/whatsapp/."
    nome, separador, termo = entrada.partition("|")
    termo = normalizar(termo.strip())
    if comando == "buscar" and not termo:
        return "Use /whatsapp buscar arquivo.txt | termo"
    if separador and comando != "buscar":
        return f"Use /whatsapp {comando} arquivo.txt"
    arquivo = disponiveis.get(nome.strip())
    if not arquivo:
        return "Arquivo indisponível. Use o nome exato exibido por /whatsapp listar."
    if arquivo.stat().st_size > LIMITE:
        return "A consulta aceita arquivos de até 10 MiB."

    trechos = deque(maxlen=10)
    autores = Counter()
    total = encontrados = 0
    for hora, texto in mensagens(arquivo):
        if not total:
            primeira = hora
        total += 1
        if comando == "resumo":
            autor, marca, _ = texto.partition(": ")
            if marca and 0 < len(autor) <= 80:
                autores[autor] += 1
            continue
        if termo and termo not in normalizar(texto):
            continue
        encontrados += 1
        trechos.append(f"› {hora} · {texto[:400]}" + ("…" if len(texto) > 400 else ""))
    if not total:
        return "Não reconheci mensagens com data e hora nessa exportação."
    if comando == "resumo":
        nomes = "\n".join(f"› {a} · {n}" for a, n in autores.most_common(10))
        return (f"{total} registros de {primeira} até {hora}, incluindo avisos.\n"
                f"Remetentes identificados (até 10)\n{nomes or 'Nenhum'}")
    if not encontrados:
        return "Nenhum resultado nesta conversa."
    return f"Últimos {len(trechos)} de {encontrados} registros · exportação local\n" + "\n".join(trechos)
