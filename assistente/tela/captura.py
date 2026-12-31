"""Captura da tela: GPU (DXGI Desktop Duplication via DLL Rust) com queda para Pillow/GDI.

A imagem nunca é salva em disco. Coordenadas do modelo usam a grade 0..1000
(ideia de normalização adotada por Opensky e Freefall), independente do tamanho
da imagem enviada. A captura pela GPU é a mesma rota usada por dxcam/bettercam;
aqui o laço pesado fica na DLL Rust (captura-rs/).
"""
import base64
import ctypes
import io
import threading
import time

LARGURA_ENVIO = 1280
GRADE = 1000


def preparar_dpi():
    """Deixa captura, overlay e mouse na mesma escala física do Windows."""
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass


def _monitor_gdi():
    preparar_dpi()
    u = ctypes.windll.user32
    w, h = int(u.GetSystemMetrics(0)), int(u.GetSystemMetrics(1))
    return [dict(indice=0, nome="Tela principal", x=0, y=0, largura=w, altura=h, principal=True)]


def monitores():
    """Lista de monitores ativos. Usa a GPU se disponível; senão a tela principal do Windows."""
    preparar_dpi()
    try:
        from . import captura_gpu
        lista = captura_gpu.listar()
        if lista:
            return lista
    except Exception:
        pass
    return _monitor_gdi()


def monitor(indice=None):
    """Monitor pelo índice; None ou inválido cai para o principal."""
    lista = monitores()
    if indice is not None:
        for m in lista:
            if int(m["indice"]) == int(indice):
                return m
    return next((m for m in lista if m.get("principal")), lista[0])


def monitor_do_ponto(x, y):
    """Monitor que contém o ponto físico (x, y); cai para o principal."""
    for m in monitores():
        if (int(m["x"]) <= x < int(m["x"])+int(m["largura"]) and
                int(m["y"]) <= y < int(m["y"])+int(m["altura"])):
            return m
    return monitor(None)


def tamanho_tela(indice=None):
    m = monitor(indice)
    return int(m["largura"]), int(m["altura"])


def sessao_bloqueada():
    """True quando a tela de bloqueio do Windows está na frente (entrada real não chega às janelas)."""
    try:
        u = ctypes.windll.user32
        hwnd = u.GetForegroundWindow()
        classe = ctypes.create_unicode_buffer(256)
        titulo = ctypes.create_unicode_buffer(256)
        u.GetClassNameW(hwnd, classe, 256)
        u.GetWindowTextW(hwnd, titulo, 256)
        if classe.value == "Windows.UI.Core.CoreWindow":
            return any(p in titulo.value.casefold() for p in ("bloqueio", "lock screen"))
    except Exception:
        pass
    return False


def bgra_para_imagem(arr):
    """Array BGRA (altura, largura, 4) para PIL RGB."""
    from PIL import Image
    import numpy as np
    h, w = arr.shape[:2]
    if getattr(arr, "flags", None) is not None and arr.flags["C_CONTIGUOUS"]:
        buf = arr
    else:
        buf = np.ascontiguousarray(arr)
    return Image.frombuffer("RGB", (w, h), buf, "raw", "BGRX", 0, 1)


