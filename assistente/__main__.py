from pathlib import Path
import sys


if __name__ == "__main__":
    if sys.platform == "win32":
        from .espera import iniciar
        iniciar(Path(__file__).resolve().parents[1], sys.argv[1] if len(sys.argv) > 1 else "")
    else:
        from .dados import preparar
        from .interface import abrir
        abrir(preparar()).mainloop()
