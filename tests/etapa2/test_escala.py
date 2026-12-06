"""A escala (px -> mm) é da etapa 2: mudar a largura não toca na etapa 1."""
import os
import struct
import tempfile

import numpy as np

from helpers import _demo, _fast_cfg
from img_to_stl import ImageToStl, PlanarMap
from img_to_stl.comum_a_todas.manifesto import impressao
from img_to_stl.etapa1_reconhecimento import Etapa1
from img_to_stl.etapa1_reconhecimento.modelos import Border, Family, InterestPoint, Region
from img_to_stl.etapa2_texturas.mapa_fisico import MapaFisico, para_fisico


def _extensao_x(stl_path):
    data = open(stl_path, "rb").read()
    n = struct.unpack("<I", data[80:84])[0]
    tri = np.frombuffer(data[84:84 + 50 * n], dtype=np.dtype([("n", "<f4", 3), ("v", "<f4", (3, 3)), ("a", "<u2")]))
    x = tri["v"][..., 0]
    return float(x.max() - x.min())


def test_mudar_a_escala_nao_toca_na_etapa_1():
    with tempfile.TemporaryDirectory() as d:
        app = ImageToStl(_fast_cfg(0.5, d))
        proj = app.project_dir("demo")
        pm = app.run_etapa1(_demo(d), proj)
        antes = impressao(Etapa1.saidas(proj))
        extensoes = {}
        for largura in (50.0, 100.0, 200.0):
            app.config.etapa2.width_mm = largura
            app.run_etapa2(proj, pm)
            app.run_etapa3(proj)                                         # o STL é sempre da etapa 3
            extensoes[largura] = _extensao_x(app.stl_path(proj))
            # o STL tem a largura pedida (+ o cordão da moldura, que mantém o tamanho físico)
            assert abs(extensoes[largura] - (largura + app.config.etapa2.border_width_mm)) < 0.5, (largura, extensoes[largura])
        assert impressao(Etapa1.saidas(proj)) == antes                  # a foto não foi reprocessada
        assert app.estados(proj)["etapa1"] == "ok"


def test_mapa_fisico_feito_a_mao():
    """A etapa 2 só precisa do contrato: um mapa em pixels montado à mão, sem rodar a etapa 1."""
    labels = np.zeros((30, 40), np.int32)
    labels[:, 20:] = 1
    regs = [Region(0, 600.0, (255, 0, 0), (10.0, 15.0), name="00_vermelho", color_name="vermelho", touches_frame=True),
            Region(1, 600.0, (0, 0, 255), (30.0, 15.0), name="01_azul", color_name="azul", touches_frame=True, ignored=True)]
    pm = PlanarMap(labels=labels, regions=regs, families=[Family(0, "familia_00", [0, 1], (255, 0, 0))],
                   borders=[Border(0, 0, 1, np.array([[20.0, 0.0], [20.0, 30.0]]), name="F00")],
                   points=[InterestPoint(0, (20.0, 0.0), "capital", "A")])
    fm = para_fisico(pm, 80.0)                                          # 2 mm por pixel
    assert fm.mm_per_px == 2.0 and fm.size_mm == (80.0, 60.0)
    assert fm.regions[0].area_mm2 == 2400.0 and fm.regions[1].ignored
    assert fm.regions[0].centroid_mm == (20.0, 30.0)                    # y: (30 - 15) * 2 — a única inversão de eixo
    assert fm.points[0].xy_mm == (40.0, 60.0)                           # topo da imagem (y_px = 0) = y_mm máximo
    assert np.allclose(fm.borders[0].points_mm, [[40.0, 60.0], [40.0, 0.0]]) and abs(fm.borders[0].length_mm - 60.0) < 1e-9
    assert fm.label_at(70.0, 5.0) == 1 and fm.label_at(10.0, 55.0) == 0
    assert para_fisico(fm, 5.0) is fm                                   # já físico: devolve o mesmo
    for ruim in (0, -3):
        try:
            para_fisico(pm, ruim)
        except ValueError:
            continue
        raise AssertionError(ruim)
    assert isinstance(fm, MapaFisico) and fm.adjacency() == {0: {1}, 1: {0}}
