"""Testes da etapa 2 (mapa de texturas, edição e relevo)."""
import json
import os
import sys
import tempfile

import numpy as np

from img_to_stl.etapa2_texturas.mapa_fisico import para_fisico  # noqa: E402
from helpers import _demo, _fast_cfg  # noqa: F401
from img_to_stl import (Etapa1Config, Etapa2Config, ImageReader, ImageToStl, PipelineConfig,  # noqa: F401,E402
                        PlanarMap, TextureLibrary, TextureTransform, TransformedTexture)
from img_to_stl.etapa2_texturas.relevo import HeightField  # noqa: F401,E402
from img_to_stl.etapa2_texturas.stl import HeightfieldMesher  # noqa: F401,E402


def test_pontos_triplices_so_viram_relevo_se_ligados():
    from img_to_stl.etapa2_texturas.relevo import ReliefBuilder
    with tempfile.TemporaryDirectory() as d:
        pm = para_fisico(ImageReader(Etapa1Config()).read(_demo(d)), 100.0)    # mapa em mm: entrada da etapa 2
        cfg = Etapa2Config(resolution_mm=0.2)
        base = ReliefBuilder(pm, cfg).build().z
        assert ReliefBuilder(pm, cfg).points == []
        cfg.model_triple_points = True
        on = ReliefBuilder(pm, cfg)
        assert len(on.points) == 4 and not np.allclose(base, on.build().z)
        # ponto de interesse sempre vira relevo, com a forma da classe
        from img_to_stl.etapa2_texturas.mapa_fisico import InterestPoint
        cfg2 = Etapa2Config(resolution_mm=0.1, point_shape_by_class={"capital": "square"})
        pm.points = [InterestPoint(0, (30.0, 40.0), "capital", "Capital A")]
        hf = ReliefBuilder(pm, cfg2).build()
        assert hf.z.max() >= cfg2.base_thickness_mm + cfg2.point_height_mm - 1e-3


def test_base_silhueta_exclui_fundo():
    from PIL import Image, ImageDraw
    with tempfile.TemporaryDirectory() as d:
        im = Image.new("RGB", (200, 150), (255, 255, 255))          # fundo branco
        dr = ImageDraw.Draw(im)
        dr.ellipse([40, 30, 160, 120], fill=(200, 40, 40))           # ilha vermelha
        path = os.path.join(d, "ilha.png")
        im.save(path)
        cfg = _fast_cfg(0.3, d)
        cfg.etapa1.ignore_color = (255, 255, 255)
        cfg.etapa2.base_mode = "silhueta"
        app = ImageToStl(cfg)
        pm = app.run_etapa1(path)
        assert any(r.ignored for r in pm.regions)
        cfg.etapa2.base_mode = "retangular"
        proj = os.path.join(d, "repositorio", "ilha")
        app.run_etapa2(proj)
        rect = app.run_etapa3(proj).validate()
        cfg.etapa2.base_mode = "silhueta"
        app = ImageToStl(cfg)
        app.run_etapa2(proj)
        sil = app.run_etapa3(proj).validate()
        assert sil["estanque"] and rect["estanque"]
        assert sil["volume_mm3"] < 0.75 * rect["volume_mm3"]         # o fundo saiu da base
