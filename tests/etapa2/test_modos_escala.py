"""Etapa 2.0: modos de escala, regiões improduzíveis, estimativa prévia e modo rascunho."""
import json
import os
import tempfile

import numpy as np

from helpers import _demo, _fast_cfg
from img_to_stl import Etapa1Config, Etapa2Config, ImageReader, ImageToStl
from img_to_stl.etapa2_texturas.mapa_texturas import (criterio_fusao_improduziveis, espessuras_px, estimar,
                                                       improduziveis, resolucao_efetiva, resolver_escala)


def _px(d):
    return ImageReader(Etapa1Config()).read(_demo(d))


def test_quatro_modos_de_escala():
    with tempfile.TemporaryDirectory() as d:
        pm = _px(d)
        w_px, h_px = pm.size_px
        assert resolver_escala(pm, Etapa2Config(width_mm=80.0))[0] == 80.0                       # largura
        larg, info = resolver_escala(pm, Etapa2Config(scale_mode="fator", scale_value=0.25))     # mm por pixel
        assert abs(larg - 0.25 * w_px) < 1e-9 and abs(info["mm_por_pixel"] - 0.25) < 1e-6
        # menor trecho: a região mais fina passa a ter exatamente n mm de espessura
        larg, info = resolver_escala(pm, Etapa2Config(scale_mode="menor_trecho", scale_value=4.0))
        esp = espessuras_px(pm)
        fina = min(v for v in esp.values() if v > 0)
        assert abs(fina * info["mm_por_pixel"] - 4.0) < 0.01 and info["regiao_mais_fina"]
        # caber: a peça (com o cordão da moldura) cabe na mesa e encosta num dos lados
        cfg = Etapa2Config(scale_mode="caber", bed_mm=[200.0, 100.0])
        larg, info = resolver_escala(pm, cfg)
        altura = larg * h_px / w_px
        assert larg + cfg.border_width_mm <= 200.0 + 1e-6 and altura + cfg.border_width_mm <= 100.0 + 1e-6
        assert abs(larg + cfg.border_width_mm - 200.0) < 1e-6 or abs(altura + cfg.border_width_mm - 100.0) < 1e-6
        for ruim in (dict(scale_mode="fator"), dict(scale_mode="menor_trecho", scale_value=0), dict(scale_mode="xyz")):
            try:
                Etapa2Config(**ruim).validate()
            except ValueError:
                continue
            raise AssertionError(ruim)


def test_improduziveis_dependem_da_escala_e_fundem_como_edicao():
    with tempfile.TemporaryDirectory() as d:
        pm = _px(d)
        menor = min(pm.regions, key=lambda r: r.area_px)
        # numa escala grande a região cabe; numa pequena, não
        cfg = Etapa2Config(min_region_area_mm2=50.0)
        assert not any(i["nome"] == menor.name for i in improduziveis(pm, cfg, 400.0) if i["por_area"])
        assert any(i["nome"] == menor.name for i in improduziveis(pm, cfg, 60.0) if i["por_area"])
        assert criterio_fusao_improduziveis(pm, cfg, 400.0) is None
        assert criterio_fusao_improduziveis(pm, cfg, 60.0).startswith("menores=")
        # política "fundir": a fusão entra na lista de edições (desfazível) e o mapa fica com menos regiões
        c = _fast_cfg(0.5, d)
        c.etapa2.width_mm, c.etapa2.min_region_area_mm2, c.etapa2.unproducible_policy = 60.0, 50.0, "fundir"
        app = ImageToStl(c)
        proj = app.project_dir("demo")
        base = app.run_etapa1(_demo(d), proj)
        app.run_etapa2(proj, base)
        assert len(app.load_etapa1(proj).regions) < len(base.regions)
        assert [e["op"] for e in app.edicoes(proj)] == ["fundir"]
        app.desfazer_edicao(proj)
        assert len(app.load_etapa1(proj).regions) == len(base.regions)


def test_estimativa_e_rascunho():
    with tempfile.TemporaryDirectory() as d:
        pm = _px(d)
        fino = estimar(pm, Etapa2Config(resolution_mm=0.1), 100.0)
        grosso = estimar(pm, Etapa2Config(resolution_mm=0.5), 100.0)
        assert fino["triangulos"] > 20 * grosso["triangulos"] and fino["stl_mb"] > grosso["stl_mb"]
        assert not fino["avisos"] and estimar(pm, Etapa2Config(resolution_mm=0.1, max_triangles_warn=1000), 100.0)["avisos"]
        assert resolucao_efetiva(Etapa2Config(resolution_mm=0.1, rascunho=True)) == 0.3
        assert resolucao_efetiva(Etapa2Config(resolution_mm=0.5, rascunho=True)) == 0.5      # nunca mais fino que o pedido
        # rascunho: grade grossa e STL com outro nome; o STL "de verdade" fica intacto
        c = _fast_cfg(0.1, d)
        app = ImageToStl(c)
        proj = app.project_dir("demo")
        pmap = app.run_etapa1(_demo(d), proj)
        c.etapa2.rascunho = True
        app.run_etapa2(proj, pmap)
        app.run_etapa3(proj)
        assert os.path.isfile(os.path.join(d, "saidas", "demo_rascunho.stl"))
        assert not os.path.isfile(os.path.join(d, "saidas", "demo.stl"))
        meta = np.load(os.path.join(proj, "etapa2_texturas", "relevo.npz"))
        assert json.loads(str(meta["meta"]))["rascunho"] is True and abs(float(meta["dxdy"][0]) - 0.3) < 0.02
