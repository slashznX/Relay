"""Diferença entre quadros por blocos (tiles).

Compara uma amostra espaçada do quadro novo com a do anterior. A tela é
dividida em uma grade (16x9 por padrão); só os blocos que mudaram acima do
limiar contam. Tela parada custa só a amostragem (quase nada); uma animação
paga apenas o que mudou. A ideia de comparar quadros antes de processar vem
da leitura de tela de colorbots (captura contínua + só o que mudou).

Quando a DLL Rust de captura está disponível, a comparação dos blocos roda
nela (mais rápido e sem cópias Python). Caso contrário, usa a versão NumPy.
"""
import time

GRADE_X = 16
GRADE_Y = 9
PASSO_AMOSTRA = 4
LIMIAR_PADRAO = 6.0


class Diferenca:
    def __init__(self, grade_x=GRADE_X, grade_y=GRADE_Y, limiar=LIMIAR_PADRAO, passo=PASSO_AMOSTRA):
        self.grade_x = int(grade_x)
        self.grade_y = int(grade_y)
        self.limiar = float(limiar)
        self.passo = max(1, int(passo))
        self._anterior = None  # amostra numpy (caminho Python)
        self._anterior_full = None  # quadro BGRA completo (caminho Rust)
        self._formato = None
        self._rust = None  # cache de disponibilidade

    def reset(self):
        self._anterior = None
        self._anterior_full = None
        self._formato = None

    def _amostra(self, arr):
        a = arr[::self.passo, ::self.passo]
        if a.ndim == 3:
            a = a[:, :, :3]
        return a

    def _rust_disponivel(self):
        if self._rust is not None:
            return self._rust
        try:
            from . import captura_gpu
            self._rust = captura_gpu.comparar_blocos is not None and captura_gpu._carregar() is not None
        except Exception:
            self._rust = False
        return self._rust

    def comparar(self, arr):
        """Compara arr (BGRA ou RGB em numpy) com o quadro anterior.

        Devolve dict(mudou, tiles, total_tiles, fracao, caixa, caixa_norm, tempo_ms).
        caixa é [x, y, largura, altura] em pixels do quadro recebido.
        caixa_norm é [gx0, gy0, gx1, gy1] na grade 0..1000.
        """
        import numpy as np
        t0 = time.perf_counter()
        h, w = arr.shape[:2]
        gx, gy = self.grade_x, self.grade_y
        total = gx * gy

        formato = (h, w)
        primeiro = self._anterior is None and self._anterior_full is None
        if self._formato != formato:
            primeiro = True

        if primeiro:
            # armazena para a próxima comparação
            try:
                if self._anterior_full is None or getattr(self._anterior_full, "shape", None) != np.ascontiguousarray(arr).shape:
                    self._anterior_full = np.ascontiguousarray(arr).copy()
                else:
                    self._anterior_full[...] = arr
            except Exception:
                try:
                    self._anterior_full = np.ascontiguousarray(arr).copy()
                except Exception:
                    self._anterior_full = None
            try:
                self._anterior = self._amostra(arr).copy()
            except Exception:
                self._anterior = None
            self._formato = formato
            return dict(mudou=True, tiles=list(range(total)), total_tiles=total, fracao=1.0,
                        caixa=[0, 0, int(w), int(h)], caixa_norm=[0, 0, 1000, 1000],
                        tempo_ms=round((time.perf_counter()-t0)*1000, 3))

        # tenta Rust
        mudados = None
        if self._rust_disponivel() and self._anterior_full is not None:
            try:
                from . import captura_gpu
                mudados = captura_gpu.comparar_blocos(self._anterior_full, arr, w, h, self.passo, gx, gy, self.limiar)
            except Exception:
                mudados = None

        # atualiza anterior
        try:
            if self._anterior_full is None or getattr(self._anterior_full, "shape", None) != np.ascontiguousarray(arr).shape:
                self._anterior_full = np.ascontiguousarray(arr).copy()
            else:
                self._anterior_full[...] = arr
        except Exception:
            try:
                self._anterior_full = np.ascontiguousarray(arr).copy()
            except Exception:
                self._anterior_full = None

        if mudados is None:
            # caminho Python (fallback)
            amostra = self._amostra(arr)
            cur = amostra.astype(np.int16)
            prev = self._anterior.astype(np.int16) if self._anterior is not None else None
            if prev is None or prev.shape != cur.shape:
                self._anterior = amostra.copy()
                self._formato = formato
                return dict(mudou=True, tiles=list(range(total)), total_tiles=total, fracao=1.0,
                            caixa=[0, 0, int(w), int(h)], caixa_norm=[0, 0, 1000, 1000],
                            tempo_ms=round((time.perf_counter()-t0)*1000, 3))
            dif = np.abs(cur - prev).max(axis=2)
            self._anterior = amostra.copy()
            sh, sw = dif.shape
            id_y = (np.arange(sh)*self.passo*gy)//h
            id_x = (np.arange(sw)*self.passo*gx)//w
            ids_y = np.clip(id_y, 0, gy-1)
            ids_x = np.clip(id_x, 0, gx-1)
            ys = [int(np.searchsorted(ids_y, ty, side="left")) for ty in range(gy+1)]
            xs = [int(np.searchsorted(ids_x, tx, side="left")) for tx in range(gx+1)]
            mudados = []
            x0 = y0 = None
            x1 = y1 = -1
            for ty in range(gy):
                ya, yb = ys[ty], ys[ty+1]
                if ya >= yb:
                    continue
                for tx in range(gx):
                    xa, xb = xs[tx], xs[tx+1]
                    if xa >= xb:
                        continue
                    bloco = dif[ya:yb, xa:xb]
                    if float(bloco.mean()) > self.limiar:
                        mudados.append(ty*gx + tx)
                        if x0 is None or tx < x0:
                            x0 = tx
                        if y0 is None or ty < y0:
                            y0 = ty
                        if tx > x1:
                            x1 = tx
                        if ty > y1:
                            y1 = ty
        else:
            # Rust retornou lista de tiles; calcular caixa a partir deles
            x0 = y0 = None
            x1 = y1 = -1
            for tile in mudados:
                ty = tile // gx
                tx = tile % gx
                if x0 is None or tx < x0:
                    x0 = tx
                if y0 is None or ty < y0:
                    y0 = ty
                if tx > x1:
                    x1 = tx
                if ty > y1:
                    y1 = ty

        tempo = round((time.perf_counter()-t0)*1000, 3)
        if not mudados:
            return dict(mudou=False, tiles=[], total_tiles=total, fracao=0.0,
                        caixa=None, caixa_norm=None, tempo_ms=tempo)
        px0 = int(x0*w/gx)
        py0 = int(y0*h/gy)
        px1 = int((x1+1)*w/gx)
        py1 = int((y1+1)*h/gy)
        norm = [round(x0*1000/gx), round(y0*1000/gy), round((x1+1)*1000/gx), round((y1+1)*1000/gy)]
        return dict(mudou=True, tiles=mudados, total_tiles=total,
                    fracao=round(len(mudados)/total, 3),
                    caixa=[px0, py0, max(1, px1-px0), max(1, py1-py0)], caixa_norm=norm,
                    tempo_ms=tempo)
