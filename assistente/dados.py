from pathlib import Path


def preparar(raiz=Path(__file__).resolve().parents[1]):
    pasta = raiz / "dados"
    pasta.mkdir(exist_ok=True)
    antigos = [raiz / nome for nome in ("perfil.json", "lembrancas.json")
               if (raiz / nome).exists()]
    for origem in antigos:
        if (pasta / origem.name).exists():
            raise FileExistsError(f"Há duas cópias de {origem.name}. Confira a raiz e dados/ antes de abrir.")
    for origem in antigos:
        origem.rename(pasta / origem.name)
    return pasta
