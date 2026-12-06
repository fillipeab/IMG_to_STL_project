"""Testes da etapa 1 (imagem -> regiões, fronteiras, pontos)."""
import json
import os
import sys
import tempfile

import numpy as np

from helpers import _demo, _fast_cfg  # noqa: F401
from img_to_stl import (Etapa1Config, Etapa2Config, ImageReader, ImageToStl, PipelineConfig,  # noqa: F401,E402
                        PlanarMap, TextureLibrary, TextureTransform, TransformedTexture)
from img_to_stl.etapa2_texturas.relevo import HeightField  # noqa: F401,E402
from img_to_stl.etapa2_texturas.stl import HeightfieldMesher  # noqa: F401,E402


def _dangling_ends(pmap):
    import collections
    cnt = collections.Counter()
    for b in pmap.borders:
        if not b.closed:
            for q in (b.points_px[0], b.points_px[-1]):
                cnt[(round(q[0], 3), round(q[1], 3))] += 1
    return [k for k, v in cnt.items() if v == 1]


def test_etapa1_regioes_nomes_familias_e_pontos_triplices():
    with tempfile.TemporaryDirectory() as d:
        pm = ImageReader(Etapa1Config()).read(_demo(d))
        assert len(pm.regions) == 7, "esperado: 6 células + 1 ilha (o ponto minúsculo deve sumir)"
        assert any(b.outer for b in pm.borders)
        assert len({r.name for r in pm.regions}) == 7 and all(r.name[:2].isdigit() for r in pm.regions)
        assert sorted(i for f in pm.families for i in f.region_ids) == list(range(7))
        assert pm.classes() == {"triplice": 4}              # sempre calculados e reportados
        assert all(len(p.regions) >= 3 for p in pm.points)


def test_familias_agrupam_cores_parecidas():
    cfg = Etapa1Config()
    cfg.family_tolerance = 0
    with tempfile.TemporaryDirectory() as d:
        img = _demo(d)
        assert len(ImageReader(cfg).read(img).families) == 7
        cfg.family_tolerance = 200                          # tudo parecido
        assert len(ImageReader(cfg).read(img).families) == 1


def test_contornos_finos_e_fronteiras_continuas():
    from PIL import Image, ImageDraw
    with tempfile.TemporaryDirectory() as d:
        base = _demo(d, "base.png")
        ref = ImageReader(Etapa1Config()).read(base)
        im = Image.open(base).convert("RGB")
        dr = ImageDraw.Draw(im)
        w, h = im.size
        dr.line([(0, h // 2), (w, h // 2)], fill=(0, 0, 0), width=2)
        dr.line([(w // 5, h // 5), (w // 5, h // 3)], fill=(20, 20, 20), width=2)
        lined = os.path.join(d, "linhas.png")
        im.save(lined)
        pm = ImageReader(Etapa1Config()).read(lined)
        assert len(pm.regions) <= len(ref.regions) + 1
        assert _dangling_ends(pm) == []
        assert pm.classes().get("triplice", 0) <= 8          # nenhum ponto falso em massa


def test_pontos_de_interesse_marcadores_e_arquivo():
    from PIL import Image, ImageDraw
    with tempfile.TemporaryDirectory() as d:
        base = _demo(d, "base.png")
        im = Image.open(base).convert("RGB")
        w, h = im.size
        dr = ImageDraw.Draw(im)
        for cx, cy in ((w * 0.25, h * 0.3), (w * 0.7, h * 0.6)):
            dr.ellipse([cx - 5, cy - 5, cx + 5, cy + 5], fill=(1, 255, 2))      # marcadores verde-limão
        marked = os.path.join(d, "marcada.png")
        im.save(marked)
        ref = ImageReader(Etapa1Config()).read(base)
        cfg = Etapa1Config(point_markers=[{"classe": "capital", "cor": [1, 255, 2], "tolerancia": 25}])
        pm = ImageReader(cfg).read(marked)
        caps = pm.points_of("capital")
        assert len(caps) == 2 and len(pm.regions) == len(ref.regions)         # marcador não vira região
        W, H = pm.size_px                                   # a etapa 1 só tem pixels, y para baixo (como a imagem)
        assert abs(caps[0].xy_px[0] - W * 0.25) < 1.5 * W / 100 and abs(caps[0].xy_px[1] - H * 0.3) < 1.5 * W / 100
        # arquivo de pontos: pixels da imagem original (x_mm/y_mm não valem mais: a etapa 1 não conhece mm)
        pts = os.path.join(d, "pontos.json")
        json.dump([{"classe": "cidade", "nome": "A", "x_px": w * 0.5, "y_px": h * 0.5},
                   {"classe": "cidade", "nome": "B", "x_px": 10, "y_px": 20}], open(pts, "w"))
        pm = ImageReader(Etapa1Config(points_file=pts)).read(base)
        a, b = pm.points_of("cidade")
        assert abs(a.xy_px[0] - W / 2) < 0.5 and abs(a.xy_px[1] - H / 2) < 0.5
        assert abs(b.xy_px[0] - 10 * W / w) < 0.5 and abs(b.xy_px[1] - 20 * H / h) < 0.5
        mm = os.path.join(d, "pontos_mm.json")
        json.dump([{"classe": "cidade", "x_mm": 10, "y_mm": 10}], open(mm, "w"))
        try:
            ImageReader(Etapa1Config(points_file=mm)).read(base)
            raise AssertionError("x_mm deveria ser recusado na etapa 1")
        except ValueError as e:
            assert "x_px" in str(e)
        csv_path = os.path.join(d, "pontos.csv")
        open(csv_path, "w").write("classe,nome,x_px,y_px\ncapital,X,10,20\n")
        assert len(ImageReader(Etapa1Config(points_file=csv_path)).read(base).points_of("capital")) == 1


def test_pasta_de_saida_completa_e_recarga_da_etapa1():
    import cv2
    with tempfile.TemporaryDirectory() as d:
        img = _demo(d, "minha_imagem.png")
        cfg = _fast_cfg(0.4, d)
        app = ImageToStl(cfg)
        pm = app.run_etapa1(img)
        proj = os.path.join(d, "repositorio", "minha_imagem")
        e1 = os.path.join(proj, "etapa1_reconhecimento")
        for f in ("identificacao.txt", "imagem_original.png"):
            assert os.path.isfile(os.path.join(proj, f)), f
        for f in ("parametros.json", "resultado.json", "rotulos.png", "parametros_e_resultados.txt", "previa.png"):
            assert os.path.isfile(os.path.join(e1, f)), f
        txt = open(os.path.join(e1, "parametros_e_resultados.txt"), encoding="utf-8").read()
        assert "número de regiões: 7" in txt and "pontos tríplices: 4" in txt
        neg = os.path.join(e1, "negativos")
        for r in pm.regions:                                           # negativos nomeados/numerados
            assert cv2.imread(os.path.join(neg, "regioes", f"regiao_{r.name}.png"), 0) is not None
        for f in ("fronteiras/fronteiras.png", "fronteiras/fronteiras_numeradas.png",
                  "pontos/pontos_triplice.png", "pontos/pontos_marcados.png"):
            assert os.path.isfile(os.path.join(neg, f)), f
        # recarrega e confere
        pm2 = PlanarMap.load(e1)
        assert np.array_equal(pm.labels, pm2.labels) and [r.name for r in pm2.regions] == [r.name for r in pm.regions]
        assert len(pm2.borders) == len(pm.borders) and pm2.classes() == pm.classes()
        assert np.allclose(pm2.borders[0].points_px, pm.borders[0].points_px, atol=1e-2)
