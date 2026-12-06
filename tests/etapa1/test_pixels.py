"""A etapa 1 é só imagem: tudo em pixels (y para baixo), limites relativos, projetos antigos migrados."""
import json
import os
import shutil
import tempfile

import cv2
import numpy as np

from helpers import FIXTURES, _demo
from img_to_stl import Etapa1Config, ImageReader, PlanarMap
from img_to_stl.etapa1_reconhecimento.config import converter_legado
from img_to_stl.etapa1_reconhecimento.saida import save_stage1


def test_resultado_em_pixels_y_para_baixo():
    with tempfile.TemporaryDirectory() as d:
        pm = ImageReader(Etapa1Config()).read(_demo(d))
        w, h = pm.size_px
        assert pm.labels.shape == (h, w)
        for r in pm.regions:                                   # centroide = média dos pixels da região (y para baixo)
            ys, xs = np.nonzero(pm.labels == r.id)
            assert abs(r.centroid_px[0] - (xs.mean() + 0.5)) < 1e-6 and abs(r.centroid_px[1] - (ys.mean() + 0.5)) < 1e-6
            assert r.area_px == len(xs)
        for b in pm.borders:                                   # toda fronteira cabe na imagem
            assert b.points_px.min() >= -1e-6 and b.points_px[:, 0].max() <= w + 1e-6 and b.points_px[:, 1].max() <= h + 1e-6
        # o arquivo não tem nada físico e declara o formato
        pm.save(d)
        txt = open(os.path.join(d, "resultado.json"), encoding="utf-8").read()
        data = json.loads(txt)
        assert data["versao"] == 2 and data["unidade"] == "px" and data["size_px"] == [w, h]
        assert "_mm" not in txt and "mm_per_px" not in txt
        assert PlanarMap.load(d).summary() == pm.summary()


def test_limites_relativos_valem_para_qualquer_tamanho():
    from PIL import Image
    with tempfile.TemporaryDirectory() as d:
        grande = _demo(d, "grande.png")
        im = Image.open(grande)
        pequena = os.path.join(d, "pequena.png")
        im.resize((im.width // 2, im.height // 2), Image.LANCZOS).save(pequena)
        a = ImageReader(Etapa1Config()).read(grande)
        b = ImageReader(Etapa1Config()).read(pequena)
        assert b.size_px == (a.size_px[0] // 2, a.size_px[1] // 2)
        assert len(a.regions) == len(b.regions) and len(a.borders) == len(b.borders)


def test_negativos_um_para_um():
    with tempfile.TemporaryDirectory() as d:
        cfg = Etapa1Config()
        pm = ImageReader(cfg).read(_demo(d))
        out = os.path.join(d, "e1")
        save_stage1(pm, cfg, out, [], True)
        w, h = pm.size_px
        for rel in ("regioes_niveis_de_cinza.png", os.path.join("fronteiras", "fronteiras.png"),
                    os.path.join("pontos", "pontos_marcados.png")):
            img = cv2.imread(os.path.join(out, "negativos", rel), cv2.IMREAD_UNCHANGED)
            assert img.shape[:2] == (h, w), rel                # 1 pixel = 1 pixel: sem reamostrar


def test_parametros_antigos_viram_percentuais():
    novo, largura = converter_legado({"width_mm": 150, "min_region_thickness_mm": 1.5, "min_border_length_mm": 6,
                                      "min_region_area_mm2": 45, "merge_regions": [[1, 2]], "max_regions": 9,
                                      "negatives_px_per_mm": 10, "negatives_line_mm": 0.5})
    assert largura == 150 and novo["max_regions"] == 9 and "merge_regions" not in novo
    assert abs(novo["min_region_thickness_pct"] - 1.0) < 1e-9 and abs(novo["min_border_length_pct"] - 4.0) < 1e-9
    assert abs(novo["min_region_area_pct"] - 45 / (150 * 150 * 0.75) * 100) < 1e-9 and novo["negatives_line_px"] == 5
    assert converter_legado({"max_regions": 5}) == ({"max_regions": 5}, None)        # já no formato novo: intacto
    assert Etapa1Config.from_dict({"width_mm": 150, "max_regions": 9}).max_regions == 9   # e a leitura aceita o antigo


def test_projeto_antigo_em_mm_e_migrado_ao_ler():
    """Fixture: resultado.json da versão antiga (mm, y para cima). Lido, vira o mesmo mapa que a etapa 1 de hoje."""
    old = os.path.join(FIXTURES, "projeto_v1", "etapa1_reconhecimento")
    assert "mm_per_px" in open(os.path.join(old, "resultado.json"), encoding="utf-8").read()
    migrado = PlanarMap.load(old)
    novo = ImageReader(Etapa1Config()).read(os.path.join(FIXTURES, "projeto_v1", "brasil.png"))
    assert migrado.size_px == novo.size_px and [r.name for r in migrado.regions] == [r.name for r in novo.regions]
    for a, b in zip(migrado.regions, novo.regions):
        assert abs(a.area_px - b.area_px) / b.area_px < 0.005
        assert np.hypot(a.centroid_px[0] - b.centroid_px[0], a.centroid_px[1] - b.centroid_px[1]) < 1.0
    assert len(migrado.borders) == len(novo.borders) and len(migrado.points) == len(novo.points)
    for a, b in zip(migrado.borders, novo.borders):
        assert a.points_px.shape == b.points_px.shape and np.abs(a.points_px - b.points_px).max() < 0.5
    with tempfile.TemporaryDirectory() as d:                   # regravar já grava no formato novo
        migrado.save(d)
        assert json.load(open(os.path.join(d, "resultado.json"), encoding="utf-8"))["versao"] == 2