class Capturador:
    """Captura de um monitor pela GPU com queda automática para Pillow/GDI."""

    def __init__(self, indice=None, largura_alvo=None):
        self.indice = indice
        self.largura_alvo = largura_alvo
        self._gpu = None
        self._gpu_erro_ate = 0.0
        self._ultimo = None
        self._primeiro = True
        self.via = "gpu"
        self.erro_gpu = ""

    def _alvo(self):
        m = monitor(self.indice)
        return int(m["indice"]), int(m["x"]), int(m["y"]), int(m["largura"]), int(m["altura"]), int(m["x"]), int(m["y"])

    def _abrir_gpu(self):
        if time.monotonic() < self._gpu_erro_ate:
            return None
        try:
            from . import captura_gpu
            idx = int(monitor(self.indice)["indice"])
            gpu = captura_gpu.GpuCaptura(idx, largura_alvo=self.largura_alvo)
            self._gpu = gpu
            self._primeiro = True
            self.via = "gpu"
            self.erro_gpu = ""
            return gpu
        except Exception as e:
            self._gpu_erro_ate = time.monotonic() + 3.0
            self._gpu = None
            self.via = "gdi"
            self.erro_gpu = str(e)[:120]
            return None

    def _gdi(self):
        from PIL import ImageGrab
        m = monitor(self.indice)
        self.via = "gdi"
        caixa = (int(m["x"]), int(m["y"]), int(m["x"])+int(m["largura"]), int(m["y"])+int(m["altura"]))
        return ImageGrab.grab(bbox=caixa).convert("RGB")

    def quadro_bgra(self, timeout_ms=30):
        """Próximo quadro BGRA pela GPU (None se a tela não mudou ou se a GPU falhou)."""
        gpu = self._gpu or self._abrir_gpu()
        if gpu is None:
            return None
        try:
            return gpu.quadro(timeout_ms)
        except Exception as e:
            self.erro_gpu = str(e)[:120]
            self._fechar_gpu()
            self._gpu_erro_ate = time.monotonic() + 2.0
            self.via = "gdi"
            return None

    def _fechar_gpu(self):
        gpu, self._gpu = self._gpu, None
        if gpu is not None:
            try:
                gpu.fechar()
            except Exception:
                pass

    def capturar(self):
        """Devolve um PIL.Image RGB do monitor. Usa GPU, último quadro ou Pillow/GDI."""
        from . import captura_gpu
        if self.indice is None:
            # Resolve o principal uma vez, para o alvo não mudar no meio.
            self.indice = int(monitor(None)["indice"])
        gpu = self._gpu or self._abrir_gpu()
        if gpu is not None:
            try:
                arr = None
                if self._primeiro:
                    # O primeiro quadro depois de abrir a duplicação pode vir preto; descarta.
                    fim = time.monotonic() + 0.35
                    while time.monotonic() < fim:
                        arr = gpu.quadro(timeout_ms=30)
                        if arr is not None and int(arr[::48, ::48, :3].max()) > 0:
                            break
                        arr = None if arr is not None else arr
                else:
                    arr = gpu.quadro(timeout_ms=30)
                if arr is not None:
                    self._primeiro = False
                    self._ultimo = gpu.copiar()
                    return bgra_para_imagem(self._ultimo)
                if self._ultimo is not None and self._ultimo.shape[:2] == (gpu.altura, gpu.largura):
                    # A tela não mudou desde o último quadro: ele ainda vale.
                    return bgra_para_imagem(self._ultimo)
            except Exception as e:
                self.erro_gpu = str(e)[:120]
                self._fechar_gpu()
                self._gpu_erro_ate = time.monotonic() + 2.0
                self.via = "gdi"
        return self._gdi()

    def fechar(self):
        self._fechar_gpu()
        self._ultimo = None


class FonteTela:
    """Fonte contínua para o laço de vídeo: GPU com queda para Pillow/GDI."""

    def __init__(self, indice=None, largura_alvo=LARGURA_ENVIO, fps_gdi=4):
        self.capturador = Capturador(indice, largura_alvo)
        self.indice = indice
        self.largura_alvo = largura_alvo
        self.fps_gdi = fps_gdi
        self._ultimo_gdi = 0.0
        self.via = "gpu"
        self.erro = ""

    def quadro_bgra(self, timeout_ms=5):
        arr = self.capturador.quadro_bgra(timeout_ms)
        if arr is not None:
            self.via = "gpu"
            self.erro = self.capturador.erro_gpu
            return arr
        # Tela parada não é falha: só cai para GDI quando a GPU não está aberta.
        if self.capturador._gpu is None:
            agora = time.monotonic()
            if agora - self._ultimo_gdi >= 1.0/max(1, self.fps_gdi):
                self._ultimo_gdi = agora
                try:
                    from PIL import Image
                    import numpy as np
                    img = self.capturador._gdi()
                    if self.largura_alvo and img.size[0] > self.largura_alvo:
                        h2 = max(1, round(img.size[1]*self.largura_alvo/img.size[0]))
                        img = img.resize((self.largura_alvo, h2), Image.Resampling.BILINEAR)
                    rgb = np.asarray(img)
                    arr = np.empty((rgb.shape[0], rgb.shape[1], 4), dtype=np.uint8)
                    arr[..., 2] = rgb[..., 0]
                    arr[..., 1] = rgb[..., 1]
                    arr[..., 0] = rgb[..., 2]
                    arr[..., 3] = 255
                    self.via = "gdi"
                    self.erro = self.capturador.erro_gpu
                    return arr
                except Exception as e:
                    self.erro = (type(e).__name__ + ": " + str(e))[:160]
        return None

    def fechar(self):
        self.capturador.fechar()


