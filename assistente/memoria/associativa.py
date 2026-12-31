"""Experimento local de memória associativa. Cada conceito é uma unidade."""
import json
import threading
from ..dados import preparar



class Memoria:
    def __init__(self, pares=()):
        self.pares = []
        self.nomes = []
        self._pesos = None
        for a, b in pares:
            self.ensinar(a, b)

    @property
    def pesos(self):
        if self._pesos is None:
            import numpy as np
            self._pesos = np.zeros((0, 0))
        return self._pesos

    def ensinar(self, a, b):
        a, b = a.strip().casefold(), b.strip().casefold()
        if not a or not b or a == b:
            raise ValueError("Use dois conceitos diferentes.")
        for nome in (a, b):
            if nome not in self.nomes:
                self.nomes.append(nome)
                import numpy as np
                self._pesos = np.pad(self.pesos, ((0, 1), (0, 1)))
        self.pares.append((a, b))
        # Regra hebbiana. A coativação reforça as duas direções.
        i, j = self.nomes.index(a), self.nomes.index(b)
        self.pesos[i, j] += 1
        self.pesos[j, i] += 1

    def lembrar(self, pista):
        pista = pista.strip().casefold()
        if pista not in self.nomes:
            return []
        i = self.nomes.index(pista)
        transicao = self.pesos / self.pesos.sum(axis=1, keepdims=True)
        import numpy as np
        atividade = np.zeros(len(self.nomes))
        atividade[i] = 1
        total = np.zeros_like(atividade)
        for _ in range(3):
            atividade = 0.55 * (atividade @ transicao)
            atividade[i] = 0
            total += atividade
        return [(self.nomes[j], bool(self.pesos[i, j]))
                for j in np.argsort(-total) if total[j] > 0][:5]

    def salvar(self, arquivo):
        tmp = arquivo.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.pares, ensure_ascii=False), encoding="utf8")
        tmp.replace(arquivo)

    @classmethod
    def abrir(cls, arquivo):
        return cls(json.loads(arquivo.read_text(encoding="utf8")) if arquivo.exists() else [])


def main():
    arquivo = preparar() / "lembrancas.json"
    rede = Memoria.abrir(arquivo)
    trava = threading.Lock()
    parar = threading.Event()
    import time
    ultima = time.monotonic()

    def revisitar():
        nonlocal ultima
        pos = 0
        while not parar.wait(1):
            with trava:
                if time.monotonic() - ultima < 60 or not rede.nomes:
                    continue
                pista = rede.nomes[pos % len(rede.nomes)]
                itens = rede.lembrar(pista)
                alvo, direto = next((x for x in itens if not x[1]), itens[0])
                tipo = "direta" if direto else "indireta"
                print(f"\n[Associação {tipo}] {pista} → {alvo}\n> ", end="", flush=True)
                pos += 1
                ultima = time.monotonic()

    print("Ensine com chuva = janela ou consulte com chuva. /sair encerra.")
    print("As associações ficam em lembrancas.json. Após 60 s de silêncio, uma reaparece.")
    threading.Thread(target=revisitar, daemon=True).start()
    try:
        while True:
            linha = input("> ").strip()
            with trava:
                ultima = time.monotonic()
                if linha == "/sair":
                    break
                if "=" in linha:
                    try:
                        rede.ensinar(*linha.split("=", 1))
                    except ValueError as erro:
                        print(erro)
                        continue
                    rede.salvar(arquivo)
                    print("Associação aprendida.")
                elif linha:
                    itens = rede.lembrar(linha)
                    print(", ".join(n if d else n + " (indireta)" for n, d in itens)
                          or "Ainda não conheço esse conceito.")
    except (KeyboardInterrupt, EOFError):
        pass
    finally:
        parar.set()


if __name__ == "__main__":
    main()
