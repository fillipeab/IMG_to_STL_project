"""Demo: gera uma imagem sintética e roda as três etapas.  python examples/run_demo.py

O mesmo pela API (a que outros programas usam):

    from img_to_stl.api import Programa
    p = Programa(repositorio="repositorio", saidas="saidas", ajustes={"etapa2.width_mm": 100})
    p.tudo("demo.png")                      # -> dict com o caminho do STL
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from img_to_stl import ImageToStl, PipelineConfig  # noqa: E402
import make_demo_image  # noqa: E402

here = os.path.dirname(os.path.abspath(__file__))
img = os.path.join(here, "demo.png")
make_demo_image.make(img)

cfg = PipelineConfig()
cfg.base_dir = os.path.join(here, "repositorio")
cfg.stl_dir = os.path.join(here, "saidas")
cfg.etapa2.width_mm = 100.0              # a escala é da etapa 2; a etapa 1 só olha a imagem
cfg.etapa2.resolution_mm = 0.15           # 0.1 para a versão final (arquivo maior)

app = ImageToStl(cfg, log=print)
pmap = app.run_etapa1(img)                # repositorio/demo/etapa1_reconhecimento/...
# Aqui você pode abrir repositorio/demo/etapa2_texturas/texturas.json depois da 1ª execução e editar as texturas.
proj = os.path.join(cfg.base_dir, "demo")
app.run_etapa2(proj, pmap)                # escala + mapa de texturas + relevo (relevo.npz)
app.run_etapa3(proj)                      # análise, ajustes finais e o STL em saidas/demo.stl
