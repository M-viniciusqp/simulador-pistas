"""Gera a textura.png de uma pista a partir do PDF oficial.

Uso: python ferramentas/preparar_pista.py pistas/carros_autonomos
Precisa de pypdfium2 (requirements-dev.txt).
"""

import sys
from pathlib import Path

import pypdfium2 as pdfium

LADO_PX = 4000  # 8 m / 4000 px = 2 mm por pixel


def main(pasta: Path) -> None:
    pagina = pdfium.PdfDocument(pasta / "pista.pdf")[0]
    largura, altura = pagina.get_size()
    imagem = pagina.render(scale=LADO_PX / max(largura, altura)).to_pil().convert("RGB")
    imagem.save(pasta / "textura.png", optimize=True)
    print("Textura gerada:", imagem.size)


if __name__ == "__main__":
    main(Path(sys.argv[1]))