_local = threading.local()


def _capturador_padrao(indice=None, largura_alvo=None):
    c = getattr(_local, "capturador", None)
    if c is None or (indice is not None and c.indice != indice) or c.largura_alvo != largura_alvo:
        if c is not None:
            c.fechar()
        c = Capturador(indice, largura_alvo)
        _local.capturador = c
    return c


def fechar_local():
    """Fecha a sessão de GPU da thread atual."""
    c = getattr(_local, "capturador", None)
    if c is not None:
        c.fechar()
        _local.capturador = None


def capturar(indice=None, largura_alvo=None):
    """Devolve um objeto PIL.Image RGB do monitor (principal por padrão).

    largura_alvo reduz o quadro ainda na DLL (box filter), sem redimensionar depois.
    """
    preparar_dpi()
    return _capturador_padrao(indice, largura_alvo).capturar()


def via_captura(indice=None):
    c = _capturador_padrao(indice)
    return getattr(c, "via", "gdi")


def para_modelo(imagem, largura=LARGURA_ENVIO):
    """Reduz e codifica em JPEG. Devolve (bytes, (largura_envio, altura_envio))."""
    from PIL import Image
    w, h = imagem.size
    if w > largura:
        h2 = max(1, round(h*largura/w))
        imagem = imagem.resize((largura, h2), Image.Resampling.BILINEAR)
    buf = io.BytesIO()
    imagem.save(buf, "JPEG", quality=72)
    return buf.getvalue(), imagem.size


def aquecer():
    """Carrega Pillow/JPEG e NumPy uma vez fora da thread de captura (evita atraso no 1º quadro)."""
    try:
        import io
        import numpy  # noqa: F401
        from PIL import Image
        buf = io.BytesIO()
        Image.new("RGB", (8, 8), (10, 20, 30)).save(buf, "JPEG", quality=72)
    except Exception:
        pass


def data_url(jpeg):
    return "data:image/jpeg;base64," + base64.b64encode(jpeg).decode("ascii")


def normalizar(x, y, largura, altura):
    """Pixels para a grade 0..1000."""
    if largura <= 1 or altura <= 1:
        return 0, 0
    gx = max(0, min(GRADE, round(float(x)*GRADE/(largura-1))))
    gy = max(0, min(GRADE, round(float(y)*GRADE/(altura-1))))
    return gx, gy


def pixel(x, y, largura, altura):
    """Grade 0..1000 para pixels da tela física."""
    x = max(0.0, min(float(GRADE), float(x)))
    y = max(0.0, min(float(GRADE), float(y)))
    px = min(largura-1, max(0, int(round(x*largura/GRADE))))
    py = min(altura-1, max(0, int(round(y*altura/GRADE))))
    return px, py


def medir_captura(indice=None):
    """Mede uma captura real: tempo, tamanho e variação de pixels."""
    inicio = time.perf_counter()
    c = _capturador_padrao(indice)
    img = c.capturar()
    tempo = time.perf_counter()-inicio
    jpeg, tamanho = para_modelo(img)
    extrema = img.resize((64, 36)).convert("L").getextrema()
    return dict(tempo_ms=round(tempo*1000, 1), tamanho=list(img.size), envio=list(tamanho),
                jpeg_bytes=len(jpeg), variacao=extrema[1]-extrema[0], via=getattr(c, "via", "gdi"))
